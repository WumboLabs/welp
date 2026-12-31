"""Hosted transport security, credentials, redirect blocking, SSE assembly, usage, and drift tests."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import unittest

import support
from hosted_mock import CANARY_SECRET, MockHostedEngine, MockHostedHTTPServer, build_mock_profile
from welp_next import hosted_policy, hosted_transport, policy


class HostedTransportAndSecurityTests(unittest.TestCase):
    def setUp(self):
        self.work = support.make_workdir("hosted-transport")
        self.addCleanup(shutil.rmtree, self.work)

    def _profile(self, **kwargs):
        camp = self.work / kwargs.pop("campaign_id", "trans-camp")
        return build_mock_profile(str(camp), campaign_id=camp.name, **kwargs)

    def test_origin_enforcement_https_vs_loopback_and_private_ip_rejection(self):
        # HOSTED_API requires HTTPS public domain
        self.assertEqual(
            hosted_policy.validate_endpoint_origin("https://api.nipux.com/", "HOSTED_API"),
            "https://api.nipux.com",
        )
        for bad in (
            "http://api.nipux.com",
            "https://127.0.0.1:8080",
            "https://192.168.1.50",
            "https://10.0.0.5",
            "https://localhost",
            "https://user:pass@api.nipux.com",
            "https://api.nipux.com/v1/chat",
            "https://api.nipux.com?foo=bar",
            "inprocess://mock",
        ):
            with self.assertRaises(policy.CheckError, msg=bad):
                hosted_policy.validate_endpoint_origin(bad, "HOSTED_API")

        # SYNTHETIC_HOSTED_TEST strictly loopback/inprocess only
        self.assertEqual(
            hosted_policy.validate_endpoint_origin("inprocess://mock", "SYNTHETIC_HOSTED_TEST"),
            "inprocess://mock",
        )
        self.assertEqual(
            hosted_policy.validate_endpoint_origin("http://127.0.0.1:9123", "SYNTHETIC_HOSTED_TEST"),
            "http://127.0.0.1:9123",
        )
        for bad_syn in ("https://api.nipux.com", "http://127.0.0.1", "http://example.com:80"):
            with self.assertRaises(policy.CheckError, msg=bad_syn):
                hosted_policy.validate_endpoint_origin(bad_syn, "SYNTHETIC_HOSTED_TEST")

    def test_credential_provider_env_file_permissions_symlink_and_memory(self):
        # Memory provider
        cp = hosted_transport.CredentialProvider(memory_secrets={"k1": CANARY_SECRET})
        self.assertEqual(cp.resolve({"source": "memory_provider", "ref": "k1"}), CANARY_SECRET)

        # Env provider
        os.environ["WELP_TEST_SYNTH_KEY"] = CANARY_SECRET
        self.addCleanup(lambda: os.environ.pop("WELP_TEST_SYNTH_KEY", None))
        self.assertEqual(cp.resolve({"source": "env", "ref": "WELP_TEST_SYNTH_KEY"}), CANARY_SECRET)

        # File provider: requires 0700 dir + 0600 regular file (no symlink)
        sdir = self.work / "priv"
        sdir.mkdir(mode=0o700)
        os.chmod(sdir, 0o700)
        sfile = sdir / "key.txt"
        sfile.write_text(CANARY_SECRET + "\n", encoding="utf-8")
        os.chmod(sfile, 0o600)
        self.assertEqual(cp.resolve({"source": "file", "ref": str(sfile)}), CANARY_SECRET)

        # Group-readable 0640 file rejected!
        os.chmod(sfile, 0o640)
        with self.assertRaises(policy.CheckError):
            cp.resolve({"source": "file", "ref": str(sfile)})
        os.chmod(sfile, 0o600)

        # Symlink rejected!
        link = sdir / "key-link.txt"
        link.symlink_to(sfile)
        with self.assertRaises(policy.CheckError):
            cp.resolve({"source": "file", "ref": str(link)})

    def test_http_302_redirect_blocked_with_zero_credential_forwarding(self):
        engine = MockHostedEngine(expected_bearer=CANARY_SECRET)
        server = MockHostedHTTPServer(engine)
        self.addCleanup(server.close)

        prof = self._profile(endpoint_origin=server.origin)
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        tr = hosted_transport.HostedTransport(prof, credential_provider=cp)

        ex = tr.send_chat(
            {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 32},
            timeout_seconds=10.0,
            path="/redirect-trap",
        )
        self.assertFalse(ex["ok"])
        self.assertEqual(ex["error_class"], "redirect_blocked")
        self.assertEqual(ex["http_status"], 302)
        # HTTP 302 arrived from initial origin after POST transmission -> unresolved unless documented non-billable!
        self.assertTrue(ex["billable_uncertain"])
        self.assertEqual(ex["settlement_class"], "UNRESOLVED_REDIRECT")
        # Target must NEVER have been contacted!
        self.assertEqual(server.redirect_target_hits, [])
        # Canary must NOT appear anywhere in exchange metadata
        self.assertNotIn(CANARY_SECRET, json.dumps(ex))

    def test_credential_leak_and_external_data_safety_guards(self):
        # Embedded credential key or secret token in profile rejected
        p = self._profile()
        p["api_key"] = CANARY_SECRET
        with self.assertRaises(policy.CheckError):
            hosted_policy.validate_hosted_profile(p)

        # Secret in outgoing request payload blocked BEFORE transport
        p2 = self._profile()
        engine = MockHostedEngine()
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        tr = hosted_transport.HostedTransport(p2, credential_provider=cp, inprocess_handler=engine.handle)
        with self.assertRaises(policy.CheckError):
            tr.send_chat(
                {"model": "blitz-1", "messages": [{"role": "user", "content": f"leak {CANARY_SECRET}"}], "max_completion_tokens": 16},
                timeout_seconds=5.0,
            )
        # Private path / host / LAN IP blocked BEFORE transport
        for bad_text in (
            "Read /home/example-user/secret.txt",
            "Connect to WumboJetsII",
            "Ping 192.168.1.10",
            "Read ~/.ssh/id_rsa",
        ):
            with self.assertRaises(policy.CheckError, msg=bad_text):
                tr.send_chat(
                    {"model": "blitz-1", "messages": [{"role": "user", "content": bad_text}], "max_completion_tokens": 16},
                    timeout_seconds=5.0,
                )
        self.assertEqual(len(engine.requests), 0)

        # Provider echoing secret back in HTTP 500 error body is scrubbed!
        engine.fault_queue.append({
            "status": 500,
            "headers": {"x-request-id": "err-1"},
            "body": f"Internal error echoing Bearer {CANARY_SECRET}".encode("utf-8"),
        })
        ex = tr.send_chat(
            {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 16},
            timeout_seconds=5.0,
        )
        self.assertFalse(ex["ok"])
        self.assertNotIn(CANARY_SECRET, json.dumps(ex))
        self.assertIn("[REDACTED]", ex.get("raw_body_sanitized", ""))

        # Provider echoing secret back in HTTP 200 response fails closed as credential_echo_detected!
        engine.fault_queue.append({
            "status": 200,
            "headers": {"content-type": "application/json"},
            "body": json.dumps({
                "id": "cmpl-echo",
                "model": "blitz-1",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": CANARY_SECRET}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
            }).encode("utf-8"),
        })
        ex2 = tr.send_chat(
            {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 16},
            timeout_seconds=5.0,
        )
        self.assertFalse(ex2["ok"])
        self.assertEqual(ex2["error_class"], "credential_leak")
        self.assertNotIn(CANARY_SECRET, json.dumps(ex2))

    def test_sse_split_utf8_role_ignore_reasoning_timing_and_error_cases(self):
        # 1. Incremental UTF-8 decoder handles multi-byte emoji/accents split mid-sequence
        rocket = "🚀 café".encode("utf-8")
        frame = b'data: {"id":"c1","model":"m","choices":[{"index":0,"delta":{"content":"' + rocket + b'"},"finish_reason":null}]}\n\n'
        # Split directly inside the 4-byte 🚀 UTF-8 sequence!
        idx = frame.index(rocket) + 2
        lines = list(hosted_transport._iter_stream_lines([frame[:idx], frame[idx:]]))
        self.assertIn("🚀 café", lines[0])

        # 2. replay_sse_events ignores keepalive & empty role-only delta for TTFT,
        # distinguishes reasoning delta timing vs visible content timing, and NEVER
        # infers reasoning timing from terminal reasoning_tokens alone.
        recs = [
            {"seconds": 0.05, "line": ": keepalive"},
            {"seconds": 0.10, "line": 'data: {"id":"c1","model":"m","choices":[{"index":0,"delta":{"role":"assistant"},"finish_reason":null}]}'},
            {"seconds": 0.20, "line": 'data: {"id":"c1","model":"m","choices":[{"index":0,"delta":{"reasoning_content":"think"},"finish_reason":null}]}'},
            {"seconds": 0.35, "line": 'data: {"id":"c1","model":"m","choices":[{"index":0,"delta":{"content":"answer"},"finish_reason":null}]}'},
            {"seconds": 0.45, "line": 'data: {"id":"c1","model":"m","choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}'},
            {"seconds": 0.50, "line": 'data: {"id":"c1","model":"m","choices":[],"usage":{"prompt_tokens":10,"completion_tokens":20,"total_tokens":30,"completion_tokens_details":{"reasoning_tokens":5}}}'},
            {"seconds": 0.51, "line": "data: [DONE]"},
        ]
        rep = hosted_transport.replay_sse_events(recs, end_to_end_latency_s=0.52)
        self.assertTrue(rep["ok"])
        t = rep["timings"]
        self.assertEqual(t["time_to_first_byte_s"], 0.05)
        self.assertEqual(t["time_to_first_observable_content_s"], 0.20)  # NOT 0.10 (empty role delta ignored!)
        self.assertEqual(t["time_to_first_reasoning_delta_s"], 0.20)
        self.assertEqual(t["time_to_first_visible_content_s"], 0.35)
        self.assertEqual(t["time_to_last_content_s"], 0.35)
        self.assertTrue(t["stream_terminal_done"])
        self.assertEqual(t["measurement_scope"], "client_observed_hosted_api")
        self.assertFalse(t["native_hardware_timing"])

        # Terminal reasoning_tokens without reasoning delta MUST leave time_to_first_reasoning_delta_s = None
        recs_no_reas_delta = [r for r in recs if "reasoning_content" not in r["line"]]
        rep2 = hosted_transport.replay_sse_events(recs_no_reas_delta, end_to_end_latency_s=0.52)
        self.assertTrue(rep2["ok"])
        self.assertIsNone(rep2["timings"]["time_to_first_reasoning_delta_s"])
        self.assertEqual(rep2["timings"]["time_to_first_observable_content_s"], 0.35)

        # Missing [DONE] fails closed!
        rep_no_done = hosted_transport.replay_sse_events(recs[:-1])
        self.assertFalse(rep_no_done["ok"])
        self.assertEqual(rep_no_done["error"], "missing_stream_terminal_done")

        # Malformed JSON frame fails closed!
        rep_bad = hosted_transport.replay_sse_events([{"seconds": 0.1, "line": "data: {not-json"}, {"seconds": 0.2, "line": "data: [DONE]"}])
        self.assertFalse(rep_bad["ok"])
        self.assertEqual(rep_bad["error"], "malformed_sse_events:1")

    def test_usage_contradictions_http_errors_timeout_and_identity_drift(self):
        # Usage contradictions caught
        for bad_usage in (
            None,
            {"prompt_tokens": 10},
            {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 99},
            {"prompt_tokens": 10, "completion_tokens": 5, "completion_tokens_details": {"reasoning_tokens": 8}},
            {"prompt_tokens": 10, "completion_tokens": 5, "prompt_tokens_details": {"cached_tokens": 20}},
        ):
            u, err = hosted_transport.validate_usage(
                bad_usage, pricing={"reasoning_billing": "included_in_completion"}
            )
            self.assertIsNone(u)
            self.assertIsNotNone(err)

        # HTTP 401, 429, 400 context_length_exceeded, 500, TimeoutError classification
        p = self._profile()
        engine = MockHostedEngine()
        cp = hosted_transport.CredentialProvider(memory_secrets={"mock-nipux-key": CANARY_SECRET})
        tr = hosted_transport.HostedTransport(p, credential_provider=cp, inprocess_handler=engine.handle)

        cases = [
            ({"status": 401, "headers": {}, "body": b'{"error":"auth"}'}, "auth_failure", False),
            ({"status": 429, "headers": {"retry-after": "5"}, "body": b'{"error":"rate"}'}, "rate_limited", False),
            ({"status": 400, "headers": {}, "body": b'{"error":{"code":"context_length_exceeded"}}'}, "context_length_exceeded", False),
            ({"status": 503, "headers": {}, "body": b'{"error":"down"}'}, "server_error", True),
            ({"raise": TimeoutError("read timed out")}, "ambiguous_timeout", True),
        ]
        for fault, exp_class, exp_uncertain in cases:
            engine.fault_queue.append(fault)
            ex = tr.send_chat(
                {"model": "blitz-1", "messages": [{"role": "user", "content": "hi"}], "max_completion_tokens": 16},
                timeout_seconds=1.0,
            )
            self.assertFalse(ex["ok"])
            self.assertEqual(ex["error_class"], exp_class)
            self.assertEqual(ex["billable_uncertain"], exp_uncertain)

        # Identity drift detection: model alias drift halts materially; fingerprint shift flagged
        d1 = hosted_policy.detect_identity_drift(
            p,
            {"returned_model": "blitz-2-unexpected", "system_fingerprint": None, "exposed_revision": None},
            {"returned_model": "blitz-1", "system_fingerprint": None, "exposed_revision": None},
        )
        self.assertTrue(d1["drifted"])
        self.assertEqual(d1["action"], "HALT_MATERIAL_DRIFT")

        d2 = hosted_policy.detect_identity_drift(
            p,
            {"returned_model": "blitz-1", "system_fingerprint": "fp-new", "exposed_revision": None},
            {"returned_model": "blitz-1", "system_fingerprint": "fp-old", "exposed_revision": None},
        )
        self.assertTrue(d2["drifted"])
        self.assertEqual(d2["action"], "CONTINUE_WITH_NOTE")


if __name__ == "__main__":
    unittest.main()
