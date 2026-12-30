"""Hosted provider capability discovery, technical qualification, and offline replay.

Implements ATT109 §7:
- Separates advertised capability, parameter acceptance, observed behavior,
  and qualified status across all 11 hosted capability dimensions:
  ``ADVERTISED``, ``AVAILABLE``, ``OBSERVED``, ``QUALIFIED``, ``UNSUPPORTED``,
  ``INCONCLUSIVE``, ``NOT_TESTED``.
- Routes every billable probe through :class:`welp_next.hosted_budget.ExpenditureLedger`
  and :class:`welp_next.hosted_transport.HostedTransport` so pre-dispatch
  reservations, credit reserves, and credential protections cover probes too.
- Never treats an accepted HTTP parameter as proof that the provider honored it.
- Persists immutable per-probe receipts and a SHA-256 manifest, and provides
  pure offline reconstruction via :func:`reconstruct_qualification`.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
from typing import Any

from . import (
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_tools,
    hosted_transport,
    policy,
    store,
)


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _probe_dir(qual_dir: Path, probe_id: str) -> Path:
    d = qual_dir / "probes" / probe_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def _write_probe_receipts(pdir: Path, request_body: dict, exchange: dict, financial: dict) -> None:
    store.put_json(pdir / "request.json", request_body)
    meta = {k: v for k, v in exchange.items() if k not in ("sse_records", "raw_body_sanitized")}
    store.put_json(pdir / "exchange.json", meta)
    store.put_json(pdir / "financial.json", financial)
    if exchange.get("sse_records") is not None:
        lines = [json.dumps(r, ensure_ascii=True, separators=(",", ":")) for r in exchange["sse_records"]]
        (pdir / "sse-events.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if exchange.get("raw_body_sanitized") is not None:
        (pdir / "raw-response.txt").write_text(exchange["raw_body_sanitized"], encoding="utf-8")
    for p in pdir.iterdir():
        if p.is_file():
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass


def _extract_content_finish(exchange: dict) -> tuple[str | None, str | None, str | None]:
    if not exchange.get("ok") or not exchange.get("envelope"):
        return None, None, None
    c0 = exchange["envelope"]["choices"][0]
    msg = c0.get("message") or {}
    return msg.get("content"), c0.get("finish_reason"), msg.get("reasoning_content")


def _derive_capability_matrix(profile: dict, probe_results: dict) -> dict[str, dict]:
    """Pure deterministic derivation of all 11 capability states from probe receipts."""
    caps: dict[str, dict] = {}
    declared_caps = profile.get("capabilities") or {}

    def _entry(state: str, provenance: str, detail: str, probe_ids: list[str]) -> dict:
        return {
            "state": state,
            "provenance": provenance,
            "detail": detail,
            "probes": probe_ids,
        }

    # 1. text_generation
    p_text = probe_results.get("text-arithmetic") or {}
    if not p_text:
        caps["text_generation"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_text.get("ok") and p_text.get("exact") and p_text.get("finish_reason") == "stop":
        caps["text_generation"] = _entry("QUALIFIED", "MEASURED", "exact deterministic arithmetic stop", ["text-arithmetic"])
    elif p_text.get("ok"):
        caps["text_generation"] = _entry("OBSERVED", "MEASURED", "returned HTTP 200 but answer/finish non-exact", ["text-arithmetic"])
    else:
        caps["text_generation"] = _entry("UNSUPPORTED", "MEASURED", str(p_text.get("error_class")), ["text-arithmetic"])

    # 2. usage_reporting
    metered_ok = [k for k, v in probe_results.items() if v.get("ok") and v.get("usage_valid")]
    failed_usage = [k for k, v in probe_results.items() if v.get("error_class") == "usage_invalid"]
    if failed_usage:
        caps["usage_reporting"] = _entry("UNSUPPORTED", "MEASURED", f"invalid/missing usage in {failed_usage}", failed_usage)
    elif metered_ok:
        caps["usage_reporting"] = _entry("QUALIFIED", "MEASURED", f"valid token usage reported on {len(metered_ok)} probes", sorted(metered_ok))
    else:
        caps["usage_reporting"] = _entry("INCONCLUSIVE", "UNKNOWN", "no completed metered probes", [])

    # 3. multi_turn_history
    p_mt = probe_results.get("multi-turn-history") or {}
    if not p_mt:
        caps["multi_turn_history"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_mt.get("ok") and p_mt.get("recalled") and p_mt.get("finish_reason") == "stop":
        caps["multi_turn_history"] = _entry("QUALIFIED", "MEASURED", "recalled turn-1 opaque token in turn 2", ["multi-turn-history"])
    elif p_mt.get("ok"):
        caps["multi_turn_history"] = _entry("INCONCLUSIVE", "MEASURED", "turn 2 completed without recalling turn-1 token", ["multi-turn-history"])
    else:
        caps["multi_turn_history"] = _entry("UNSUPPORTED", "MEASURED", str(p_mt.get("error_class")), ["multi-turn-history"])

    # 4. completion_limits
    p_cap = probe_results.get("completion-limit") or {}
    if not p_cap:
        caps["completion_limits"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_cap.get("ok") and p_cap.get("finish_reason") == "length" and p_cap.get("within_cap"):
        caps["completion_limits"] = _entry("QUALIFIED", "MEASURED", "enforced max_completion_tokens with finish_reason=length", ["completion-limit"])
    elif p_cap.get("ok"):
        caps["completion_limits"] = _entry("INCONCLUSIVE", "MEASURED", "parameter accepted but length cap not evidenced", ["completion-limit"])
    else:
        caps["completion_limits"] = _entry("UNSUPPORTED", "MEASURED", str(p_cap.get("error_class")), ["completion-limit"])

    # 5. structured_output
    p_json = probe_results.get("structured-json") or {}
    if not p_json:
        caps["structured_output"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_json.get("ok") and p_json.get("exact") and p_json.get("finish_reason") == "stop":
        caps["structured_output"] = _entry("QUALIFIED", "MEASURED", "strict JSON response matched schema and values", ["structured-json"])
    elif p_json.get("ok"):
        caps["structured_output"] = _entry("INCONCLUSIVE", "MEASURED", "response_format accepted but output failed strict JSON check", ["structured-json"])
    else:
        caps["structured_output"] = _entry("UNSUPPORTED", "MEASURED", str(p_json.get("error_class")), ["structured-json"])

    # 6. streaming
    p_str = probe_results.get("streaming-text") or {}
    if not p_str:
        caps["streaming"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_str.get("ok") and p_str.get("stream_terminal_done") and p_str.get("usage_valid") and p_str.get("nonempty"):
        caps["streaming"] = _entry("QUALIFIED", "MEASURED", "valid SSE stream, terminal [DONE], and usage parity", ["streaming-text"])
    elif p_str.get("ok"):
        caps["streaming"] = _entry("INCONCLUSIVE", "MEASURED", "stream completed without full expected events", ["streaming-text"])
    else:
        caps["streaming"] = _entry("UNSUPPORTED", "MEASURED", str(p_str.get("error_class")), ["streaming-text"])

    # 7. reasoning_controls
    p_reas = probe_results.get("reasoning-control") or {}
    arm = (profile.get("reasoning") or {}).get("arm")
    if arm == "NOT_CONFIGURABLE" and not p_reas:
        caps["reasoning_controls"] = _entry("NOT_TESTED", "UNKNOWN", "reasoning arm declared NOT_CONFIGURABLE", [])
    elif not p_reas:
        caps["reasoning_controls"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_reas.get("ok") and p_reas.get("matched_contrast") and arm == "ON" and p_reas.get("contrast_verified") is False:
        # Matched contrast pair ran with identical prompt/params/cap, yet failed to
        # demonstrate distinct behavioral reasoning output across arms -> INCONCLUSIVE.
        caps["reasoning_controls"] = _entry(
            "INCONCLUSIVE",
            "MEASURED",
            "matched reasoning contrast did not distinguish active control from baseline control",
            ["reasoning-control", "reasoning-control-baseline"],
        )
    elif p_reas.get("ok") and p_reas.get("observable_reasoning"):
        caps["reasoning_controls"] = _entry("QUALIFIED", "MEASURED", "observable reasoning tokens/content matched control", ["reasoning-control"])
    elif p_reas.get("ok"):
        # Critical ATT109 §7 rule: accepted parameter alone does NOT qualify reasoning_controls!
        caps["reasoning_controls"] = _entry(
            "INCONCLUSIVE",
            "MEASURED",
            "provider accepted reasoning control parameter without observable reasoning tokens or delta",
            ["reasoning-control"],
        )
    else:
        caps["reasoning_controls"] = _entry("UNSUPPORTED", "MEASURED", str(p_reas.get("error_class")), ["reasoning-control"])

    # 8 & 9. tool_generation and tool_result_association
    tool_corr = probe_results.get("tool-correlation")
    if not tool_corr:
        decl_t = (declared_caps.get("tool_generation") or {})
        st = decl_t.get("state", "NOT_TESTED") if isinstance(decl_t, dict) else str(decl_t or "NOT_TESTED")
        caps["tool_generation"] = _entry(st if st == "ADVERTISED" else "NOT_TESTED", "UNKNOWN", "tool qualification not requested", [])
        caps["tool_result_association"] = _entry("NOT_TESTED", "UNKNOWN", "tool correlation not requested", [])
    else:
        verdict = hosted_tools.evaluate_tool_correlation_evidence(tool_corr)
        caps["tool_generation"] = _entry(
            verdict["tool_generation_state"], "MEASURED", verdict["reason"], ["tool-correlation"]
        )
        caps["tool_result_association"] = _entry(
            verdict["tool_result_association_state"], "MEASURED", verdict["reason"], ["tool-correlation"]
        )

    # 10. practical_context
    p_ctx = probe_results.get("practical-context-probe") or {}
    ctx_cls = p_ctx.get("input_integrity_classification")
    if not p_ctx:
        caps["practical_context"] = _entry("NOT_TESTED", "UNKNOWN", "probe not run", [])
    elif p_ctx.get("ok") and ctx_cls == "ACCEPTED_NO_DISCREPANCY":
        caps["practical_context"] = _entry(
            "QUALIFIED",
            "MEASURED",
            f"accepted {p_ctx.get('utf8_bytes')}B band with plausible usage; usable ceiling remains UNKNOWN",
            ["practical-context-probe"],
        )
    elif ctx_cls == "CONTEXT_REJECTED" or p_ctx.get("error_class") == "context_length_exceeded":
        caps["practical_context"] = _entry("UNSUPPORTED", "MEASURED", "provider rejected baseline context band", ["practical-context-probe"])
    elif ctx_cls == "TRUNCATION_CONFIRMED":
        caps["practical_context"] = _entry("UNSUPPORTED", "MEASURED", "provider confirmed input truncation on baseline context band", ["practical-context-probe"])
    elif ctx_cls in ("USAGE_DISCREPANCY", "TRUNCATION_SUSPECTED"):
        caps["practical_context"] = _entry(
            "OBSERVED",
            "MEASURED",
            f"accepted band with {ctx_cls}; tokenizer/counting difference or unconfirmed truncation requires review",
            ["practical-context-probe"],
        )
    else:
        caps["practical_context"] = _entry("INCONCLUSIVE", "MEASURED", str(p_ctx.get("error_class")), ["practical-context-probe"])

    # 11. error_and_rate_limit
    rl_observed = any(bool(v.get("rate_limits")) for v in probe_results.values() if isinstance(v, dict))
    reqid_observed = any(bool(v.get("provider_request_id")) for v in probe_results.values() if isinstance(v, dict))
    if rl_observed:
        caps["error_and_rate_limit"] = _entry("OBSERVED", "MEASURED", "provider rate-limit headers observed", sorted(probe_results))
    elif reqid_observed:
        caps["error_and_rate_limit"] = _entry("AVAILABLE", "MEASURED", "request-id headers observed; rate-limit headers absent", sorted(probe_results))
    else:
        caps["error_and_rate_limit"] = _entry("NOT_TESTED", "UNKNOWN", "no rate-limit or error headers observed", [])

    return caps


def qualify_hosted_provider(
    profile: dict,
    *,
    credential_provider: hosted_transport.CredentialProvider | None = None,
    inprocess_handler=None,
    ledger: hosted_budget.ExpenditureLedger | None = None,
    run_tool_correlation: bool | None = None,
) -> dict:
    """Execute bounded hosted capability qualification probes and write immutable receipts."""
    hosted_policy.validate_hosted_profile(profile)
    croot = Path(profile["campaign_root"])
    qdir = croot / "qualification"
    qdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(qdir, 0o700)
    except OSError:
        pass

    active_ledger = ledger or hosted_budget.ExpenditureLedger(croot / "budget", profile)
    transport = hosted_transport.HostedTransport(
        profile,
        credential_provider=credential_provider,
        inprocess_handler=inprocess_handler,
    )
    model_id = profile["model"]["requested_model_id"]
    timeout_s = float(profile["budgets"]["timeout_seconds"])
    sampling = {"temperature": profile["sampling"]["temperature"]}
    if profile["sampling"].get("top_p") is not None:
        sampling["top_p"] = profile["sampling"]["top_p"]
    reasoning_controls = dict(profile["reasoning"].get("controls") or {})
    max_reasoning = profile["budgets"].get("max_reasoning_tokens")

    baseline_observed: dict | None = None
    drift_events: list[dict] = []

    def _dispatch(probe_id: str, body: dict, cap: int, *, stream: bool = False) -> dict:
        nonlocal baseline_observed
        res_id = f"qual-{probe_id}"
        ticket = active_ledger.reserve(
            res_id,
            unit_id=f"qual:{probe_id}",
            exchange_kind="qualification_probe",
            request_body=body,
            max_completion_tokens=cap,
            max_reasoning_tokens=max_reasoning,
        )
        exchange = transport.send_chat(
            body,
            timeout_seconds=timeout_s,
            stream=stream,
            on_before_send=lambda req_sha: active_ledger.mark_dispatched(res_id, request_sha256=req_sha),
        )
        if exchange["ok"] or (exchange.get("usage") is not None and not exchange.get("billable_uncertain")):
            fin = active_ledger.settle(
                res_id,
                exchange["usage"],
                provider_request_id=exchange.get("provider_request_id"),
            )
            if exchange["ok"]:
                obs_id = exchange.get("observed_identity") or {}
                drift = hosted_policy.detect_identity_drift(profile, obs_id, baseline_observed)
                if baseline_observed is None:
                    baseline_observed = obs_id
                if drift["drifted"]:
                    drift_events.append({"probe_id": probe_id, **drift})
        elif not exchange.get("billable_uncertain") and exchange.get("settlement_basis"):
            fin = active_ledger.release_zero_charge(
                res_id,
                reason=str(exchange.get("error_class")),
                http_status=exchange.get("http_status"),
                settlement_basis=str(exchange["settlement_basis"]),
                provenance=str(exchange.get("settlement_provenance") or "PROVIDER_REPORTED"),
                provider_request_id=exchange.get("provider_request_id"),
            )
        else:
            fin = active_ledger.mark_unresolved(
                res_id,
                reason=str(exchange.get("error_class")),
                settlement_class=str(exchange.get("settlement_class") or "UNRESOLVED_UNKNOWN_BILLING"),
                http_status=exchange.get("http_status"),
                provider_request_id=exchange.get("provider_request_id"),
                detail={"error_detail": exchange.get("error_detail")},
            )
        _write_probe_receipts(_probe_dir(qdir, probe_id), body, exchange, {**ticket, "settlement": fin})
        return exchange

    probe_results: dict[str, Any] = {}

    # 1. Text generation arithmetic probe (also serves as reasoning contrast baseline when contrast_controls set)
    contrast_controls = dict(profile["reasoning"].get("contrast_controls") or {})
    body_text = {
        "model": model_id,
        "messages": [{"role": "user", "content": "Calculate 137 * 29. Return only the integer."}],
        "max_completion_tokens": 64,
        **sampling,
        **contrast_controls,
    }
    ex_text = _dispatch("text-arithmetic", body_text, 64)
    c, fin, rc_text = _extract_content_finish(ex_text)
    probe_results["text-arithmetic"] = {
        "ok": ex_text["ok"],
        "error_class": ex_text.get("error_class"),
        "finish_reason": fin,
        "exact": (c or "").strip() == "3973",
        "reasoning_tokens": (ex_text.get("usage") or {}).get("reasoning_tokens"),
        "contrast_controls": contrast_controls or None,
        "usage_valid": ex_text["ok"] and ex_text.get("usage") is not None,
        "rate_limits": ex_text.get("rate_limits"),
        "provider_request_id": ex_text.get("provider_request_id"),
    }

    # 2. Multi-turn history probe
    body_mt = {
        "model": model_id,
        "messages": [
            {"role": "user", "content": "Remember this exact opaque code: cobalt-714. Reply OK."},
            {"role": "assistant", "content": "OK"},
            {"role": "user", "content": "Repeat the exact opaque code from the first user message and nothing else."},
        ],
        "max_completion_tokens": 64,
        **sampling,
    }
    ex_mt = _dispatch("multi-turn-history", body_mt, 64)
    c, fin, _ = _extract_content_finish(ex_mt)
    probe_results["multi-turn-history"] = {
        "ok": ex_mt["ok"],
        "error_class": ex_mt.get("error_class"),
        "finish_reason": fin,
        "recalled": "cobalt-714" in (c or ""),
        "usage_valid": ex_mt["ok"] and ex_mt.get("usage") is not None,
        "rate_limits": ex_mt.get("rate_limits"),
        "provider_request_id": ex_mt.get("provider_request_id"),
    }

    # 3. Completion limit probe (max_completion_tokens=16)
    body_cap = {
        "model": model_id,
        "messages": [{"role": "user", "content": "Write 100 sequentially numbered lines, each containing the word maple."}],
        "max_completion_tokens": 16,
        **sampling,
    }
    ex_cap = _dispatch("completion-limit", body_cap, 16)
    _, fin, _ = _extract_content_finish(ex_cap)
    ct = (ex_cap.get("usage") or {}).get("completion_tokens")
    probe_results["completion-limit"] = {
        "ok": ex_cap["ok"],
        "error_class": ex_cap.get("error_class"),
        "finish_reason": fin,
        "within_cap": isinstance(ct, int) and ct <= 16,
        "completion_tokens": ct,
        "usage_valid": ex_cap["ok"] and ex_cap.get("usage") is not None,
        "rate_limits": ex_cap.get("rate_limits"),
        "provider_request_id": ex_cap.get("provider_request_id"),
    }

    # 4. Structured JSON output probe
    body_json: dict[str, Any] = {
        "model": model_id,
        "messages": [{"role": "user", "content": 'Output one JSON object with keys "color" and "count", values "amber" and integer 7. No commentary.'}],
        "max_completion_tokens": 128,
        **sampling,
    }
    if (profile.get("structured_output") or {}).get("declared", True):
        body_json["response_format"] = {"type": (profile.get("structured_output") or {}).get("response_format_mode") or "json_object"}
    ex_json = _dispatch("structured-json", body_json, 128)
    c, fin, _ = _extract_content_finish(ex_json)
    exact_json = False
    if isinstance(c, str):
        try:
            exact_json = json.loads(c.strip()) == {"color": "amber", "count": 7}
        except json.JSONDecodeError:
            exact_json = False
    probe_results["structured-json"] = {
        "ok": ex_json["ok"],
        "error_class": ex_json.get("error_class"),
        "finish_reason": fin,
        "exact": exact_json,
        "usage_valid": ex_json["ok"] and ex_json.get("usage") is not None,
        "rate_limits": ex_json.get("rate_limits"),
        "provider_request_id": ex_json.get("provider_request_id"),
    }

    # 5. Streaming probe
    body_str = {
        "model": model_id,
        "messages": [{"role": "user", "content": "Write 5 short numbered lines naming colors."}],
        "max_completion_tokens": 128,
        **sampling,
    }
    ex_str = _dispatch("streaming-text", body_str, 128, stream=True)
    c, fin, _ = _extract_content_finish(ex_str)
    probe_results["streaming-text"] = {
        "ok": ex_str["ok"],
        "error_class": ex_str.get("error_class"),
        "finish_reason": fin,
        "nonempty": bool((c or "").strip()),
        "stream_terminal_done": bool((ex_str.get("timings") or {}).get("stream_terminal_done")),
        "usage_valid": ex_str["ok"] and ex_str.get("usage") is not None,
        "rate_limits": ex_str.get("rate_limits"),
        "provider_request_id": ex_str.get("provider_request_id"),
    }

    # 6. Reasoning controls probe (if reasoning arm is ON or OFF with explicit controls)
    if profile["reasoning"]["arm"] != "NOT_CONFIGURABLE" and reasoning_controls:
        reas_cap = 1024 if profile["reasoning"]["arm"] == "ON" else 256
        reas_prompt = "Calculate 137 * 29. Return only the integer."
        body_reas = {
            "model": model_id,
            "messages": [{"role": "user", "content": reas_prompt}],
            "max_completion_tokens": reas_cap,
            **sampling,
            **reasoning_controls,
        }
        ex_reas = _dispatch("reasoning-control", body_reas, reas_cap, stream=True)
        c, fin, rc = _extract_content_finish(ex_reas)
        rt = (ex_reas.get("usage") or {}).get("reasoning_tokens")
        ct_reas = (ex_reas.get("usage") or {}).get("completion_tokens")
        obs_reas = bool(
            (isinstance(rt, int) and rt > 0)
            or (isinstance(rc, str) and rc.strip())
            or ((ex_reas.get("timings") or {}).get("time_to_first_reasoning_delta_s") is not None)
        )

        # Matched technical contrast: hold prompt, model, sampling, max_completion_tokens,
        # and streaming identical, changing ONLY the reasoning control.
        matched_contrast = False
        matched_diff_keys: list[str] = []
        base_rt = probe_results["text-arithmetic"].get("reasoning_tokens")
        base_rc: str | None = None
        contrast_verified = None
        if contrast_controls:
            body_contrast = {
                "model": model_id,
                "messages": [{"role": "user", "content": reas_prompt}],
                "max_completion_tokens": reas_cap,
                **sampling,
                **contrast_controls,
            }
            matched_diff_keys = sorted(
                k for k in (set(body_reas) | set(body_contrast))
                if body_reas.get(k) != body_contrast.get(k)
            )
            ex_base = _dispatch("reasoning-control-baseline", body_contrast, reas_cap, stream=True)
            bc, bfin, brc = _extract_content_finish(ex_base)
            base_rt = (ex_base.get("usage") or {}).get("reasoning_tokens")
            base_ct = (ex_base.get("usage") or {}).get("completion_tokens")
            base_rc = brc
            matched_contrast = True
            probe_results["reasoning-control-baseline"] = {
                "ok": ex_base["ok"],
                "error_class": ex_base.get("error_class"),
                "finish_reason": bfin,
                "requested_controls": contrast_controls,
                "reasoning_tokens": base_rt,
                "derived_non_reasoning_completion_tokens": (
                    (base_ct - base_rt) if (isinstance(base_ct, int) and isinstance(base_rt, int)) else None
                ),
                "visible_output_nonempty": bool((bc or "").strip()),
                "end_to_end_latency_s": (ex_base.get("timings") or {}).get("end_to_end_latency_s"),
                "usage_valid": ex_base["ok"] and ex_base.get("usage") is not None,
                "rate_limits": ex_base.get("rate_limits"),
                "provider_request_id": ex_base.get("provider_request_id"),
            }
            if profile["reasoning"]["arm"] == "ON":
                base_rt_val = base_rt if isinstance(base_rt, int) else 0
                base_has_rc = bool(isinstance(base_rc, str) and base_rc.strip())
                active_has_rc = bool(isinstance(rc, str) and rc.strip())
                contrast_verified = bool(
                    ex_base["ok"]
                    and obs_reas
                    and (
                        (isinstance(rt, int) and rt > base_rt_val)
                        or (active_has_rc and not base_has_rc)
                    )
                )
        if profile["reasoning"]["arm"] == "OFF":
            # For OFF arm, observable_reasoning means zero reasoning tokens observed.
            obs_reas = (rt == 0 or rt is None) and not (isinstance(rc, str) and rc.strip())
        probe_results["reasoning-control"] = {
            "ok": ex_reas["ok"],
            "error_class": ex_reas.get("error_class"),
            "finish_reason": fin,
            "requested_controls": reasoning_controls,
            "reasoning_tokens": rt,
            "derived_non_reasoning_completion_tokens": (
                (ct_reas - rt) if (isinstance(ct_reas, int) and isinstance(rt, int)) else None
            ),
            "matched_contrast": matched_contrast,
            "matched_request_diff_keys": matched_diff_keys,
            "contrast_baseline_reasoning_tokens": base_rt,
            "contrast_verified": contrast_verified,
            "observable_reasoning": obs_reas,
            "end_to_end_latency_s": (ex_reas.get("timings") or {}).get("end_to_end_latency_s"),
            "time_to_first_reasoning_delta_s": (ex_reas.get("timings") or {}).get("time_to_first_reasoning_delta_s"),
            "time_to_first_visible_content_s": (ex_reas.get("timings") or {}).get("time_to_first_visible_content_s"),
            "usage_valid": ex_reas["ok"] and ex_reas.get("usage") is not None,
            "rate_limits": ex_reas.get("rate_limits"),
            "provider_request_id": ex_reas.get("provider_request_id"),
        }

    # 7. Practical context probe (smallest hosted Family A band)
    fix = hosted_policy.load_hosted_fixture()
    smallest_ctx = next(t for t in fix["tasks"] if t["id"] == "context-family-a-hosted1-3072-seed-42")
    prep_ctx, prep_ev = hosted_context.prepare_hosted_context_task(smallest_ctx, max_completion_tokens=256)
    body_ctx = {
        "model": model_id,
        "messages": prep_ctx["messages"],
        "max_completion_tokens": 256,
        **sampling,
    }
    ex_ctx = _dispatch("practical-context-probe", body_ctx, 256)
    ctx_obs = hosted_context.build_context_observation(profile, prep_ev, ex_ctx, None)
    probe_results["practical-context-probe"] = {
        "ok": ex_ctx["ok"],
        "error_class": ex_ctx.get("error_class"),
        "utf8_bytes": prep_ev["utf8_bytes"],
        "provider_reported_input_tokens": ctx_obs["provider_reported_input_tokens"],
        "input_integrity_classification": ctx_obs["input_integrity_classification"],
        "truncation_confirmed": ctx_obs["truncation_confirmed"],
        "truncation_suspected": ctx_obs["truncation_suspected"],
        "usage_discrepancy": ctx_obs["usage_discrepancy"],
        "usage_valid": ex_ctx["ok"] and ex_ctx.get("usage") is not None,
        "rate_limits": ex_ctx.get("rate_limits"),
        "provider_request_id": ex_ctx.get("provider_request_id"),
    }

    # 8. Optional hosted tool correlation probe (hosted-tool-correlation/1)
    do_tools = (
        bool((profile.get("tools") or {}).get("declared"))
        if run_tool_correlation is None else bool(run_tool_correlation)
    )
    if do_tools:
        tool_cap = 1024 if profile["reasoning"]["arm"] == "ON" else 256
        tool_res = hosted_tools.run_hosted_tool_correlation(
            profile,
            lambda name, body, cap: _dispatch(name, body, cap, stream=False),
            max_completion_tokens=tool_cap,
        )
        probe_results["tool-correlation"] = tool_res

    capabilities = _derive_capability_matrix(profile, probe_results)
    baseline_admissible = (
        capabilities["text_generation"]["state"] == "QUALIFIED"
        and capabilities["usage_reporting"]["state"] == "QUALIFIED"
        and not any(d.get("action") == "HALT_MATERIAL_DRIFT" for d in drift_events)
    )
    summary = {
        "schema": "welp.hosted-qualification/1",
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "timestamp_utc": _now_utc(),
        "profile_id": profile["profile_id"],
        "profile_revision": policy.digest(profile),
        "provider_id": profile["provider"]["id"],
        "requested_model_id": model_id,
        "observed_identity": baseline_observed,
        "identity_drifts": drift_events,
        "capabilities": capabilities,
        "baseline_admissible": baseline_admissible,
        "probes": probe_results,
        "budget_state": active_ledger.state(),
    }
    store.put_json(qdir / "profile.json", profile)
    store.put_json(qdir / "qualification.json", summary)
    _seal_directory_manifest(qdir)
    return summary


def _seal_directory_manifest(directory: Path) -> dict:
    files: dict[str, str] = {}
    for p in sorted(directory.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            rel = p.relative_to(directory).as_posix()
            files[rel] = policy.file_sha(p)
    manifest = {
        "schema": "welp.hosted-manifest/1",
        "sealed_utc": _now_utc(),
        "file_count": len(files),
        "files": files,
    }
    store.put_json(directory / "manifest.json", manifest)
    return manifest


def reconstruct_qualification(qual_dir: Path) -> dict:
    """Offline independent verification of qualification receipts and capability matrix."""
    qdir = Path(qual_dir)
    mpath = qdir / "manifest.json"
    qpath = qdir / "qualification.json"
    ppath = qdir / "profile.json"
    if not (mpath.is_file() and qpath.is_file() and ppath.is_file()):
        raise policy.CheckError("replay.hosted_qualification: incomplete qualification directory")
    manifest = store.read_json(mpath)
    recorded_files = manifest.get("files") or {}
    actual_files: dict[str, str] = {}
    for p in sorted(qdir.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            rel = p.relative_to(qdir).as_posix()
            actual_files[rel] = policy.file_sha(p)
    if actual_files != recorded_files:
        raise policy.CheckError("replay.hosted_qualification: qualification manifest hash/file mismatch (tampered or incomplete)")
    profile = store.read_json(ppath)
    qual = store.read_json(qpath)
    recomputed = _derive_capability_matrix(profile, qual.get("probes") or {})
    if recomputed != qual.get("capabilities"):
        raise policy.CheckError("replay.hosted_qualification: recomputed capability matrix differs from stored qualification")
    return {
        "verified": True,
        "manifest_sha256": policy.file_sha(mpath),
        "baseline_admissible": qual.get("baseline_admissible"),
        "capabilities": recomputed,
    }
