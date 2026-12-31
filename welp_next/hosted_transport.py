"""Provider-neutral OpenAI-compatible hosted API transport, security, and SSE assembly.

Implements ATT109 §§12 & 14:
- Strict in-memory credential resolution (``env``, owner-only ``0600`` ``file``
  with ``O_NOFOLLOW``, or ``memory_provider`` for tests).
- Never logs, serializes, or forwards credentials across redirects or URLs.
- Enforces HTTPS public origin for ``HOSTED_API`` and loopback/inprocess ONLY
  for ``SYNTHETIC_HOSTED_TEST``.
- Records only allowlisted response headers (rate limits, request ID, content
  type, date) and scrubs any accidental secret echoes fail-closed.
- Incremental UTF-8 SSE decoding and deterministic event assembly handling
  fragmented payloads, split multi-byte UTF-8, empty role announcements,
  keepalives, duplicate/malformed frames, missing ``[DONE]``, and streaming
  tool-call delta reconstruction.
- Captures exact client-observed API timings without mislabeling them as native
  GPU prefill/decode rates or inferring reasoning timing from terminal counts.
- Supports pure offline replay of retained SSE event streams.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

import codecs
from datetime import datetime, timezone
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import time
from typing import Any, Callable
import urllib.error
import urllib.request

from . import hosted_policy, policy

MAX_RESPONSE_BYTES = 8 * 1024 * 1024  # 8 MiB hard safety cap
MAX_ERROR_BODY_BYTES = 128 * 1024

ALLOWED_RESPONSE_HEADERS = frozenset({
    "content-type",
    "date",
    "x-request-id",
    "request-id",
    "x-ratelimit-limit-requests",
    "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests",
    "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-tokens",
    "retry-after",
    "cf-ray",
    "openai-processing-ms",
    "openai-version",
    "x-model-revision",
    "x-backend-fingerprint",
})

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{6,}", re.I)
_KEY_LITERAL_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{12,}|nipux_[A-Za-z0-9_-]{6,}|ghp_[A-Za-z0-9]{16,})\b"
)
_CONTEXT_ERR_RE = re.compile(
    r"context[_ ]length[_ ]exceeded|maximum context length|too many tokens|prompt is too long",
    re.I,
)


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Forbid all HTTP 3xx redirects so Authorization headers can never leak."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if fp is not None:
            try:
                fp.close()
            except Exception:
                pass
        raise urllib.error.HTTPError(
            req.full_url, code, f"redirect blocked ({code})", headers, None
        )


class CredentialProvider:
    """In-memory credential resolver; never persists or exposes secret values."""

    def __init__(self, *, memory_secrets: dict[str, str] | None = None,
                 env: dict[str, str] | None = None):
        self._memory = dict(memory_secrets or {})
        self._env = os.environ if env is None else env

    def resolve(self, decl: dict) -> str:
        if not isinstance(decl, dict):
            _fail("credentials", "declaration object required")
        source = decl.get("source")
        ref = decl.get("ref")
        if not isinstance(ref, str) or not ref.strip():
            _fail("credentials.ref", "non-empty reference required")
        if source == "memory_provider":
            secret = self._memory.get(ref)
            if not isinstance(secret, str) or not secret.strip():
                _fail("credentials.memory_provider", f"secret reference {ref!r} unavailable")
            return secret.strip()
        if source == "env":
            secret = self._env.get(ref)
            if not isinstance(secret, str) or not secret.strip():
                _fail("credentials.env", f"environment variable {ref!r} is unset or empty")
            return secret.strip()
        if source == "file":
            path = Path(ref)
            try:
                pstat = path.parent.lstat()
            except OSError:
                _fail("credentials.file", "credential directory unreadable")
            if (not stat.S_ISDIR(pstat.st_mode) or pstat.st_uid != os.getuid()
                    or stat.S_IMODE(pstat.st_mode) != 0o700):
                _fail("credentials.file", "credential parent directory must be owner-only 0700")
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            except OSError:
                _fail("credentials.file", "credential file unreadable or symlink")
            try:
                fst = os.fstat(fd)
                if (not stat.S_ISREG(fst.st_mode) or fst.st_uid != os.getuid()
                        or stat.S_IMODE(fst.st_mode) != 0o600
                        or not 1 <= fst.st_size <= 8192):
                    _fail("credentials.file", "credential file must be regular, owner-only 0600, 1..8192 bytes")
                raw = os.read(fd, 8192).strip()
            finally:
                os.close(fd)
            try:
                secret = raw.decode("ascii")
            except UnicodeDecodeError:
                _fail("credentials.file", "credential file must be ASCII")
            if not secret:
                _fail("credentials.file", "credential file is empty")
            return secret
        _fail("credentials.source", f"unsupported credential source {source!r}")
        raise AssertionError("unreachable")


def scrub_text(text: str, secret: str | None = None) -> str:
    out = text
    if secret:
        out = out.replace(secret, "[REDACTED]")
    out = _BEARER_RE.sub(r"\1[REDACTED]", out)
    out = _KEY_LITERAL_RE.sub("[REDACTED]", out)
    return out


def scrub_bytes(raw: bytes, secret: str | None = None) -> bytes:
    out = raw
    if secret:
        out = out.replace(secret.encode("utf-8"), b"[REDACTED]")
    return scrub_text(out.decode("utf-8", errors="replace"), secret).encode("utf-8")


def filter_response_headers(headers: Any) -> dict[str, str]:
    """Keep strictly allowlisted non-sensitive HTTP response headers."""
    out: dict[str, str] = {}
    if headers is None:
        return out
    items = headers.items() if hasattr(headers, "items") else list(headers)
    for k, v in items:
        lk = str(k).lower()
        if lk in ALLOWED_RESPONSE_HEADERS:
            out[lk] = scrub_text(str(v).strip())
    return out


def extract_rate_limits(headers: dict[str, str]) -> dict[str, str]:
    return {k: v for k, v in headers.items()
            if k.startswith("x-ratelimit-") or k == "retry-after"}


def validate_usage(usage: Any, pricing: dict | None = None) -> tuple[dict | None, str | None]:
    """Validate OpenAI-compatible usage block strictly."""
    if not isinstance(usage, dict):
        return None, "missing_usage"
    pt = usage.get("prompt_tokens")
    ct = usage.get("completion_tokens")
    tt = usage.get("total_tokens")
    if (not isinstance(pt, int) or isinstance(pt, bool) or pt < 0
            or not isinstance(ct, int) or isinstance(ct, bool) or ct < 0):
        return None, "invalid_token_counts"
    if tt is not None:
        if not isinstance(tt, int) or isinstance(tt, bool) or tt != pt + ct:
            return None, "contradictory_total_tokens"
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    if cached is None:
        cached = usage.get("cached_tokens", 0)
    if not isinstance(cached, int) or isinstance(cached, bool) or cached < 0 or cached > pt:
        return None, "contradictory_cached_tokens"
    reasoning = (usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
    if reasoning is None:
        reasoning = usage.get("reasoning_tokens")
    if reasoning is not None:
        if not isinstance(reasoning, int) or isinstance(reasoning, bool) or reasoning < 0:
            return None, "invalid_reasoning_tokens"
        if (pricing is None or pricing.get("reasoning_billing") == "included_in_completion") and reasoning > ct:
            return None, "contradictory_reasoning_tokens_exceeds_completion"
    normalized = {
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": pt + ct,
        "cached_tokens": cached,
        "reasoning_tokens": reasoning,
        "prompt_tokens_details": {"cached_tokens": cached},
        "completion_tokens_details": (
            {"reasoning_tokens": reasoning} if reasoning is not None else {}
        ),
    }
    if isinstance(usage.get("extra_billable"), dict):
        normalized["extra_billable"] = dict(usage["extra_billable"])
    return normalized, None


def validate_nonstream_envelope(raw_obj: Any, pricing: dict | None = None) -> tuple[dict | None, str | None]:
    """Validate and normalize a non-streaming OpenAI Chat Completions JSON envelope."""
    if not isinstance(raw_obj, dict):
        return None, "invalid_envelope_not_object"
    if raw_obj.get("error"):
        return None, "provider_error_envelope"
    choices = raw_obj.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return None, "missing_choices"
    c0 = choices[0]
    msg = c0.get("message")
    if not isinstance(msg, dict):
        return None, "missing_message"
    finish = c0.get("finish_reason")
    if not isinstance(finish, str) or not finish:
        return None, "missing_finish_reason"
    usage, uerr = validate_usage(raw_obj.get("usage"), pricing=pricing)
    if uerr:
        return None, uerr
    content = msg.get("content")
    if content is not None and not isinstance(content, str):
        return None, "invalid_message_content_type"
    reasoning_content = msg.get("reasoning_content")
    if reasoning_content is None:
        reasoning_content = msg.get("reasoning")
    if reasoning_content is not None and not isinstance(reasoning_content, str):
        return None, "invalid_reasoning_content_type"
    tool_calls = msg.get("tool_calls")
    if tool_calls is not None and not isinstance(tool_calls, list):
        return None, "invalid_tool_calls_type"
    normalized_msg = {
        "role": msg.get("role") or "assistant",
        "content": content,
    }
    if reasoning_content is not None:
        normalized_msg["reasoning_content"] = reasoning_content
    if tool_calls is not None:
        normalized_msg["tool_calls"] = tool_calls
    return {
        "id": raw_obj.get("id"),
        "object": raw_obj.get("object", "chat.completion"),
        "model": raw_obj.get("model"),
        "system_fingerprint": raw_obj.get("system_fingerprint"),
        "exposed_revision": raw_obj.get("revision") or raw_obj.get("model_revision"),
        "provider_truncation": _extract_provider_truncation(raw_obj),
        "provider_termination": _extract_provider_termination(raw_obj),
        "choices": [{"index": 0, "message": normalized_msg, "finish_reason": finish}],
        "usage": usage,
    }, None


def _extract_provider_truncation(raw_obj: dict) -> dict | None:
    """Extract explicit provider-reported input truncation metadata when present."""
    if not isinstance(raw_obj, dict):
        return None
    if raw_obj.get("input_truncated") is True or raw_obj.get("prompt_truncated") is True:
        return {
            "input_truncated": True,
            "reason": raw_obj.get("truncation_reason") or raw_obj.get("input_truncation_reason") or "provider_flagged_input_truncated",
            "truncated_tokens": raw_obj.get("truncated_input_tokens"),
        }
    return None


def _extract_provider_termination(raw_obj: dict) -> dict | None:
    """Extract explicit provider-reported completion termination cause when present."""
    if not isinstance(raw_obj, dict):
        return None
    if raw_obj.get("credit_exhausted") is True or raw_obj.get("termination_reason") == "insufficient_credits":
        return {"cause": "CREDIT_EXHAUSTION_CONFIRMED", "detail": raw_obj.get("termination_reason") or "credit_exhausted"}
    if raw_obj.get("completion_clamped_by_provider") is True or raw_obj.get("provider_completion_cap_hit") is True:
        return {"cause": "PROVIDER_TRUNCATION_CONFIRMED", "detail": raw_obj.get("termination_reason") or "provider_completion_cap_hit"}
    return None


def replay_sse_events(
    sse_records: list[dict],
    *,
    pricing: dict | None = None,
    end_to_end_latency_s: float | None = None,
) -> dict:
    """Deterministically reconstruct normalized envelope & API timings from recorded SSE lines.

    Each element of ``sse_records`` has ``{"seconds": float, "line": str}``.
    Pure offline function: no network, no clock reads, identical behavior online
    and during offline replay.
    """
    content_chunks: list[str] = []
    reasoning_chunks: list[str] = []
    tool_acc: dict[int, dict[str, Any]] = {}

    first_byte_s: float | None = None
    first_observable_s: float | None = None
    first_reasoning_s: float | None = None
    first_visible_s: float | None = None
    first_tool_s: float | None = None
    last_content_s: float | None = None

    response_id = None
    model = None
    fingerprint = None
    exposed_revision = None
    finish_reason = None
    raw_usage = None
    terminal_done = False
    malformed_events = 0
    duplicate_done = 0
    stream_error: str | None = None
    content_event_count = 0
    reasoning_event_count = 0
    tool_delta_count = 0
    seen_data_lines = 0

    for rec in sse_records:
        sec = float(rec["seconds"])
        line = str(rec["line"])
        if first_byte_s is None:
            first_byte_s = sec
        if not line or line.startswith(":"):
            # Keepalive / SSE comment line — never counts as generated content.
            continue
        if not line.startswith("data:"):
            continue
        seen_data_lines += 1
        payload_str = line[5:].strip()
        if payload_str == "[DONE]":
            if terminal_done:
                duplicate_done += 1
            terminal_done = True
            continue
        if terminal_done:
            # Data frame after [DONE] is a protocol defect.
            malformed_events += 1
            continue
        try:
            event = json.loads(payload_str)
        except json.JSONDecodeError:
            malformed_events += 1
            continue
        if not isinstance(event, dict):
            malformed_events += 1
            continue
        if event.get("error"):
            stream_error = str(event["error"])
            continue
        response_id = event.get("id") or response_id
        model = event.get("model") or model
        fingerprint = event.get("system_fingerprint") or fingerprint
        exposed_revision = event.get("revision") or event.get("model_revision") or exposed_revision
        if event.get("usage") is not None:
            raw_usage = event["usage"]
        for ch in event.get("choices") or ():
            if not isinstance(ch, dict):
                malformed_events += 1
                continue
            delta = ch.get("delta") or {}
            if not isinstance(delta, dict):
                malformed_events += 1
                continue
            rc = delta.get("reasoning_content")
            if rc is None:
                rc = delta.get("reasoning")
            vis = delta.get("content")
            tcs = delta.get("tool_calls")

            # Empty role-only announcements ({"role": "assistant", "content": ""})
            # MUST NOT count as first generated content.
            has_rc = isinstance(rc, str) and len(rc) > 0
            has_vis = isinstance(vis, str) and len(vis) > 0
            has_tc = isinstance(tcs, list) and len(tcs) > 0

            if has_rc or has_vis or has_tc:
                if first_observable_s is None:
                    first_observable_s = sec
                last_content_s = sec
            if has_rc:
                reasoning_event_count += 1
                reasoning_chunks.append(rc)
                if first_reasoning_s is None:
                    first_reasoning_s = sec
            if has_vis:
                content_event_count += 1
                content_chunks.append(vis)
                if first_visible_s is None:
                    first_visible_s = sec
            if has_tc:
                tool_delta_count += 1
                if first_tool_s is None:
                    first_tool_s = sec
                for item in tcs:
                    if not isinstance(item, dict):
                        malformed_events += 1
                        continue
                    idx = item.get("index", 0)
                    if not isinstance(idx, int) or isinstance(idx, bool) or idx < 0:
                        malformed_events += 1
                        continue
                    slot = tool_acc.setdefault(idx, {
                        "id": None,
                        "type": "function",
                        "function": {"name": "", "arguments": ""},
                    })
                    if isinstance(item.get("id"), str) and item["id"]:
                        slot["id"] = item["id"]
                    if isinstance(item.get("type"), str) and item["type"]:
                        slot["type"] = item["type"]
                    fn = item.get("function") or {}
                    if isinstance(fn, dict):
                        if isinstance(fn.get("name"), str) and fn["name"]:
                            # Guard against duplicate full-name chunk replay vs delta
                            if not slot["function"]["name"]:
                                slot["function"]["name"] = fn["name"]
                            elif fn["name"] != slot["function"]["name"]:
                                slot["function"]["name"] += fn["name"]
                        if isinstance(fn.get("arguments"), str):
                            slot["function"]["arguments"] += fn["arguments"]
            if isinstance(ch.get("finish_reason"), str) and ch["finish_reason"]:
                finish_reason = ch["finish_reason"]

    assembled_tools = [tool_acc[i] for i in sorted(tool_acc)] if tool_acc else None
    msg: dict[str, Any] = {
        "role": "assistant",
        "content": "".join(content_chunks) if (content_chunks or not assembled_tools) else None,
    }
    if reasoning_chunks:
        msg["reasoning_content"] = "".join(reasoning_chunks)
    if assembled_tools is not None:
        msg["tool_calls"] = assembled_tools

    usage, usage_err = validate_usage(raw_usage, pricing=pricing)

    protocol_error: str | None = None
    if stream_error:
        protocol_error = f"sse_error:{stream_error}"
    elif malformed_events > 0:
        protocol_error = f"malformed_sse_events:{malformed_events}"
    elif not terminal_done:
        protocol_error = "missing_stream_terminal_done"
    elif duplicate_done > 0:
        protocol_error = "duplicate_stream_terminal_done"
    elif not finish_reason:
        protocol_error = "missing_finish_reason"
    elif usage_err:
        protocol_error = usage_err

    envelope = None
    if protocol_error is None:
        envelope = {
            "id": response_id,
            "object": "chat.completion",
            "model": model,
            "system_fingerprint": fingerprint,
            "exposed_revision": exposed_revision,
            "choices": [{"index": 0, "message": msg, "finish_reason": finish_reason}],
            "usage": usage,
        }

    total_lat = end_to_end_latency_s if end_to_end_latency_s is not None else last_content_s
    completion_lat = (
        round(last_content_s - first_observable_s, 6)
        if (last_content_s is not None and first_observable_s is not None and last_content_s >= first_observable_s)
        else None
    )
    eff_tps = (
        round(usage["completion_tokens"] / total_lat, 3)
        if (usage is not None and total_lat is not None and total_lat > 0)
        else None
    )

    timings = {
        "measurement_scope": "client_observed_hosted_api",
        "native_hardware_timing": False,
        "time_to_first_byte_s": round(first_byte_s, 6) if first_byte_s is not None else None,
        "time_to_first_observable_content_s": round(first_observable_s, 6) if first_observable_s is not None else None,
        "time_to_first_reasoning_delta_s": round(first_reasoning_s, 6) if first_reasoning_s is not None else None,
        "time_to_first_visible_content_s": round(first_visible_s, 6) if first_visible_s is not None else None,
        "time_to_first_tool_call_delta_s": round(first_tool_s, 6) if first_tool_s is not None else None,
        "time_to_last_content_s": round(last_content_s, 6) if last_content_s is not None else None,
        "completion_latency_s": completion_lat,
        "end_to_end_latency_s": round(total_lat, 6) if total_lat is not None else None,
        "effective_completion_tps": eff_tps,
        "stream_terminal_done": terminal_done,
        "content_event_count": content_event_count,
        "reasoning_event_count": reasoning_event_count,
        "tool_delta_count": tool_delta_count,
        "data_frames_seen": seen_data_lines,
        "malformed_events": malformed_events,
    }
    return {
        "ok": protocol_error is None,
        "error": protocol_error,
        "envelope": envelope,
        "usage": usage,
        "timings": timings,
    }


def _iter_stream_lines(chunk_iter) -> Any:
    """Incrementally decode UTF-8 chunks (safe for split multi-byte sequences) into lines."""
    decoder = codecs.getincrementaldecoder("utf-8")(errors="strict")
    buf = ""
    total_bytes = 0
    for chunk in chunk_iter:
        if not chunk:
            continue
        total_bytes += len(chunk)
        if total_bytes > MAX_RESPONSE_BYTES:
            raise policy.CheckError("transport.response_limit: stream exceeded MAX_RESPONSE_BYTES")
        text = decoder.decode(chunk, final=False)
        buf += text
        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            yield line.rstrip("\r")
    tail = decoder.decode(b"", final=True)
    buf += tail
    if buf:
        yield buf.rstrip("\r")


class HostedTransport:
    """Provider-neutral OpenAI-compatible Chat Completions transport.

    Supports both live/localhost HTTP(S) and in-process mock handlers with
    identical security, credential-scrubbing, header-filtering, SSE assembly,
    and telemetry semantics.
    """

    def __init__(
        self,
        profile: dict,
        *,
        credential_provider: CredentialProvider | None = None,
        inprocess_handler: Callable[[str, dict[str, str], bytes, float], dict] | None = None,
        user_agent: str = "WELP-Hosted-API/1.0",
    ):
        hosted_policy.validate_hosted_profile(profile)
        self.profile = profile
        self.evidence_kind = profile["evidence_kind"]
        self.origin = hosted_policy.validate_endpoint_origin(
            profile["provider"]["endpoint_origin"], self.evidence_kind
        )
        self.chat_path = profile["provider"]["chat_completions_path"]
        self.pricing = profile["pricing"]
        self.credentials = credential_provider or CredentialProvider()
        if self.evidence_kind == "HOSTED_API" and inprocess_handler is not None:
            _fail(
                "transport.evidence_kind",
                "inprocess_handler is forbidden for HOSTED_API; synthetic in-process transport is restricted to SYNTHETIC_HOSTED_TEST",
            )
        self.inprocess_handler = inprocess_handler
        self.user_agent = user_agent
        self._opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
            _NoRedirectHandler(),
        )

    def _build_url(self, path: str) -> str:
        if not path.startswith("/"):
            _fail("transport.path", "request path must start with '/'")
        return self.origin + path

    def send_chat(
        self,
        request_body: dict,
        *,
        timeout_seconds: float,
        stream: bool = False,
        path: str | None = None,
        on_before_send: Callable[[str], None] | None = None,
    ) -> dict:
        """Transmit one validated Chat Completions request with zero automatic retries."""
        secret = self.credentials.resolve(self.profile["credentials"])
        # External-data & credential-leak guard BEFORE serialization on actual outbound payload.
        hosted_policy.validate_external_input_safety(
            request_body, field="request_body", canaries=(secret,)
        )
        payload = dict(request_body)
        if stream:
            payload["stream"] = True
            payload.setdefault("stream_options", {"include_usage": True})
        else:
            payload["stream"] = False
            payload.pop("stream_options", None)
        body_bytes = json.dumps(payload, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        if secret.encode("utf-8") in body_bytes:
            _fail("transport.credential_leak", "resolved credential detected inside request payload")
        # Scan serialized JSON string as well so dynamically generated follow-ups/tool feedback are checked.
        hosted_policy.validate_external_input_safety(
            body_bytes.decode("utf-8"), field="serialized_request", canaries=(secret,)
        )
        req_sha = hashlib.sha256(body_bytes).hexdigest()

        url = self._build_url(path or self.chat_path)
        req_headers = {
            "Authorization": f"Bearer {secret}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream" if stream else "application/json",
            "User-Agent": self.user_agent,
        }
        started_utc = _now_utc()
        t0 = time.monotonic()

        if on_before_send is not None:
            on_before_send(req_sha)

        try:
            if self.origin.startswith("inprocess://"):
                if self.evidence_kind == "HOSTED_API":
                    _fail("transport.evidence_kind", "inprocess:// origin is forbidden for HOSTED_API")
                if self.inprocess_handler is None:
                    _fail("transport.inprocess", "inprocess_handler required for inprocess:// origin")
                resp_info = self.inprocess_handler(url, req_headers, body_bytes, float(timeout_seconds))
                rec = self._consume_inprocess(resp_info, secret=secret, stream=stream,
                                              started_utc=started_utc, t0=t0,
                                              request_sha256=req_sha)
                rec["transport_mode"] = "inprocess"
                rec["synthetic_transport"] = True
                return rec
            rec = self._consume_http(url, req_headers, body_bytes, timeout_seconds=float(timeout_seconds),
                                     secret=secret, stream=stream, started_utc=started_utc, t0=t0)
            is_https = self.origin.startswith("https://")
            rec.setdefault("transport_mode", "https_network" if is_https else "http_loopback")
            rec.setdefault("synthetic_transport", not is_https)
            return rec
        except Exception as exc:
            elapsed = round(time.monotonic() - t0, 6)
            rec = self._classify_exception(exc, secret=secret, started_utc=started_utc,
                                           elapsed=elapsed,
                                           request_sha256=req_sha)
            is_https = self.origin.startswith("https://")
            rec.setdefault(
                "transport_mode",
                "inprocess" if self.origin.startswith("inprocess://") else ("https_network" if is_https else "http_loopback"),
            )
            rec.setdefault("synthetic_transport", not is_https)
            return rec

    def _consume_inprocess(
        self,
        resp: dict,
        *,
        secret: str,
        stream: bool,
        started_utc: str,
        t0: float,
        request_sha256: str,
    ) -> dict:
        status = int(resp.get("status", 200))
        headers = filter_response_headers(resp.get("headers") or {})
        rate_limits = extract_rate_limits(headers)
        t_headers = round(time.monotonic() - t0, 6)

        if status != 200:
            raw_err = resp.get("body", b"")
            if isinstance(raw_err, str):
                raw_err = raw_err.encode("utf-8")
            return self._build_http_error(
                status=status, raw_body=raw_err[:MAX_ERROR_BODY_BYTES],
                headers=headers, rate_limits=rate_limits, secret=secret,
                started_utc=started_utc, t0=t0, t_headers=t_headers,
                request_sha256=request_sha256,
            )

        if stream:
            chunks = resp.get("chunks")
            if chunks is None:
                body = resp.get("body", b"")
                chunks = [body.encode("utf-8") if isinstance(body, str) else body]
            return self._process_stream_chunks(
                chunks, status=status, headers=headers, rate_limits=rate_limits,
                secret=secret, started_utc=started_utc, t0=t0, t_headers=t_headers,
                request_sha256=request_sha256,
            )

        raw = resp.get("body", b"")
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        return self._process_nonstream_bytes(
            raw, status=status, headers=headers, rate_limits=rate_limits,
            secret=secret, started_utc=started_utc, t0=t0, t_headers=t_headers,
            request_sha256=request_sha256,
        )

    def _consume_http(
        self,
        url: str,
        req_headers: dict[str, str],
        body_bytes: bytes,
        *,
        timeout_seconds: float,
        secret: str,
        stream: bool,
        started_utc: str,
        t0: float,
    ) -> dict:
        req = urllib.request.Request(url, data=body_bytes, headers=req_headers, method="POST")
        req_sha = hashlib.sha256(body_bytes).hexdigest()
        try:
            with self._opener.open(req, timeout=timeout_seconds) as resp:
                status = int(resp.status)
                headers = filter_response_headers(resp.headers)
                rate_limits = extract_rate_limits(headers)
                t_headers = round(time.monotonic() - t0, 6)
                if stream:
                    def _chunk_gen():
                        while True:
                            chunk = resp.read(4096)
                            if not chunk:
                                break
                            yield chunk
                    return self._process_stream_chunks(
                        _chunk_gen(), status=status, headers=headers, rate_limits=rate_limits,
                        secret=secret, started_utc=started_utc, t0=t0, t_headers=t_headers,
                        request_sha256=req_sha,
                    )
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
                if len(raw) > MAX_RESPONSE_BYTES:
                    return self._error_record(
                        error_class="protocol_error",
                        error_detail="response exceeded MAX_RESPONSE_BYTES",
                        http_status=status, headers=headers, rate_limits=rate_limits,
                        started_utc=started_utc, t0=t0, t_headers=t_headers,
                        billable_uncertain=True, request_sha256=req_sha,
                    )
                return self._process_nonstream_bytes(
                    raw, status=status, headers=headers, rate_limits=rate_limits,
                    secret=secret, started_utc=started_utc, t0=t0, t_headers=t_headers,
                    request_sha256=req_sha,
                )
        except urllib.error.HTTPError as exc:
            headers = filter_response_headers(exc.headers)
            rate_limits = extract_rate_limits(headers)
            t_headers = round(time.monotonic() - t0, 6)
            try:
                raw_err = exc.read(MAX_ERROR_BODY_BYTES) if exc.fp is not None else b""
            except Exception:
                raw_err = b""
            return self._build_http_error(
                status=int(exc.code), raw_body=raw_err, headers=headers,
                rate_limits=rate_limits, secret=secret, started_utc=started_utc,
                t0=t0, t_headers=t_headers, request_sha256=req_sha,
            )

    def _process_stream_chunks(
        self,
        chunks,
        *,
        status: int,
        headers: dict[str, str],
        rate_limits: dict[str, str],
        secret: str,
        started_utc: str,
        t0: float,
        t_headers: float,
        request_sha256: str,
    ) -> dict:
        sse_records: list[dict] = []
        secret_bytes = secret.encode("utf-8")

        def _checked_chunks():
            for chunk in chunks:
                if secret_bytes in chunk:
                    raise policy.CheckError("transport.credential_echo: credential echoed in stream")
                yield chunk

        try:
            for line in _iter_stream_lines(_checked_chunks()):
                now_s = round(time.monotonic() - t0, 6)
                clean = scrub_text(line, secret)
                sse_records.append({"seconds": now_s, "line": clean})
        except policy.CheckError as exc:
            return self._error_record(
                error_class="credential_leak" if "credential_echo" in str(exc) else "protocol_error",
                error_detail=scrub_text(str(exc), secret),
                http_status=status, headers=headers, rate_limits=rate_limits,
                started_utc=started_utc, t0=t0, t_headers=t_headers,
                billable_uncertain=True, sse_records=sse_records,
                request_sha256=request_sha256,
            )
        except (TimeoutError, socket.timeout, http.client.HTTPException, OSError, UnicodeDecodeError) as exc:
            return self._error_record(
                error_class="stream_truncated" if not isinstance(exc, (TimeoutError, socket.timeout)) else "ambiguous_timeout",
                error_detail=scrub_text(f"{type(exc).__name__}: {exc}", secret),
                http_status=status, headers=headers, rate_limits=rate_limits,
                started_utc=started_utc, t0=t0, t_headers=t_headers,
                billable_uncertain=True, sse_records=sse_records,
                request_sha256=request_sha256,
            )

        elapsed = round(time.monotonic() - t0, 6)
        ended_utc = _now_utc()
        replayed = replay_sse_events(sse_records, pricing=self.pricing, end_to_end_latency_s=elapsed)
        timings = {**replayed["timings"], "time_to_headers_s": t_headers}

        if not replayed["ok"]:
            err = replayed["error"] or "stream_protocol_error"
            eclass = (
                "usage_invalid" if "usage" in err or "token" in err
                else "stream_truncated" if "terminal_done" in err
                else "protocol_error"
            )
            return {
                "ok": False,
                "error_class": eclass,
                "error_detail": err,
                "billable_uncertain": True,
                "http_status": status,
                "headers": headers,
                "rate_limits": rate_limits,
                "provider_request_id": headers.get("x-request-id") or headers.get("request-id"),
                "started_utc": started_utc,
                "ended_utc": ended_utc,
                "request_sha256": request_sha256,
                "stream": True,
                "sse_records": sse_records,
                "raw_body_sanitized": None,
                "envelope": None,
                "usage": replayed["usage"],
                "timings": timings,
                "observed_identity": {
                    "endpoint_origin": self.origin,
                    "returned_model": None,
                    "system_fingerprint": headers.get("x-backend-fingerprint"),
                    "exposed_revision": headers.get("x-model-revision"),
                },
            }

        env = replayed["envelope"]
        return {
            "ok": True,
            "error_class": None,
            "error_detail": None,
            "billable_uncertain": False,
            "http_status": status,
            "headers": headers,
            "rate_limits": rate_limits,
            "provider_request_id": headers.get("x-request-id") or headers.get("request-id"),
            "started_utc": started_utc,
            "ended_utc": ended_utc,
            "request_sha256": request_sha256,
            "stream": True,
            "sse_records": sse_records,
            "raw_body_sanitized": None,
            "envelope": env,
            "usage": replayed["usage"],
            "timings": timings,
            "observed_identity": {
                "endpoint_origin": self.origin,
                "returned_model": env.get("model"),
                "system_fingerprint": env.get("system_fingerprint") or headers.get("x-backend-fingerprint"),
                "exposed_revision": env.get("exposed_revision") or headers.get("x-model-revision"),
            },
        }

    def _process_nonstream_bytes(
        self,
        raw: bytes,
        *,
        status: int,
        headers: dict[str, str],
        rate_limits: dict[str, str],
        secret: str,
        started_utc: str,
        t0: float,
        t_headers: float,
        request_sha256: str,
    ) -> dict:
        elapsed = round(time.monotonic() - t0, 6)
        ended_utc = _now_utc()
        if secret.encode("utf-8") in raw:
            return self._error_record(
                error_class="credential_leak",
                error_detail="credential echoed in provider response",
                http_status=status, headers=headers, rate_limits=rate_limits,
                started_utc=started_utc, t0=t0, t_headers=t_headers,
                billable_uncertain=True, request_sha256=request_sha256,
            )
        sanitized_raw = scrub_bytes(raw, secret).decode("utf-8", errors="replace")
        try:
            obj = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return self._error_record(
                error_class="protocol_error",
                error_detail=scrub_text(f"invalid JSON response: {exc}", secret),
                http_status=status, headers=headers, rate_limits=rate_limits,
                started_utc=started_utc, t0=t0, t_headers=t_headers,
                billable_uncertain=True, raw_body_sanitized=sanitized_raw,
                request_sha256=request_sha256,
            )
        env, err = validate_nonstream_envelope(obj, pricing=self.pricing)
        if err is not None:
            eclass = "usage_invalid" if ("usage" in err or "token" in err) else "protocol_error"
            return self._error_record(
                error_class=eclass,
                error_detail=err,
                http_status=status, headers=headers, rate_limits=rate_limits,
                started_utc=started_utc, t0=t0, t_headers=t_headers,
                billable_uncertain=True, raw_body_sanitized=sanitized_raw,
                request_sha256=request_sha256,
            )
        usage = env["usage"]
        eff_tps = round(usage["completion_tokens"] / elapsed, 3) if elapsed > 0 else None
        timings = {
            "measurement_scope": "client_observed_hosted_api",
            "native_hardware_timing": False,
            "time_to_headers_s": t_headers,
            "time_to_first_byte_s": t_headers,
            "time_to_first_observable_content_s": None,
            "time_to_first_reasoning_delta_s": None,
            "time_to_first_visible_content_s": None,
            "time_to_first_tool_call_delta_s": None,
            "time_to_last_content_s": None,
            "completion_latency_s": None,
            "end_to_end_latency_s": elapsed,
            "effective_completion_tps": eff_tps,
        }
        return {
            "ok": True,
            "error_class": None,
            "error_detail": None,
            "billable_uncertain": False,
            "http_status": status,
            "headers": headers,
            "rate_limits": rate_limits,
            "provider_request_id": headers.get("x-request-id") or headers.get("request-id"),
            "started_utc": started_utc,
            "ended_utc": ended_utc,
            "request_sha256": request_sha256,
            "stream": False,
            "sse_records": None,
            "raw_body_sanitized": sanitized_raw,
            "envelope": env,
            "usage": usage,
            "timings": timings,
            "observed_identity": {
                "endpoint_origin": self.origin,
                "returned_model": env.get("model"),
                "system_fingerprint": env.get("system_fingerprint") or headers.get("x-backend-fingerprint"),
                "exposed_revision": env.get("exposed_revision") or headers.get("x-model-revision"),
            },
        }

    def _build_http_error(
        self,
        *,
        status: int,
        raw_body: bytes,
        headers: dict[str, str],
        rate_limits: dict[str, str],
        secret: str,
        started_utc: str,
        t0: float,
        t_headers: float,
        request_sha256: str,
    ) -> dict:
        sanitized = scrub_bytes(raw_body, secret).decode("utf-8", errors="replace")
        # Parse optional provider JSON error code & authoritative usage (if provider returned usage on error)
        parsed_err = None
        err_code = None
        parsed_usage = None
        try:
            parsed_err = json.loads(sanitized)
            if isinstance(parsed_err, dict):
                eobj = parsed_err.get("error")
                if isinstance(eobj, dict):
                    err_code = eobj.get("code") or eobj.get("type")
                if "usage" in parsed_err:
                    u_valid, u_err = validate_usage(parsed_err.get("usage"), pricing=self.pricing)
                    if u_err is None:
                        parsed_usage = u_valid
        except Exception:
            parsed_err = None

        if 300 <= status < 400:
            eclass = "redirect_blocked"
        elif status in (401, 403):
            eclass = "auth_failure"
        elif status == 402:
            eclass = "insufficient_credits"
        elif status == 429:
            eclass = "rate_limited"
        elif status == 400 and _CONTEXT_ERR_RE.search(sanitized):
            eclass = "context_length_exceeded"
        elif 400 <= status < 500:
            eclass = "client_error"
        else:
            eclass = "server_error"

        # Evidence-based settlement determination (Area B):
        # HTTP status alone NEVER proves zero charge unless explicitly documented
        # in validated pricing.billing_policy OR authoritative usage is present.
        bp = self.pricing.get("billing_policy") or {}
        nb_statuses = set(bp.get("non_billable_http_statuses") or ())
        nb_codes = set(bp.get("non_billable_error_codes") or ())
        bp_prov = bp.get("provenance") or "UNKNOWN"

        if parsed_usage is not None:
            billable_uncertain = False
            settlement_class = "USAGE_REPORTED"
            settlement_basis = "provider_error_with_usage"
            settlement_provenance = "PROVIDER_REPORTED"
        elif bp_prov != "UNKNOWN" and (status in nb_statuses or (err_code and err_code in nb_codes)):
            billable_uncertain = False
            settlement_class = "DOCUMENTED_NON_BILLABLE_ERROR"
            settlement_basis = "documented_non_billable_error"
            settlement_provenance = bp_prov
        else:
            billable_uncertain = True
            settlement_class = (
                "UNRESOLVED_REDIRECT" if 300 <= status < 400
                else "UNRESOLVED_SERVER_ERROR" if status >= 500
                else "UNRESOLVED_HTTP_ERROR"
            )
            settlement_basis = None
            settlement_provenance = "UNKNOWN"

        rec = self._error_record(
            error_class=eclass,
            error_detail=f"HTTP {status}: {sanitized[:300]}",
            http_status=status, headers=headers, rate_limits=rate_limits,
            started_utc=started_utc, t0=t0, t_headers=t_headers,
            billable_uncertain=billable_uncertain,
            raw_body_sanitized=sanitized,
            request_sha256=request_sha256,
            settlement_class=settlement_class,
            settlement_basis=settlement_basis,
            settlement_provenance=settlement_provenance,
            usage=parsed_usage,
        )
        rec["provider_error_code"] = err_code
        return rec

    def _classify_exception(
        self,
        exc: Exception,
        *,
        secret: str,
        started_utc: str,
        elapsed: float,
        request_sha256: str,
    ) -> dict:
        reason_exc = exc.reason if isinstance(exc, urllib.error.URLError) else exc
        # Demonstrably never transmitted (DNS failure / connection refused before connect)
        never_transmitted = isinstance(reason_exc, (ConnectionRefusedError, socket.gaierror))
        if isinstance(reason_exc, (TimeoutError, socket.timeout)):
            eclass = "ambiguous_timeout"
            sclass = "AMBIGUOUS_TIMEOUT"
            uncertain = True
            sbasis = None
            sprov = "UNKNOWN"
        elif never_transmitted:
            eclass = "connection_refused"
            sclass = "CONFIRMED_ZERO_NON_TRANSMITTED"
            uncertain = False
            sbasis = "never_transmitted"
            sprov = "MEASURED"
        elif isinstance(exc, policy.CheckError):
            eclass = "credential_leak" if "credential" in str(exc) else "policy_error"
            sclass = "CONFIRMED_ZERO_NON_TRANSMITTED"
            uncertain = False
            sbasis = "never_transmitted"
            sprov = "MEASURED"
        else:
            eclass = "transport_error"
            sclass = "UNRESOLVED_TRANSPORT_ERROR"
            uncertain = True
            sbasis = None
            sprov = "UNKNOWN"
        return {
            "ok": False,
            "error_class": eclass,
            "error_detail": scrub_text(f"{type(exc).__name__}: {exc}", secret),
            "billable_uncertain": uncertain,
            "settlement_class": sclass,
            "settlement_basis": sbasis,
            "settlement_provenance": sprov,
            "http_status": None,
            "headers": {},
            "rate_limits": {},
            "provider_request_id": None,
            "started_utc": started_utc,
            "ended_utc": _now_utc(),
            "request_sha256": request_sha256,
            "stream": False,
            "sse_records": None,
            "raw_body_sanitized": None,
            "envelope": None,
            "usage": None,
            "timings": {
                "measurement_scope": "client_observed_hosted_api",
                "native_hardware_timing": False,
                "end_to_end_latency_s": elapsed,
            },
            "observed_identity": {
                "endpoint_origin": self.origin,
                "returned_model": None,
                "system_fingerprint": None,
                "exposed_revision": None,
            },
        }

    def _error_record(
        self,
        *,
        error_class: str,
        error_detail: str,
        http_status: int | None,
        headers: dict[str, str],
        rate_limits: dict[str, str],
        started_utc: str,
        t0: float,
        t_headers: float,
        billable_uncertain: bool,
        request_sha256: str,
        raw_body_sanitized: str | None = None,
        sse_records: list[dict] | None = None,
        settlement_class: str | None = None,
        settlement_basis: str | None = None,
        settlement_provenance: str = "UNKNOWN",
        usage: dict | None = None,
    ) -> dict:
        elapsed = round(time.monotonic() - t0, 6)
        if settlement_class is None:
            settlement_class = (
                "MISSING_USAGE_AFTER_SUCCESS" if error_class == "usage_invalid"
                else "INTERRUPTED_STREAM" if error_class == "stream_truncated"
                else "AMBIGUOUS_TIMEOUT" if error_class == "ambiguous_timeout"
                else "PARSE_FAILURE_AFTER_TRANSMISSION" if error_class == "protocol_error" and http_status == 200
                else "UNRESOLVED_UNKNOWN_BILLING" if billable_uncertain
                else "DOCUMENTED_NON_BILLABLE_ERROR"
            )
        return {
            "ok": False,
            "error_class": error_class,
            "error_detail": error_detail,
            "billable_uncertain": billable_uncertain,
            "settlement_class": settlement_class,
            "settlement_basis": settlement_basis,
            "settlement_provenance": settlement_provenance,
            "http_status": http_status,
            "headers": headers,
            "rate_limits": rate_limits,
            "provider_request_id": headers.get("x-request-id") or headers.get("request-id"),
            "started_utc": started_utc,
            "ended_utc": _now_utc(),
            "request_sha256": request_sha256,
            "stream": sse_records is not None,
            "sse_records": sse_records,
            "raw_body_sanitized": raw_body_sanitized,
            "envelope": None,
            "usage": usage,
            "timings": {
                "measurement_scope": "client_observed_hosted_api",
                "native_hardware_timing": False,
                "time_to_headers_s": t_headers,
                "end_to_end_latency_s": elapsed,
            },
            "observed_identity": {
                "endpoint_origin": self.origin,
                "returned_model": None,
                "system_fingerprint": headers.get("x-backend-fingerprint"),
                "exposed_revision": headers.get("x-model-revision"),
            },
        }
