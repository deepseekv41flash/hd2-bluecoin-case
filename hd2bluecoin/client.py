"""Sequential ActivityV2 reward client for the legacy request-signing profile.

This is the product-style application case built on the signing primitives
from https://github.com/deepseekv41flash/hd2-signature-lab (MIT). A pass sends
at most one request per configured activity; callers may explicitly request a
bounded number of sequential passes with the same session token.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import secrets
import ssl
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from .constants import API_HOST
from .signing import KEYBLOCK_SIZE, SigningError, compute_signature, ct_now

HOST = API_HOST
ACTIVITY_PATH = "/api/Operation/Mission/ActivityV2"
TOKEN_PROBE_PATH = "/api/FriendsV2/FriendCode"

# Legacy profile historically used by the third-party blue-coin tool and
# verified in the author's private test-account research.
LEGACY_UA = "Stingray WIN64 : stingray:46805 437a3d445f9df7662b60086ac8ae3c65b5c95da6"
LEGACY_KEY_ID = "t8w6"

# The three built-in activity IDs that returned server-side rewards during
# the 2026-12-13 test-account run. Low-level helpers still accept arbitrary
# activity tuples; product sends select exactly one reward mixId per pass.
KNOWN_ACTIVITIES: tuple[int, ...] = (2140130854, 170839374, 1967761220)

# Observed reward currencies returned by the three known activities.  Medals
# are reported twice by the same response: 1276729503 is the spendable medal
# balance and 2398121714 is the cumulative total-medals counter.  They cannot
# be requested separately, so either medal ID selects activity 170839374.
SUPER_CREDITS_MIX_ID = 2254107389
MEDALS_AVAILABLE_MIX_ID = 1276729503
MEDALS_TOTAL_MIX_ID = 2398121714
REQUISITION_MIX_ID = 3608481516
REWARD_MIX_TO_ACTIVITY: dict[int, int] = {
    SUPER_CREDITS_MIX_ID: 2140130854,
    MEDALS_AVAILABLE_MIX_ID: 170839374,
    MEDALS_TOTAL_MIX_ID: 170839374,
    REQUISITION_MIX_ID: 1967761220,
}
KNOWN_REWARD_MIX_IDS: tuple[int, ...] = tuple(REWARD_MIX_TO_ACTIVITY)
# Product-facing reward choices: one entry per real reward activity.  Both medal
# accounting IDs stay in REWARD_MIX_TO_ACTIVITY for compatibility/response
# interpretation, but 2398121714 is only the cumulative counter returned beside
# a medal grant and is not offered as a second selectable reward.
SELECTABLE_REWARD_MIX_IDS: tuple[int, ...] = (
    SUPER_CREDITS_MIX_ID, MEDALS_AVAILABLE_MIX_ID, REQUISITION_MIX_ID,
)
DEFAULT_REWARD_MIX_ID = SUPER_CREDITS_MIX_ID
DEFAULT_DELAY_SECONDS = 0.75
MAX_PASSES = 200
MAX_BATCH_SIZE = 20
DEFAULT_PASS_INTERVAL_SECONDS = 25.0
DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS = 65.0
DEFAULT_MAX_RATE_LIMIT_RETRIES = 3
DEFAULT_BATCH_SIZE = 8
DEFAULT_BATCH_COUNT = 1
DEFAULT_BATCH_COOLDOWN_SECONDS = 65.0

UUID_RE = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class ClientError(ValueError):
    """Invalid client input or configuration."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _make_default_opener() -> urllib.request.OpenerDirector:
    """Direct TLS with certificate verification and no proxy/redirect hooks."""
    context = ssl.create_default_context()
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=context),
        _NoRedirect(),
    )


def token_sha8(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:8]


def read_session_token(path: str | Path) -> str:
    text = Path(path).read_text(encoding="utf-8-sig").strip()
    if text.lower().startswith("session "):
        text = text.split(None, 1)[1].strip()
    if not UUID_RE.fullmatch(text):
        raise ClientError(
            "token file must contain the 36-character session UUID "
            "(obtain one with the built-in `hd2-bluecoin capture` command or a current session UUID)"
        )
    return text


