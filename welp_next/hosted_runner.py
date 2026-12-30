"""Hosted API campaign planning, execution, resume, reporting, replay, and public-safe export.

Implements the complete CPU-testable ``hosted-baseline/1`` lifecycle (ATT109):
- ``plan_hosted(profile)``: offline preflight, external-data safety audit,
  capability applicability, and conservative cost envelope calculation.
- ``run_hosted(profile, ...)`` / ``resume_hosted(campaign_root, ...)``:
  file-locked execution across all 60 ``hosted-baseline/1`` identities
  (58 capability identities + 2 streaming API performance workloads),
  reusing existing WELP scorers (``baseline.score_response``), isolated
  ``bwrap`` coding sandbox (``sandbox.execute_probe``), deterministic
  ``hosted-practical-context/1`` construction, exact Decimal pre-dispatch
  reservations, identity-drift checks, and clean interrupt/resume recovery.
- ``export_hosted_reviews`` / ``import_hosted_reviews``: direct integration
  with WELP's existing blinded 15-case v2 qualitative reviewer workflow
  (``welp_next.review``).
- ``report_hosted(campaign_root, ...)``: human-readable Markdown + JSON
  reports clearly labeled ``WELP Hosted API`` with separate denominators,
  descriptive API latency/throughput statistics, provider token usage,
  exact Decimal estimated/confirmed cost, explicit ``UNKNOWN`` backend
  fields, and ``hosted_advancement_eligibility``.
- ``validate_hosted_campaign(campaign_root)``: 100% offline independent
  reconstruction verifying manifest hashes, SSE stream assembly & timings,
  hosted practical-context bytes, qualification receipts, budget ledger
  arithmetic, deterministic scores, and review bindings.
- ``export_hosted_public(campaign_root)``: public-safe overlay enforcing
  ``publication.public_safe`` and ``NOT_FOR_PUBLICATION`` on synthetic runs.

Stdlib only; raises :class:`welp_next.policy.CheckError`.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import statistics
from typing import Any

from . import (
    baseline,
    hosted_budget,
    hosted_context,
    hosted_policy,
    hosted_qualify,
    hosted_transport,
    policy,
    publication,
    review,
    sandbox,
    store,
)

SECTION_NAME = "hosted-baseline"


def _now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _fail(field: str, message: str) -> None:
    raise policy.CheckError(f"{field}: {message}", field=field)


def _write_json_atomic(path: Path, value: Any) -> None:
    """Atomically replace a mutable state/report file (fsync + os.replace)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.tmp.{os.getpid()}"
    tmp.write_bytes(policy.canonical(value) + b"\n")
    with tmp.open("rb") as fh:
        os.fsync(fh.fileno())
    os.replace(tmp, path)


def _put_immutable_snapshot(path: Path, value: Any, label: str) -> None:
    """Write once via store.put_json; on resume verify byte-exact equality."""
    if not path.exists():
        store.put_json(path, value)
    elif policy.digest(store.read_json(path)) != policy.digest(value):
        _fail("hosted.resume", f"immutable {label} changed between runs")


def _section_dir(campaign_root: Path) -> Path:
    return Path(campaign_root) / "sections" / SECTION_NAME


def _task_budget(profile: dict, task: dict) -> dict:
    budgets = profile["budgets"]
    cat_ov = (budgets.get("by_category") or {}).get(task["category"]) or {}
    return {
        "max_completion_tokens": int(cat_ov.get("max_completion_tokens", budgets["max_completion_tokens"])),
        "max_reasoning_tokens": budgets.get("max_reasoning_tokens"),
        "timeout_seconds": float(cat_ov.get("timeout_seconds", budgets["timeout_seconds"])),
    }


def _task_applicability(profile: dict, task: dict, capabilities: dict | None = None) -> tuple[bool, str | None]:
    caps = capabilities or profile.get("capabilities") or {}

    def _st(name: str) -> str:
        raw = caps.get(name)
        return str(raw.get("state", "NOT_TESTED")) if isinstance(raw, dict) else str(raw or "NOT_TESTED")

    for req in task.get("requires") or ():
        if req == "sandbox":
            ok, reason = sandbox.bwrap_usable()
            if not ok:
                return False, f"INTEGRATION_BLOCKED: isolated coding sandbox unavailable ({reason})"
        elif req == "practical_context":
            if _st("practical_context") == "UNSUPPORTED":
                return False, "UNSUPPORTED: provider rejected practical context band"
    if task["category"] == "performance":
        if (profile.get("streaming") or {}).get("enabled_for_performance", True) and _st("streaming") == "UNSUPPORTED":
            return False, "UNSUPPORTED: provider does not support streaming performance measurement"
    return True, None


def plan_hosted(profile: dict) -> dict:
    """Offline planning for a hosted-baseline/1 campaign (zero API calls, zero credentials)."""
    hosted_policy.validate_hosted_profile(profile)
    fixture = hosted_policy.load_hosted_fixture()
    croot = Path(profile["campaign_root"])
    qpath = croot / "qualification" / "qualification.json"
    qual = store.read_json(qpath) if qpath.is_file() else None
    caps = qual["capabilities"] if qual else profile["capabilities"]

    planned: list[dict] = []
    excluded: dict[str, str] = {}
    est_operational_total = Decimal("0")
    est_contractual_total = Decimal("0")
    has_contractual_ceiling = True
    doc_combined = profile["pricing"].get("documented_combined_context_tokens")
    doc_max_in = profile["pricing"].get("documented_max_input_tokens")
    if doc_combined is None and doc_max_in is None:
        adv_ctx = (profile.get("model") or {}).get("advertised_context_tokens") or {}
        if isinstance(adv_ctx.get("value"), int) and adv_ctx.get("provenance") in ("PROVIDER_REPORTED", "INDEPENDENTLY_VERIFIED"):
            doc_max_in = adv_ctx["value"]

    for task in fixture["tasks"]:
        ok, reason = _task_applicability(profile, task, caps)
        if not ok:
            excluded[task["id"]] = reason or "EXCLUDED"
            continue
        tb = _task_budget(profile, task)
        planned.append({
            "unit_id": task["id"],
            "category": task["category"],
            "scorer": task["scorer"],
            "repetitions": task.get("repetitions", 1),
            "max_completion_tokens": tb["max_completion_tokens"],
            "timeout_seconds": tb["timeout_seconds"],
        })
        dispatches = 2 if task.get("scorer") == "multi_turn" else task.get("repetitions", 1)
        body_placeholder = {"model": profile["model"]["requested_model_id"], "messages": task["messages"]}
        if task["category"] == "context":
            body_placeholder = {
                "model": profile["model"]["requested_model_id"],
                "messages": [{"role": "user", "content": "x" * int(task["target_band_bytes"])}],
            }
        wc = hosted_budget.compute_worst_case_reserve(
            profile["pricing"],
            body_placeholder,
            max_completion_tokens=tb["max_completion_tokens"],
            max_reasoning_tokens=tb["max_reasoning_tokens"],
            documented_max_input_tokens=doc_max_in,
            documented_combined_context_tokens=doc_combined,
            provider_enforced_request_max_usd=profile["authorization"].get("provider_enforced_request_max_usd"),
        )
        est_operational_total += Decimal(wc["operational_reserve_usd"]) * dispatches
        if wc["contractual_ceiling_usd"] is not None:
            est_contractual_total += Decimal(wc["contractual_ceiling_usd"]) * dispatches
        else:
            has_contractual_ceiling = False

    spendable = hosted_budget.effective_spendable_limit(profile["authorization"])
    return {
        "section": SECTION_NAME,
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "evidence_kind": profile["evidence_kind"],
        "profile_id": profile["profile_id"],
        "profile_revision": policy.digest(profile),
        "fixture_id": fixture["fixture_id"],
        "fixture_sha256": policy.digest(fixture),
        "completion_budget_contract": fixture["completion_budget_contract"],
        "totals": fixture["totals"],
        "planned_count": len(planned),
        "excluded_count": len(excluded),
        "planned_units": planned,
        "excluded_units": excluded,
        "qualification_present": qual is not None,
        "qualification_admissible": bool(qual and qual.get("baseline_admissible")),
        "operational_reserve_campaign_usd": hosted_budget.format_usd(est_operational_total),
        "operational_reserve_bound_class": "CONSERVATIVE_OPERATIONAL_ESTIMATE",
        "contractual_ceiling_campaign_usd": (
            hosted_budget.format_usd(est_contractual_total) if has_contractual_ceiling else None
        ),
        "contractual_bound_class": (
            "DOCUMENTED_CONTRACTUAL_LIMIT" if has_contractual_ceiling else "UNKNOWN_MAXIMUM_EXPOSURE"
        ),
        "estimated_worst_case_campaign_usd": hosted_budget.format_usd(est_operational_total),
        "authorized_spendable_limit_usd": hosted_budget.format_usd(spendable),
        "protections": hosted_budget.describe_expenditure_protections(
            profile["authorization"],
            profile["pricing"],
            evidence_kind=profile["evidence_kind"],
            model=profile.get("model"),
        ),
    }


def _build_chat_request(profile: dict, messages: list[dict], max_completion_tokens: int) -> dict:
    req: dict[str, Any] = {
        "model": profile["model"]["requested_model_id"],
        "messages": messages,
        "max_completion_tokens": int(max_completion_tokens),
        "temperature": profile["sampling"]["temperature"],
    }
    if profile["sampling"].get("top_p") is not None:
        req["top_p"] = profile["sampling"]["top_p"]
    if profile["sampling"].get("seed") is not None:
        req["seed"] = profile["sampling"]["seed"]
    for k, v in (profile["reasoning"].get("controls") or {}).items():
        req[k] = v
    return req


def _save_exchange_files(edir: Path, prefix: str, req: dict, ex: dict, fin: dict) -> None:
    store.put_json(edir / f"{prefix}request.json", req)
    ex_meta = {k: v for k, v in ex.items() if k not in ("sse_records", "raw_body_sanitized")}
    store.put_json(edir / f"{prefix}exchange.json", ex_meta)
    store.put_json(edir / f"{prefix}timings.json", ex.get("timings") or {})
    store.put_json(edir / f"{prefix}usage.json", ex.get("usage") or {})
    store.put_json(edir / f"{prefix}financial.json", fin)
    if ex.get("envelope") is not None:
        store.put_json(edir / f"{prefix}response.json", ex["envelope"])
        (edir / f"{prefix}response.raw").write_bytes(policy.canonical(ex["envelope"]))
    if ex.get("sse_records") is not None:
        lines = [json.dumps(r, ensure_ascii=True, separators=(",", ":")) for r in ex["sse_records"]]
        (edir / f"{prefix}sse-events.jsonl").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    if ex.get("raw_body_sanitized") is not None:
        (edir / f"{prefix}raw-response.txt").write_text(ex["raw_body_sanitized"], encoding="utf-8")
    for p in edir.iterdir():
        if p.is_file():
            try:
                os.chmod(p, 0o600)
            except OSError:
                pass


