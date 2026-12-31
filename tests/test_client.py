from __future__ import annotations

import base64
import email.message
import gzip
import hashlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import client, signing

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/session"))
UA = "Synthetic-Agent/1.0 (product unit tests)"
KEY_ID = "test"
BLOCK = bytes((i * 29 + 5) & 255 for i in range(512))


class FakeResponse:
    def __init__(self, status: int, headers: dict[str, str] | None = None, body: bytes = b"") -> None:
        self.status = status
        self.headers = headers or {}
        self._body = body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self, *_args) -> bytes:
        return self._body


class SequenceOpener:
    def __init__(self, outcomes: list[FakeResponse | Exception]) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[tuple[object, float]] = []

    def open(self, req, timeout):
        self.calls.append((req, timeout))
        if not self.outcomes:
            raise AssertionError("unexpected extra request")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class CancellingEvent:
    """Event double that marks cancellation when a cooldown wait starts."""
    def __init__(self) -> None:
        self.waits: list[float] = []
        self._set = False

    def is_set(self) -> bool:
        return self._set

    def wait(self, timeout: float) -> bool:
        self.waits.append(timeout)
        self._set = True
        return True


def message_headers(values: dict[str, str] | None = None) -> email.message.Message:
    msg = email.message.Message()
    for k, v in (values or {}).items():
        msg[k] = v
    return msg


def http_error(code: int, body: bytes = b"", headers: dict[str, str] | None = None) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://" + client.HOST + client.ACTIVITY_PATH, code, "synthetic", message_headers(headers), io.BytesIO(body)
    )


def success_body(mix_ids: list[int]) -> bytes:
    return json.dumps({
        "rewards": [{
            "platformAccountId": "synthetic-account-id-must-not-be-logged",
            "rewards": [{"mixId": m, "amount": i + 1} for i, m in enumerate(mix_ids)],
        }]
    }).encode()


def signed_headers(req) -> dict[str, str]:
    return {k.lower(): v for k, v in req.header_items()}


class PayloadAndRequestTests(unittest.TestCase):
    def test_payload_exact_shape_and_order(self) -> None:
        payload = client.build_activity_payload(
            2140130854, unique_id=1239342883, object_id=3687200673,
            mission_id="synthetic-mission-id",
        )
        expected = (
            b'{"uniqueId":1239342883,"activityId32":2140130854,'
            b'"missionId":"synthetic-mission-id","objectId":3687200673,'
            b'"gmiStr":"","participants":[]}'
        )
        self.assertEqual(client.encode_activity_payload(payload), expected)
        self.assertEqual(list(payload), ["uniqueId", "activityId32", "missionId", "objectId", "gmiStr", "participants"])

    def test_payload_random_fields_are_valid_and_fresh(self) -> None:
        first = client.build_activity_payload(170839374)
        second = client.build_activity_payload(170839374)
        for payload in (first, second):
            self.assertGreaterEqual(payload["uniqueId"], 1)
            self.assertLessEqual(payload["uniqueId"], 0xFFFFFFFF)
            self.assertGreaterEqual(payload["objectId"], 1)
            self.assertLessEqual(payload["objectId"], 0xFFFFFFFF)
            parsed = uuid.UUID(payload["missionId"])
            self.assertEqual(parsed.version, 4)
            self.assertEqual(payload["gmiStr"], "")
            self.assertEqual(payload["participants"], [])
        self.assertNotEqual(first, second)

    def test_payload_rejects_invalid_values(self) -> None:
        for activity in (0, -1, 1 << 32, True, "1"):
            with self.subTest(activity=activity):
                with self.assertRaises(client.ClientError):
                    client.build_activity_payload(activity)  # type: ignore[arg-type]
        for kw in ({"unique_id": 0}, {"unique_id": 1 << 32}, {"object_id": 0}, {"mission_id": ""}):
            with self.subTest(kw=kw):
                with self.assertRaises(client.ClientError):
                    client.build_activity_payload(1, **kw)

    def test_signed_request_headers_and_body(self) -> None:
        ct = 1700000000123456
        req, payload, body, used_ct, sig = client.build_activity_request(
            token=TOKEN, ua=UA, key_id=KEY_ID, keyblock=BLOCK, activity_id=1967761220,
            ct=ct, unique_id=111, object_id=222, mission_id="synthetic-mission",
        )
        self.assertEqual(req.full_url, "https://" + client.HOST + "/api/Operation/Mission/ActivityV2")
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(req.data, body)
        self.assertEqual(json.loads(body), payload)
        self.assertEqual(used_ct, ct)
        headers = signed_headers(req)
        self.assertEqual(headers["user-agent"], UA)
        self.assertEqual(headers["authorization"], "session " + TOKEN)
        self.assertEqual(headers["key_id"], KEY_ID)
        self.assertEqual(headers["ct"], str(ct))
        self.assertEqual(headers["x-signature"], sig)
        self.assertEqual(headers["content-type"], "application/json")
        self.assertEqual(headers["accept"], "application/json")
        self.assertEqual(headers["accept-encoding"], "gzip")
        self.assertEqual(sig, signing.compute_signature(body=body, ct=ct, user_agent=UA, key_id=KEY_ID, keyblock=BLOCK))