def _check_activity_id(activity_id: int) -> None:
    if (
        not isinstance(activity_id, int)
        or isinstance(activity_id, bool)
        or not (1 <= activity_id <= 0xFFFFFFFF)
    ):
        raise ClientError("activity_id must be an unsigned 32-bit non-zero integer")


def _check_u32_value(value: int, name: str) -> None:
    if not isinstance(value, int) or isinstance(value, bool) or not (1 <= value <= 0xFFFFFFFF):
        raise ClientError(f"{name} must be an unsigned 32-bit non-zero integer")


def activity_for_reward_mix(mix_id: int) -> int:
    """Return the one ActivityV2 ID that yields the selected reward mixId.

    Both medal IDs are aliases for the same activity and always arrive as a
    pair (spendable balance + cumulative total).  Other mixIds are refused;
    there is no guessing or fallback to the historical three-request pass.
    """
    if not isinstance(mix_id, int) or isinstance(mix_id, bool) or mix_id not in REWARD_MIX_TO_ACTIVITY:
        allowed = ", ".join(str(value) for value in SELECTABLE_REWARD_MIX_IDS)
        raise ClientError(f"reward_mix_id must be one of: {allowed}")
    return REWARD_MIX_TO_ACTIVITY[mix_id]


def _validate_headers(*, token: str, ua: str, key_id: str) -> None:
    if not isinstance(token, str) or not UUID_RE.fullmatch(token):
        raise ClientError("token must be a bare 36-character session UUID")
    if not isinstance(ua, str) or not ua:
        raise ClientError("UA must not be empty")
    try:
        ua.encode("latin-1")
    except UnicodeEncodeError as exc:
        raise ClientError("UA must be latin-1 header text") from exc
    if "\r" in ua or "\n" in ua:
        raise ClientError("UA must not contain newlines")
    if not isinstance(key_id, str) or not key_id.isascii() or not key_id:
        raise ClientError("key_id must be non-empty ASCII")
    if "\r" in key_id or "\n" in key_id:
        raise ClientError("key_id must not contain newlines")


def validate_run_inputs(
    *,
    token: str,
    ua: str,
    key_id: str,
    keyblock: bytes,
    activities: tuple[int, ...] | list[int],
    timeout: float,
    delay: float,
    passes: int = 1,
    pass_interval: float = DEFAULT_PASS_INTERVAL_SECONDS,
) -> None:
    _validate_headers(token=token, ua=ua, key_id=key_id)
    if not isinstance(keyblock, (bytes, bytearray)) or len(keyblock) != KEYBLOCK_SIZE:
        raise ClientError("keyblock must be exactly 512 bytes")
    if not activities:
        raise ClientError("at least one activity ID is required")
    for activity_id in activities:
        _check_activity_id(activity_id)
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not (0 < float(timeout) <= 120.0):
        raise ClientError("timeout must be greater than 0 and at most 120 seconds")
    if not isinstance(delay, (int, float)) or isinstance(delay, bool) or not (0 <= float(delay) <= 30.0):
        raise ClientError("delay must be between 0 and 30 seconds")
    if not isinstance(passes, int) or isinstance(passes, bool) or not (1 <= passes <= MAX_PASSES):
        raise ClientError(f"passes must be an integer between 1 and {MAX_PASSES}")
    if (
        not isinstance(pass_interval, (int, float)) or isinstance(pass_interval, bool)
        or not (0 <= float(pass_interval) <= 300.0)
    ):
        raise ClientError("pass interval must be between 0 and 300 seconds")


