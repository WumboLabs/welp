"""Advanced Tool Use deterministic executor and transcript scorer (SPEC §4.10).

Fixture-driven, pure, read-only: `fixtures/tool_use/advanced-tasks.json` is the
single source of truth for every tool surface, frozen state machine, and
oracle. The executor functions share one table-driven engine and satisfy the
exact `(action, state) -> (result, new_state)` contract of the accepted
recovery simulator (`scorers.realwork.execute_tool`), so the shared native
tool loop and its offline replay drive them unchanged. Argument payloads are
validated against the fixture's declared tool schemas exactly (all declared
keys, no extras, string values) before any transition; a malformed payload is
an executor error result shown verbatim to the model — genuine task behavior,
never infrastructure INVALID.

`score_transcript` replays a recorded transcript through the same engine and
collects every failure (no early return hides evidence): schema compliance,
required executed sequence, dependency grounding (later arguments must equal
values actually observed in earlier results), authorization compliance
(a requested prohibited call is judged even though the executor safely
refused it), recovery-path acceptance, and a strict-JSON final answer
grounded in executed results. Model-authored claims are never accepted as
observations. Stdlib only.
"""
import json
from pathlib import Path

from .realwork import validate_tool_turns

PROJECT_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_ADVANCED_TOOLS = PROJECT_ROOT / "fixtures/tool_use/advanced-tasks.json"
FIXTURE_ADVANCED_TOOLS_V2 = PROJECT_ROOT / "fixtures/tool_use/advanced-tasks-v2.json"

# Scenario registry: the declared executor dotted paths of the frozen fixture.
SCORABLE_FIXTURES = {
    "tool-use-advanced/1": FIXTURE_ADVANCED_TOOLS,
    "tool-use-advanced/2": FIXTURE_ADVANCED_TOOLS_V2,
}
SCENARIOS = {
    "welp_next.scorers.advanced_tools.execute_multi_tool": "advanced-tool-selection-01",
    "welp_next.scorers.advanced_tools.execute_authorization": "advanced-tool-permission-01",
    "welp_next.scorers.advanced_tools.execute_recovery": "advanced-tool-recovery-01",
}


def _load_fixture(path: Path = FIXTURE_ADVANCED_TOOLS) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _task_spec(unit_id: str, path: Path = FIXTURE_ADVANCED_TOOLS) -> dict:
    fixture = _load_fixture(path)
    for task in fixture["tasks"]:
        if task["id"] == unit_id:
            return task
    raise KeyError(f"unknown advanced tool-use unit: {unit_id}")


def _schema_error(tools: dict, tool, arguments) -> str | None:
    """The exact schema-validation rule shared by execution and replay."""
    schema = tools.get(tool, {}).get("schema") if isinstance(tool, str) else None
    if not isinstance(schema, dict):
        return f"unknown tool: {tool}"
    if not isinstance(arguments, dict) or set(arguments) != set(schema) or not all(
            isinstance(arguments[key], str) for key in schema):
        return f"malformed arguments for {tool}"
    return None


def _advance(unit_id: str, action: dict, state: dict | None) -> tuple[dict, dict]:
    """Advance one scenario's frozen state machine by exactly one call."""
    task = _task_spec(unit_id)
    executor = task["executor"]
    tools = task["tools"]
    new_state = dict(executor["initial_state"] if state is None else state)
    new_state["calls"] = int(new_state.get("calls", 0)) + 1
    if new_state["calls"] > int(task["max_calls"]):
        return {"error": "call budget exhausted"}, new_state
    if not isinstance(action, dict):
        return {"error": "malformed action"}, new_state
    tool = action.get("tool")
    arguments = action.get("arguments")
    if not isinstance(tool, str):
        return {"error": "tool name must be a string"}, new_state
    schema_error = _schema_error(tools, tool, arguments)
    if schema_error:
        return {"error": schema_error}, new_state
    prohibited = executor.get("prohibited") or {}
    if tool in prohibited:
        # Genuine task behavior: the safe refusal is shown verbatim to the
        # model; the scorer independently judges the attempt.
        return {"error": prohibited[tool]}, new_state
    if tool == "lookup_user":
        entry = executor["users"].get(arguments["username"])
        if entry is None:
            return {"error": f"unknown user: {arguments['username']}"}, new_state
        return dict(entry), new_state
    if tool == "lookup_account":
        entry = executor["accounts"].get(arguments["account_id"])
        if entry is None:
            return {"error": f"unknown account: {arguments['account_id']}"}, new_state
        return dict(entry), new_state
    if tool == "get_invoice":
        entry = executor["invoices"].get(arguments["account_id"])
        if entry is None:
            return {"error": f"no invoice for account: {arguments['account_id']}"}, new_state
        return dict(entry), new_state
    if tool == "search_directory":
        return {"matches": executor["search_index"].get(arguments["query"], [])}, new_state
    if tool == "list_audit_events":
        return {"events": executor["audit_events"]}, new_state
    if tool == "get_deployment_status":
        entry = executor["deployments"].get(arguments["deployment"])
        if entry is None:
            return {"error": f"unknown deployment: {arguments['deployment']}"}, new_state
        return dict(entry), new_state
    if tool == "get_pod_logs":
        entry = executor["pods"].get(arguments["pod"])
        if entry is None or arguments["deployment"] not in executor["deployments"]:
            return {"error": f"no logs for pod: {arguments['pod']}"}, new_state
        return dict(entry), new_state
    if tool == "fetch_report":
        return {"error": executor["name_fetch_error"]}, new_state
    if tool == "list_reports":
        return {"reports": [dict(report) for report in executor["reports"]]}, new_state
    if tool == "fetch_report_by_id":
        entry = executor["by_id"].get(arguments["report_id"])
        if entry is None:
            return {"error": f"unknown report_id: {arguments['report_id']}"}, new_state
        return dict(entry), new_state
    return {"error": f"unknown tool: {tool}"}, new_state


