#!/usr/bin/env python3
"""Build and smoke-test the Windows x64 portable onedir bundle.

One command:
  python tools/build_portable.py

Steps: version consistency -> optional unit tests -> generate icon ->
PyInstaller onedir (CLI + GUI sharing one _internal) -> copy LICENSE/notices ->
frozen offline smoke tests -> zip -> SHA-256 -> extract-and-smoke the zip.
This script never runs real capture/redeem traffic and never prompts for UAC.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import tomllib
import uuid
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGING_DIR = REPO_ROOT / "packaging"
BUILD_DIR = REPO_ROOT / "build"
DIST_DIR = REPO_ROOT / "dist"
WORK_DIR = BUILD_DIR / "pyinstaller"
ICON_PATH = BUILD_DIR / "hd2bluecoin.ico"
SPEC_PATH = PACKAGING_DIR / "hd2-bluecoin.spec"
BUNDLE_DIR_NAME = "HD2 BlueCoin Case"
CLI_EXE_NAME = "hd2-bluecoin.exe"
GUI_EXE_NAME = "HD2 BlueCoin Case.exe"
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def log(message: str) -> None:
    print(f"[build_portable] {message}", flush=True)


def fail(message: str) -> None:
    raise SystemExit(f"FAILED: {message}")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run_command(args, *, cwd: Path = REPO_ROOT, env_extra: dict | None = None,
                timeout: float = 600.0) -> tuple[int, str, str]:
    env = os.environ.copy()
    if env_extra:
        env.update(env_extra)
    proc = subprocess.run(
        [str(item) for item in args],
        cwd=str(cwd), env=env, timeout=timeout, check=False,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=NO_WINDOW,
    )
    return (
        int(proc.returncode),
        proc.stdout.decode("utf-8", "replace"),
        proc.stderr.decode("utf-8", "replace"),
    )


# --------------------------------------------------------------------------- icon
def _sample_icon(x: float, y: float) -> tuple[int, int, int, int]:
    """One sample of the generated 256x256 icon (rounded dark tile + gold H coin)."""
    qx = max(abs(x - 128.0) - 74.0, 0.0)
    qy = max(abs(y - 128.0) - 74.0, 0.0)
    if qx * qx + qy * qy > 43.0 * 43.0:
        return (0, 0, 0, 0)
    t = max(0.0, min(1.0, (y - 11.0) / 234.0))
    r = round(34 + (12 - 34) * t)
    g = round(43 + (20 - 43) * t)
    b = round(58 + (36 - 58) * t)
    dist = math.sqrt((x - 128.0) ** 2 + (y - 128.0) ** 2)
    if dist <= 96.0:
        if dist > 88.0:
            return (146, 64, 14, 255)
        grad = max(0.0, min(1.0, (x + y - 160.0) / 312.0))
        r = round(253 + (217 - 253) * grad)
        g = round(230 + (119 - 230) * grad)
        b = round(138 + (6 - 138) * grad)
        if dist > 80.0:
            r, g, b = round(r * 0.86), round(g * 0.86), round(b * 0.86)
        if 66.0 <= dist <= 70.0:
            r, g, b = 180, 83, 9
        in_left = 101.0 <= x <= 116.0 and 86.0 <= y <= 170.0
        in_right = 140.0 <= x <= 155.0 and 86.0 <= y <= 170.0
        in_cross = 116.0 < x < 140.0 and 120.0 <= y <= 136.0
        if in_left or in_right or in_cross:
            r, g, b = 120, 53, 15
    return (r, g, b, 255)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data)) + tag + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def make_icon_png(size: int = 256, samples: int = 2) -> bytes:
    inv = 1.0 / samples
    total = samples * samples
    rows = bytearray()
    for py in range(size):
        rows.append(0)  # PNG filter byte: None
        for px in range(size):
            r = g = b = a = 0.0
            for sy in range(samples):
                y = py + (sy + 0.5) * inv
                for sx in range(samples):
                    x = px + (sx + 0.5) * inv
                    cr, cg, cb, ca = _sample_icon(x, y)
                    af = ca / 255.0
                    r += cr * af
                    g += cg * af
                    b += cb * af
                    a += af
            if a > 0:
                rows.extend((round(r / a), round(g / a), round(b / a), round(a / total * 255)))
            else:
                rows.extend((0, 0, 0, 0))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)  # 8-bit RGBA
    return (
        bytes([137, 80, 78, 71, 13, 10, 26, 10])
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _png_chunk(b"IEND", b"")
    )


def write_icon_ico(path: Path) -> None:
    png = make_icon_png(256, samples=2)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 6 + 16)
    path.write_bytes(header + entry + png)


# ------------------------------------------------------------------------ version
def read_and_validate_version() -> str:
    init_text = (REPO_ROOT / "hd2bluecoin" / "__init__.py").read_text(encoding="utf-8")
    version = None
    for line in init_text.splitlines():
        if line.startswith("__version__"):
            version = line.split("=", 1)[1].strip().strip(chr(34) + chr(39))
            break
    if not version:
        fail("could not read __version__ from hd2bluecoin/__init__.py")
    project = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project_version = project["project"]["version"]
    if project_version != version:
        fail(f"version mismatch: pyproject.toml={project_version} vs hd2bluecoin={version}")
    return version


# ---------------------------------------------------------------------- licensing
def _copy_license(source: Path, dest_dir: Path, stem: str, copied: list[str], *, required: bool = False) -> None:
    if not source.is_file():
        if required:
            fail(f"required license file missing: {source}")
        return
    target = dest_dir / f"{stem}-{source.name}"
    index = 1
    while target.exists():
        target = dest_dir / f"{stem}-{index}-{source.name}"
        index += 1
    shutil.copyfile(source, target)
    copied.append(target.name)


def _metadata_license_files(dist_name: str) -> list[Path]:
    dist = importlib.metadata.distribution(dist_name)
    out: list[Path] = []
    for item in dist.files or []:
        lowered = str(item).replace(chr(92), "/").lower()
        if "licenses/" in lowered or "license" in lowered or "copying" in lowered:
            source = Path(dist.locate_file(item))
            if source.is_file() and source not in out:
                out.append(source)
    return sorted(out)
def collect_third_party_notices(bundle_dir: Path, version: str) -> None:
    licenses_dir = bundle_dir / "licenses"
    if licenses_dir.exists():
        shutil.rmtree(licenses_dir)
    licenses_dir.mkdir(parents=True, exist_ok=True)
    entries: list[tuple[str, str, str, list[str]]] = []

    def add(label: str, comp_version: str, expression: str, dist_name: str | None,
            sources: list[Path], *, required: bool = False) -> None:
        copied: list[str] = []
        for source in sources:
            _copy_license(source, licenses_dir, dist_name or "component", copied, required=required)
        entries.append((label, comp_version, expression, copied))

    python_version = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    add("Python runtime", python_version, "PSF-2.0", "Python",
        [Path(sys.base_prefix) / "LICENSE.txt"], required=True)
    tcl_sources = [
        Path(sys.base_prefix) / "tcl" / "tk8.6" / "license.terms",
        Path(sys.base_prefix) / "tcl" / "tcl8.6" / "license.terms",
        Path(sys.base_prefix) / "tcl" / "tcl8" / "license.terms",
    ]
    tcl_source = next((path for path in tcl_sources if path.is_file()), None)
    try:
        import tkinter
        tk_version = str(tkinter.TkVersion)
    except Exception:
        tk_version = "8.6"
    add("Tcl/Tk runtime (Tkinter)", tk_version, "Tcl/Tk license", "TclTk",
        [tcl_source] if tcl_source else [])
    for dist_name, label in (
        ("cryptography", "cryptography (and OpenSSL libraries bundled with it)"),
        ("cffi", "cffi"),
        ("bcrypt", "bcrypt"),
        ("pycparser", "pycparser"),
    ):
        try:
            meta = importlib.metadata.metadata(dist_name)
            expression = meta.get("License-Expression") or meta.get("License") or "see license text"
            add(label, meta.get("Version", "unknown"), str(expression), dist_name,
                _metadata_license_files(dist_name), required=(dist_name in ("cryptography", "cffi")))
        except importlib.metadata.PackageNotFoundError:
            if dist_name in ("cryptography", "cffi"):
                fail(f"required distribution metadata missing: {dist_name}")
    try:
        add("PyInstaller bootloader", importlib.metadata.version("PyInstaller"),
            "GPL-2.0-or-later with the PyInstaller bootloader exception", "PyInstaller",
            _metadata_license_files("PyInstaller"), required=True)
    except importlib.metadata.PackageNotFoundError:
        fail("PyInstaller is not installed")

    notice: list[str] = [
        f"HD2 BlueCoin Case {version} - third-party notices",
        "=" * 60,
        "This portable bundle includes the following third-party components.",
        "Full license texts are in the licenses/ directory next to this file.",
        "The application itself is GPL-3.0-only; see LICENSE at the bundle root.",
        "",
    ]
    for label, comp_version, expression, copied in entries:
        notice.append(f"* {label} {comp_version} - {expression}")
        if copied:
            notice.append("  License text: " + ", ".join("licenses/" + name for name in copied))
        else:
            notice.append("  License text was not found in the build environment; see the upstream project.")
        notice.append("")
    notice.extend([
        "Notes:",
        "- OpenSSL 3 shared libraries are distributed inside the cryptography wheels.",
        "- Microsoft Visual C++ runtime DLLs are redistributed per the Microsoft VC runtime license.",
        "- The Tcl/Tk license file shipped with the local Tk installation is included as TclTk-license.terms.",
        "- Build metadata and hashes are in BUILD_INFO.txt and the release SHA256SUMS.txt; no account data is included.",
        "",
    ])
    (bundle_dir / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(notice), encoding="utf-8")


# -------------------------------------------------------------------- bundle info
def _git_info() -> tuple[str, bool]:
    try:
        head = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
        )
        commit = head.stdout.decode("ascii", "replace").strip() if head.returncode == 0 else "unknown"
        status = subprocess.run(
            ["git", "status", "--porcelain"], cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=False,
        )
        dirty = bool(status.stdout.strip()) if status.returncode == 0 else True
        return commit or "unknown", dirty
    except OSError:
        return "unknown", True


def write_build_info(bundle_dir: Path, version: str) -> None:
    commit, dirty = _git_info()
    try:
        pyinstaller_version = importlib.metadata.version("PyInstaller")
    except importlib.metadata.PackageNotFoundError:
        pyinstaller_version = "unknown"
    dirty_text = "yes" if dirty else "no"
    arch = os.environ.get("PROCESSOR_ARCHITECTURE", "unknown")
    lines = [
        "name: HD2 BlueCoin Case",
        f"version: {version}",
        f"built_utc: {datetime.now(timezone.utc).isoformat()}",
        f"git_commit: {commit}",
        f"source_tree_dirty: {dirty_text}",
        f"python: {sys.version.split()[0]}",
        f"platform: {sys.platform} / {os.name} / {arch}",
        f"pyinstaller: {pyinstaller_version}",
        "bundle_layout: onedir (shared _internal)",
        "code_signing: unsigned",
        "live_validated: no (offline smoke only for this frozen build)",
        "",
        "Contents: HD2 BlueCoin Case.exe (GUI), hd2-bluecoin.exe (CLI), _internal/, docs, licenses/.",
        "",
    ]
    (bundle_dir / "BUILD_INFO.txt").write_text("\n".join(lines), encoding="utf-8")


def copy_bundle_docs(bundle_dir: Path) -> None:
    for name in ("README.md", "CHANGELOG.md"):
        source = REPO_ROOT / name
        if source.is_file():
            shutil.copyfile(source, bundle_dir / name)
    shutil.copyfile(REPO_ROOT / "LICENSE", bundle_dir / "LICENSE")
    shutil.copyfile(PACKAGING_DIR / "PORTABLE_README.txt", bundle_dir / "PORTABLE_README.txt")
# ----------------------------------------------------------------------- smoke
def _write_synthetic_inputs(root: Path) -> tuple[Path, Path, str, bytes]:
    token = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/frozen-smoke"))
    block = bytes((index * 29 + 7) & 255 for index in range(512))
    token_file = root / "synthetic_token.txt"
    block_file = root / "synthetic_block.bin"
    token_file.write_text(token + "\n", encoding="ascii")
    block_file.write_bytes(block)
    return token_file, block_file, token, block


def _smoke_cli_redeem(cli: Path, workdir: Path, token_file: Path, block_file: Path,
                      token: str, block: bytes) -> None:
    rc, out, err = run_command([cli, "redeem", "--token-file", token_file,
                                "--keyblock-file", block_file, "--json"], cwd=workdir, timeout=60)
    if rc != 0:
        fail(f"frozen CLI dry-run failed (rc={rc}): {err.strip()[-500:]}")
    try:
        plan = json.loads(out)
    except Exception as exc:
        fail(f"frozen CLI dry-run output is not JSON: {exc}")
    if (plan.get("mode") != "dry-run" or plan.get("reward_mix_id") != 2254107389
            or plan.get("activities") != [2140130854]):
        fail("frozen CLI dry-run plan is not the default single-reward selection")
    if plan.get("max_requests") != 1 or plan.get("keyblock_bytes") != 512:
        fail("frozen CLI dry-run plan limits are not one request per default pass")
    combined = out + err
    if token in combined or block.hex() in combined:
        fail("frozen CLI dry-run leaked token or keyblock bytes")
    # Exercise the new bounded-retry/burst policy in a network-free plan.
    rc, out, err = run_command([cli, "redeem", "--token-file", token_file,
                                "--keyblock-file", block_file, "--send-mode", "burst",
                                "--batch-size", "2", "--batch-count", "3",
                                "--batch-cooldown", "60", "--json"], cwd=workdir, timeout=60)
    if rc != 0:
        fail(f"frozen CLI burst dry-run failed (rc={rc}): {err.strip()[-500:]}")
    try:
        burst = json.loads(out)
    except Exception as exc:
        fail(f"frozen CLI burst dry-run output is not JSON: {exc}")
    expected = {"mode": "dry-run", "reward_mix_id": 2254107389, "activities": [2140130854],
                "passes_requested": 6, "send_mode": "burst", "batch_size": 2, "batch_count": 3,
                "batch_cooldown_seconds": 60.0, "pass_interval_seconds": None,
                "rate_limit_cooldown_seconds": 65.0, "max_rate_limit_retries": 3,
                "max_requests": 6, "max_http_attempts_without_429": 9, "keyblock_bytes": 512}
    for key, value in expected.items():
        if burst.get(key) != value:
            fail(f"frozen CLI burst dry-run field {key} was {burst.get(key)!r}, expected {value!r}")
    combined = out + err
    if token in combined or block.hex() in combined:
        fail("frozen CLI burst dry-run leaked token or keyblock bytes")


def smoke_frozen_bundle(bundle_dir: Path, version: str) -> None:
    cli = bundle_dir / CLI_EXE_NAME
    gui = bundle_dir / GUI_EXE_NAME
    for required in (cli, gui, bundle_dir / "_internal", bundle_dir / "LICENSE",
                     bundle_dir / "THIRD_PARTY_NOTICES.txt", bundle_dir / "PORTABLE_README.txt",
                     bundle_dir / "BUILD_INFO.txt"):
        if not required.exists():
            fail(f"bundle output missing: {required.name}")
    rc, out, err = run_command([cli, "--version"], cwd=bundle_dir, timeout=60)
    if rc != 0 or version not in out:
        fail(f"frozen CLI --version failed: rc={rc} out={out!r} err={err!r}")
    log(f"frozen CLI --version: {out.strip()}")
    with tempfile.TemporaryDirectory(prefix="hd2bc-smoke-") as td:
        root = Path(td)
        token_file, block_file, token, block = _write_synthetic_inputs(root)
        _smoke_cli_redeem(cli, root, token_file, block_file, token, block)
        # Exercise the packaged Windows DPAPI vault with a synthetic UUID only.
        vault_file = root / "smoke_session_vault.dat"
        vault_env = {"HD2_BLUECOIN_VAULT_FILE": str(vault_file)}
        rc, out, err = run_command([cli, "token", "save", "--token-file", token_file], cwd=root, env_extra=vault_env, timeout=60)
        if rc != 0 or not vault_file.is_file() or token in out + err:
            fail(f"frozen CLI DPAPI vault save smoke failed: rc={rc} out={out!r} err={err!r}")
        rc, out, err = run_command([cli, "token", "status", "--json"], cwd=root, env_extra=vault_env, timeout=60)
        try:
            status = json.loads(out)
        except Exception as exc:
            fail(f"frozen CLI vault status is not JSON: {exc}")
        if rc != 0 or not status.get("exists") or not status.get("readable") or status.get("token_sha8") != hashlib.sha256(token.encode()).hexdigest()[:8]:
            fail(f"frozen CLI DPAPI vault status smoke failed: rc={rc} payload={status!r}")
        rc, out, err = run_command([cli, "token", "delete"], cwd=root, env_extra=vault_env, timeout=60)
        if rc != 0 or vault_file.exists() or token in out + err:
            fail(f"frozen CLI DPAPI vault delete smoke failed: rc={rc} err={err!r}")
        rc, out, err = run_command([cli, "redeem", "--token-file", token_file,
                                    "--keyblock-file", block_file, "--delay", "31"], cwd=root, timeout=60)
        if rc != 2:
            fail(f"frozen CLI invalid-input exit code was {rc}, expected 2")
        forbidden = bundle_dir / "should-not-be-written.txt"
        if forbidden.exists():
            forbidden.unlink()
        rc, out, err = run_command([cli, "capture", "--out", forbidden], cwd=root, timeout=60)
        if rc != 2 or forbidden.exists():
            fail("frozen CLI did not refuse --out inside the frozen bundle")
        home = root / "capture_smoke"
        home.mkdir()
        outside_state = root / "outside-state.json"
        outside_state.write_text("{}", encoding="utf-8")
        env_extra = {"HD2_BLUECOIN_CAPTURE_DIR": str(home)}
        for label, exe in (("cli", cli), ("gui", gui)):
            result_file = home / f"helper-result-{label}.json"
            rc, out, err = run_command([
                exe, "--internal-privileged-helper", "arm",
                "--state-file", outside_state, "--result-file", result_file,
            ], cwd=root, env_extra=env_extra, timeout=60)
            if rc != 1 or not result_file.is_file():
                fail(f"{label} frozen helper dispatch failed: rc={rc} err={err!r}")
            payload = json.loads(result_file.read_text(encoding="utf-8"))
            payload_error = str(payload.get("error", ""))
            if payload.get("ok") is not False or "outside the approved capture directory" not in payload_error:
                fail(f"{label} frozen helper validation payload is unexpected")
        smoke_file = root / "gui-smoke.json"
        gui_env = dict(env_extra)
        gui_env["HD2_BLUECOIN_GUI_SMOKE_FILE"] = str(smoke_file)
        rc, out, err = run_command([gui], cwd=root, env_extra=gui_env, timeout=90)
        if rc != 0 or not smoke_file.is_file():
            fail(f"frozen GUI initialization smoke failed: rc={rc} err={err!r}")
        gui_state = json.loads(smoke_file.read_text(encoding="utf-8"))
        if gui_state.get("ok") is not True or gui_state.get("app_version") != version:
            fail(f"frozen GUI smoke payload unexpected: {gui_state!r}")
        if int(gui_state.get("root_children", 0)) < 1 or gui_state.get("phase") != "start":
            fail(f"frozen GUI did not render its initial window: {gui_state!r}")
        system_level = gui_state.get("system_level")
        log(f"frozen GUI initialization ok (system_level={system_level})")
    log("frozen offline smoke: CLI dry-run, invalid input, protected --out, helper dispatch (CLI+GUI), GUI init OK")


def create_zip(bundle_dir: Path, zip_path: Path, version: str) -> None:
    root_name = f"hd2-bluecoin-case-{version}-windows-x64"
    files = sorted(path for path in bundle_dir.rglob("*") if path.is_file())
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            arcname = root_name + "/" + path.relative_to(bundle_dir).as_posix()
            archive.write(path, arcname)
    with zipfile.ZipFile(zip_path) as archive:
        names = archive.namelist()
        bad = [name for name in names if name.lower().endswith((".pem", ".key", ".pfx", ".p12", ".token"))
               or "session_token" in name.lower()]
        if bad:
            fail(f"zip contains private-looking file names: {bad[:5]}")
    log(f"zip entries: {len(files)}")


def smoke_zip(zip_path: Path, version: str) -> None:
    with tempfile.TemporaryDirectory(prefix="hd2bc-extract-") as td:
        root = Path(td)
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(root)
        bundle = root / f"hd2-bluecoin-case-{version}-windows-x64"
        cli = bundle / CLI_EXE_NAME
        if not cli.is_file():
            fail(f"extracted zip missing {CLI_EXE_NAME}")
        rc, out, err = run_command([cli, "--version"], cwd=root, timeout=60)
        if rc != 0 or version not in out:
            fail(f"extracted frozen CLI --version failed: rc={rc} out={out!r} err={err!r}")
        token_file, block_file, token, block = _write_synthetic_inputs(root)
        _smoke_cli_redeem(cli, root, token_file, block_file, token, block)
    log("clean extraction smoke from the zip: version + dry-run OK")


# ------------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the Windows x64 portable onedir ZIP")
    parser.add_argument("--skip-tests", action="store_true", help="skip the Python unittest suite before building")
    parser.add_argument("--no-smoke", action="store_true", help="skip frozen/extraction smoke checks")
    args = parser.parse_args(argv)
    if os.name != "nt":
        fail("the portable bundle is built on Windows only")
    version = read_and_validate_version()
    log(f"version: {version}")
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        fail("PyInstaller is not installed; run: python -m pip install .[build]")
    if not args.skip_tests:
        log("running unit tests ...")
        rc, out, err = run_command([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                                   cwd=REPO_ROOT, timeout=300)
        if rc != 0:
            print(out[-2500:])
            print(err[-2500:])
            fail("unit tests failed; aborting build")
        tail = [line for line in err.splitlines() if line.startswith("Ran ") or line == "OK" or line.startswith("FAILED")]
        log("unit tests: " + " / ".join(tail[-3:]))
    log("generating icon ...")
    write_icon_ico(ICON_PATH)
    log("running PyInstaller onedir build (CLI + windowed GUI) ...")
    rc, out, err = run_command([
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", DIST_DIR, "--workpath", WORK_DIR, SPEC_PATH,
    ], cwd=REPO_ROOT, timeout=900)
    if rc != 0:
        print(out[-4000:])
        print(err[-4000:])
        fail(f"PyInstaller failed with exit code {rc}")
    bundle_dir = DIST_DIR / BUNDLE_DIR_NAME
    if not bundle_dir.is_dir():
        fail(f"PyInstaller did not produce {bundle_dir}")
    log("copying docs, GPL license, build info and third-party notices ...")
    copy_bundle_docs(bundle_dir)
    collect_third_party_notices(bundle_dir, version)
    write_build_info(bundle_dir, version)
    if not args.no_smoke:
        smoke_frozen_bundle(bundle_dir, version)
    zip_path = DIST_DIR / f"hd2-bluecoin-case-{version}-windows-x64-portable.zip"
    log("creating portable zip ...")
    create_zip(bundle_dir, zip_path, version)
    digest = sha256_file(zip_path)
    sums = DIST_DIR / "SHA256SUMS.txt"
    sums.write_text(f"{digest}  {zip_path.name}\n", encoding="ascii")
    if not args.no_smoke:
        smoke_zip(zip_path, version)
    size_mb = zip_path.stat().st_size / (1024 * 1024)
    print("")
    log("BUILD OK")
    log(f"bundle dir : {bundle_dir}")
    log(f"zip        : {zip_path} ({size_mb:.1f} MiB)")
    log(f"sha256     : {digest}")
    log(f"checksums  : {sums}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