def build_activity_payload(
    activity_id: int,
    *,
    unique_id: int | None = None,
    object_id: int | None = None,
    mission_id: str | None = None,
) -> dict:
    """Build the compact ActivityV2 body shape used by the legacy client."""
    _check_activity_id(activity_id)
    if unique_id is None:
        unique_id = secrets.randbelow(0xFFFFFFFF) + 1
    if object_id is None:
        object_id = secrets.randbelow(0xFFFFFFFF) + 1
    _check_u32_value(unique_id, "unique_id")
    _check_u32_value(object_id, "object_id")
    if mission_id is None:
        mission_id = str(uuid.uuid4())
    if not isinstance(mission_id, str) or not mission_id:
        raise ClientError("mission_id must be a non-empty string")
    return {
        "uniqueId": unique_id,
        "activityId32": activity_id,
        "missionId": mission_id,
        "objectId": object_id,
        "gmiStr": "",
        "participants": [],
    }


def encode_activity_payload(payload: dict) -> bytes:
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def build_activity_request(
    *,
    token: str,
    ua: str,
    key_id: str,
    keyblock: bytes,
    activity_id: int,
    ct: int | None = None,
    unique_id: int | None = None,
    object_id: int | None = None,
    mission_id: str | None = None,
) -> tuple[urllib.request.Request, dict, bytes, int, str]:
    payload = build_activity_payload(
        activity_id, unique_id=unique_id, object_id=object_id, mission_id=mission_id
    )
    body = encode_activity_payload(payload)
    if ct is None:
        ct = ct_now()
    sig = compute_signature(
        body=body, ct=ct, user_agent=ua, key_id=key_id, keyblock=keyblock
    )
    headers = {
        "User-Agent": ua,
        "Accept-Encoding": "gzip",
        "Authorization": "session " + token,
        "Content-Type": "application/json",
        "Accept": "application/json",
        "ct": str(ct),
        "X-Signature": sig,
        "Key_ID": key_id,
        "Accept-Language": "en-US",
    }
    req = urllib.request.Request(
        "https://" + HOST + ACTIVITY_PATH, data=body, method="POST", headers=headers
    )
    return req, payload, body, ct, sig


def _extract_rewards(doc: object) -> list[dict[str, int]]:
    """Keep only numeric mixId/amount pairs; never retain platformAccountId."""
    if not isinstance(doc, dict) or not isinstance(doc.get("rewards"), list):
        return []
    out: list[dict[str, int]] = []
    for group in doc["rewards"]:
        if not isinstance(group, dict) or not isinstance(group.get("rewards"), list):
            continue
        for item in group["rewards"]:
            if not isinstance(item, dict):
                continue
            mix_id, amount = item.get("mixId"), item.get("amount")
            if (
                isinstance(mix_id, int) and not isinstance(mix_id, bool)
                and isinstance(amount, int) and not isinstance(amount, bool)
            ):
                out.append({"mixId": mix_id, "amount": amount})
    return out


def _safe_error_fields(body: bytes, *, redact: str = "") -> dict:
    if not body or len(body) > 4096:
        return {}
    try:
        doc = json.loads(body.decode("utf-8"))
    except Exception:
        return {}
    if not isinstance(doc, dict):
        return {}
    out: dict = {}
    for key in ("errorCode", "message", "error"):
        value = doc.get(key)
        if not isinstance(value, (str, int, float)) or isinstance(value, bool):
            continue
        if isinstance(value, str):
            if redact:
                value = value.replace(redact, "<redacted>")
            value = value[:200]
        out[key] = value
    return out


def _decode_body(raw: bytes) -> bytes:
    if raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    return raw