class SendAndRedeemTests(unittest.TestCase):
    def test_send_activity_success_gzip_and_sanitized_result(self) -> None:
        raw_doc = success_body([2254107389, 987654321])
        opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid", "Set-Cookie": "secret-cookie"}, gzip.compress(raw_doc))])
        result = client.send_activity(
            token=TOKEN, ua=UA, key_id=KEY_ID, keyblock=BLOCK, activity_id=2140130854,
            opener=opener, ct=1700000000123456, unique_id=111, object_id=222, mission_id="m-1",
        )
        self.assertEqual(len(opener.calls), 1)
        self.assertTrue(result["accepted"])
        self.assertTrue(result["rewarded"])
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["hash_status"], "SignatureValid")
        self.assertEqual(result["rewards"], [{"mixId": 2254107389, "amount": 1}, {"mixId": 987654321, "amount": 2}])
        self.assertEqual(result["response_bytes"], len(raw_doc))
        self.assertEqual(result["response_sha256"], hashlib.sha256(raw_doc).hexdigest())
        self.assertEqual(result["request_body_sha256"], hashlib.sha256(opener.calls[0][0].data).hexdigest())
        dumped = json.dumps(result)
        self.assertNotIn(TOKEN, dumped)
        self.assertNotIn("platformAccountId", dumped)
        self.assertNotIn("synthetic-account-id", dumped)
        self.assertNotIn("secret-cookie", dumped)
        self.assertNotIn(BLOCK.hex(), dumped)
        self.assertNotIn(base64.b64encode(BLOCK).decode(), dumped)

    def test_redeem_three_requests_signed_fresh_and_paced(self) -> None:
        rewards = [[2254107389], [1276729503, 2398121714], [3608481516]]
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body(r))
            for r in rewards
        ])
        sleeps: list[float] = []
        report = client.redeem(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, timeout=9.0, delay=0.25,
            opener=opener, sleep=sleeps.append,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["requests_sent"], 3)
        self.assertEqual(report["activity_total"], 3)
        self.assertEqual(report["stopped_reason"], None)
        self.assertEqual(len(opener.calls), 3)
        self.assertEqual(sleeps, [0.25, 0.25])
        seen_ids = []
        for (req, timeout), expected_activity in zip(opener.calls, client.KNOWN_ACTIVITIES):
            self.assertEqual(timeout, 9.0)
            payload = json.loads(req.data)
            self.assertEqual(payload["activityId32"], expected_activity)
            seen_ids.append(payload["missionId"])
            headers = signed_headers(req)
            self.assertEqual(headers["authorization"], "session " + TOKEN)
            self.assertEqual(headers["key_id"], KEY_ID)
            self.assertEqual(headers["x-signature"], signing.compute_signature(
                body=req.data, ct=int(headers["ct"]), user_agent=UA, key_id=KEY_ID, keyblock=BLOCK,
            ))
        self.assertEqual(len(set(seen_ids)), 3)
        self.assertEqual([len(item["rewards"]) for item in report["activities"]], [1, 2, 1])
        dumped = json.dumps(report)
        self.assertNotIn(TOKEN, dumped)
        self.assertNotIn("platformAccountId", dumped)
        self.assertNotIn(BLOCK.hex(), dumped)
        self.assertIn("sha8=" + hashlib.sha256(TOKEN.encode()).hexdigest()[:8], report["token_masked"])

    def test_redeem_stops_on_first_rejected_or_unrewarded(self) -> None:
        cases = [
            ("401", [http_error(401, b"", {"HashStatus": "SignatureInvalid"})], "not_accepted"),
            ("422", [http_error(422, b'{"errorCode":422,"message":"bad sig"}', {"HashStatus": "SignatureInvalid"})], "not_accepted"),
            ("404", [http_error(404, b'{"errorCode":8012013,"message":"activity missing"}', {"HashStatus": "SignatureValid"})], "not_accepted"),
            ("no-rewards", [FakeResponse(200, {"HashStatus": "SignatureValid"}, b'{"rewards":[]}')], "no_rewards"),
            ("missing-hashstatus", [FakeResponse(200, {}, success_body([2254107389]))], "not_accepted"),
            ("network", [urllib.error.URLError("synthetic failure " + TOKEN)], "not_accepted"),
        ]
        for name, outcomes, reason in cases:
            with self.subTest(case=name):
                opener = SequenceOpener(outcomes)
                sleeps: list[float] = []
                report = client.redeem(
                    token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
                    opener=opener, sleep=sleeps.append,
                )
                self.assertFalse(report["ok"])
                self.assertEqual(report["requests_sent"], 1)
                self.assertEqual(report["stopped_reason"], reason)
                self.assertEqual(len(opener.calls), 1)
                self.assertEqual(sleeps, [])
                item = report["activities"][0]
                if name == "network":
                    self.assertIsNone(item["status"])
                    self.assertTrue(item["network_error"].startswith("URLError:"))
                    self.assertNotIn(TOKEN, json.dumps(report))
                else:
                    self.assertEqual(len(item["rewards"]), 0)
                    if name in ("422", "404"):
                        self.assertIn("error_fields", item)
                        self.assertLessEqual(len(item["error_fields"]["message"]), 200)
                self.assertNotIn(TOKEN, json.dumps(report))

    def test_redeem_stops_at_second_failure_without_third_request(self) -> None:
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
            http_error(422, b'{"errorCode":422,"message":"bad"}', {"HashStatus": "SignatureInvalid"}),
        ])
        sleeps: list[float] = []
        report = client.redeem(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
            opener=opener, sleep=sleeps.append,
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["requests_sent"], 2)
        self.assertEqual(report["stopped_reason"], "not_accepted")
        self.assertEqual(len(opener.calls), 2)
        self.assertEqual(sleeps, [client.DEFAULT_DELAY_SECONDS])
        self.assertTrue(report["activities"][0]["rewarded"])
        self.assertFalse(report["activities"][1]["accepted"])

    def test_error_message_redacts_token_and_truncates(self) -> None:
        body = json.dumps({"errorCode": 422, "message": "rejected " + TOKEN + " " + "x" * 400, "error": "detail", "ignored": "nope"}).encode()
        opener = SequenceOpener([http_error(422, body, {"HashStatus": "SignatureInvalid", "Set-Cookie": "no"})])
        result = client.send_activity(
            token=TOKEN, ua=UA, key_id=KEY_ID, keyblock=BLOCK, activity_id=1, opener=opener,
        )
        self.assertFalse(result["accepted"])
        self.assertEqual(result["error_fields"]["errorCode"], 422)
        self.assertEqual(result["error_fields"]["error"], "detail")
        self.assertLessEqual(len(result["error_fields"]["message"]), 200)
        self.assertNotIn(TOKEN, json.dumps(result))
        self.assertNotIn("ignored", result["error_fields"])
        self.assertNotIn("cookie", json.dumps(result).lower())

    def test_invalid_inputs_never_call_opener(self) -> None:
        cases = [
            dict(token="not-a-uuid"),
            dict(token=TOKEN + "\n"),
            dict(ua=""),
            dict(ua="bad\nua"),
            dict(ua="\u2603"),
            dict(key_id=""),
            dict(key_id="bad\nid"),
            dict(keyblock=b"x" * 511),
            dict(keyblock="x" * 512),
            dict(activities=()),
            dict(activities=(0,)),
            dict(activities=(1 << 32,)),
            dict(activities=(True,)),
            dict(timeout=0),
            dict(timeout=121),
            dict(delay=-1),
            dict(delay=31),
        ]
        for override in cases:
            with self.subTest(keys=list(override)):
                opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([1]))])
                kwargs = dict(token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, opener=opener, sleep=lambda _: None)
                kwargs.update(override)
                with self.assertRaises(client.ClientError):
                    client.redeem(**kwargs)
                self.assertEqual(opener.calls, [])

    def test_redirect_and_default_opener(self) -> None:
        self.assertIsNone(client._NoRedirect().redirect_request(None, None, 302, "Found", {}, "https://example.invalid/"))
        proxy_env = {"HTTPS_PROXY": "http://127.0.0.1:9", "https_proxy": "http://127.0.0.1:9"}
        with mock.patch.dict(os.environ, proxy_env):
            opener = client._make_default_opener()
        names = {type(h).__name__ for h in opener.handlers}
        self.assertIn("HTTPSHandler", names)
        self.assertIn("_NoRedirect", names)
        self.assertNotIn("HTTPRedirectHandler", names)
        self.assertFalse(any(getattr(h, "proxies", None) for h in opener.handlers))
        for handlers in opener.handle_open.values():
            self.assertFalse(any(isinstance(h, urllib.request.ProxyHandler) for h in handlers))

    def test_network_error_redacts_token(self) -> None:
        opener = SequenceOpener([urllib.error.URLError("synthetic " + TOKEN)])
        result = client.send_activity(
            token=TOKEN, ua=UA, key_id=KEY_ID, keyblock=BLOCK, activity_id=1, opener=opener,
        )
        self.assertIsNone(result["status"])
        self.assertFalse(result["accepted"])
        self.assertTrue(result["network_error"].startswith("URLError:"))
        self.assertNotIn(TOKEN, json.dumps(result))
        self.assertLessEqual(len(result["network_error"]), 500)

    def test_token_file_reader(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "token.txt"
            for text, expected in ((TOKEN + "\n", TOKEN), ("session " + TOKEN + "\n", TOKEN), ("\ufeff" + TOKEN, TOKEN)):
                fp.write_text(text, encoding="utf-8")
                self.assertEqual(client.read_session_token(fp), expected)
            for bad in ("", "not-a-token", TOKEN + " trailing", TOKEN[:-1]):
                fp.write_text(bad, encoding="utf-8")
                with self.assertRaises(client.ClientError) as ctx:
                    client.read_session_token(fp)
                self.assertNotIn(TOKEN, str(ctx.exception))


class RepeatedRedeemTests(unittest.TestCase):
    def test_redeem_passes_reuses_token_with_fresh_requests_and_cooldown(self) -> None:
        rewards = [[2254107389], [1276729503, 2398121714], [3608481516]] * 2
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body(r))
            for r in rewards
        ])
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
            passes=2, pass_interval=3.0, timeout=9.0, delay=0.25,
            opener=opener, sleep=sleeps.append,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["passes_requested"], 2)
        self.assertEqual(report["passes_completed"], 2)
        self.assertEqual(report["activity_total"], 6)
        self.assertEqual(report["requests_sent"], 6)
        self.assertEqual([item["pass_index"] for item in report["activities"]], [1, 1, 1, 2, 2, 2])
        self.assertEqual(sleeps, [0.25, 0.25, 3.0, 0.25, 0.25])
        self.assertFalse(report["rate_limited"])
        self.assertFalse(report["cancelled"])
        mission_ids: list[str] = []
        for (req, timeout), expected_activity in zip(opener.calls, list(client.KNOWN_ACTIVITIES) * 2):
            self.assertEqual(timeout, 9.0)
            payload = json.loads(req.data)
            self.assertEqual(payload["activityId32"], expected_activity)
            mission_ids.append(payload["missionId"])
            headers = signed_headers(req)
            self.assertEqual(headers["authorization"], "session " + TOKEN)
            self.assertEqual(headers["x-signature"], signing.compute_signature(
                body=req.data, ct=int(headers["ct"]), user_agent=UA, key_id=KEY_ID, keyblock=BLOCK,
            ))
        self.assertEqual(len(set(mission_ids)), 6)
        dumped = json.dumps(report)
        self.assertNotIn(TOKEN, dumped)
        self.assertNotIn("platformAccountId", dumped)
        self.assertNotIn(BLOCK.hex(), dumped)

    def test_redeem_passes_waits_and_retries_pending_429_with_fresh_signature(self) -> None:
        outcomes = [
            http_error(429, b'{"message":"slow down"}', {"Retry-After": "17", "HashStatus": ""}),
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
        ]
        opener = SequenceOpener(outcomes)
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=1, opener=opener, sleep=sleeps.append,
        )
        self.assertTrue(report["ok"])
        self.assertIsNone(report["stopped_reason"])
        self.assertEqual(report["passes_completed"], 1)
        self.assertEqual(report["requests_sent"], 2)
        self.assertEqual(report["requests_succeeded"], 1)
        self.assertEqual(report["activity_total"], 1)
        self.assertTrue(report["rate_limited"])
        self.assertFalse(report["rate_limit_exhausted"])
        self.assertEqual(report["rate_limit_events"], 1)
        self.assertEqual(report["rate_limit_waits"], 1)
        self.assertEqual(report["max_rate_limit_retries"], client.DEFAULT_MAX_RATE_LIMIT_RETRIES)
        self.assertEqual(report["rate_limit_cooldown_seconds"], 65.0)
        self.assertEqual(sleeps, [65.0])
        self.assertEqual(len(opener.calls), 2)
        first, second = report["activities"]
        self.assertEqual((first["status"], first["pass_index"], first["attempt"]), (429, 1, 1))
        self.assertEqual(first["retry_after"], "17")
        self.assertFalse(first["rewarded"])
        self.assertEqual((second["status"], second["pass_index"], second["attempt"]), (200, 1, 2))
        self.assertTrue(second["rewarded"])
        payloads = [json.loads(req.data) for req, _timeout in opener.calls]
        self.assertEqual(payloads[0]["activityId32"], 2140130854)
        self.assertEqual(payloads[1]["activityId32"], 2140130854)
        self.assertNotEqual(payloads[0], payloads[1])
        signatures = [signed_headers(req)["x-signature"] for req, _timeout in opener.calls]
        self.assertNotEqual(signatures[0], signatures[1])
        for (req, _timeout), signature in zip(opener.calls, signatures):
            headers = signed_headers(req)
            self.assertEqual(signature, signing.compute_signature(
                body=req.data, ct=int(headers["ct"]), user_agent=UA, key_id=KEY_ID, keyblock=BLOCK,
            ))
        self.assertEqual([c["kind"] for c in report["cooldowns"]], ["rate_limit"])
        self.assertTrue(report["cooldowns"][0]["waited"])
        self.assertEqual(report["cooldowns"][0]["pass_index"], 1)
        self.assertEqual(report["cooldowns"][0]["activity_id"], 2140130854)
        self.assertNotIn(TOKEN, json.dumps(report))

    def test_redeem_passes_zero_retries_restores_immediate_429_stop(self) -> None:
        outcomes = [
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))
            for _ in range(3)
        ] + [http_error(429, b'{"message":"slow down"}', {"Retry-After": "17", "HashStatus": ""})]
        opener = SequenceOpener(outcomes)
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=4, pass_interval=1.0, max_rate_limit_retries=0, opener=opener, sleep=sleeps.append,
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["passes_completed"], 3)
        self.assertEqual(report["requests_sent"], 4)
        self.assertEqual(report["requests_succeeded"], 3)
        self.assertEqual(report["activity_total"], 4)
        self.assertEqual(report["stopped_reason"], "rate_limited")
        self.assertTrue(report["rate_limit_exhausted"])
        self.assertTrue(report["rate_limited"])
        self.assertEqual(report["rate_limit_events"], 1)
        self.assertEqual(report["rate_limit_waits"], 0)
        self.assertEqual(report["cooldowns"], [])
        self.assertEqual(len(opener.calls), 4)
        self.assertEqual(sleeps, [1.0, 1.0, 1.0])
        item = report["activities"][-1]
        self.assertEqual((item["pass_index"], item["attempt"], item["status"]), (4, 1, 429))
        self.assertEqual(item["retry_after"], "17")
        self.assertFalse(item["rewarded"])

    def test_redeem_passes_429_retry_budget_is_bounded_and_exhaustion_is_terminal(self) -> None:
        outcomes = [
            http_error(429, b'{"message":"slow down"}', {"Retry-After": "17", "HashStatus": ""}) for _ in range(3)
        ] + [FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))]
        opener = SequenceOpener(outcomes)
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=3, max_rate_limit_retries=2, opener=opener, sleep=sleeps.append,
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["stopped_reason"], "rate_limited")
        self.assertTrue(report["rate_limit_exhausted"])
        self.assertEqual(report["passes_completed"], 0)
        self.assertEqual(report["requests_sent"], 3)
        self.assertEqual(report["requests_succeeded"], 0)
        self.assertEqual(report["activity_total"], 3)
        self.assertEqual(report["rate_limit_events"], 3)
        self.assertEqual(report["rate_limit_waits"], 2)
        self.assertEqual(report["max_rate_limit_retries"], 2)
        self.assertEqual(len(opener.calls), 3)
        self.assertEqual(sleeps, [65.0, 65.0])
        self.assertEqual([item["attempt"] for item in report["activities"]], [1, 2, 3])
        self.assertEqual(len(report["cooldowns"]), 2)
        self.assertNotIn(TOKEN, json.dumps(report))

    def test_redeem_passes_retry_budget_is_per_run_across_passes(self) -> None:
        outcomes = [
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
            http_error(429, b'{"message":"slow down"}', {"HashStatus": ""}),
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
        ]
        opener = SequenceOpener(outcomes)
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=2, pass_interval=5.0, max_rate_limit_retries=1, opener=opener, sleep=sleeps.append,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["passes_completed"], 2)
        self.assertEqual(report["requests_sent"], 3)
        self.assertEqual(report["requests_succeeded"], 2)
        self.assertEqual(report["rate_limit_waits"], 1)
        self.assertEqual(report["rate_limit_events"], 1)
        self.assertEqual(sleeps, [5.0, 65.0])
        self.assertEqual([item["pass_index"] for item in report["activities"]], [1, 2, 2])
        self.assertEqual([item["attempt"] for item in report["activities"]], [1, 1, 2])

    def test_redeem_passes_stops_on_empty_rewards_after_first_pass(self) -> None:
        outcomes = [
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([1]))
            for _ in range(3)
        ] + [FakeResponse(200, {"HashStatus": "SignatureValid"}, b'{"rewards":[]}')]
        opener = SequenceOpener(outcomes)
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
            passes=3, pass_interval=2.0, delay=0.1, opener=opener, sleep=sleeps.append,
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["passes_completed"], 1)
        self.assertEqual(report["requests_sent"], 4)
        self.assertEqual(report["stopped_reason"], "no_rewards")
        self.assertFalse(report["rate_limited"])
        self.assertEqual(len(opener.calls), 4)
        self.assertEqual(sleeps, [0.1, 0.1, 2.0])

    def test_redeem_passes_cancel_during_interval_stops_before_next_pass(self) -> None:
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([1]))
            for _ in range(3)
        ])
        event = CancellingEvent()
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
            reward_mix_id=2254107389, passes=3, pass_interval=2.0, opener=opener,
            cancel_event=event,
        )
        self.assertFalse(report["ok"])
        self.assertTrue(report["cancelled"])
        self.assertEqual(report["passes_completed"], 1)
        self.assertEqual(report["requests_sent"], 1)
        self.assertEqual(report["stopped_reason"], "cancelled")
        self.assertEqual(len(opener.calls), 1)
        self.assertEqual(event.waits, [2.0])
        self.assertEqual(report["cooldowns"], [])

    def test_burst_mode_sends_batches_back_to_back_then_longs_cooldown(self) -> None:
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))
            for _ in range(6)
        ])
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=6, send_mode="burst", batch_size=2, batch_cooldown=65.0,
            pass_interval=25.0, delay=0.75, opener=opener, sleep=sleeps.append,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["send_mode"], "burst")
        self.assertEqual(report["batch_size"], 2)
        self.assertEqual(report["batch_count"], 3)
        self.assertIsNone(report["pass_interval_seconds"])
        self.assertEqual(report["batch_cooldown_seconds"], 65.0)
        self.assertEqual(report["requests_sent"], 6)
        self.assertEqual(report["requests_succeeded"], 6)
        self.assertEqual(report["passes_completed"], 6)
        # No intra-batch pause, no pass-interval, and no cooldown after the final pass.
        self.assertEqual(sleeps, [65.0, 65.0])
        self.assertEqual([e["kind"] for e in report["cooldowns"]], ["batch", "batch"])
        self.assertEqual([e["completed_passes"] for e in report["cooldowns"]], [2, 4])
        self.assertEqual([e["next_pass_index"] for e in report["cooldowns"]], [3, 5])
        self.assertTrue(all(e["waited"] for e in report["cooldowns"]))
        self.assertFalse(report["rate_limited"])
        self.assertEqual(report["rate_limit_events"], 0)
        self.assertEqual([json.loads(req.data)["activityId32"] for req, _t in opener.calls], [2140130854] * 6)
        mission_ids = [json.loads(req.data)["missionId"] for req, _t in opener.calls]
        self.assertEqual(len(set(mission_ids)), 6)
        self.assertNotIn(TOKEN, json.dumps(report))

    def test_burst_single_full_batch_has_no_cooldown(self) -> None:
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))
            for _ in range(8)
        ])
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=8, send_mode="burst", batch_size=8, batch_cooldown=65.0,
            opener=opener, sleep=sleeps.append,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["requests_sent"], 8)
        self.assertEqual(report["batch_count"], 1)
        self.assertEqual(sleeps, [])
        self.assertEqual(report["cooldowns"], [])
        self.assertEqual([item["attempt"] for item in report["activities"]], [1] * 8)

    def test_burst_progress_events_cover_429_recovery_and_batch_cooldown(self) -> None:
        outcomes = [
            http_error(429, b'{"message":"slow down"}', {"HashStatus": ""}),
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
        ]
        opener = SequenceOpener(outcomes)
        sleeps: list[float] = []
        events: list[dict] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=2, send_mode="burst", batch_size=1, batch_cooldown=65.0,
            max_rate_limit_retries=1, opener=opener, sleep=sleeps.append, progress=events.append,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["batch_count"], 2)
        self.assertEqual(sleeps, [65.0, 65.0])
        self.assertEqual(report["rate_limit_events"], 1)
        self.assertEqual(report["rate_limit_waits"], 1)
        self.assertEqual([e["event"] for e in events], [
            "request", "cooldown", "resume", "request", "pass_done",
            "cooldown", "resume", "request", "pass_done",
        ])
        self.assertEqual((events[0]["status"], events[0]["attempt"], events[0]["pass_index"]), (429, 1, 1))
        self.assertEqual((events[1]["kind"], events[1]["waited_seconds"], events[2]["kind"], events[2]["attempt"]), ("rate_limit", 65.0, "rate_limit", 2))
        self.assertEqual((events[3]["status"], events[3]["attempt"], events[4]["passes_completed"]), (200, 2, 1))
        self.assertEqual((events[5]["kind"], events[5]["completed_passes"], events[5]["next_pass_index"], events[6]["kind"]), ("batch", 1, 2, "batch"))
        self.assertEqual((events[7]["pass_index"], events[7]["attempt"], events[8]["passes_completed"]), (2, 1, 2))
        self.assertEqual([c["kind"] for c in report["cooldowns"]], ["rate_limit", "batch"])
        self.assertTrue(all(c["waited"] for c in report["cooldowns"]))

    def test_progress_callback_failure_does_not_abort_sending(self) -> None:
        opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))])
        def broken(_event: dict) -> None:
            raise RuntimeError("observer failed")
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=1, opener=opener, progress=broken,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(len(opener.calls), 1)

    def test_cancel_during_429_cooldown_sends_no_retry(self) -> None:
        opener = SequenceOpener([
            http_error(429, b'{"message":"slow down"}', {"HashStatus": ""}),
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389])),
        ])
        event = CancellingEvent()
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=2, opener=opener, cancel_event=event,
        )
        self.assertFalse(report["ok"])
        self.assertTrue(report["cancelled"])
        self.assertEqual(report["stopped_reason"], "cancelled")
        self.assertEqual(report["requests_sent"], 1)
        self.assertEqual(report["rate_limit_events"], 1)
        self.assertEqual(report["rate_limit_waits"], 0)
        self.assertFalse(report["rate_limit_exhausted"])
        self.assertEqual(event.waits, [65.0])
        self.assertEqual(len(opener.calls), 1)
        self.assertEqual(len(report["cooldowns"]), 1)
        self.assertFalse(report["cooldowns"][0]["waited"])
        self.assertEqual(report["cooldowns"][0]["kind"], "rate_limit")

    def test_cancel_during_batch_cooldown_sends_no_next_pass(self) -> None:
        opener = SequenceOpener([
            FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))
            for _ in range(4)
        ])
        event = CancellingEvent()
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=4, send_mode="burst", batch_size=2, batch_cooldown=65.0,
            opener=opener, cancel_event=event,
        )
        self.assertFalse(report["ok"])
        self.assertTrue(report["cancelled"])
        self.assertEqual(report["stopped_reason"], "cancelled")
        self.assertEqual(report["passes_completed"], 2)
        self.assertEqual(report["requests_sent"], 2)
        self.assertEqual(len(opener.calls), 2)
        self.assertEqual(event.waits, [65.0])
        self.assertEqual(len(report["cooldowns"]), 1)
        self.assertEqual(report["cooldowns"][0]["kind"], "batch")
        self.assertFalse(report["cooldowns"][0]["waited"])
        self.assertEqual(report["cooldowns"][0]["completed_passes"], 2)

    def test_passed_cancelled_event_stops_before_first_request(self) -> None:
        opener = SequenceOpener([])
        event = CancellingEvent(); event._set = True
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=2, opener=opener, cancel_event=event,
        )
        self.assertFalse(report["ok"])
        self.assertTrue(report["cancelled"])
        self.assertEqual(report["requests_sent"], 0)
        self.assertEqual(report["stopped_reason"], "cancelled")
        self.assertEqual(opener.calls, [])

    def test_non_429_failures_are_not_retried_even_with_full_retry_budget(self) -> None:
        cases = [
            (http_error(422, b'{"message":"bad"}', {"HashStatus": "SignatureInvalid"}), "not_accepted"),
            (FakeResponse(200, {"HashStatus": "SignatureValid"}, b'{"rewards":[]}'), "no_rewards"),
            (urllib.error.URLError("synthetic network down"), "not_accepted"),
        ]
        for outcome, expected_reason in cases:
            with self.subTest(reason=expected_reason, outcome=type(outcome).__name__):
                opener = SequenceOpener([outcome])
                sleeps: list[float] = []
                report = client.redeem_passes(
                    token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
                    passes=4, send_mode="burst", batch_size=2, batch_cooldown=65.0,
                    rate_limit_cooldown=65.0, max_rate_limit_retries=3, opener=opener, sleep=sleeps.append,
                )
                self.assertFalse(report["ok"])
                self.assertEqual(report["stopped_reason"], expected_reason)
                self.assertEqual(report["requests_sent"], 1)
                self.assertEqual(report["requests_succeeded"], 0)
                self.assertEqual(len(opener.calls), 1)
                self.assertEqual(sleeps, [])
                self.assertFalse(report["rate_limited"])
                self.assertFalse(report["rate_limit_exhausted"])
                self.assertEqual(report["rate_limit_waits"], 0)
                self.assertEqual(report["cooldowns"], [])

    def test_steady_mode_accepts_gui_none_burst_fields_and_reports_them_absent(self) -> None:
        opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))])
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=1, send_mode="steady", batch_size=None, batch_cooldown=None, opener=opener,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["send_mode"], "steady")
        self.assertIsNone(report["batch_size"])
        self.assertIsNone(report["batch_count"])
        self.assertIsNone(report["batch_cooldown_seconds"])
        self.assertEqual(report["activity_total"], 1)

    def test_invalid_send_policy_never_calls_opener(self) -> None:
        cases = [
            dict(send_mode="fast"), dict(send_mode=""), dict(send_mode=None),
            dict(send_mode="burst", batch_size=0), dict(send_mode="burst", batch_size=21),
            dict(send_mode="burst", batch_size=True), dict(send_mode="burst", batch_size=1.5),
            dict(send_mode="burst", batch_size=None, batch_cooldown=65),
            dict(send_mode="burst", batch_size=1, batch_cooldown=-0.1),
            dict(send_mode="burst", batch_size=1, batch_cooldown=300.1),
            dict(send_mode="burst", batch_size=1, batch_cooldown=float("nan")),
            dict(send_mode="burst", batch_size=1, batch_cooldown=None),
            dict(rate_limit_cooldown=-0.1), dict(rate_limit_cooldown=301), dict(rate_limit_cooldown=float("nan")),
            dict(max_rate_limit_retries=-1), dict(max_rate_limit_retries=11),
            dict(max_rate_limit_retries=True), dict(max_rate_limit_retries=1.5),
            dict(send_mode="burst", batch_size=2, batch_cooldown=65, activities=(1, 2), reward_mix_id=None),
        ]
        for override in cases:
            with self.subTest(keys=override):
                opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))])
                kwargs = dict(
                    token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
                    opener=opener, sleep=lambda _seconds: self.fail("no wait expected"),
                )
                kwargs.update(override)
                with self.assertRaises(client.ClientError):
                    client.redeem_passes(**kwargs)  # type: ignore[arg-type]
                self.assertEqual(opener.calls, [])

    def test_send_policy_batch_count_and_product_are_bounded(self) -> None:
        for batch_size, batch_count in ((4, 5), (8, 1), (1, 200), (10, 20)):
            client.validate_send_policy(
                send_mode="burst", batch_size=batch_size, batch_count=batch_count, batch_cooldown=65.0,
            )
        for batch_size, batch_count in ((3, 71), (9, 23), (19, 11), (21, 1), (8, 0), (8, 201), (8, True), (8, 1.5)):
            with self.subTest(batch_size=batch_size, batch_count=batch_count):
                with self.assertRaises(client.ClientError):
                    client.validate_send_policy(
                        send_mode="burst", batch_size=batch_size, batch_count=batch_count, batch_cooldown=65.0,
                    )

    def test_redeem_passes_invalid_options_never_call_opener(self) -> None:
        cases = [dict(passes=0), dict(passes=201), dict(passes=True), dict(passes=1.5),
                 dict(pass_interval=-0.1), dict(pass_interval=301), dict(pass_interval=True)]
        for override in cases:
            with self.subTest(keys=override):
                opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([1]))])
                kwargs = dict(token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, opener=opener, sleep=lambda _: None)
                kwargs.update(override)
                with self.assertRaises(client.ClientError):
                    client.redeem_passes(**kwargs)
                self.assertEqual(opener.calls, [])


