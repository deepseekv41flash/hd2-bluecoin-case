from __future__ import annotations

import contextlib
import os
import tempfile
import threading
import unittest
import uuid
from pathlib import Path
from unittest import mock

from hd2bluecoin import capture
from hd2bluecoin.constants import API_HOST, HOSTS_MARKER
from hd2bluecoin.elevation import ElevationNotStarted

TOKEN = str(uuid.uuid5(uuid.NAMESPACE_URL, "hd2-bluecoin-case-test/capture-core"))
CLEAN_HOSTS = "# synthetic hosts\r\n127.0.0.1 localhost\r\n"


class _FakeCRL:
    def __init__(self, owner, path, port):
        self.owner = owner
        self.path = path
        self.port = port
        self.started = False
        self.stopped = False
        owner.crls.append(self)

    def start(self):
        self.owner.order.append("crl.start")
        if self.owner.crl_start_error is not None:
            raise self.owner.crl_start_error
        self.started = True

    def stop(self):
        self.stopped = True


class _FakeProxy:
    def __init__(self, owner, **kwargs):
        self.owner = owner
        self.kwargs = kwargs
        self.started = False
        self.stopped = False
        self.stop_grace: float | None = None
        self.waits = 0
        owner.proxies.append(self)

    def start(self):
        self.owner.order.append("proxy.start")
        if self.owner.proxy_start_error is not None:
            raise self.owner.proxy_start_error
        self.started = True

    def stop(self, grace=0.0):
        self.stop_grace = grace
        self.stopped = True
        return {
            "drained": True, "grace_seconds": grace,
            "waited_seconds": 0.0, "connections_force_closed": 0, "graceful_closed": 0,
        }

    def wait_for_token(self, timeout):
        self.waits += 1
        handler = self.owner.wait_handler
        if handler is not None:
            return handler(self)
        return self.owner.next_token


class _FakeClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        self.now += 10.0
        return self.now


class CaptureFlowTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="hd2bc-capture-")
        self.root = Path(self._tmp.name)
        self.home = self.root / "capture"
        self.home.mkdir()
        capture._RETAINED_SERVICES.clear()
        self.events: list[capture.CaptureEvent] = []
        self.logs: list[str] = []
        self.proxies: list[_FakeProxy] = []
        self.crls: list[_FakeCRL] = []
        self.helper_calls: list[str] = []
        self.hosts_text = CLEAN_HOSTS
        self.next_token: str | None = None
        self.wait_handler = None
        self.order: list[str] = []
        self.proxy_start_error: BaseException | None = None
        self.crl_start_error: BaseException | None = None
        self.helper_plan: dict[str, list] = {
            "arm": [{"ok": True}],
            "disarm": [{"ok": True, "hosts_clean": True, "cert_removed": True}],
        }
        self._stack = contextlib.ExitStack()
        self.addCleanup(self._stack.close)
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(capture._RETAINED_SERVICES.clear)
        self._stack.enter_context(mock.patch.object(capture, "capture_home", return_value=self.home))
        self._stack.enter_context(mock.patch.object(capture, "_hosts_text", side_effect=lambda: self.hosts_text))
        self._stack.enter_context(mock.patch.object(capture, "resolve_origin_ips", return_value=["192.0.2.10"]))
        self._stack.enter_context(mock.patch.object(capture, "local_ip_for_route", return_value="192.168.10.20"))
        self._stack.enter_context(mock.patch.object(capture, "pick_crl_port", return_value=18080))
        self._stack.enter_context(mock.patch.object(capture, "generate_capture_certs", side_effect=self._fake_certs))
        self._stack.enter_context(mock.patch.object(
            capture, "CRLServer", side_effect=lambda path, port: _FakeCRL(self, path, port)
        ))
        self._stack.enter_context(mock.patch.object(
            capture, "CaptureProxyServer", side_effect=lambda **kw: _FakeProxy(self, **kw)
        ))
        self._stack.enter_context(mock.patch.object(capture, "run_privileged_helper", side_effect=self._helper))

    def _fake_certs(self, out_dir, *, host, crl_port, days=2):
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        return {
            "crl_der": str(out / "ca.crl"),
            "server_pem": str(out / "server.pem"),
            "server_key": str(out / "server.key"),
            "anchor_cer": str(out / "anchor.cer"),
            "anchor_pem": str(out / "anchor.pem"),
            "ca_thumbprint_sha1": "A" * 40,
            "ca_sha256": "b" * 64,
        }

    def _helper(self, action, *, state_file, result_file):
        self.helper_calls.append(action)
        self.order.append(f"helper:{action}")
        seq = self.helper_plan.get(action, [])
        if not seq:
            raise AssertionError(f"unexpected helper call: {action}")
        item = seq.pop(0)
        if callable(item):
            item = item()
        if isinstance(item, BaseException):
            raise item
        return dict(item)

    def _capture(self, **kwargs):
        kwargs.setdefault("timeout", 30.0)
        kwargs.setdefault("log", self.logs.append)
        kwargs.setdefault("progress", self.events.append)
        return capture.capture_session(**kwargs)

    def test_success_returns_structured_result_and_cleanup_verified(self) -> None:
        self.next_token = TOKEN
        result = self._capture()
        self.assertEqual(result.token, TOKEN)
        self.assertTrue(result.hosts_clean)
        self.assertTrue(result.cert_removed)
        self.assertEqual(result.phase, "complete")
        self.assertTrue(result.drain_complete)
        self.assertEqual(result.drain_seconds, 0.0)
        self.assertEqual(result.drain_force_closed, 0)
        self.assertEqual(result.drain_graceful_closed, 0)
        self.assertNotIn(TOKEN, repr(result))
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertEqual(self.order, ["helper:arm", "crl.start", "proxy.start", "helper:disarm"])
        self.assertEqual(len(self.proxies), 1)
        self.assertTrue(self.proxies[0].started)
        self.assertTrue(self.proxies[0].stopped)
        self.assertEqual(self.proxies[0].stop_grace, capture.DEFAULT_DRAIN_SECONDS)
        self.assertTrue(self.crls[0].started)
        self.assertTrue(self.crls[0].stopped)
        self.assertFalse((self.home / "state.json").exists())
        self.assertFalse((self.home / "certs").exists())
        phases = [event.phase for event in self.events]
        for expected in ("preparing", "resolving", "certificates", "starting", "arming",
                         "armed", "waiting", "captured", "cleanup", "complete"):
            self.assertIn(expected, phases)
        for event in self.events:
            self.assertNotIn(TOKEN, repr(event))
        self.assertNotIn(TOKEN, "\n".join(self.logs))
        complete = [event for event in self.events if event.phase == "complete"][0]
        self.assertTrue(complete.data.get("drain_complete"))
        self.assertEqual(complete.data.get("drain_seconds"), 0.0)
        self.assertEqual(complete.data.get("drain_force_closed"), 0)

    def test_cancel_during_wait_still_cleans_and_returns_no_token(self) -> None:
        cancel_event = threading.Event()

        def wait(_proxy):
            cancel_event.set()
            return None

        self.wait_handler = wait
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture(cancel_event=cancel_event)
        err = ctx.exception
        self.assertEqual(err.code, "cancelled")
        self.assertTrue(err.cleanup_complete)
        self.assertTrue(err.hosts_clean)
        self.assertTrue(err.cert_removed)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertTrue(self.proxies[0].stopped)
        self.assertTrue(self.crls[0].stopped)
        self.assertFalse((self.home / "state.json").exists())
        self.assertFalse(capture._RETAINED_SERVICES)
        self.assertEqual(self.events[-1].phase, "error")
        self.assertEqual(self.events[-1].data.get("code"), "cancelled")
        self.assertNotIn(TOKEN, repr(err.to_dict()))

    def test_pre_set_cancel_does_not_touch_services_or_request_uac(self) -> None:
        cancel_event = threading.Event()
        cancel_event.set()
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture(cancel_event=cancel_event)
        self.assertEqual(ctx.exception.code, "cancelled")
        self.assertTrue(ctx.exception.cleanup_complete)
        self.assertEqual(self.helper_calls, [])
        self.assertEqual(self.proxies, [])
        self.assertFalse((self.home / "state.json").exists())

    def test_timeout_is_structured_and_cleanup_verified(self) -> None:
        clock = _FakeClock()
        self.next_token = None
        with mock.patch.object(capture, "time", clock):
            with self.assertRaises(capture.CaptureError) as ctx:
                self._capture(timeout=5.0)
        err = ctx.exception
        self.assertEqual(err.code, "timeout")
        self.assertTrue(err.cleanup_complete)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertTrue(self.proxies[0].stopped)
        self.assertFalse((self.home / "state.json").exists())

    def test_invalid_timeout_has_structured_code_before_any_change(self) -> None:
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture(timeout=1.0)
        self.assertEqual(ctx.exception.code, "invalid_timeout")
        self.assertTrue(ctx.exception.cleanup_complete)
        self.assertEqual(self.helper_calls, [])
        self.assertEqual(self.proxies, [])

    def test_invalid_drain_grace_has_structured_code_before_any_change(self) -> None:
        for bad in (-1, 301, True, "10"):
            with self.subTest(bad=bad):
                with self.assertRaises(capture.CaptureError) as ctx:
                    self._capture(drain_seconds=bad)
                self.assertEqual(ctx.exception.code, "invalid_drain_grace")
                self.assertTrue(ctx.exception.cleanup_complete)
        self.assertEqual(self.helper_calls, [])
        self.assertEqual(self.proxies, [])

    def test_uac_not_started_with_clean_hosts_skips_second_uac(self) -> None:
        self.helper_plan["arm"] = [
            ElevationNotStarted("UAC elevation was cancelled; no hosts/certificate change was made")
        ]
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "arm_not_authorized")
        self.assertTrue(err.cleanup_complete)
        self.assertEqual(self.helper_calls, ["arm"])
        self.assertEqual(self.order, ["helper:arm"])
        self.assertEqual(self.proxies, [])
        self.assertEqual(self.crls, [])
        self.assertFalse((self.home / "state.json").exists())
        self.assertTrue(any("no cleanup UAC needed" in line for line in self.logs))

    def test_uac_not_started_with_dirty_hosts_falls_back_to_helper_disarm(self) -> None:
        def arm_and_hosts_becomes_dirty():
            # Simulates an external change between preparation and cleanup:
            # the helper never started, but hosts is no longer clean, so the
            # trusted-evidence shortcut must not be used.
            self.hosts_text = CLEAN_HOSTS + f"192.168.10.20 {API_HOST} {HOSTS_MARKER}\r\n"
            return ElevationNotStarted("UAC elevation was cancelled; no hosts/certificate change was made")

        self.helper_plan["arm"] = [arm_and_hosts_becomes_dirty]
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "arm_not_authorized")
        self.assertTrue(err.cleanup_complete)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertEqual(self.order, ["helper:arm", "helper:disarm"])
        self.assertEqual(self.proxies, [])
        self.assertEqual(self.crls, [])

    def test_arm_reported_failure_never_starts_services(self) -> None:
        self.helper_plan["arm"] = [{"ok": False, "error": "synthetic arm failure"}]
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "arm_failed")
        self.assertEqual(err.phase, "arming")
        self.assertTrue(err.cleanup_complete)
        self.assertTrue(err.hosts_clean)
        self.assertTrue(err.cert_removed)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertEqual(self.order, ["helper:arm", "helper:disarm"])
        self.assertEqual(self.proxies, [])
        self.assertEqual(self.crls, [])
        self.assertFalse((self.home / "state.json").exists())
        self.assertFalse((self.home / "certs").exists())
        self.assertIn("synthetic arm failure", str(err))

    def test_proxy_start_failure_after_arm_rolls_back_hosts_and_ca(self) -> None:
        self.proxy_start_error = OSError("synthetic relay bind failure")
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "services_start_failed")
        self.assertEqual(err.phase, "starting")
        self.assertTrue(err.cleanup_complete)
        self.assertTrue(err.hosts_clean)
        self.assertTrue(err.cert_removed)
        self.assertIn("synthetic relay bind failure", str(err))
        self.assertIn("hosts and certificate trust will be restored", str(err))
        self.assertNotIn("no hosts change was made", str(err))
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertEqual(
            self.order, ["helper:arm", "crl.start", "proxy.start", "helper:disarm"]
        )
        self.assertEqual(len(self.proxies), 1)
        self.assertFalse(self.proxies[0].started)
        self.assertTrue(self.proxies[0].stopped)
        self.assertEqual(self.proxies[0].stop_grace, capture.DEFAULT_DRAIN_SECONDS)
        self.assertEqual(len(self.crls), 1)
        self.assertTrue(self.crls[0].started)
        self.assertTrue(self.crls[0].stopped)
        self.assertEqual(capture._RETAINED_SERVICES, [])
        self.assertFalse((self.home / "state.json").exists())
        self.assertFalse((self.home / "certs").exists())
        phases = [event.phase for event in self.events]
        self.assertLess(phases.index("arming"), phases.index("starting"))
        self.assertEqual(self.events[-1].phase, "error")
        self.assertEqual(self.events[-1].data.get("code"), "services_start_failed")

    def test_crl_start_failure_after_arm_never_builds_relay_and_disarms(self) -> None:
        self.crl_start_error = OSError("synthetic CRL start failure")
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "services_start_failed")
        self.assertTrue(err.cleanup_complete)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])
        self.assertEqual(self.order, ["helper:arm", "crl.start", "helper:disarm"])
        self.assertEqual(len(self.crls), 1)
        self.assertFalse(self.crls[0].started)
        self.assertTrue(self.crls[0].stopped)
        self.assertEqual(self.proxies, [])
        self.assertEqual(capture._RETAINED_SERVICES, [])
        self.assertFalse((self.home / "state.json").exists())

    def test_firewall_rule_result_is_logged_as_narrow_and_persistent(self) -> None:
        self.next_token = TOKEN
        self.helper_plan["arm"] = [{
            "ok": True, "firewall_rule_added": True,
            "firewall_rule_name": "HD2 BlueCoin Case Capture Relay 0123456789",
        }]
        result = self._capture()
        self.assertEqual(result.token, TOKEN)
        self.assertTrue(any("inbound TCP 443 only" in line for line in self.logs), self.logs)
        self.assertTrue(any("kept after capture" in line for line in self.logs), self.logs)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])

    def test_hosts_cleanup_failure_keeps_relay_and_retry_stops_it(self) -> None:
        self.next_token = TOKEN
        self.helper_plan["disarm"] = [
            {"ok": False, "hosts_clean": False, "cert_removed": False, "error": "hosts still mapped"}
        ]
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "hosts_cleanup_failed")
        self.assertFalse(err.cleanup_complete)
        self.assertFalse(err.hosts_clean)
        self.assertFalse(self.proxies[0].stopped)
        self.assertFalse(self.crls[0].stopped)
        self.assertTrue((self.home / "state.json").exists())
        self.assertEqual(len(capture._RETAINED_SERVICES), 1)

        self.helper_plan["disarm"].append({"ok": True, "hosts_clean": True, "cert_removed": True})
        with mock.patch.object(capture, "capture_home", return_value=self.home):
            out = capture.cleanup_stale_capture(log=self.logs.append)
        self.assertTrue(out["cleaned"])
        self.assertEqual(self.helper_calls, ["arm", "disarm", "disarm"])
        self.assertTrue(self.proxies[0].stopped)
        self.assertTrue(self.crls[0].stopped)
        self.assertEqual(self.proxies[0].stop_grace, capture.DEFAULT_DRAIN_SECONDS)
        self.assertEqual(capture._RETAINED_SERVICES, [])
        self.assertFalse((self.home / "state.json").exists())
        self.assertFalse((self.home / "certs").exists())

    def test_certificate_cleanup_failure_stops_relay_but_keeps_state(self) -> None:
        self.next_token = TOKEN
        self.helper_plan["disarm"] = [
            {"ok": False, "hosts_clean": True, "cert_removed": False, "error": "certutil failed"}
        ]
        with self.assertRaises(capture.CaptureError) as ctx:
            self._capture()
        err = ctx.exception
        self.assertEqual(err.code, "certificate_cleanup_failed")
        self.assertFalse(err.cleanup_complete)
        self.assertTrue(err.hosts_clean)
        self.assertFalse(err.cert_removed)
        self.assertTrue(self.proxies[0].stopped)
        self.assertEqual(capture._RETAINED_SERVICES, [])
        self.assertTrue((self.home / "state.json").exists())

    def test_progress_callback_errors_do_not_break_capture(self) -> None:
        self.next_token = TOKEN

        def bad_progress(_event):
            raise RuntimeError("UI callback failed")

        result = capture.capture_session(
            timeout=30.0, log=self.logs.append, progress=bad_progress,
        )
        self.assertEqual(result.token, TOKEN)
        self.assertEqual(self.helper_calls, ["arm", "disarm"])

    def test_capture_token_wrapper_still_returns_only_token(self) -> None:
        self.next_token = TOKEN
        token = capture.capture_token(timeout=30.0, log=self.logs.append)
        self.assertEqual(token, TOKEN)


if __name__ == "__main__":
    unittest.main()