def _append_unit_index(sdir: Path, row: dict) -> None:
    idx_path = sdir / "units.jsonl"
    line = json.dumps(row, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n"
    with idx_path.open("a", encoding="utf-8") as fh:
        fh.write(line)
        fh.flush()
        os.fsync(fh.fileno())


def _completed_units(sdir: Path) -> dict[str, dict]:
    idx_path = sdir / "units.jsonl"
    out: dict[str, dict] = {}
    if not idx_path.is_file():
        return out
    for raw in idx_path.read_text(encoding="utf-8").splitlines():
        if raw.strip():
            row = json.loads(raw)
            out[row["unit_id"]] = row
    return out


def run_hosted(
    profile: dict,
    *,
    credential_provider: hosted_transport.CredentialProvider | None = None,
    inprocess_handler=None,
    interrupt_after: int | None = None,
) -> dict:
    """Execute (or resume) a hosted-baseline/1 campaign with atomic budget protection."""
    hosted_policy.validate_hosted_profile(profile)
    croot = Path(profile["campaign_root"])
    qdir = croot / "qualification"
    qpath = qdir / "qualification.json"
    if not qpath.is_file():
        _fail("hosted.admission", "technical qualification required before scored hosted execution")
    qual_check = hosted_qualify.reconstruct_qualification(qdir)
    qual = store.read_json(qpath)
    if not qual_check["baseline_admissible"]:
        _fail("hosted.admission", "provider technical qualification is not baseline_admissible")
    qprof_path = qdir / "profile.json"
    if qprof_path.is_file():
        qprof = store.read_json(qprof_path)
        if policy.digest(qprof.get("authorization")) != policy.digest(profile["authorization"]):
            _fail("hosted.authorization_drift", "profile authorization differs from qualification profile")
        if policy.digest(qprof.get("pricing")) != policy.digest(profile["pricing"]):
            _fail("hosted.pricing_drift", "profile pricing differs from qualification profile")

    sdir = _section_dir(croot)
    if (sdir / "manifest.json").exists():
        _fail("hosted.finalized", "hosted-baseline section is already finalized; never rewrite finalized evidence")
    sdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(sdir, 0o700)
    except OSError:
        pass
    lock_path = croot / "campaign.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            _fail("hosted.lock", "another process currently holds the campaign lock")

        fixture = hosted_policy.load_hosted_fixture()
        plan = plan_hosted(profile)
        _put_immutable_snapshot(sdir / "profile.json", profile, "profile.json")
        _put_immutable_snapshot(sdir / "fixture.json", fixture, "fixture.json")
        _put_immutable_snapshot(sdir / "pricing-snapshot.json", profile["pricing"], "pricing-snapshot.json")
        _put_immutable_snapshot(sdir / "authorization-snapshot.json", profile["authorization"], "authorization-snapshot.json")
        if not (sdir / "config.json").exists():
            store.put_json(sdir / "config.json", {
                "section": SECTION_NAME,
                "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
                "evaluation_family": hosted_policy.EVALUATION_FAMILY,
                "evidence_kind": profile["evidence_kind"],
                "profile_id": profile["profile_id"],
                "profile_revision": policy.digest(profile),
                "fixture_sha256": policy.digest(fixture),
                "unit_ids": [u["unit_id"] for u in plan["planned_units"]],
                "excluded_units": plan["excluded_units"],
                "started_utc": _now_utc(),
            })

        ledger = hosted_budget.ExpenditureLedger(croot / "budget", profile)
        crash_recovery = ledger.recover_after_crash(evidence_root=sdir / "evidence")
        unresolved_units = {
            rec.get("unit_id")
            for rec in (crash_recovery["state"].get("reservations") or {}).values()
            if rec.get("status") == "UNRESOLVED" and rec.get("unit_id")
        }
        transport = hosted_transport.HostedTransport(
            profile,
            credential_provider=credential_provider,
            inprocess_handler=inprocess_handler,
        )

        interrupted = False
        prev_sigint = signal.getsignal(signal.SIGINT)

        def _handle_sigint(_sig, _frame):
            nonlocal interrupted
            interrupted = True

        try:
            signal.signal(signal.SIGINT, _handle_sigint)
        except ValueError:
            prev_sigint = None

        done = _completed_units(sdir)
        tasks_by_id = {t["id"]: t for t in fixture["tasks"]}
        baseline_observed = qual.get("observed_identity")
        drift_log_path = sdir / "identity-drift.json"
        drifts: list[dict] = store.read_json(drift_log_path) if drift_log_path.is_file() else []
        halted_reason: str | None = None
        executed_this_run = 0

        def _dispatch_exchange(res_id: str, unit_id: str, kind: str, req: dict,
                               tb: dict, *, stream: bool = False) -> tuple[dict, dict]:
            nonlocal baseline_observed
            ticket = ledger.reserve(
                res_id,
                unit_id=unit_id,
                exchange_kind=kind,
                request_body=req,
                max_completion_tokens=tb["max_completion_tokens"],
                max_reasoning_tokens=tb["max_reasoning_tokens"],
            )
            ex = transport.send_chat(
                req,
                timeout_seconds=tb["timeout_seconds"],
                stream=stream,
                on_before_send=lambda req_sha: ledger.mark_dispatched(res_id, request_sha256=req_sha),
            )
            if ex["ok"] or (ex.get("usage") is not None and not ex.get("billable_uncertain")):
                settlement = ledger.settle(
                    res_id,
                    ex["usage"],
                    provider_request_id=ex.get("provider_request_id"),
                )
                if ex["ok"]:
                    obs = ex.get("observed_identity") or {}
                    drift = hosted_policy.detect_identity_drift(profile, obs, baseline_observed)
                    if baseline_observed is None:
                        baseline_observed = obs
                    if drift["drifted"]:
                        drifts.append({"unit_id": unit_id, "reservation_id": res_id, **drift})
                        _write_json_atomic(drift_log_path, drifts)
            elif not ex.get("billable_uncertain") and ex.get("settlement_basis"):
                settlement = ledger.release_zero_charge(
                    res_id,
                    reason=str(ex.get("error_class")),
                    http_status=ex.get("http_status"),
                    settlement_basis=str(ex["settlement_basis"]),
                    provenance=str(ex.get("settlement_provenance") or "PROVIDER_REPORTED"),
                    provider_request_id=ex.get("provider_request_id"),
                )
            else:
                settlement = ledger.mark_unresolved(
                    res_id,
                    reason=str(ex.get("error_class")),
                    settlement_class=str(ex.get("settlement_class") or "UNRESOLVED_UNKNOWN_BILLING"),
                    http_status=ex.get("http_status"),
                    provider_request_id=ex.get("provider_request_id"),
                    detail={"error_detail": ex.get("error_detail")},
                )
            return ex, {**ticket, "settlement": settlement}

        try:
            for item in plan["planned_units"]:
                uid = item["unit_id"]
                if uid in done:
                    continue
                if uid in unresolved_units:
                    # Never silently retry a unit with an unresolved uncertain transmission!
                    halted_reason = f"unresolved_reservation_blocks_retry:{uid}"
                    break
                if interrupted or (interrupt_after is not None and executed_this_run >= interrupt_after):
                    interrupted = True
                    break
                task = tasks_by_id[uid]
                tb = _task_budget(profile, task)
                # Allocate next unused attempt_id so reconciled/released prior attempts never collide
                existing_rids = set((ledger.state().get("reservations") or {}).keys())
                att_num = 1
                while (
                    (sdir / "evidence" / uid / f"{att_num:04d}").exists()
                    or any(r.startswith(f"{uid}-{att_num:04d}") for r in existing_rids)
                ):
                    att_num += 1
                attempt_id = f"{att_num:04d}"
                edir = sdir / "evidence" / uid / attempt_id
                edir.mkdir(parents=True, exist_ok=True)
                store.put_json(edir / "intent.json", {
                    "unit_id": uid,
                    "attempt_id": attempt_id,
                    "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
                    "profile_revision": policy.digest(profile),
                    "budget": tb,
                    "started_utc": _now_utc(),
                })

                # Prepare hosted practical context if context unit
                active_task = task
                prep_ev = None
                if task["category"] == "context":
                    active_task, prep_ev = hosted_context.prepare_hosted_context_task(
                        task, max_completion_tokens=tb["max_completion_tokens"]
                    )
                    store.put_json(edir / "preparation.json", prep_ev)
                    store.put_json(edir / "prepared-task.json", active_task)

                score_result = _execute_unit(
                    profile, active_task, tb, edir, prep_ev, _dispatch_exchange, attempt_id=attempt_id
                )
                score_record = {
                    **score_result,
                    "unit_id": uid,
                    "attempt_id": attempt_id,
                    "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
                    "evidence_kind": profile["evidence_kind"],
                    "profile_id": profile["profile_id"],
                    "profile_revision": policy.digest(profile),
                    "path": str(edir),
                }
                store.put_json(edir / "score.json", score_record)
                _append_unit_index(sdir, {
                    "unit_id": uid,
                    "attempt_id": attempt_id,
                    "category": task["category"],
                    "outcome": score_record["outcome"],
                    "reason": score_record["reason"],
                    "execution": score_record["execution"],
                    "completion": score_record["completion"],
                    "scoring": score_record["scoring"],
                    "limits": score_record["limits"],
                    "path": str(edir),
                })
                done[uid] = score_record
                executed_this_run += 1

                if any(d.get("action") == "HALT_MATERIAL_DRIFT" for d in drifts):
                    halted_reason = "material_identity_drift"
                    break
        finally:
            if prev_sigint is not None:
                signal.signal(signal.SIGINT, prev_sigint)

        remaining = [u["unit_id"] for u in plan["planned_units"] if u["unit_id"] not in done]
        state = (
            "BLOCKED" if halted_reason
            else "INTERRUPTED" if (interrupted and remaining)
            else "COMPLETED" if not remaining
            else "COMPLETED_PARTIAL"
        )
        status_obj = {
            "section": SECTION_NAME,
            "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
            "state": state,
            "halted_reason": halted_reason,
            "completed_units": len(done),
            "remaining_units": remaining,
            "excluded_units": plan["excluded_units"],
            "identity_drifts": drifts,
            "budget_state": ledger.state(),
        }
        _write_json_atomic(sdir / "run-state.json", status_obj)
        return status_obj
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def _execute_unit(profile, task, tb, edir: Path, prep_ev: dict | None, dispatch_fn, *, attempt_id: str = "0001") -> dict:
    uid = task["id"]
    scorer = task["scorer"]
    reps = int(task.get("repetitions", 1))
    is_perf = task["category"] == "performance"
    stream_perf = bool((profile.get("streaming") or {}).get("enabled_for_performance", True))

    if scorer == "multi_turn":
        # Genuine 2-turn conversation
        req1 = _build_chat_request(profile, task["messages"], tb["max_completion_tokens"])
        ex1, fin1 = dispatch_fn(f"{uid}-{attempt_id}-t1", uid, "multi_turn_1", req1, tb, stream=False)
        _save_exchange_files(edir, "turn-01-", req1, ex1, fin1)
        if not ex1["ok"]:
            return _failed_exchange_score(task, ex1)
        env1 = ex1["envelope"]
        c1 = env1["choices"][0]["message"].get("content") or ""
        if env1["choices"][0].get("finish_reason") == "length":
            return baseline.score_response(task, env1)
        followups = task.get("followups") or []
        if followups and isinstance(followups, list):
            follow_msg = dict(followups[0])
        else:
            follow_up = task.get("follow_up") or task.get("turn_2") or ""
            follow_msg = follow_up if isinstance(follow_up, dict) else {"role": "user", "content": str(follow_up)}
        msgs2 = list(task["messages"]) + [
            {"role": "assistant", "content": c1},
            follow_msg,
        ]
        req2 = _build_chat_request(profile, msgs2, tb["max_completion_tokens"])
        ex2, fin2 = dispatch_fn(f"{uid}-{attempt_id}-t2", uid, "multi_turn_2", req2, tb, stream=False)
        _save_exchange_files(edir, "", req2, ex2, fin2)
        if not ex2["ok"]:
            return _failed_exchange_score(task, ex2)
        envelope = dict(ex2["envelope"])
        envelope["turn_1_content"] = c1
        return baseline.score_response(task, envelope)

    if reps > 1:
        repeats = []
        repeat_conditions = []
        last_env = None
        for idx in range(1, reps + 1):
            req = _build_chat_request(profile, task["messages"], tb["max_completion_tokens"])
            prefix = f"repeat-{idx:02d}-"
            ex, fin = dispatch_fn(
                f"{uid}-{attempt_id}-r{idx}", uid,
                "performance_stream" if is_perf else "consistency_repeat",
                req, tb, stream=(is_perf and stream_perf),
            )
            _save_exchange_files(edir, prefix, req, ex, fin)
            cond = {
                "client_deadline_exhausted": ex.get("error_class") == "ambiguous_timeout",
                "transport_error": None if ex["ok"] else ex.get("error_class"),
                "timings": ex.get("timings"),
                "usage": ex.get("usage"),
            }
            repeat_conditions.append(cond)
            repeats.append(ex["envelope"] if ex["ok"] else {})
            if ex["ok"]:
                last_env = ex["envelope"]
        if last_env is None:
            return _failed_exchange_score(task, {"error_class": "all_repeats_failed"})
        composite = dict(last_env)
        composite["repeats"] = repeats
        composite["repeat_conditions"] = repeat_conditions
        store.put_json(edir / "response.json", last_env)
        return baseline.score_response(task, composite)

    # Single-exchange capability unit
    req = _build_chat_request(profile, task["messages"], tb["max_completion_tokens"])
    ex, fin = dispatch_fn(f"{uid}-{attempt_id}", uid, "capability", req, tb, stream=False)
    _save_exchange_files(edir, "", req, ex, fin)
    if not ex["ok"]:
        score = _failed_exchange_score(task, ex)
        if prep_ev is not None:
            obs = hosted_context.build_context_observation(profile, prep_ev, ex, score)
            store.put_json(edir / "context-observation.json", obs)
        return score

    envelope = dict(ex["envelope"])
    if scorer == "coding_sandbox":
        sub = envelope["choices"][0]["message"].get("content") or ""
        sb_rec = sandbox.execute_probe(task.get("check") or {}, sub, timeout_seconds=tb["timeout_seconds"])
        sub_sha = hashlib.sha256(sub.encode("utf-8")).hexdigest() if sub.strip() else None
        store.put_json(edir / "sandbox-execution.json", {
            "submission_sha256": sub_sha,
            "record": sb_rec,
        })
        envelope["sandbox_execution"] = sb_rec

    score = baseline.score_response(task, envelope)
    score = _attach_probe_check_diagnostics(task, envelope, score)
    score = _apply_completion_termination_classification(profile, envelope, ex.get("usage") or {}, tb, score)

    if prep_ev is not None:
        obs = hosted_context.build_context_observation(profile, prep_ev, ex, score)
        store.put_json(edir / "context-observation.json", obs)
        # Area C: confirmed provider input truncation is a technical/provider fault, NEVER a model FAIL!
        if obs["input_integrity_classification"] == "TRUNCATION_CONFIRMED":
            facets = policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE")
            score = {
                **score,
                **facets,
                "reason": "PROVIDER_INPUT_TRUNCATION_CONFIRMED",
                "record": {
                    **dict(score.get("record") or {}),
                    "input_integrity_classification": "TRUNCATION_CONFIRMED",
                    "provider_truncation_metadata": obs["provider_truncation_metadata"],
                },
            }
    return score


_UNICODE_DASHES = ("\u2010", "\u2011", "\u2012", "\u2013", "\u2014", "\u2015", "\u2212")


def diagnose_probe_check(spec: dict, content: str) -> dict:
    """Pure diagnostic breakdown of failed/passed predicates for probe/quality checks.

    Never alters scoring outcomes or normalizes punctuation/text; exists solely so
    score records identify the exact failed predicate (e.g. literal ASCII hyphen vs
    Unicode en dash rather than misattributing a length violation).
    """
    method = spec.get("method")
    text = (content or "").strip()
    diag: dict[str, Any] = {
        "method": method,
        "observed_chars": len(text),
        "failed_predicates": [],
    }
    if method == "contains":
        max_chars = spec.get("max_chars", 10 ** 6)
        diag["max_chars"] = max_chars
        diag["max_chars_exceeded"] = len(text) > max_chars
        if diag["max_chars_exceeded"]:
            diag["failed_predicates"].append(f"max_chars_exceeded:{len(text)}>{max_chars}")
        if "any_values" in spec:
            matched_any = [v for v in spec["any_values"] if v in text]
            diag["any_values_matched"] = matched_any
            if not matched_any:
                diag["failed_predicates"].append("any_values_missing")
        missing_vals = [v for v in spec.get("values", []) if v not in text]
        diag["missing_values"] = missing_vals
        if missing_vals:
            diag["failed_predicates"].append("required_literal_missing")
            # Detect Unicode dash near-miss diagnostically (never relaxes literal scoring!)
            ascii_dash_text = text
            for ud in _UNICODE_DASHES:
                ascii_dash_text = ascii_dash_text.replace(ud, "-")
            near_misses = [v for v in missing_vals if "-" in v and v in ascii_dash_text]
            if near_misses:
                found_dashes = sorted({f"U+{ord(ch):04X}" for ch in text if ch in _UNICODE_DASHES})
                diag["unicode_dash_near_miss"] = {
                    "values": near_misses,
                    "observed_unicode_dashes": found_dashes,
                    "note": "output used Unicode dash(es) where frozen check requires literal ASCII hyphen U+002D",
                }
        forbid_hits = [f for f in spec.get("forbid", []) if f in text]
        diag["forbidden_hits"] = forbid_hits
        if forbid_hits:
            diag["failed_predicates"].append("forbidden_substring_present")
    elif method == "exact_tokens":
        if text.split() != spec.get("tokens"):
            diag["failed_predicates"].append("exact_tokens_mismatch")
    elif method == "three_lowercase_words":
        words = text.split()
        if len(words) != 3:
            diag["failed_predicates"].append(f"word_count:{len(words)}!=3")
        if not all(w.islower() for w in words):
            diag["failed_predicates"].append("not_all_lowercase")
        if spec.get("content", "") not in text:
            diag["failed_predicates"].append("required_content_missing")
    elif method == "no_letter":
        min_chars = spec.get("min_chars", 0)
        if len(text) <= min_chars:
            diag["failed_predicates"].append(f"min_chars:{len(text)}<={min_chars}")
        if spec.get("letter", "") in text.lower():
            diag["failed_predicates"].append("forbidden_letter_present")
    return diag


def _attach_probe_check_diagnostics(task: dict, envelope: dict, score: dict) -> dict:
    if task.get("scorer") not in ("probe", "quality") or not isinstance(task.get("check"), dict):
        return score
    choices = envelope.get("choices") if isinstance(envelope, dict) else None
    content = ""
    if isinstance(choices, list) and choices:
        content = ((choices[0].get("message") or {}).get("content")) or ""
    diag = diagnose_probe_check(task["check"], content)
    rec = {**dict(score.get("record") or {}), "check_diagnostics": diag}
    return {**score, "record": rec}


def classify_completion_termination(
    profile: dict,
    envelope: dict,
    usage: dict,
    requested_max_completion_tokens: int,
) -> dict:
    """Evidence-grounded completion termination classification (ATT110 Stage C).

    A numerical threshold alone NEVER proves confirmed provider truncation:
    - ``NORMAL_STOP``: non-length finish_reason (e.g. ``stop``, ``tool_calls``).
    - ``CREDIT_EXHAUSTION_CONFIRMED``: explicit provider metadata confirms credit exhaustion.
    - ``PROVIDER_TRUNCATION_CONFIRMED``: explicit provider metadata confirms provider clamping.
    - ``CONTEXT_CAPACITY_EXHAUSTION``: ``prompt_tokens + completion_tokens`` reached the
      documented combined context ceiling.
    - ``LEGITIMATE_BUDGET_LIMITED``: ``finish_reason == "length"`` at/near requested cap.
    - ``UNEXPECTED_EARLY_LENGTH_TERMINATION``: ``finish_reason == "length"`` materially below
      requested cap (``< 75%`` for caps ``>= 128``) WITHOUT explicit provider cause; records
      an anomaly flag with ``termination_cause: "UNKNOWN"`` rather than asserting a proven clamp.
    """
    fin_reason = (envelope.get("choices") or [{}])[0].get("finish_reason")
    comp_toks = usage.get("completion_tokens")
    prompt_toks = usage.get("prompt_tokens")
    req_cap = int(requested_max_completion_tokens)
    prov_term = envelope.get("provider_termination") if isinstance(envelope, dict) else None
    combined_ctx = (profile.get("pricing") or {}).get("documented_combined_context_tokens")

    if isinstance(prov_term, dict) and prov_term.get("cause") == "CREDIT_EXHAUSTION_CONFIRMED":
        return {
            "termination_class": "CREDIT_EXHAUSTION_CONFIRMED",
            "termination_cause": prov_term.get("detail") or "credit_exhausted",
            "early_length_anomaly": True,
            "requested_max_completion_tokens": req_cap,
            "observed_completion_tokens": comp_toks,
        }
    if isinstance(prov_term, dict) and prov_term.get("cause") == "PROVIDER_TRUNCATION_CONFIRMED":
        return {
            "termination_class": "PROVIDER_TRUNCATION_CONFIRMED",
            "termination_cause": prov_term.get("detail") or "provider_completion_cap_hit",
            "early_length_anomaly": True,
            "requested_max_completion_tokens": req_cap,
            "observed_completion_tokens": comp_toks,
        }
    if fin_reason != "length":
        return {
            "termination_class": "NORMAL_STOP" if fin_reason in ("stop", "tool_calls") else "UNKNOWN",
            "termination_cause": fin_reason,
            "early_length_anomaly": False,
            "requested_max_completion_tokens": req_cap,
            "observed_completion_tokens": comp_toks,
        }
    if (
        isinstance(combined_ctx, int)
        and combined_ctx > 0
        and isinstance(prompt_toks, int)
        and isinstance(comp_toks, int)
        and (prompt_toks + comp_toks) >= combined_ctx
    ):
        return {
            "termination_class": "CONTEXT_CAPACITY_EXHAUSTION",
            "termination_cause": f"prompt_tokens ({prompt_toks}) + completion_tokens ({comp_toks}) reached combined context ({combined_ctx})",
            "early_length_anomaly": comp_toks < req_cap,
            "requested_max_completion_tokens": req_cap,
            "observed_completion_tokens": comp_toks,
        }
    if isinstance(comp_toks, int) and req_cap >= 128 and comp_toks < int(req_cap * 0.75):
        return {
            "termination_class": "UNEXPECTED_EARLY_LENGTH_TERMINATION",
            "termination_cause": "UNKNOWN",
            "early_length_anomaly": True,
            "requested_max_completion_tokens": req_cap,
            "observed_completion_tokens": comp_toks,
            "note": (
                f"finish_reason='length' at {comp_toks}/{req_cap} tokens without explicit "
                "provider cause; anomaly flagged without claiming confirmed provider clamp"
            ),
        }
    return {
        "termination_class": "LEGITIMATE_BUDGET_LIMITED",
        "termination_cause": "requested_completion_budget_reached",
        "early_length_anomaly": False,
        "requested_max_completion_tokens": req_cap,
        "observed_completion_tokens": comp_toks,
    }


def _apply_completion_termination_classification(
    profile: dict, envelope: dict, usage: dict, tb: dict, score: dict
) -> dict:
    info = classify_completion_termination(profile, envelope, usage, tb["max_completion_tokens"])
    tcls = info["termination_class"]
    rec = {**dict(score.get("record") or {}), "completion_termination": info}
    if tcls == "CREDIT_EXHAUSTION_CONFIRMED":
        facets = policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE")
        return {**score, **facets, "reason": "PROVIDER_CREDIT_EXHAUSTION_CONFIRMED", "record": rec}
    if tcls == "PROVIDER_TRUNCATION_CONFIRMED":
        facets = policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE")
        return {**score, **facets, "reason": "PROVIDER_COMPLETION_TRUNCATION_CONFIRMED", "record": rec}
    if tcls == "CONTEXT_CAPACITY_EXHAUSTION":
        facets = policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE")
        return {**score, **facets, "reason": "CONTEXT_CAPACITY_EXHAUSTED_DURING_GENERATION", "record": rec}
    if tcls == "UNEXPECTED_EARLY_LENGTH_TERMINATION":
        facets = policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE")
        return {**score, **facets, "reason": "EARLY_LENGTH_TERMINATION_CAUSE_UNKNOWN", "record": rec}
    return {**score, "record": rec}


def _failed_exchange_score(task: dict, exchange: dict) -> dict:
    ec = exchange.get("error_class") or "execution_error"
    if ec == "ambiguous_timeout":
        facets = policy.derive_outcome("VALID", "INCOMPLETE", "NOT_SCOREABLE", "BUDGET")
    else:
        facets = policy.derive_outcome("INVALID", "INCOMPLETE", "NOT_SCOREABLE", "NONE")
    return {
        **facets,
        "scorer": task["scorer"],
        "record": {"error_class": ec, "error_detail": exchange.get("error_detail")},
    }


def resume_hosted(
    campaign_root: Path,
    *,
    credential_provider: hosted_transport.CredentialProvider | None = None,
    inprocess_handler=None,
    interrupt_after: int | None = None,
) -> dict:
    sdir = _section_dir(Path(campaign_root))
    ppath = sdir / "profile.json"
    if not ppath.is_file():
        _fail("hosted.resume", "no saved hosted profile.json to resume")
    profile = store.read_json(ppath)
    return run_hosted(
        profile,
        credential_provider=credential_provider,
        inprocess_handler=inprocess_handler,
        interrupt_after=interrupt_after,
    )


def unresolved_hosted(campaign_root: Path) -> dict:
    """Inspect unresolved or crash-orphaned hosted reservations without modifying evidence."""
    croot = Path(campaign_root)
    sdir = _section_dir(croot)
    ppath = sdir / "profile.json"
    if not ppath.is_file():
        ppath = croot / "qualification" / "profile.json"
    if not ppath.is_file():
        _fail("hosted.unresolved", "no hosted profile.json found in campaign")
    profile = store.read_json(ppath)
    st = hosted_budget.reconstruct_ledger(
        croot / "budget" / "ledger.jsonl", profile["authorization"], profile["pricing"]
    )
    items = [
        rec for rec in st["reservations"].values()
        if rec["status"] in ("UNRESOLVED", "DISPATCHED", "RESERVED")
    ]
    return {
        "campaign_root": str(croot),
        "authoritative_source": "ledger.jsonl",
        "unresolved_count": len(st["unresolved_ids"]),
        "outstanding_count": len(st["outstanding_ids"]),
        "unresolved_usd": st["unresolved_usd"],
        "outstanding_reserved_usd": st["outstanding_reserved_usd"],
        "items": items,
    }


def reconcile_hosted(
    campaign_root: Path,
    *,
    reservation_id: str,
    reconciled_by: str,
    note: str,
    provider_confirmed_usd: str | None = None,
    usage: dict | None = None,
    zero_charge: bool = False,
) -> dict:
    """Supported operator reconciliation for an UNRESOLVED/DISPATCHED hosted reservation."""
    croot = Path(campaign_root)
    sdir = _section_dir(croot)
    if (sdir / "manifest.json").exists():
        _fail("hosted.reconcile", "hosted-baseline is finalized; cannot mutate finalized financial ledger")
    ppath = sdir / "profile.json"
    if not ppath.is_file():
        ppath = croot / "qualification" / "profile.json"
    if not ppath.is_file():
        _fail("hosted.reconcile", "no hosted profile.json found in campaign")
    profile = store.read_json(ppath)
    ledger = hosted_budget.ExpenditureLedger(croot / "budget", profile)
    ev = ledger.reconcile_unresolved(
        reservation_id,
        usage=usage,
        provider_confirmed_usd=provider_confirmed_usd,
        zero_charge=zero_charge,
        reconciled_by=reconciled_by,
        note=note,
    )
    return {"reconciled": ev, "budget_state": ledger.state()}


def observe_hosted_balance(
    campaign_root: Path,
    *,
    observed_balance_usd: str,
    observed_by: str,
    note: str,
) -> dict:
    """Record an externally observed provider credit balance on a hosted campaign."""
    croot = Path(campaign_root)
    sdir = _section_dir(croot)
    ppath = sdir / "profile.json"
    if not ppath.is_file():
        ppath = croot / "qualification" / "profile.json"
    if not ppath.is_file():
        _fail("hosted.observe_balance", "no hosted profile.json found in campaign")
    profile = store.read_json(ppath)
    ledger = hosted_budget.ExpenditureLedger(croot / "budget", profile)
    ev = ledger.record_external_balance_observation(
        observed_balance_usd, observed_by=observed_by, note=note
    )
    return {"observation": ev, "budget_state": ledger.state()}


def status_hosted(campaign_root: Path) -> dict:
    croot = Path(campaign_root)
    sdir = _section_dir(croot)
    if not (sdir / "profile.json").is_file():
        _fail("hosted.status", "hosted-baseline section not initialized")
    profile = store.read_json(sdir / "profile.json")
    done = _completed_units(sdir)
    config = store.read_json(sdir / "config.json")
    remaining = [u for u in config["unit_ids"] if u not in done]
    ledger_state = hosted_budget.reconstruct_ledger(
        croot / "budget" / "ledger.jsonl", profile["authorization"], profile["pricing"]
    )
    return {
        "section": SECTION_NAME,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "finalized": (sdir / "manifest.json").is_file(),
        "completed_units": len(done),
        "total_planned": len(config["unit_ids"]),
        "remaining_units": remaining,
        "budget_state": ledger_state,
    }


def _inventory_units_for_review(sdir: Path) -> dict[str, list[dict]]:
    units: dict[str, list[dict]] = {}
    for uid, row in _completed_units(sdir).items():
        score_path = Path(row["path"]) / "score.json"
        if score_path.is_file():
            units[uid] = [store.read_json(score_path)]
    return units


def _resolved_hosted_attempt(attempts: list[dict]) -> dict | None:
    valid = [
        a for a in attempts
        if isinstance(a, dict) and a.get("evidence_kind") in hosted_policy.HOSTED_EVIDENCE_KINDS
    ]
    return valid[-1] if valid else None


def _hosted_pending_packets(sdir: Path) -> list[dict]:
    fixture = store.read_json(sdir / "fixture.json")
    units = _inventory_units_for_review(sdir)
    packets = []
    for task in fixture["tasks"]:
        score = _resolved_hosted_attempt(units.get(task["id"], []))
        if score and review.required(task, score):
            target = review.packet(sdir, task, score)
            packets.append({
                "unit_id": task["id"],
                "task": task,
                "packet_sha256": policy.digest(target),
                "packet": target,
            })
    return packets


def _hosted_identity_markers(sdir: Path) -> set[str]:
    profile = store.read_json(sdir / "profile.json")
    terms = {
        sdir.parent.parent.name,
        profile["campaign_id"],
        profile["profile_id"],
        profile["provider"]["id"],
        profile["provider"]["name"],
        profile["model"]["model_key"],
        profile["model"]["requested_model_id"],
    }
    return {t for t in terms if isinstance(t, str) and len(t) >= 4}


def export_hosted_reviews(campaign_root: Path, destination: Path) -> dict:
    """Export anonymous blinded reviewer transport packets (reusing welp_next.review)."""
    sdir = _section_dir(Path(campaign_root))
    targets = _hosted_pending_packets(sdir)
    markers = _hosted_identity_markers(sdir)
    projected = []
    attribution = {}
    ctx_defs: dict[str, dict] = {}
    task_defs: dict[str, dict] = {}

    for target in targets:
        proj = review.projection(target, markers=tuple(markers))
        rid = proj["review_id"]
        projected.append(proj)
        attribution[rid] = {
            "unit_id": target["unit_id"],
            "attempt_id": target["packet"]["binding"]["attempt_id"],
            "packet_sha256": target["packet_sha256"],
        }
        task = target["task"]
        cdef = review._definitions_for_task(task)
        if cdef is not None:
            c_sha = policy.digest(cdef)
            ctx_defs[rid] = {**cdef, review.DEFINITIONS_DIGEST_KEY: c_sha}
            attribution[rid][review.DEFINITIONS_DIGEST_KEY] = c_sha
        tdef = review._task_review_definitions_for_task(task)
        if tdef is not None:
            t_sha = policy.digest(tdef)
            task_defs[rid] = {**tdef, review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY: t_sha}
            attribution[rid][review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY] = t_sha

    transport_doc: dict[str, Any] = {
        "schema_version": 1,
        "rubric_contract": review.RUBRIC,
        "qualification_fixture": "fixtures/review/qualitative-qualification-v2.json",
        "qualification_fixture_sha256": policy.file_sha(review.QUALIFICATION_V2),
        "evidence_review_criteria": list(review.EVIDENCE_REVIEW_CRITERIA),
        "operating_instruction": review.OPERATING_INSTRUCTION,
        "packets": projected,
    }
    if ctx_defs:
        transport_doc[review.DEFINITIONS_KEY] = ctx_defs
    if task_defs:
        transport_doc[review.TASK_REVIEW_DEFINITIONS_KEY] = task_defs

    dest = Path(destination)
    store.put_json(dest, transport_doc)
    try:
        os.chmod(dest, 0o600)
    except OSError:
        pass
    return {
        "transport": str(dest),
        "pending_count": len(projected),
        "attribution": attribution,
    }


def _validate_hosted_review_packages(sdir: Path, accepting: dict | None = None) -> dict[str, list[dict]]:
    targets = _hosted_pending_packets(sdir)
    by_ref = {review.reference(t["packet_sha256"]): t for t in targets}
    by_unit = {t["unit_id"]: t for t in targets}

    expected_ctx_sha: dict[str, str] = {}
    expected_task_sha: dict[str, str] = {}
    for target in targets:
        task = target["task"]
        uid = target["unit_id"]
        cdef = review._definitions_for_task(task)
        if cdef is not None:
            expected_ctx_sha[uid] = policy.digest(cdef)
        tdef = review._task_review_definitions_for_task(task)
        if tdef is not None:
            expected_task_sha[uid] = policy.digest(tdef)

    rev_dir = sdir / "reviews"
    packages = [store.read_json(p) for p in sorted(rev_dir.glob("*.json"))] if rev_dir.is_dir() else []
    if accepting is not None:
        packages.append(accepting)

    judgments: dict[str, list[dict]] = {}
    for pkg in packages:
        if not isinstance(pkg, dict) or pkg.get("schema_version") != 1:
            _fail("review.package", "schema_version 1 object required")
        reviewer = pkg.get("reviewer")
        review.validate_reviewer(reviewer, require_v2=(pkg is accepting))
        entries = pkg.get("reviews")
        if not isinstance(entries, list) or not entries:
            _fail("review.package", "non-empty reviews list required")
        for j in entries:
            if not isinstance(j, dict):
                _fail("review.entry", "review judgment must be an object")
            review._reject_private(
                j, "review.submission", review.SUBMISSION_KEYS,
                content_keys=review.REVIEW_CONTENT_KEYS,
            )
            rid = j.get("review_id")
            uid = j.get("unit_id")
            target = by_ref.get(rid) if rid else by_unit.get(uid)
            if target is None or j.get("packet_sha256") != target["packet_sha256"]:
                _fail("review.bound", "judgment does not match a pending packet_sha256")
            tuid = target["unit_id"]
            if tuid in expected_ctx_sha and j.get(review.DEFINITIONS_DIGEST_KEY) != expected_ctx_sha[tuid]:
                _fail("review.definitions", f"{tuid!r} missing exact {review.DEFINITIONS_DIGEST_KEY}")
            if tuid in expected_task_sha and j.get(review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY) != expected_task_sha[tuid]:
                _fail("review.definitions", f"{tuid!r} missing exact {review.TASK_REVIEW_DEFINITIONS_DIGEST_KEY}")
            review._verdict(j, target["packet"]["visible_answer"])
            judgments.setdefault(tuid, []).append({**j, "reviewer_id": reviewer["id"]})
    return judgments


def _effective_hosted_scores(sdir: Path, fixture: dict, units: dict[str, list[dict]]) -> dict[str, dict | None]:
    judgments = _validate_hosted_review_packages(sdir) if (sdir / "reviews").is_dir() else {}
    result: dict[str, dict | None] = {}
    for task in fixture["tasks"]:
        uid = task["id"]
        score = _resolved_hosted_attempt(units.get(uid, []))
        if score is None:
            result[uid] = None
            continue
        eff = dict(score)
        if review.required(task, score):
            decs = judgments.get(uid, [])
            disp = decs[0]["disposition"] if decs else "NOT_EVALUABLE"
            if len(decs) == 2:
                disp = decs[1]["disposition"] if (decs[0]["disposition"] == "NOT_EVALUABLE" or decs[0]["disposition"] == decs[1]["disposition"]) else "NOT_EVALUABLE"
            mechanical = (score.get("record") or {}).get("mechanical_pass", True)
            if disp == "PASS" and mechanical is False:
                disp = "FAIL"
            facets = policy.derive_outcome(
                "VALID", "COMPLETE",
                {"PASS": "SCORED_PASS", "FAIL": "SCORED_FAIL", "NOT_EVALUABLE": "NOT_SCOREABLE"}[disp],
                "NONE",
            )
            eff.update(facets)
            eff["review"] = {"disposition": disp, "judgments": decs, "original_outcome": score["outcome"]}
        result[uid] = eff
    return result


def import_hosted_reviews(campaign_root: Path, review_package_path: Path) -> dict:
    """Validate and append blinded 15-case v2 reviewer judgments."""
    sdir = _section_dir(Path(campaign_root))
    if (sdir / "manifest.json").exists():
        _fail("review.finalized", "hosted-baseline is finalized; cannot import reviews")
    payload = store.read_json(review_package_path)
    packages = payload if isinstance(payload, list) else [payload]
    rev_dir = sdir / "reviews"
    rev_dir.mkdir(parents=True, exist_ok=True)
    for pkg in packages:
        existing = sorted(rev_dir.glob("*.json"))
        if any(store.read_json(p) == pkg for p in existing):
            continue
        _validate_hosted_review_packages(sdir, accepting=pkg)
        dest = rev_dir / f"{len(existing) + 1:04d}-{policy.digest(pkg)}.json"
        store.put_json(dest, pkg)
    stored = sorted(rev_dir.glob("*.json"))
    return {"imported": str(review_package_path), "packages": len(stored)}


def _compute_performance_summary(sdir: Path, fixture: dict) -> dict:
    perf_summary: dict[str, Any] = {}
    for task in fixture["tasks"]:
        if task["category"] != "performance":
            continue
        uid = task["id"]
        edir = sdir / "evidence" / uid / "0001"
        samples = []
        for idx in range(1, int(task.get("repetitions", 3)) + 1):
            tpath = edir / f"repeat-{idx:02d}-timings.json"
            upath = edir / f"repeat-{idx:02d}-usage.json"
            if not tpath.is_file():
                continue
            timings = store.read_json(tpath)
            usage = store.read_json(upath) if upath.is_file() else {}
            samples.append({
                "sample": idx,
                "end_to_end_latency_s": timings.get("end_to_end_latency_s"),
                "time_to_first_visible_content_s": timings.get("time_to_first_visible_content_s"),
                "time_to_first_reasoning_delta_s": timings.get("time_to_first_reasoning_delta_s"),
                "effective_completion_tps": timings.get("effective_completion_tps"),
                "prompt_tokens": usage.get("prompt_tokens"),
                "completion_tokens": usage.get("completion_tokens"),
                "reasoning_tokens": usage.get("reasoning_tokens"),
            })
        lats = [s["end_to_end_latency_s"] for s in samples if isinstance(s.get("end_to_end_latency_s"), (int, float))]
        tps = [s["effective_completion_tps"] for s in samples if isinstance(s.get("effective_completion_tps"), (int, float))]
        ttft = [s["time_to_first_visible_content_s"] for s in samples if isinstance(s.get("time_to_first_visible_content_s"), (int, float))]

        def _stats(vals):
            if not vals:
                return None
            return {
                "count": len(vals),
                "min": round(min(vals), 6),
                "median": round(statistics.median(vals), 6),
                "mean": round(statistics.mean(vals), 6),
                "max": round(max(vals), 6),
            }

        perf_summary[uid] = {
            "measurement_scope": "client_observed_hosted_api",
            "native_hardware_timing": False,
            "samples": samples,
            "end_to_end_latency_s": _stats(lats),
            "time_to_first_visible_content_s": _stats(ttft),
            "effective_completion_tps": _stats(tps),
        }
    return perf_summary


def _aggregate_usage(sdir: Path) -> dict:
    pt = ct = rt = cached = 0
    exchanges = 0
    for upath in sorted((sdir / "evidence").rglob("*usage.json")):
        u = store.read_json(upath)
        if not u or u.get("prompt_tokens") is None:
            continue
        exchanges += 1
        pt += int(u.get("prompt_tokens") or 0)
        ct += int(u.get("completion_tokens") or 0)
        cached += int(u.get("cached_tokens") or 0)
        if isinstance(u.get("reasoning_tokens"), int):
            rt += u["reasoning_tokens"]
    non_reasoning = max(0, ct - rt)
    return {
        "metered_exchanges": exchanges,
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "total_tokens": pt + ct,
        "cached_tokens": cached,
        "reasoning_tokens": rt,
        "derived_non_reasoning_completion_tokens": non_reasoning,
        "derived_non_reasoning_completion_provenance": "DERIVED",
        "derived_non_reasoning_completion_note": (
            "Derived as completion_tokens - reasoning_tokens; represents non-reasoning "
            "completion usage (which may include visible answer text, tool calls, or other "
            "protocol tokens) rather than exclusively visible prose unless contractually established."
        ),
        "provenance": "PROVIDER_REPORTED",
    }


def _summarize_context_observations(context_observations: dict[str, dict], profile: dict) -> dict:
    """Summarize independent hosted practical-context maxima without conflating distinct requests."""
    max_bytes_rec: dict | None = None
    max_tokens_rec: dict | None = None
    for uid, obs in sorted(context_observations.items()):
        b = obs.get("accepted_request_utf8_bytes")
        t = obs.get("provider_reported_input_tokens")
        if isinstance(b, int) and (
            max_bytes_rec is None or b > max_bytes_rec["accepted_request_utf8_bytes"]
        ):
            max_bytes_rec = {
                "unit_id": uid,
                "band_label": obs.get("band_label"),
                "accepted_request_utf8_bytes": b,
                "provider_reported_input_tokens": t,
                "content_sha256": obs.get("content_sha256"),
            }
        if isinstance(t, int) and (
            max_tokens_rec is None or t > max_tokens_rec["provider_reported_input_tokens"]
        ):
            max_tokens_rec = {
                "unit_id": uid,
                "band_label": obs.get("band_label"),
                "provider_reported_input_tokens": t,
                "accepted_request_utf8_bytes": b,
                "content_sha256": obs.get("content_sha256"),
            }
    same_req = (
        max_bytes_rec is not None
        and max_tokens_rec is not None
        and max_bytes_rec["unit_id"] == max_tokens_rec["unit_id"]
    )
    adv_ctx = (profile.get("model") or {}).get("advertised_context_tokens") or {
        "value": None, "provenance": "UNKNOWN"
    }
    return {
        "schedule": hosted_policy.HOSTED_CONTEXT_SCHEDULE,
        "units_observed": len(context_observations),
        "max_accepted_utf8_input": max_bytes_rec,
        "max_provider_reported_input": max_tokens_rec,
        "maxima_originated_from_same_request": same_req,
        "advertised_context_capacity": adv_ctx,
        "usable_context_ceiling": {
            "value": None,
            "provenance": "UNKNOWN",
            "note": (
                "Accepted fixed UTF-8 byte bands never establish maximum usable context; "
                "byte and token maxima are tracked independently with originating task provenance."
            ),
        },
    }


def _summarize_dispatch_accounting(ledger_state: dict) -> dict:
    """Explicitly separate billable inference requests, qualification probes, scientific dispatches, retries, and failures."""
    res_map = ledger_state.get("reservations") or {}
    qual_count = 0
    sci_count = 0
    other_count = 0
    retries = 0
    released_zero = 0
    unresolved_or_failed = 0
    for rid, rec in res_map.items():
        ek = rec.get("exchange_kind") or ""
        if ek == "qualification_probe" or rid.startswith("qual-"):
            qual_count += 1
        elif ek in ("capability", "multi_turn_1", "multi_turn_2", "consistency_repeat", "performance_stream"):
            sci_count += 1
        else:
            other_count += 1
        if "-0001" not in rid and any(f"-{n:04d}" in rid for n in range(2, 100)):
            retries += 1
        if rec.get("status") == "RELEASED_ZERO_CHARGE":
            released_zero += 1
        if rec.get("status") == "UNRESOLVED":
            unresolved_or_failed += 1
    return {
        "billable_inference_requests_total": len(res_map),
        "qualification_exchanges": qual_count,
        "scientific_dispatches": sci_count,
        "other_inference_exchanges": other_count,
        "retries": retries,
        "released_zero_charge_exchanges": released_zero,
        "unresolved_or_failed_exchanges": unresolved_or_failed,
        "free_readonly_metadata_checks": "tracked_outside_inference_ledger",
    }


def report_hosted(campaign_root: Path, *, reviews: Path | None = None, finalize: bool = True) -> dict:
    """Build finalized reports, advancement eligibility, and immutable SHA-256 manifest."""
    croot = Path(campaign_root)
    sdir = _section_dir(croot)
    if reviews is not None:
        import_hosted_reviews(croot, Path(reviews))
    profile = store.read_json(sdir / "profile.json")
    fixture = store.read_json(sdir / "fixture.json")
    config = store.read_json(sdir / "config.json")
    qual = store.read_json(croot / "qualification" / "qualification.json")
    units_map = _inventory_units_for_review(sdir)
    effective = _effective_hosted_scores(sdir, fixture, units_map)

    categories: dict[str, dict] = {}
    cap_pass = cap_fail = cap_indet = cap_budget = cap_invalid = 0
    perf_complete = 0
    for task in fixture["tasks"]:
        cat = task["category"]
        uid = task["id"]
        c = categories.setdefault(cat, {
            "applicable": 0, "measured": 0, "scored": 0,
            "pass": 0, "fail": 0, "indeterminate": 0, "budget_limited": 0, "invalid": 0,
            "excluded": {},
        })
        if uid in (config.get("excluded_units") or {}):
            c["excluded"][uid] = config["excluded_units"][uid]
            continue
        c["applicable"] += 1
        eff = effective.get(uid)
        if eff is None:
            continue
        if eff.get("execution") == "VALID":
            c["measured"] += 1
        if cat == "performance":
            if eff.get("outcome") == "PASS":
                perf_complete += 1
                c["pass"] += 1
            elif eff.get("outcome") == "FAIL":
                c["fail"] += 1
            else:
                c["invalid"] += 1
            continue
        out = eff.get("outcome")
        if out == "PASS":
            c["scored"] += 1; c["pass"] += 1; cap_pass += 1
        elif out == "FAIL":
            c["scored"] += 1; c["fail"] += 1; cap_fail += 1
        elif out == "NOT_EVALUABLE" and eff.get("reason") == "BUDGET_LIMITED":
            c["budget_limited"] += 1; cap_budget += 1
        elif out == "NOT_EVALUABLE":
            c["indeterminate"] += 1; cap_indet += 1
        else:
            c["invalid"] += 1; cap_invalid += 1

    context_observations = {}
    for task in fixture["tasks"]:
        if task["category"] == "context":
            opath = sdir / "evidence" / task["id"] / "0001" / "context-observation.json"
            if opath.is_file():
                context_observations[task["id"]] = store.read_json(opath)

    perf_summary = _compute_performance_summary(sdir, fixture)
    usage_summary = _aggregate_usage(sdir)
    ledger_state = hosted_budget.reconstruct_ledger(
        croot / "budget" / "ledger.jsonl", profile["authorization"], profile["pricing"]
    )
    context_summary = _summarize_context_observations(context_observations, profile)
    dispatch_accounting = _summarize_dispatch_accounting(ledger_state)
    adv = hosted_policy.hosted_advancement_eligibility(effective, qual["capabilities"], fixture)
    drifts = store.read_json(sdir / "identity-drift.json") if (sdir / "identity-drift.json").is_file() else []
    prov_conf_avail = bool(ledger_state.get("provider_confirmed_billing_available"))
    prov_conf_note = (
        "Includes explicit provider-confirmed billing amounts."
        if prov_conf_avail else
        "No provider billing/invoice confirmation recorded (provider_confirmed_usd == 0 does NOT mean zero consumption; see calculated estimated_settled_usd)."
    )

    summary = {
        "schema": "welp.hosted-summary/1",
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "evidence_kind": profile["evidence_kind"],
        "publication_disposition": profile["publication_disposition"],
        "profile_id": profile["profile_id"],
        "profile_revision": policy.digest(profile),
        "fixture_id": fixture["fixture_id"],
        "fixture_sha256": policy.digest(fixture),
        "completion_budget_contract": fixture["completion_budget_contract"],
        "provider": {
            "id": profile["provider"]["id"],
            "name": profile["provider"]["name"],
            "protocol": profile["provider"]["protocol"],
        },
        "model": {
            "model_key": profile["model"]["model_key"],
            "requested_model_id": profile["model"]["requested_model_id"],
            "observed_identity": qual.get("observed_identity"),
            "backend_properties": profile["model"]["backend_properties"],
            "advertised_context_tokens": profile["model"]["advertised_context_tokens"],
        },
        "reasoning": profile["reasoning"],
        "evaluation_window": {
            "started_utc": config.get("started_utc"),
            "reported_utc": _now_utc(),
        },
        "capabilities": qual["capabilities"],
        "identity_drifts": drifts,
        "capability_totals": {
            "capability_identities": fixture["totals"]["capability_identities"],
            "pass": cap_pass,
            "fail": cap_fail,
            "indeterminate": cap_indet,
            "budget_limited": cap_budget,
            "invalid": cap_invalid,
        },
        "performance_totals": {
            "workloads": fixture["totals"]["performance_workloads"],
            "complete": perf_complete,
        },
        "categories": categories,
        "context_summary": context_summary,
        "context_observations": context_observations,
        "api_performance": perf_summary,
        "dispatch_accounting": dispatch_accounting,
        "token_usage": usage_summary,
        "financial": {
            "currency": "USD",
            "pricing_schedule_version": profile["pricing"]["schedule_version"],
            "pricing_effective_date": profile["pricing"]["effective_date"],
            "pricing_provenance": profile["pricing"]["provenance"],
            "reasoning_billing": profile["pricing"]["reasoning_billing"],
            "calculated_expenditure_usd": ledger_state["estimated_settled_usd"],
            "calculated_expenditure_provenance": "DERIVED",
            "estimated_settled_usd": ledger_state["estimated_settled_usd"],
            "provider_confirmed_usd": ledger_state["provider_confirmed_usd"],
            "provider_confirmed_billing_available": prov_conf_avail,
            "provider_confirmed_billing_note": prov_conf_note,
            "settled_usd": ledger_state["settled_usd"],
            "unresolved_usd": ledger_state["unresolved_usd"],
            "remaining_spendable_usd": ledger_state["remaining_spendable_usd"],
            "derived_remaining_credit_lower_bound_usd": ledger_state["derived_remaining_credit_lower_bound_usd"],
            "exact_account_balance_status": ledger_state["exact_account_balance_status"],
            "external_balance_tightened": ledger_state["external_balance_tightened"],
            "protections": ledger_state["protections"],
        },
        "advancement_eligibility": adv,
        "units": {
            uid: {
                "outcome": (eff or {}).get("outcome"),
                "reason": (eff or {}).get("reason"),
                "execution": (eff or {}).get("execution"),
                "completion": (eff or {}).get("completion"),
                "scoring": (eff or {}).get("scoring"),
                "limits": (eff or {}).get("limits"),
            }
            for uid, eff in effective.items()
        },
    }
    _write_json_atomic(sdir / "summary.json", summary)
    md = _render_hosted_markdown(summary)
    (sdir / "SECTION-REPORT.md").write_text(md, encoding="utf-8")
    (croot / "REPORT.md").write_text(md, encoding="utf-8")

    manifest_sha = None
    if finalize and not (sdir / "manifest.json").exists():
        # Include budget ledger and qualification manifest bindings in section manifest
        files: dict[str, str] = {}
        for p in sorted(sdir.rglob("*")):
            if p.is_file() and p.name != "manifest.json":
                files[p.relative_to(sdir).as_posix()] = policy.file_sha(p)
        manifest = {
            "schema": "welp.hosted-section-manifest/1",
            "section": SECTION_NAME,
            "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
            "sealed_utc": _now_utc(),
            "profile_revision": policy.digest(profile),
            "fixture_sha256": policy.digest(fixture),
            "qualification_manifest_sha256": policy.file_sha(croot / "qualification" / "manifest.json"),
            "budget_ledger_sha256": policy.file_sha(croot / "budget" / "ledger.jsonl"),
            "file_count": len(files),
            "files": files,
        }
        store.put_json(sdir / "manifest.json", manifest)
        manifest_sha = policy.file_sha(sdir / "manifest.json")
    elif (sdir / "manifest.json").exists():
        manifest_sha = policy.file_sha(sdir / "manifest.json")

    return {
        "disposition": "PASS",
        "section": SECTION_NAME,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "summary_path": str(sdir / "summary.json"),
        "report_path": str(sdir / "SECTION-REPORT.md"),
        "manifest_sha256": manifest_sha,
        "summary": summary,
    }


def _render_hosted_markdown(s: dict) -> str:
    ct = s["capability_totals"]
    pt = s["performance_totals"]
    fin = s["financial"]
    u = s["token_usage"]
    lines = [
        f"# WELP {s['evaluation_family']} — `{s['methodology']}`",
        "",
        f"- **Evidence Class:** `{s['evidence_kind']}` (`{s['publication_disposition']}`)",
        f"- **Provider / Model:** `{s['provider']['name']}` (`{s['provider']['id']}`) / `{s['model']['requested_model_id']}`",
        f"- **Profile:** `{s['profile_id']}` (revision `{s['profile_revision']}`)",
        f"- **Fixture:** `{s['fixture_id']}` (`{s['fixture_sha256']}`)",
        f"- **Reasoning Arm:** `{s['reasoning']['arm']}` (`controls={s['reasoning']['controls']}`)",
        f"- **Evaluation Window (UTC):** `{s['evaluation_window']['started_utc']}` -> `{s['evaluation_window']['reported_utc']}`",
        "",
        "## Scientific Boundaries & Unknown Backend Properties",
        "",
        "- Hosted API evaluations measure externally observable remote service behavior only.",
        "- Denominators (`58` capability identities + `2` separate API performance workloads) are independent of local `model-baseline/6` (`61`) and `model-baseline-text/2` (`60`).",
        "- Backend hardware, model weights, parameter count, quantization, inference engine, and tokenizer remain **UNKNOWN** unless independently verified.",
        "- API latency and effective completion throughput are **client-observed end-to-end metrics**, never native GPU prefill/decode rates.",
        "",
        "## Capability Coverage (`58` Capability Identities + `2` API Performance Workloads)",
        "",
        f"**Capability Totals:** `{ct['pass']} PASS / {ct['fail']} FAIL / {ct['indeterminate']} INDETERMINATE / {ct['budget_limited']} BUDGET_LIMITED / {ct['invalid']} INVALID` | **API Performance Workloads:** `{pt['complete']}/{pt['workloads']} COMPLETE`",
        "",
        "| Category | Applicable | Measured | Scored | PASS | FAIL | Indeterminate | Budget-Limited | Invalid |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for cat, row in s["categories"].items():
        lines.append(
            f"| {cat} | {row['applicable']} | {row['measured']} | {row['scored']} | "
            f"{row['pass']} | {row['fail']} | {row['indeterminate']} | {row['budget_limited']} | {row['invalid']} |"
        )
    da = s.get("dispatch_accounting") or {}
    cs = s.get("context_summary") or {}
    non_reas = u.get("derived_non_reasoning_completion_tokens", max(0, u["completion_tokens"] - u["reasoning_tokens"]))
    lines.extend([
        "",
        "## Token Usage, Dispatch & Expenditure Accounting",
        "",
        f"- **Provider-Reported Tokens (`{u['provenance']}`):** prompt `{u['prompt_tokens']}`, completion `{u['completion_tokens']}` (reasoning `{u['reasoning_tokens']}`, derived non-reasoning completion usage `{non_reas}` [`DERIVED`], cached `{u['cached_tokens']}`), total `{u['total_tokens']}` across `{u['metered_exchanges']}` metered scientific exchanges.",
        f"- **Dispatch Accounting:** total billable inference requests `{da.get('billable_inference_requests_total', 'UNKNOWN')}` (qualification `{da.get('qualification_exchanges', 'UNKNOWN')}`, scientific `{da.get('scientific_dispatches', 'UNKNOWN')}`, retries `{da.get('retries', 0)}`, released zero-charge `{da.get('released_zero_charge_exchanges', 0)}`, unresolved `{da.get('unresolved_or_failed_exchanges', 0)}`); free read-only metadata checks tracked outside the inference ledger.",
        f"- **Pricing Schedule:** `{fin['pricing_schedule_version']}` (effective `{fin['pricing_effective_date']}`, provenance `{fin['pricing_provenance']}`, reasoning billing `{fin['reasoning_billing']}`).",
        f"- **Expenditure (USD):** calculated from pricing & usage (`DERIVED`) `${fin['estimated_settled_usd']}`, ledger settled `${fin['settled_usd']}`, provider-confirmed billing `${fin['provider_confirmed_usd']}` (`available={fin.get('provider_confirmed_billing_available', False)}`; `$0` means no provider invoice confirmation recorded, not zero consumption), unresolved `${fin['unresolved_usd']}`, remaining spendable `${fin['remaining_spendable_usd']}`, derived remaining credit lower bound `${fin.get('derived_remaining_credit_lower_bound_usd', 'UNKNOWN')}` (exact account balance `{fin.get('exact_account_balance_status', 'UNKNOWN')}`).",
        f"- **Protection Enforcement Bound Class:** `{(fin.get('protections') or {}).get('campaign_limit', {}).get('bound_class', 'UNKNOWN')}` (source: `{(fin.get('protections') or {}).get('campaign_limit', {}).get('derivation_source', 'UNKNOWN')}`).",
    ])
    if cs.get("max_accepted_utf8_input") and cs.get("max_provider_reported_input"):
        mb = cs["max_accepted_utf8_input"]
        mt = cs["max_provider_reported_input"]
        lines.extend([
            "",
            "## Practical-Context Independent Maxima (`hosted-practical-context/1`)",
            "",
            f"- **Max Accepted UTF-8 Input:** `{mb['accepted_request_utf8_bytes']} B` (`{mb['provider_reported_input_tokens']}` provider-reported input tokens) on `{mb['unit_id']}` (`{mb['band_label']}`).",
            f"- **Max Provider-Reported Input Tokens:** `{mt['provider_reported_input_tokens']}` tokens (`{mt['accepted_request_utf8_bytes']} B`) on `{mt['unit_id']}` (`{mt['band_label']}`).",
            f"- **Same Originating Request:** `{cs.get('maxima_originated_from_same_request')}`; usable context ceiling remains **`UNKNOWN`**.",
        ])
    lines.extend([
        "",
        "## Hosted Advancement Eligibility",
        "",
    ])
    for route, dec in s["advancement_eligibility"]["decisions"].items():
        lines.append(f"- `{route}` (`{dec['route']}`): **{dec['decision']}** — {dec['reason']}")
    lines.append("")
    return "\n".join(lines)


def validate_hosted_campaign(campaign_root: Path, *, canaries: tuple[str, ...] = ()) -> dict:
    """100% offline independent reconstruction & integrity verification (zero API calls)."""
    croot = Path(campaign_root)
    sdir = _section_dir(croot)
    mpath = sdir / "manifest.json"
    if not mpath.is_file():
        _fail("replay.hosted", "hosted-baseline manifest.json missing (section not finalized)")
    manifest = store.read_json(mpath)

    # 1. Verify qualification manifest & recompute capability matrix
    qual_res = hosted_qualify.reconstruct_qualification(croot / "qualification")
    if manifest.get("qualification_manifest_sha256") != qual_res["manifest_sha256"]:
        _fail("replay.hosted", "qualification manifest digest mismatch")

    # 2. Verify every file in section manifest (detect tampering/missing/extra files)
    recorded_files = manifest.get("files") or {}
    actual_files: dict[str, str] = {}
    for p in sorted(sdir.rglob("*")):
        if p.is_file() and p.name != "manifest.json":
            rel = p.relative_to(sdir).as_posix()
            actual_files[rel] = policy.file_sha(p)
    if actual_files != recorded_files:
        _fail("replay.hosted", "section manifest hash/file mismatch (tampered or modified evidence)")

    profile = store.read_json(sdir / "profile.json")
    hosted_policy.validate_hosted_profile(profile, canaries=canaries)
    fixture = store.read_json(sdir / "fixture.json")
    expected_fixture = hosted_policy.load_hosted_fixture()
    if policy.digest(fixture) != policy.digest(expected_fixture):
        _fail("replay.hosted", "stored fixture digest differs from pinned hosted-baseline/1 inventory")

    # 3. Verify budget ledger hash & reconstruct independently
    ledger_path = croot / "budget" / "ledger.jsonl"
    if manifest.get("budget_ledger_sha256") != policy.file_sha(ledger_path):
        _fail("replay.hosted", "budget ledger SHA-256 mismatch against section manifest")
    ledger_state = hosted_budget.reconstruct_ledger(
        ledger_path, profile["authorization"], profile["pricing"]
    )
    if (croot / "budget" / "state.json").is_file():
        saved_state = store.read_json(croot / "budget" / "state.json")
        for key in ("settled_usd", "estimated_settled_usd", "unresolved_usd", "remaining_spendable_usd", "request_count"):
            if saved_state.get(key) != ledger_state.get(key):
                _fail("replay.hosted", f"budget state.json mismatch on {key}")

    # 4. Replay every recorded unit: SSE streams, hosted context bytes, sandbox, deterministic scores, secrets
    replayed_units = 0
    config = store.read_json(sdir / "config.json")
    tasks_by_id = {t["id"]: t for t in fixture["tasks"]}
    replayed_scores: dict[str, list[dict]] = {}

    completed_idx = _completed_units(sdir)
    for uid in config["unit_ids"]:
        row = completed_idx.get(uid) or {}
        attempt_id = row.get("attempt_id") or "0001"
        edir = sdir / "evidence" / uid / attempt_id
        if not (edir / "score.json").is_file():
            _fail("replay.hosted", f"missing score.json for planned unit {uid!r}")
        saved_score = store.read_json(edir / "score.json")
        task = tasks_by_id[uid]

        # Canary/secret leak check across all JSON/text files in attempt dir
        for f in sorted(edir.iterdir()):
            if f.is_file() and f.suffix in (".json", ".jsonl", ".txt", ".raw"):
                hosted_policy.scan_for_secrets(
                    f.read_text(encoding="utf-8", errors="replace"),
                    field=f"evidence.{uid}.{f.name}",
                    canaries=canaries,
                )

        # Hosted practical-context byte-exact reconstruction
        if task["category"] == "context":
            prep_ev = store.read_json(edir / "preparation.json")
            prep_task = store.read_json(edir / "prepared-task.json")
            hosted_context.validate_hosted_context_preparation(task, prep_task, prep_ev)

        # SSE stream replay for any streaming exchange
        for sse_file in sorted(edir.glob("*sse-events.jsonl")):
            prefix = sse_file.name[: -len("sse-events.jsonl")]
            recs = [json.loads(l) for l in sse_file.read_text(encoding="utf-8").splitlines() if l.strip()]
            saved_timings = store.read_json(edir / f"{prefix}timings.json")
            replayed_sse = hosted_transport.replay_sse_events(
                recs,
                pricing=profile["pricing"],
                end_to_end_latency_s=saved_timings.get("end_to_end_latency_s"),
            )
            if not replayed_sse["ok"]:
                _fail("replay.hosted", f"SSE replay failed on {uid}/{sse_file.name}: {replayed_sse['error']}")
            saved_env = store.read_json(edir / f"{prefix}response.json")
            if replayed_sse["envelope"] != saved_env:
                _fail("replay.hosted", f"SSE reconstructed envelope mismatch on {uid}/{sse_file.name}")

        # Re-score deterministically from retained responses
        if saved_score.get("execution") == "VALID":
            if task["scorer"] == "multi_turn":
                env1 = store.read_json(edir / "turn-01-response.json")
                if env1["choices"][0].get("finish_reason") == "length":
                    recomputed = baseline.score_response(task, env1)
                else:
                    env2 = dict(store.read_json(edir / "response.json"))
                    env2["turn_1_content"] = env1["choices"][0]["message"].get("content") or ""
                    recomputed = baseline.score_response(task, env2)
            elif int(task.get("repetitions", 1)) > 1:
                reps = []
                rconds = []
                for idx in range(1, int(task["repetitions"]) + 1):
                    p = f"repeat-{idx:02d}-"
                    ex_m = store.read_json(edir / f"{p}exchange.json")
                    reps.append(store.read_json(edir / f"{p}response.json") if ex_m.get("ok") else {})
                    rconds.append({
                        "client_deadline_exhausted": ex_m.get("error_class") == "ambiguous_timeout",
                        "transport_error": None if ex_m.get("ok") else ex_m.get("error_class"),
                    })
                comp = dict(store.read_json(edir / "response.json"))
                comp["repeats"] = reps
                comp["repeat_conditions"] = rconds
                recomputed = baseline.score_response(task, comp)
            else:
                env = dict(store.read_json(edir / "response.json"))
                if task["scorer"] == "coding_sandbox":
                    sb = store.read_json(edir / "sandbox-execution.json")
                    sub = env["choices"][0]["message"].get("content") or ""
                    exp_sha = hashlib.sha256(sub.encode("utf-8")).hexdigest() if sub.strip() else None
                    if sb.get("submission_sha256") != exp_sha:
                        _fail("replay.hosted", f"sandbox submission digest mismatch on {uid}")
                    rec = sb["record"]
                    if rec.get("extracted") is not None and rec["extracted"] != sandbox.extract_code(sub):
                        _fail("replay.hosted", f"sandbox extraction mismatch on {uid}")
                    env["sandbox_execution"] = rec
                recomputed = baseline.score_response(task, env)

            for facet in ("outcome", "reason", "execution", "completion", "scoring", "limits"):
                if recomputed.get(facet) != saved_score.get(facet):
                    _fail("replay.hosted", f"score replay mismatch on {uid}.{facet}: {recomputed.get(facet)!r} != {saved_score.get(facet)!r}")
        replayed_scores[uid] = [saved_score]
        replayed_units += 1

    # 5. Reconstruct review-adjusted outcomes & compare with saved summary.json
    effective = _effective_hosted_scores(sdir, fixture, replayed_scores)
    summary = store.read_json(sdir / "summary.json")
    for uid, eff in effective.items():
        if (summary.get("units") or {}).get(uid, {}).get("outcome") != (eff or {}).get("outcome"):
            _fail("replay.hosted", f"effective post-review outcome mismatch for {uid!r}")

    return {
        "verified": True,
        "section": SECTION_NAME,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "manifest_sha256": policy.file_sha(mpath),
        "qualification_verified": qual_res["verified"],
        "units_replayed": replayed_units,
        "budget_settled_usd": ledger_state["settled_usd"],
        "budget_unresolved_usd": ledger_state["unresolved_usd"],
        "reproducibility_note": (
            "Offline replay verifies recorded evidence, stream assembly, context bytes, "
            "scoring, and accounting; it does not imply reproducibility of an opaque remote backend."
        ),
    }


def export_hosted_public(campaign_root: Path, *, canaries: tuple[str, ...] = ()) -> dict:
    """Build a public-safe overlay for a verified hosted campaign without mutating registries."""
    croot = Path(campaign_root)
    val = validate_hosted_campaign(croot, canaries=canaries)
    sdir = _section_dir(croot)
    summary = store.read_json(sdir / "summary.json")

    disposition = summary["publication_disposition"]
    if summary["evidence_kind"] == "SYNTHETIC_HOSTED_TEST":
        disposition = "NOT_FOR_PUBLICATION"
    elif disposition != "NOT_FOR_PUBLICATION":
        # Hosted foundations are prospective Development; hold public promotion until authorized.
        disposition = "NOT_FOR_PUBLICATION"

    profile = store.read_json(sdir / "profile.json")
    ctx_summary = summary.get("context_summary") or _summarize_context_observations(
        summary.get("context_observations") or {}, profile
    )
    fin = summary["financial"]
    prov_conf_avail = bool(fin.get("provider_confirmed_billing_available"))
    overlay = {
        "schema": "welp.hosted-public-export/1",
        "evaluation_family": hosted_policy.EVALUATION_FAMILY,
        "methodology": hosted_policy.METHODOLOGY_HOSTED_V1,
        "evidence_kind": summary["evidence_kind"],
        "disposition": disposition,
        "synthetic": summary["evidence_kind"] == "SYNTHETIC_HOSTED_TEST",
        "provider": summary["provider"],
        "model": {
            "model_key": summary["model"]["model_key"],
            "requested_model_id": summary["model"]["requested_model_id"],
            "exposed_revision": ((summary["model"].get("observed_identity") or {}).get("exposed_revision")),
            "advertised_context_tokens": summary["model"]["advertised_context_tokens"],
            "backend_properties": summary["model"]["backend_properties"],
        },
        "reasoning": summary["reasoning"],
        "evaluation_window": summary["evaluation_window"],
        "fixture_id": summary["fixture_id"],
        "fixture_sha256": summary["fixture_sha256"],
        "manifest_sha256": val["manifest_sha256"],
        "capability_totals": summary["capability_totals"],
        "performance_totals": summary["performance_totals"],
        "categories": summary["categories"],
        "context_summary": ctx_summary,
        "context_observations": summary["context_observations"],
        "api_performance": summary["api_performance"],
        "dispatch_accounting": summary.get("dispatch_accounting"),
        "token_usage": summary["token_usage"],
        "financial": {
            "currency": fin["currency"],
            "pricing_schedule_version": fin["pricing_schedule_version"],
            "pricing_effective_date": fin["pricing_effective_date"],
            "pricing_provenance": fin["pricing_provenance"],
            "reasoning_billing": fin["reasoning_billing"],
            "calculated_expenditure_usd": fin.get("calculated_expenditure_usd", fin["estimated_settled_usd"]),
            "calculated_expenditure_provenance": "DERIVED",
            "estimated_settled_usd": fin["estimated_settled_usd"],
            "provider_confirmed_usd": fin["provider_confirmed_usd"],
            "provider_confirmed_billing_available": prov_conf_avail,
            "provider_confirmed_billing_note": fin.get(
                "provider_confirmed_billing_note",
                "provider_confirmed_usd == 0 means no provider invoice confirmation was recorded, not zero consumption.",
            ),
            "unresolved_usd": fin["unresolved_usd"],
            "enforcement_bound_class": (
                (fin.get("protections") or {}).get("campaign_limit", {}).get("bound_class")
            ),
        },
        "advancement_eligibility": summary["advancement_eligibility"],
        "limitations_and_comparability": [
            "Evaluation family is Hosted API (hosted-baseline/1), independent from local Model/Core and Text Core.",
            "Hosted and local results must not be merged into a shared ranking or denominator.",
            "Backend hardware, weights, quantization, inference engine, and exact tokenizer are UNKNOWN unless verified.",
            "API timings are client-observed end-to-end metrics, not native GPU decode speed.",
            "No possession or local verification of remote model weights is implied.",
        ],
    }
    publication.public_safe(overlay)
    hosted_policy.scan_for_secrets(overlay, field="hosted_export", canaries=canaries)
    return overlay