class TokenProbeTests(unittest.TestCase):
    def test_probe_is_signed_read_only_get_without_retaining_body(self) -> None:
        ct = 1700000000123456
        opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid", "Content-Type": "application/json"}, b'{"private":"synthetic-body-not-retained"}')])
        result = client.probe_token(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, timeout=7.0, opener=opener, ct=ct,
        )
        self.assertEqual(result["state"], "valid")
        self.assertEqual(result["status"], 200)
        self.assertEqual(result["hash_status"], "SignatureValid")
        self.assertEqual(result["path"], "/api/FriendsV2/FriendCode")
        self.assertEqual(result["token_sha8"], client.token_sha8(TOKEN))
        self.assertIsNone(result["network_error"])
        self.assertTrue(result["elapsed_seconds"] >= 0)
        self.assertEqual(len(opener.calls), 1)
        req, timeout = opener.calls[0]
        self.assertEqual(timeout, 7.0)
        self.assertEqual(req.get_method(), "GET")
        self.assertEqual(req.full_url, "https://" + client.HOST + "/api/FriendsV2/FriendCode")
        self.assertIsNone(req.data)
        headers = signed_headers(req)
        self.assertEqual(headers["authorization"], "session " + TOKEN)
        self.assertEqual(headers["ct"], str(ct))
        self.assertEqual(headers["key_id"], KEY_ID)
        self.assertEqual(headers["user-agent"], UA)
        self.assertEqual(headers["x-signature"], signing.compute_signature(
            body=b"", ct=ct, user_agent=UA, key_id=KEY_ID, keyblock=BLOCK,
        ))
        dumped = json.dumps(result)
        self.assertNotIn(TOKEN, dumped)
        self.assertNotIn("synthetic-body-not-retained", dumped)
        self.assertNotIn("x_signature", dumped.lower())

    def test_probe_status_classification_never_treats_transient_as_invalid(self) -> None:
        cases = [
            (FakeResponse(200, {"HashStatus": "SignatureValid"}, b"{}"), "valid", 200, None),
            (http_error(401, b"{}", {"HashStatus": "SignatureInvalid"}), "invalid", 401, None),
            (http_error(403, b"{}", {}), "invalid", 403, None),
            (http_error(429, b"slow", {"Retry-After": "17", "HashStatus": "SignatureValid"}), "unknown", 429, "17"),
            (http_error(500, b"server error", {}), "unknown", 500, None),
            (http_error(404, b"not found", {}), "unknown", 404, None),
            (urllib.error.URLError("synthetic network failure " + TOKEN), "unknown", None, None),
        ]
        for outcome, expected_state, expected_status, retry_after in cases:
            with self.subTest(state=expected_state, outcome=type(outcome).__name__, status=expected_status):
                opener = SequenceOpener([outcome])
                result = client.probe_token(token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, opener=opener, ct=1234567)
                self.assertEqual(result["state"], expected_state)
                self.assertEqual(result["status"], expected_status)
                self.assertEqual(result["retry_after"], retry_after)
                self.assertEqual(len(opener.calls), 1)
                self.assertNotIn(TOKEN, json.dumps(result))
        for outcome in (http_error(401, b"", {}), http_error(403, b"", {})):
            self.assertEqual(client.probe_token(token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, opener=SequenceOpener([outcome]))["state"], "invalid")
        # Unexpected 2xx statuses are not treated as proof of a valid session either.
        other = FakeResponse(204, {}, b"")
        self.assertEqual(client.probe_token(token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, opener=SequenceOpener([other]))["state"], "unknown")

    def test_probe_validation_rejects_bad_inputs_before_network(self) -> None:
        cases = [dict(token="not-a-token"), dict(keyblock=b"x" * 511), dict(keyblock="x" * 512),
                 dict(timeout=0), dict(timeout=121), dict(timeout=True), dict(ua=""), dict(ua="bad\nua"), dict(key_id="bad\nid")]
        for override in cases:
            with self.subTest(keys=override):
                opener = SequenceOpener([])
                kwargs = dict(token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, opener=opener)
                kwargs.update(override)
                with self.assertRaises(client.ClientError):
                    client.probe_token(**kwargs)  # type: ignore[arg-type]
                self.assertEqual(opener.calls, [])


