#!/usr/bin/env python3
"""Pre-publish hygiene check for this repository's tracked text files.

GPL-3.0-only copy adapted from the author's MIT-licensed
hd2-signature-lab/tools/check_hygiene.py and relicensed here by the
copyright holder.

This is a guard rail, not a proof that a release contains no sensitive data.
It combines conservative structural checks (credential-shaped text, opaque
high-entropy-looking literals, binary/key files, machine-specific paths) with
an optional local denylist of exact secret strings.

For a real audit, create a file OUTSIDE the repository containing one literal
value per line that must never appear in published text, for example the
current session UUID, captured X-Signature values, and the base64/hex encodings
of local keyblocks. Do not put that file, or the values, in this repository.
The scanner never prints matched values, only a file, line and rule.

Usage:
    python tools/check_hygiene.py
    python tools/check_hygiene.py --repo . --secrets %LOCALAPPDATA%/HD2SignatureLab/denylist.txt

Exit codes: 0 clean, 1 findings, 2 operational error.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

MAX_SCAN_BYTES = 16 * 1024 * 1024

# Tracked files with these shapes should never be published from this repo.
PATH_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("private-directory", re.compile(r"(?i)(?:^|/)(?:private|capture-out|ring|ring_candidates)(?:/|$)")),
    ("credential-or-key-file", re.compile(
        r"(?i)(?:^|/)(?:\.env(?:\.[^/]*)?|[^/]+\.(?:token|pem|key|pfx|p12|crt|cer|blob|bin|pyc)|token[^/]*\.txt|session_token\.txt|req_[^/]*\.txt)$"
    )),
    ("game-executable-or-dump", re.compile(r"(?i)(?:^|/)[^/]*(?:helldivers2|hd2proxy)[^/]*\.(?:exe|dll|zip)$")),
]

TEXT_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("authorization-session-uuid", re.compile(
        r"(?im)^\s*authorization\s*:\s*session\s+[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\s*$"
    )),
    ("uuid-literal", re.compile(
        r"(?i)\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"
    )),
    ("pem-private-key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH )?PRIVATE KEY-----")),
    ("machine-specific-path", re.compile(
        r"(?i)(?:\b[A-Z]:[\\/]mod\b|\b[A-Z]:[\\/]Users[\\/]Admin\b|\bhd2-" r"kernel-research\b)"
    )),
    ("opaque-hex-literal", re.compile(r"(?i)(?<![0-9a-f])[0-9a-f]{256,}(?![0-9a-f])")),
    ("opaque-base64-literal", re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{600,}={0,2}(?![A-Za-z0-9+/=])")),
]


@dataclass(frozen=True)
class Finding:
    path: str
    rule: str
    line: int | None = None


def classify_path(rel_path: str) -> str | None:
    normalized = rel_path.replace("\\", "/")
    for rule, pattern in PATH_RULES:
        if pattern.search(normalized):
            return rule
    return None


def load_secret_strings(path: str | Path) -> list[str]:
    """Load exact secret strings; blank lines and '#' comments are ignored."""
    secrets: list[str] = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        value = raw.strip()
        if not value or value.startswith("#"):
            continue
        if len(value) < 16:
            raise ValueError("denylist entries must be at least 16 characters long")
        if value not in secrets:
            secrets.append(value)
    return secrets


def inspect_bytes(rel_path: str, data: bytes, secrets: list[str] | tuple[str, ...] = ()) -> list[Finding]:
    normalized = rel_path.replace("\\", "/")
    findings: list[Finding] = []
    path_rule = classify_path(normalized)
    if path_rule:
        findings.append(Finding(normalized, path_rule))
    if len(data) > MAX_SCAN_BYTES:
        findings.append(Finding(normalized, "file-too-large-to-audit"))
        return findings
    if b"\x00" in data:
        findings.append(Finding(normalized, "binary-file"))
        return findings
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        findings.append(Finding(normalized, "non-utf8-text"))
        return findings
    for rule, pattern in TEXT_RULES:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            findings.append(Finding(normalized, rule, line))
    for secret in secrets:
        start = 0
        while True:
            pos = text.find(secret, start)
            if pos < 0:
                break
            line = text.count("\n", 0, pos) + 1
            findings.append(Finding(normalized, "matches-local-denylist", line))
            start = pos + len(secret)
    return findings


def tracked_files(repo: str | Path) -> list[str]:
    proc = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-z"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError("git ls-files failed: " + proc.stderr.decode("utf-8", "replace").strip())
    return [part.decode("utf-8") for part in proc.stdout.split(b"\x00") if part]


def scan_repository(repo: str | Path, secrets: list[str] | tuple[str, ...] = ()) -> tuple[int, list[Finding]]:
    root = Path(repo)
    files = tracked_files(root)
    findings: list[Finding] = []
    for rel in files:
        fp = root / rel
        if fp.is_symlink():
            findings.append(Finding(rel, "tracked-symlink"))
            continue
        if not fp.is_file():
            findings.append(Finding(rel, "tracked-file-unreadable"))
            continue
        findings.extend(inspect_bytes(rel, fp.read_bytes(), secrets))
    return len(files), findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Scan tracked text files for credential/key material")
    ap.add_argument("--repo", default=str(Path(__file__).resolve().parent.parent), help="git checkout to inspect")
    ap.add_argument("--secrets", help="local, untracked file of exact secret strings to deny (never printed)")
    args = ap.parse_args(argv)
    try:
        secrets = load_secret_strings(args.secrets) if args.secrets else []
        count, findings = scan_repository(args.repo, secrets)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if findings:
        for finding in findings:
            location = finding.path + (f":{finding.line}" if finding.line else "")
            print(f"FAIL {location}: {finding.rule}")
        print(f"REJECTED: {len(findings)} finding(s) across {count} tracked files (matched values are not shown).")
        return 1
    print(f"OK: {count} tracked files passed structural checks" + (" and local denylist" if secrets else "") + ".")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