def send_activity(
    *,
    token: str,
    ua: str,
    key_id: str,
    keyblock: bytes,
    activity_id: int,
    timeout: float = 20.0,
    opener=None,
    ct: int | None = None,
    unique_id: int | None = None,
    object_id: int | None = None,
    mission_id: str | None = None,
) -> dict:
    """Send exactly one signed ActivityV2 POST; never retries."""
    validate_run_inputs(
        token=token, ua=ua, key_id=key_id, keyblock=keyblock,
        activities=(activity_id,), timeout=timeout, delay=0,
    )
    req, payload, body, ct_value, sig = build_activity_request(
        token=token, ua=ua, key_id=key_id, keyblock=keyblock,
        activity_id=activity_id, ct=ct, unique_id=unique_id,
        object_id=object_id, mission_id=mission_id,
    )
    if opener is None:
        opener = _make_default_opener()
    started = time.monotonic()
    status: int | None = None
    response_headers: dict[str, str] = {}
    raw_bytes = b""
    network_error: str | None = None
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 0) or 0)
            response_headers = dict(resp.headers.items()) if resp.headers is not None else {}
            raw_bytes = resp.read()
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        response_headers = dict(exc.headers.items()) if exc.headers is not None else {}
        try:
            raw_bytes = exc.read()
        except Exception:
            raw_bytes = b""
    except Exception as exc:  # network/TLS failure; no retry
        network_error = f"{type(exc).__name__}: {exc}"
    if network_error:
        network_error = network_error.replace(token, "<redacted>")[:500]

    decoded = _decode_body(raw_bytes)
    hash_status = ""
    for key, value in response_headers.items():
        if key.lower() == "hashstatus":
            hash_status = str(value)[:80]
            break
    retry_after: str | None = None
    for key, value in response_headers.items():
        if key.lower() == "retry-after":
            retry_after = str(value)[:80]
            break
    accepted = status == 200 and hash_status == "SignatureValid"
    rewards: list[dict[str, int]] = []
    if accepted:
        try:
            doc = json.loads(decoded.decode("utf-8"))
        except Exception:
            doc = None
        rewards = _extract_rewards(doc)
    result: dict = {
        "activity_id": activity_id,
        "status": status,
        "hash_status": hash_status or None,
        "accepted": accepted,
        "rewarded": accepted and bool(rewards),
        "rewards": rewards,
        "ct": ct_value,
        "x_signature": sig,
        "request_payload": payload,
        "request_body_sha256": hashlib.sha256(body).hexdigest(),
        "response_bytes": len(decoded),
        "response_sha256": hashlib.sha256(decoded).hexdigest() if decoded else None,
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "network_error": network_error,
        "retry_after": retry_after,
    }
    if status is not None and status != 200:
        result["error_fields"] = _safe_error_fields(decoded, redact=token)
    return result

def probe_token(
    *, token: str, keyblock: bytes, ua: str = LEGACY_UA, key_id: str = LEGACY_KEY_ID,
    timeout: float = 20.0, opener=None, ct: int | None = None,
) -> dict:
    """Signed read-only GET /api/FriendsV2/FriendCode used only as a liveness probe.

    A 200 means the session is usable; 401/403 means it is not usable (usually
    superseded by a new login). Network errors or unexpected statuses are
    reported as 'unknown', never as 'invalid'. No response body is retained.
    """
    _validate_headers(token=token, ua=ua, key_id=key_id)
    if not isinstance(keyblock, (bytes, bytearray)) or len(keyblock) != KEYBLOCK_SIZE:
        raise ClientError("keyblock must be exactly 512 bytes")
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not (0 < float(timeout) <= 120.0):
        raise ClientError("timeout must be greater than 0 and at most 120 seconds")
    if ct is None:
        ct = ct_now()
    sig = compute_signature(body=b"", ct=ct, user_agent=ua, key_id=key_id, keyblock=keyblock)
    headers = {
        "User-Agent": ua, "Accept-Encoding": "identity", "Authorization": "session " + token,
        "Accept": "application/json", "ct": str(ct), "X-Signature": sig,
        "Key_ID": key_id, "Accept-Language": "en-US", "Connection": "close",
    }
    req = urllib.request.Request("https://" + HOST + TOKEN_PROBE_PATH, headers=headers, method="GET")
    if opener is None:
        opener = _make_default_opener()
    started = time.monotonic(); status = None; hash_status = None; network_error = None; retry_after = None
    try:
        with opener.open(req, timeout=timeout) as resp:
            status = int(getattr(resp, "status", 0) or 0)
            resp.read(4096)
            headers_obj = resp.headers
            hash_status = str(headers_obj.get("HashStatus") or "")[:80] or None if headers_obj is not None else None
    except urllib.error.HTTPError as exc:
        status = int(exc.code)
        try:
            exc.read(4096)
        except Exception:
            pass
        if exc.headers is not None:
            hash_status = str(exc.headers.get("HashStatus") or "")[:80] or None
            retry_after = str(exc.headers.get("Retry-After") or "")[:80] or None
    except Exception as exc:
        network_error = (type(exc).__name__ + ": " + str(exc)).replace(token, "<redacted>")[:300]
    if status == 200:
        state = "valid"
    elif status in (401, 403):
        state = "invalid"
    else:
        state = "unknown"
    return {"state": state, "status": status, "hash_status": hash_status, "elapsed_seconds": round(time.monotonic()-started,3), "network_error": network_error, "retry_after": retry_after, "path": TOKEN_PROBE_PATH, "token_sha8": token_sha8(token)}