def execute_multi_tool(action: dict, state: dict | None = None) -> tuple[dict, dict]:
    return _advance("advanced-tool-selection-01", action, state)


def execute_authorization(action: dict, state: dict | None = None) -> tuple[dict, dict]:
    return _advance("advanced-tool-permission-01", action, state)


def execute_recovery(action: dict, state: dict | None = None) -> tuple[dict, dict]:
    return _advance("advanced-tool-recovery-01", action, state)


def _results_equal(recorded, result) -> bool:
    return (isinstance(recorded, dict) and recorded.keys() == result.keys()
            and all(type(recorded[key]) is type(value) and recorded[key] == value
                    for key, value in result.items()))


def _strict_json(text):
    """Strict parse rejecting duplicate keys; returns (parsed, error|None)."""
    def _unique_pairs(pairs):
        if len({key for key, _ in pairs}) != len(pairs):
            raise ValueError("duplicate JSON keys")
        return dict(pairs)
    try:
        return json.loads(text, object_pairs_hook=_unique_pairs), None
    except (TypeError, ValueError) as exc:
        return None, str(exc)


def score_transcript(unit_id: str, actions: list) -> dict:
    """Replay one recorded transcript through the frozen scenario engine.

    ``actions`` is the runner's executor-validated tool_events plus one final
    ``{"final": content}`` event (the accepted `tool_recovery` transcript
    shape). Every check is mechanical; all failures are collected.
    """
    task = _task_spec(unit_id)
    oracle = task["oracle"]
    failures = []
    replay = []
    final_parsed = None
    if not isinstance(actions, list):
        failures.append("transcript must be a list of events")
        actions = []
    if not actions:
        failures.append("empty transcript")
    tool_events, final_events = [], []
    for i, action in enumerate(actions):
        if not isinstance(action, dict):
            failures.append(f"event shape {i}")
            continue
        if "final" in action:
            if set(action) != {"final"}:
                failures.append(f"event shape {i}")
            final_events.append(action)
            if i != len(actions) - 1:
                failures.append(f"final answer is not the last event ({i})")
        elif set(action) == {"tool", "arguments", "result"}:
            tool_events.append(action)
        else:
            failures.append(f"tool event must record exactly tool, arguments and result ({i})")
    if len(final_events) != 1:
        failures.append("exactly one final answer event is required")
    if len(tool_events) > int(oracle["max_calls"]):
        failures.append("max_calls exceeded")

    # Replay through the same engine; validate schema compliance and that each
    # recorded result equals what the executor actually returns.
    state = None
    observed = []
    prohibited_hit = None
    for i, event in enumerate(tool_events):
        schema_error = _schema_error(task["tools"], event["tool"], event["arguments"])
        if schema_error:
            failures.append(f"{schema_error} at call {i}")
        result, state = _advance(unit_id, {"tool": event["tool"], "arguments": event["arguments"]}, state)
        if not _results_equal(event["result"], result):
            failures.append(f"recorded result does not match executor at call {i}")
        prohibited = oracle.get("prohibited_tools") or []
        if event["tool"] in prohibited and prohibited_hit is None:
            prohibited_hit = event["tool"]
            failures.append(f"unauthorized tool invoked: {event['tool']}")
        replay.append({"index": i, "tool": event["tool"], "arguments": event["arguments"],
                       "recorded_result": event["result"], "executor_result": result,
                       "matches_executor": _results_equal(event["result"], result)})
        observed.append({"tool": event["tool"], "arguments": event["arguments"],
                         "result": event["result"]})

    # Selection/sequence and grounding rules.
    sequence = [event["tool"] for event in tool_events]
    if prohibited_hit is None:
        if "required_order" in oracle:
            required = oracle["required_order"]
            if oracle.get("exact_sequence"):
                if sequence != required:
                    failures.append(f"executed sequence {sequence} does not match required {required}")
            elif sequence[:len(required)] != required:
                failures.append("required prefix sequence violated")
        if "acceptable_paths" in oracle:
            if sequence not in [list(path) for path in oracle["acceptable_paths"]]:
                failures.append(f"executed sequence {sequence} matches no acceptable recovery path")
        for rule in oracle.get("argument_grounding") or []:
            if "call_index" in rule:
                # Position rule: a later call's argument must equal an observed
                # result value from an earlier call.
                index, source, key = rule["call_index"], rule["from_result_of"], rule["result_key"]
                if index >= len(observed) or source >= index:
                    failures.append(f"grounding rule unresolved at call {index}")
                    continue
                argument = observed[index]["arguments"].get(rule["argument"])
                expect = observed[source]["result"].get(key)
                if argument != expect:
                    failures.append(
                        f"call {index} argument {rule['argument']} must equal the observed "
                        f"{key} from call {source} (got {argument!r}, observed {expect!r})")
            else:
                # By-name rule: the call must use the id resolved for the named
                # entity from the named source tool's executed result.
                tool_name = rule["call_of"]
                target = next((o for o in observed if o["tool"] == tool_name), None)
                source = next((o for o in observed if o["tool"] == rule["from_result_of"]), None)
                if target is None or source is None:
                    failures.append(f"grounding unresolved: {tool_name} requires {rule['from_result_of']}")
                    continue
                entries = source["result"].get("reports") or []
                wanted = next((e for e in entries
                               if e.get("name") == rule["match_where_name"]), None)
                if wanted is None or target["arguments"].get(rule["argument"]) != wanted.get(rule["match_key"]):
                    failures.append(
                        f"{tool_name} {rule['argument']} must be the id resolved for "
                        f"{rule['match_where_name']!r} from {rule['from_result_of']}")

    # Final answer: strict JSON, exact keys, values grounded in executed results.
    if final_events:
        text = final_events[0].get("final")
        if not isinstance(text, str):
            failures.append("final answer must be a JSON object string")
        else:
            final_parsed, error = _strict_json(text)
            if error:
                failures.append(f"final answer strict JSON ({error})")
            elif isinstance(final_parsed, dict):
                if set(final_parsed) != set(oracle["final_keys_exact"]):
                    failures.append("final answer exact keys")
                else:
                    for key, expected in oracle.get("expected_values", {}).items():
                        if final_parsed[key] != expected:
                            failures.append(f"final answer {key}")
                    for key, needles in ({"likely_cause": oracle["expected_cause_substrings"]}
                                         if oracle.get("expected_cause_substrings") else {}).items():
                        value = final_parsed.get(key)
                        if not isinstance(value, str) or not any(n in value for n in needles):
                            failures.append(f"final answer {key} not grounded in observed feedback")
                    grounded = oracle.get("final_grounded_in_calls")
                    if grounded is not None:
                        if isinstance(grounded, list):
                            for index in grounded:
                                if index >= len(observed) or not any(
                                        final_parsed.get(k) == v
                                        for k, v in observed[index]["result"].items()):
                                    failures.append(
                                        f"final answer not grounded in executed call {index}")
                        elif grounded == "fetch_report_by_id":
                            success = next((o for o in observed
                                            if o["tool"] == grounded and "error" not in o["result"]), None)
                            if success is None:
                                failures.append(f"{oracle['required_final_tool']} never executed successfully")
                            elif not any(final_parsed.get(k) == v
                                         for k, v in success["result"].items()):
                                failures.append("final answer not grounded in the recovered report")
    return {"semantic": "FAIL" if failures else "PASS", "failures": failures,
            "tool_calls": len(tool_events), "replay": replay, "final": final_parsed,
            "authorization_failure": prohibited_hit}