class RewardMixSelectionTests(unittest.TestCase):
    def test_known_reward_mix_mapping_covers_all_four_ids(self) -> None:
        self.assertEqual(client.REWARD_MIX_TO_ACTIVITY, {
            2254107389: 2140130854,
            1276729503: 170839374,
            2398121714: 170839374,
            3608481516: 1967761220,
        })
        self.assertEqual(client.KNOWN_REWARD_MIX_IDS, (2254107389, 1276729503, 2398121714, 3608481516))
        self.assertEqual(client.SELECTABLE_REWARD_MIX_IDS, (2254107389, 1276729503, 3608481516))
        self.assertEqual(client.DEFAULT_REWARD_MIX_ID, 2254107389)
        for mix_id, activity_id in client.REWARD_MIX_TO_ACTIVITY.items():
            self.assertEqual(client.activity_for_reward_mix(mix_id), activity_id)
        for bad in (0, 1, 2140130854, True, False, "2254107389", 2254107389.0, None):
            with self.subTest(bad=bad):
                with self.assertRaises(client.ClientError):
                    client.activity_for_reward_mix(bad)  # type: ignore[arg-type]

    def test_each_reward_mix_sends_one_activity_per_pass_and_nothing_else(self) -> None:
        for mix_id, expected_activity in client.REWARD_MIX_TO_ACTIVITY.items():
            with self.subTest(mix_id=mix_id):
                rewards = [[mix_id], [mix_id], [mix_id]]
                opener = SequenceOpener([
                    FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body(r))
                    for r in rewards
                ])
                sleeps: list[float] = []
                report = client.redeem_passes(
                    token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
                    passes=3, pass_interval=5.0, timeout=9.0, delay=0.25,
                    reward_mix_id=mix_id, opener=opener, sleep=sleeps.append,
                )
                self.assertTrue(report["ok"])
                self.assertEqual(report["reward_mix_id"], mix_id)
                self.assertEqual(report["activity_total"], 3)
                self.assertEqual(report["requests_sent"], 3)
                self.assertEqual(report["passes_completed"], 3)
                self.assertEqual([item["pass_index"] for item in report["activities"]], [1, 2, 3])
                self.assertEqual([json.loads(req.data)["activityId32"] for req, _timeout in opener.calls], [expected_activity] * 3)
                # One request per pass: no within-pass delay; only two cooldowns.
                self.assertEqual(sleeps, [5.0, 5.0])

    def test_single_reward_pass_sends_exactly_one_request(self) -> None:
        opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))])
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=2254107389,
            passes=1, pass_interval=25.0, timeout=9.0, delay=0.75, opener=opener, sleep=lambda _: self.fail("no wait needed"),
        )
        self.assertTrue(report["ok"])
        self.assertEqual(report["activity_total"], 1)
        self.assertEqual(report["requests_sent"], 1)
        self.assertEqual([json.loads(req.data)["activityId32"] for req, _t in opener.calls], [2140130854])
        self.assertEqual(report["reward_mix_id"], 2254107389)
        self.assertNotIn(TOKEN, json.dumps(report))

    def test_selected_reward_failure_stops_without_trying_other_rewards(self) -> None:
        opener = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, b'{"rewards":[]}')])
        sleeps: list[float] = []
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID, reward_mix_id=3608481516,
            passes=5, pass_interval=3.0, delay=0.25, opener=opener, sleep=sleeps.append,
        )
        self.assertFalse(report["ok"])
        self.assertEqual(report["reward_mix_id"], 3608481516)
        self.assertEqual(report["activity_total"], 5)
        self.assertEqual(report["requests_sent"], 1)
        self.assertEqual(report["stopped_reason"], "no_rewards")
        self.assertEqual([json.loads(req.data)["activityId32"] for req, _t in opener.calls], [1967761220])
        self.assertEqual(sleeps, [])

    def test_invalid_or_conflicting_reward_selection_never_calls_opener(self) -> None:
        for bad in (0, 1, True, "2254107389", 2254107389.5):
            with self.subTest(bad=bad):
                opener = SequenceOpener([])
                with self.assertRaises(client.ClientError):
                    client.redeem_passes(
                        token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
                        reward_mix_id=bad, opener=opener,  # type: ignore[arg-type]
                    )
                self.assertEqual(opener.calls, [])
        opener = SequenceOpener([])
        with self.assertRaises(client.ClientError):
            client.redeem_passes(
                token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
                reward_mix_id=2254107389, activities=client.KNOWN_ACTIVITIES, opener=opener,
            )
        self.assertEqual(opener.calls, [])
        # Supplying the exact matching single activity remains a supported low-level path.
        opener2 = SequenceOpener([FakeResponse(200, {"HashStatus": "SignatureValid"}, success_body([2254107389]))])
        report = client.redeem_passes(
            token=TOKEN, keyblock=BLOCK, ua=UA, key_id=KEY_ID,
            reward_mix_id=2254107389, activities=(2140130854,), opener=opener2,
        )
        self.assertTrue(report["ok"])
        self.assertEqual(len(opener2.calls), 1)


if __name__ == "__main__":
    unittest.main()