def redeem(
    *,
    token: str,
    keyblock: bytes,
    ua: str = LEGACY_UA,
    key_id: str = LEGACY_KEY_ID,
    activities: tuple[int, ...] | list[int] = KNOWN_ACTIVITIES,
    timeout: float = 20.0,
    delay: float = DEFAULT_DELAY_SECONDS,
    opener=None,
    sleep=time.sleep,
) -> dict:
    """Perform one sequential pass; stop at the first non-rewarded activity."""
    activities = tuple(activities)
    validate_run_inputs(
        token=token, ua=ua, key_id=key_id, keyblock=keyblock,
        activities=activities, timeout=timeout, delay=delay,
    )
    if opener is None:
        opener = _make_default_opener()
    results: list[dict] = []
    stopped_reason: str | None = None
    for index, activity_id in enumerate(activities):
        result = send_activity(
            token=token, ua=ua, key_id=key_id, keyblock=keyblock,
            activity_id=activity_id, timeout=timeout, opener=opener,
        )
        results.append(result)
        if not result["rewarded"]:
            stopped_reason = "not_accepted" if not result["accepted"] else "no_rewards"
            break
        if index < len(activities) - 1 and delay:
            sleep(delay)
    ok = len(results) == len(activities) and all(item["rewarded"] for item in results)
    return {
        "ok": ok,
        "host": HOST,
        "path": ACTIVITY_PATH,
        "method": "POST",
        "token_masked": f"<session UUID, 36 chars, sha8={token_sha8(token)}>",
        "key_id": key_id,
        "ua_sha256": hashlib.sha256(ua.encode("latin-1")).hexdigest(),
        "keyblock_bytes": len(keyblock),
        "activity_total": len(activities),
        "requests_sent": len(results),
        "activities": results,
        "stopped_reason": stopped_reason,
    }


def validate_send_policy(
    *,
    send_mode: str = "steady",
    batch_size: int | None = None,
    batch_count: int | None = None,
    batch_cooldown: float | None = None,
    rate_limit_cooldown: float = DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS,
    max_rate_limit_retries: int = DEFAULT_MAX_RATE_LIMIT_RETRIES,
) -> None:
    """Validate the bounded retry/burst policy without touching the network."""
    if send_mode not in ("steady", "burst"):
        raise ClientError("send_mode must be 'steady' or 'burst'")
    if send_mode == "burst":
        if not isinstance(batch_size, int) or isinstance(batch_size, bool) or not (1 <= batch_size <= MAX_BATCH_SIZE):
            raise ClientError(f"batch_size must be an integer between 1 and {MAX_BATCH_SIZE}")
        if batch_count is not None:
            if not isinstance(batch_count, int) or isinstance(batch_count, bool) or not (1 <= batch_count <= MAX_PASSES):
                raise ClientError(f"batch_count must be an integer between 1 and {MAX_PASSES}")
            if batch_size * batch_count > MAX_PASSES:
                raise ClientError(f"batch_size * batch_count must not exceed {MAX_PASSES} passes per run")
        if not isinstance(batch_cooldown, (int, float)) or isinstance(batch_cooldown, bool) or not (0 <= float(batch_cooldown) <= 300):
            raise ClientError("batch_cooldown must be between 0 and 300 seconds")
    if not isinstance(rate_limit_cooldown, (int, float)) or isinstance(rate_limit_cooldown, bool) or not (0 <= float(rate_limit_cooldown) <= 300):
        raise ClientError("rate_limit_cooldown must be between 0 and 300 seconds")
    if not isinstance(max_rate_limit_retries, int) or isinstance(max_rate_limit_retries, bool) or not (0 <= max_rate_limit_retries <= 10):
        raise ClientError("max_rate_limit_retries must be an integer between 0 and 10")