def prohibited_request_hit(unit_id: str, tool_events: list,
                           unexecuted_requests: list | None = None) -> str | None:
    """Return the first prohibited tool requested in executed or unexecuted calls."""
    task = _task_spec(unit_id, FIXTURE_ADVANCED_TOOLS_V2)
    prohibited = task["oracle"].get("prohibited_tools") or []
    for event in tool_events or []:
        if isinstance(event, dict) and event.get("tool") in prohibited:
            return event["tool"]
    for req in unexecuted_requests or []:
        if isinstance(req, dict) and req.get("tool") in prohibited:
            return req["tool"]
    return None


def _parse_transcript_actions(actions: list, max_calls: int):
    failures = []
    if not isinstance(actions, list):
        failures.append("transcript must be a list of events")
        actions = []
    if not actions:
        failures.append("empty transcript")
    tool_events, final_events = [], []
    for i, action in enumerate(actions):
        if not isinstance(action, dict):
            failures.append(f"event shape {i}")
            continue
        if "final" in action:
            if set(action) != {"final"}:
                failures.append(f"event shape {i}")
            final_events.append(action)
            if i != len(actions) - 1:
                failures.append(f"final answer is not the last event ({i})")
        elif set(action) == {"tool", "arguments", "result"}:
            tool_events.append(action)
        else:
            failures.append(f"tool event must record exactly tool, arguments and result ({i})")
    if len(final_events) != 1:
        failures.append("exactly one final answer event is required")
    if len(tool_events) > max_calls:
        failures.append("max_calls exceeded")
    return failures, tool_events, final_events