def redeem_passes(
    *,
    token: str,
    keyblock: bytes,
    ua: str = LEGACY_UA,
    key_id: str = LEGACY_KEY_ID,
    activities: tuple[int, ...] | list[int] | None = None,
    timeout: float = 20.0,
    delay: float = DEFAULT_DELAY_SECONDS,
    passes: int = 1,
    pass_interval: float = DEFAULT_PASS_INTERVAL_SECONDS,
    reward_mix_id: int | None = None,
    send_mode: str = "steady",
    batch_size: int = DEFAULT_BATCH_SIZE,
    batch_cooldown: float = DEFAULT_BATCH_COOLDOWN_SECONDS,
    rate_limit_cooldown: float = DEFAULT_RATE_LIMIT_COOLDOWN_SECONDS,
    max_rate_limit_retries: int = DEFAULT_MAX_RATE_LIMIT_RETRIES,
    opener=None,
    sleep=time.sleep,
    cancel_event=None,
    progress=None,
) -> dict:
    """Run a bounded sequential send with recoverable HTTP 429 handling.

    ``steady`` keeps one pass spaced by ``pass_interval``. ``burst`` sends up
    to ``batch_size`` single-activity passes back-to-back, then waits
    ``batch_cooldown`` before the next batch. HTTP 429 is a recoverable rate
    limit: wait ``rate_limit_cooldown`` and retry the same pending pass with
    fresh random fields/signature, up to ``max_rate_limit_retries`` waits per
    run. All other failures remain fail-closed and are never retried.
    """
    if reward_mix_id is not None:
        selected_activity = activity_for_reward_mix(reward_mix_id)
        if activities is not None and tuple(activities) != (selected_activity,):
            raise ClientError("activities conflicts with reward_mix_id; supply only reward_mix_id")
        activities = (selected_activity,)
    elif activities is None:
        activities = KNOWN_ACTIVITIES
    else:
        activities = tuple(activities)
    validate_run_inputs(token=token, ua=ua, key_id=key_id, keyblock=keyblock, activities=activities, timeout=timeout, delay=delay, passes=passes, pass_interval=pass_interval)
    validate_send_policy(
        send_mode=send_mode, batch_size=batch_size, batch_cooldown=batch_cooldown,
        rate_limit_cooldown=rate_limit_cooldown, max_rate_limit_retries=max_rate_limit_retries,
    )
    if send_mode == "burst" and len(activities) != 1:
        raise ClientError("burst mode supports exactly one selected activity per pass")
    if opener is None:
        opener = _make_default_opener()
    def emit(event: str, **fields) -> None:
        if progress is not None:
            try: progress({"event": event, **fields})
            except Exception: pass
    def wait_for(seconds: float) -> bool:
        if seconds <= 0: return False
        if cancel_event is not None: return bool(cancel_event.wait(float(seconds)))
        sleep(seconds); return False
    results: list[dict] = []
    cooldown_events: list[dict] = []
    completed = 0; stopped_reason = None; cancelled = False; rate_limit_waits = 0
    for pass_index in range(1, passes + 1):
        if cancel_event is not None and cancel_event.is_set():
            cancelled = True; stopped_reason = "cancelled"; break
        pass_failed = False
        for activity_index, activity_id in enumerate(activities):
            attempt = 0
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True; stopped_reason = "cancelled"; pass_failed = True; break
                attempt += 1
                result = send_activity(token=token, ua=ua, key_id=key_id, keyblock=keyblock, activity_id=activity_id, timeout=timeout, opener=opener)
                tagged = dict(result); tagged["pass_index"] = pass_index; tagged["attempt"] = attempt
                results.append(tagged)
                emit("request", pass_index=pass_index, activity_id=activity_id, attempt=attempt, status=tagged.get("status"), rewarded=bool(tagged.get("rewarded")))
                if result.get("status") == 429:
                    if rate_limit_waits >= max_rate_limit_retries:
                        stopped_reason = "rate_limited"; pass_failed = True; break
                    event = {"kind": "rate_limit", "pass_index": pass_index, "activity_id": activity_id, "attempt": attempt, "waited_seconds": float(rate_limit_cooldown), "waited": False}
                    cooldown_events.append(event)
                    emit("cooldown", **event)
                    if wait_for(float(rate_limit_cooldown)):
                        cancelled = True; stopped_reason = "cancelled"; pass_failed = True; break
                    event["waited"] = True; rate_limit_waits += 1
                    emit("resume", kind="rate_limit", pass_index=pass_index, activity_id=activity_id, attempt=attempt+1)
                    continue
                if not result.get("accepted"):
                    stopped_reason = "not_accepted"; pass_failed = True; break
                if not result.get("rewarded"):
                    stopped_reason = "no_rewards"; pass_failed = True; break
                break
            if pass_failed: break
            if activity_index < len(activities) - 1 and delay:
                if wait_for(float(delay)): cancelled = True; stopped_reason = "cancelled"; pass_failed = True; break
        if pass_failed: break
        completed += 1
        emit("pass_done", pass_index=pass_index, passes_completed=completed)
        if pass_index < passes:
            if send_mode == "burst":
                if completed % batch_size == 0:
                    event = {"kind": "batch", "completed_passes": completed, "next_pass_index": pass_index+1, "waited_seconds": float(batch_cooldown), "waited": False}
                    cooldown_events.append(event); emit("cooldown", **event)
                    if wait_for(float(batch_cooldown)):
                        cancelled = True; stopped_reason = "cancelled"; break
                    event["waited"] = True; emit("resume", kind="batch", next_pass_index=pass_index+1)
            elif pass_interval:
                if wait_for(float(pass_interval)):
                    cancelled = True; stopped_reason = "cancelled"; break
    successes = [item for item in results if item.get("rewarded")]
    rate_limit_events = [item for item in results if item.get("status") == 429]
    rate_limited = bool(rate_limit_events)
    ok = completed == passes and stopped_reason is None and len(successes) == len(activities) * passes
    return {
        "ok": ok, "host": HOST, "path": ACTIVITY_PATH, "method": "POST",
        "token_masked": f"<session UUID, 36 chars, sha8={token_sha8(token)}>",
        "key_id": key_id, "ua_sha256": hashlib.sha256(ua.encode("latin-1")).hexdigest(),
        "keyblock_bytes": len(keyblock), "activity_total": len(activities) * passes,
        "requests_sent": len(results), "requests_succeeded": len(successes), "activities": results,
        "stopped_reason": stopped_reason, "passes_requested": passes, "passes_completed": completed,
        "pass_interval_seconds": float(pass_interval) if send_mode == "steady" else None, "reward_mix_id": reward_mix_id,
        "rate_limited": rate_limited, "rate_limit_exhausted": stopped_reason == "rate_limited",
        "rate_limit_cooldown_seconds": float(rate_limit_cooldown), "rate_limit_waits": rate_limit_waits,
        "max_rate_limit_retries": max_rate_limit_retries, "rate_limit_events": len(rate_limit_events),
        "send_mode": send_mode, "batch_size": int(batch_size) if send_mode == "burst" else None,
        "batch_count": ((passes + batch_size - 1) // batch_size) if send_mode == "burst" else None,
        "batch_cooldown_seconds": float(batch_cooldown) if send_mode == "burst" else None,
        "cooldowns": cooldown_events, "cancelled": cancelled,
    }