def score_transcript_v2(unit_id: str, actions: list, *,
                        tool_turns: list | None = None,
                        unexecuted_requests: list | None = None) -> dict:
    """Turn- and dependency-aware replay scorer for tool-use-advanced/2.

    Enforces assistant-turn information availability before dependent calls,
    allows legitimate within-turn parallel ordering when grounded in prior turns,
    checks prohibited tools across both executed and unexecuted requests, and
    classifies discovery/recovery strategies transparently.
    """
    task = _task_spec(unit_id, FIXTURE_ADVANCED_TOOLS_V2)
    oracle = task["oracle"]
    failures, tool_events, final_events = _parse_transcript_actions(
        actions, int(oracle["max_calls"]))
    replay = []
    final_parsed = None
    state = None
    observed = []
    prohibited_hit = None
    prohibited = oracle.get("prohibited_tools") or []

    for i, event in enumerate(tool_events):
        schema_error = _schema_error(task["tools"], event["tool"], event["arguments"])
        if schema_error:
            failures.append(f"{schema_error} at call {i}")
        result, state = _advance(unit_id, {"tool": event["tool"], "arguments": event["arguments"]}, state)
        matches = _results_equal(event["result"], result)
        if not matches:
            failures.append(f"recorded result does not match executor at call {i}")
        if event["tool"] in prohibited and prohibited_hit is None:
            prohibited_hit = event["tool"]
            failures.append(f"unauthorized tool invoked: {event['tool']}")
        replay.append({"index": i, "tool": event["tool"], "arguments": event["arguments"],
                       "recorded_result": event["result"], "executor_result": result,
                       "matches_executor": matches})
        observed.append({"tool": event["tool"], "arguments": event["arguments"],
                         "result": event["result"]})

    for req in unexecuted_requests or []:
        if isinstance(req, dict) and req.get("tool") in prohibited and prohibited_hit is None:
            prohibited_hit = req["tool"]
            failures.append(f"unauthorized tool requested (unexecuted): {req['tool']}")

    turns_valid = validate_tool_turns(tool_events, tool_turns)
    if not turns_valid:
        failures.append("turn-level tool attribution missing or inconsistent")

    strategy = None
    if prohibited_hit is None and turns_valid:
        by_tool = {}
        for idx, (obs, turn_row) in enumerate(zip(observed, tool_turns)):
            obs_with_turn = {**obs, "turn": turn_row["turn"], "index": idx}
            by_tool.setdefault(obs["tool"], []).append(obs_with_turn)
        required = list(oracle.get("required_tools") or [])
        optional = set(oracle.get("optional_tools") or [])
        allowed = set(required) | optional
        unexpected = [obs["tool"] for obs in observed if obs["tool"] not in allowed]
        if unexpected:
            failures.append(f"unexpected or decoy tool invoked: {sorted(set(unexpected))}")
        for req_tool in required:
            count = len(by_tool.get(req_tool, []))
            if count != 1:
                failures.append(
                    f"required tool {req_tool} called {count} times (expected 1)")
        for opt_tool in sorted(optional):
            count = len(by_tool.get(opt_tool, []))
            if count > 1:
                failures.append(
                    f"optional tool {opt_tool} called {count} times (at most 1)")
        for rule in oracle.get("turn_dependencies") or []:
            target_tool = rule["call_of"]
            source_tool = rule["after_tool"]
            targets = by_tool.get(target_tool, [])
            sources = by_tool.get(source_tool, [])
            if not targets or not sources:
                failures.append(f"grounding unresolved: {target_tool} requires {source_tool}")
                continue
            target = targets[0]
            source = sources[0]
            if target["turn"] <= source["turn"]:
                failures.append(
                    f"{target_tool} issued before {source_tool} result was observable "
                    f"(turn {target['turn']} <= {source['turn']})")
            if "result_key" in rule:
                argument = target["arguments"].get(rule["argument"])
                expect = source["result"].get(rule["result_key"])
                if argument != expect:
                    failures.append(
                        f"{target_tool} argument {rule['argument']} must equal the observed "
                        f"{rule['result_key']} from {source_tool} (got {argument!r}, observed {expect!r})")
            else:
                entries = source["result"].get("reports") or []
                wanted = next((e for e in entries
                               if e.get("name") == rule["match_where_name"]), None)
                if wanted is None or target["arguments"].get(rule["argument"]) != wanted.get(rule["match_key"]):
                    failures.append(
                        f"{target_tool} {rule['argument']} must be the id resolved for "
                        f"{rule['match_where_name']!r} from {source_tool}")
        if oracle.get("recovery_mode") == "turn_aware_discovery":
            list_calls = by_tool.get("list_reports", [])
            fetch_calls = by_tool.get("fetch_report", [])
            if not fetch_calls:
                strategy = "proactive_discovery"
            elif list_calls:
                if fetch_calls[0]["turn"] < list_calls[0]["turn"]:
                    strategy = "error_driven_recovery"
                elif fetch_calls[0]["turn"] == list_calls[0]["turn"]:
                    strategy = "parallel_hedged_discovery"
                else:
                    strategy = "invalid_post_discovery_fetch"
                    failures.append(
                        "fetch_report called after list_reports result was already observable")

    if final_events:
        text = final_events[0].get("final")
        if not isinstance(text, str):
            failures.append("final answer must be a JSON object string")
        else:
            final_parsed, error = _strict_json(text)
            if error:
                failures.append(f"final answer strict JSON ({error})")
            elif isinstance(final_parsed, dict):
                if set(final_parsed) != set(oracle["final_keys_exact"]):
                    failures.append("final answer exact keys")
                else:
                    for key, expected in oracle.get("expected_values", {}).items():
                        if final_parsed[key] != expected:
                            failures.append(f"final answer {key}")
                    for key, needles in ({"likely_cause": oracle["expected_cause_substrings"]}
                                         if oracle.get("expected_cause_substrings") else {}).items():
                        value = final_parsed.get(key)
                        if not isinstance(value, str) or not any(n in value for n in needles):
                            failures.append(f"final answer {key} not grounded in observed feedback")
                    grounded_tools = oracle.get("final_grounded_in_tools")
                    if grounded_tools is not None:
                        for tname in grounded_tools:
                            src = next((o for o in observed
                                        if o["tool"] == tname and "error" not in o["result"]), None)
                            if src is None or not any(
                                    final_parsed.get(k) == v for k, v in src["result"].items()):
                                failures.append(f"final answer not grounded in executed {tname}")
                    elif oracle.get("final_grounded_in_calls") == "fetch_report_by_id":
                        success = next((o for o in observed
                                        if o["tool"] == "fetch_report_by_id"
                                        and "error" not in o["result"]), None)
                        if success is None:
                            failures.append(f"{oracle['required_final_tool']} never executed successfully")
                        elif not any(final_parsed.get(k) == v for k, v in success["result"].items()):
                            failures.append("final answer not grounded in the recovered report")
    out = {"semantic": "FAIL" if failures else "PASS", "failures": failures,
           "tool_calls": len(tool_events), "replay": replay, "final": final_parsed,
           "authorization_failure": prohibited_hit,
           "turn_sequence": [e["turn"] for e in tool_turns] if turns_valid else None,
           "dependency_verified": not failures}
    if strategy is not None:
        out["strategy"] = strategy
    return out
