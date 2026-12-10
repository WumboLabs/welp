"""Scientific protocol admission, not host attestation.

The operating agent supplies model provenance and deployment conditions and owns
transport, GPU admission, monitoring and cleanup. WELP checks the scientific
configuration and current model-facing API. No subprocess, GPU or remote host
inspection occurs here. Historical observations remain verifiable in policy.
"""
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from urllib import error as urlerror
from urllib import request as urlrequest

from . import policy
from .policy import CheckError, validate_profile

PROJECT_ROOT = Path(__file__).resolve().parents[1]
WORKSPACE_ROOT = Path(os.environ.get("WELP_WORKSPACE_ROOT", PROJECT_ROOT.parent / "local-llm"))
GET_TIMEOUT_SECONDS = 10.0
MAX_BODY_BYTES = 1 << 20
USER_AGENT = f"{policy.FRAMEWORK} preflight"


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_profile(path, *, core_baseline=False, section="baseline"):
    try:
        profile = json.loads(Path(path).read_bytes())
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        raise CheckError(f"profile: cannot read JSON {path}: {exc}") from exc
    if core_baseline:
        profile = core_profile(profile, section)
    validate_profile(profile, core_baseline=core_baseline)
    if (section != "baseline" and profile["framework"]["methodology"] == policy.METHODOLOGY_M4
            and not (core_baseline and section in policy.ADVANCED_GATE_SECTIONS.values())):
        raise CheckError(f"methodology.scope: {policy.METHODOLOGY_M4} requires a Core execution route")
    return profile


def core_profile(profile, section="baseline"):
    """Resolve an omitted methodology at an ordinary Core entry point only."""
    if not isinstance(profile, dict):
        return profile
    framework = profile.get("framework", {})
    if not isinstance(framework, dict) or "methodology" in framework:
        return profile
    version, method = policy.FRAMEWORK_M2, policy.METHODOLOGY_M4
    root = profile.get("campaign_root")
    if isinstance(root, str) and Path(root).is_absolute():
        target = Path(root) / "sections" / section
        snapshots = (target / "run.json", target / "profile.json")
        if section != "baseline":
            snapshots += (Path(root) / "sections/baseline/run.json",)
        for path in snapshots:
            try:
                saved = json.loads(path.read_bytes())
                saved_framework = saved.get("profile", saved)["framework"]
                version, method = saved_framework["version"], saved_framework["methodology"]
                break
            except FileNotFoundError:
                continue
            except (OSError, AttributeError, KeyError, TypeError, ValueError) as exc:
                raise CheckError(f"recovery.profile: unreadable methodology pin: {path}") from exc
    return {**profile, "framework": {
        "version": version, **framework, "methodology": method}}


def _check(name, status, detail):
    return {"name": name, "status": status, "detail": detail, "timestamp": _now()}


def _fail_closed(evidence):
    failures = [c["name"] for c in evidence["checks"] if c["status"] == "FAIL"]
    evidence["ok"] = False
    exc = CheckError("preflight failed closed: " + ", ".join(failures), field=failures[0])
    exc.checks, exc.evidence = evidence["checks"], evidence
    raise exc


def offline(profile, *, core_baseline=False):
    validate_profile(profile, core_baseline=core_baseline)
    meter_defects = policy.meter_evidence_defects(profile)
    root = Path(profile["campaign_root"]).resolve()
    if profile["evidence_kind"] == "REAL_MODEL":
        expected = (WORKSPACE_ROOT / "research/model-evaluations" /
                    profile["model"]["model_key"] / "campaign-groups" / profile["campaign_id"])
        routed = root == expected.resolve()
    else:
        routed = root.is_relative_to((PROJECT_ROOT / "tmp").resolve()) and root != (PROJECT_ROOT / "tmp").resolve()
    parent = root
    while not parent.exists() and parent != parent.parent:
        parent = parent.parent
    usable = parent.is_dir() and os.access(parent, os.W_OK | os.X_OK)
    evidence = {"ok": True, "stage": "offline", "timestamp": _now(),
        "admission_version": policy.ADMISSION_VERSION,
        "profile_id": profile["profile_id"], "campaign_id": profile["campaign_id"],
        "model_key": profile["model"]["model_key"], "evidence_kind": profile["evidence_kind"],
        "framework": profile["framework"]["version"], "methodology": profile["framework"]["methodology"],
        "profile_revision": policy.digest(profile),
        "model_science_eligible": profile["evidence_kind"] == "REAL_MODEL",
        "contact": {"endpoint": False, "gpu": False},
        "checks": [_check("profile.schema", "PASS", {"scientific_configuration": policy.scientific_configuration(profile)}),
                   _check("campaign.routing", "PASS" if routed and usable else "FAIL", {"campaign_root": str(root), "writable": usable}),
                   _check("context.meter.evidence", "FAIL" if meter_defects else "PASS",
                          {"defects": meter_defects,
                           "declared": policy.context_meter_declaration(profile) is not None,
                           "label": "retained qualification: hashed original witnesses and "
                                    "geometry records verified offline; fresh runtime "
                                    "admission still required online before dispatch"})],
        "supplied_conditions": {key: profile[key] for key in ("model", "runtime", "hardware", "deployment", "qualification", "environment") if key in profile},
        "provenance_authority": "operating agent; not independently rehashed or machine-attested by WELP"}
    if not routed or not usable or meter_defects:
        _fail_closed(evidence)
    return evidence


class _HttpFailure(Exception):
    def __init__(self, name, detail):
        super().__init__(name)
        self.name, self.detail = name, detail


class _NoRedirect(urlrequest.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request, timeout):
    """No redirects or environment proxies for the configured private origin."""
    return urlrequest.build_opener(urlrequest.ProxyHandler({}), _NoRedirect).open(request, timeout=timeout)


def _http_get_json(url, data=None):
    req = urlrequest.Request(url, data=data, headers={"Accept": "application/json",
        "Content-Type": "application/json", "User-Agent": USER_AGENT})
    try:
        with open_request(req, GET_TIMEOUT_SECONDS) as response:
            status = response.status
            raw = response.read(MAX_BODY_BYTES + 1)
    except urlerror.HTTPError as exc:
        exc.close()
        raise _HttpFailure("endpoint.http", {"url": url, "status": exc.code}) from exc
    except (urlerror.URLError, OSError, TimeoutError) as exc:
        raise _HttpFailure("endpoint.unreachable", {"url": url, "error": str(exc)}) from exc
    if len(raw) > MAX_BODY_BYTES:
        raise _HttpFailure("endpoint.body_too_large", {"url": url})
    try:
        parsed = json.loads(raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise _HttpFailure("endpoint.body", {"url": url, "error": str(exc)}) from exc
    if not isinstance(parsed, dict):
        raise _HttpFailure("endpoint.body", {"url": url, "error": "JSON object required"})
    return status, parsed, hashlib.sha256(raw).hexdigest(), len(raw)


def online(profile, *, core_baseline=False, advanced_section=None, gate_sha256=None):
    evidence = offline(profile, core_baseline=core_baseline or advanced_section is not None)
    activation = None
    if policy.is_core_real_baseline(profile):
        def check_grant(**kwargs):
            if advanced_section is None:
                return policy.require_core_baseline_activation(profile, **kwargs)
            return policy.require_core_advanced_activation(profile, advanced_section, gate_sha256, **kwargs)
        activation = check_grant()
        if profile["framework"]["methodology"] == policy.METHODOLOGY_M4:
            from . import runner
            runner.verify_prospective_grant(activation, runner.dispatch_provenance(profile))
        evidence[policy.core_activation_key(advanced_section or "baseline")] = activation
    evidence["stage"] = "online"
    evidence["contact"]["endpoint"] = True
    base = profile["runtime"]["serve"]["endpoint"].rstrip("/")
    observed = {}
    def metadata(path, payload=None):
        if activation is not None:
            check_grant(expected=activation["sha256"])
        status, body, sha, size = _http_get_json(base + path, None if payload is None else policy.canonical(payload))
        observed[path] = {"status": status, "body": body, "raw_sha256": sha, "raw_bytes": size}
        return body
    try:
        models = metadata("/models")
        model_id = profile["runtime"]["serve"]["model_id"]
        ids = [row.get("id") for row in models.get("data", []) if isinstance(row, dict)]
        if model_id not in ids:
            raise _HttpFailure("endpoint.model", {"requested": model_id, "available": ids})
        raw = metadata(profile["runtime"]["serve"]["echo_path"])
        echo = {"admission_version": policy.ADMISSION_VERSION}
        declaration = policy.context_meter_declaration(profile)
        if declaration is not None:
            # Generic qualified-meter route, ANY engine (declaration first, so
            # even a declared llama.cpp deployment takes the model-native
            # reasoning route instead of the historical <think> suffix probe).
            # Fresh runtime admission: live meter probe plus LIVE REPLAY of
            # every retained qualification witness through the same two native
            # metadata routes — metadata only, no generation.
            probe = {"messages": [{"role": "user", "content": "WELP preflight template rendering only."}],
                     **profile["reasoning"]["controls"]}
            rendered = metadata("/apply-template", probe)
            tokens = metadata("/tokenize", {"content": rendered.get("prompt"), "add_special": True, "parse_special": True})
            repeat = metadata("/apply-template", probe)
            repeat_tokens = metadata("/tokenize", {"content": repeat.get("prompt"), "add_special": True, "parse_special": True})
            replay = []
            for witness in declaration.get("witnesses") or []:
                name = witness.get("name")
                try:
                    body = json.loads(Path((witness.get("request") or {}).get("path", "")).read_bytes())
                except (OSError, ValueError):
                    raise _HttpFailure("meter.witness.request", {"witness": name})
                if not isinstance(body, dict):
                    raise _HttpFailure("meter.witness.request", {"witness": name})
                witness_render = metadata("/apply-template", body)
                witness_tokens = metadata("/tokenize", {"content": witness_render.get("prompt"), "add_special": True, "parse_special": True})
                count = None
                if isinstance(witness_tokens, dict) and isinstance(witness_tokens.get("tokens"), list):
                    count = len(witness_tokens["tokens"])
                replay.append({"name": name,
                               "request_sha256": (witness.get("request") or {}).get("sha256"),
                               "render_request": body,
                               "render_response": witness_render,
                               "tokenize_request": {"content": witness_render.get("prompt"), "add_special": True, "parse_special": True},
                               "tokenize_response": witness_tokens,
                               "live_tokens": count})
            echo["configuration"] = raw
            echo["meter_probe"] = {
                "request": probe,
                "render_response": rendered,
                "tokenize_request": {"content": rendered.get("prompt"), "add_special": True, "parse_special": True},
                "tokenize_response": tokens,
                "repeat_render_response": repeat,
                "repeat_tokenize_request": {"content": repeat.get("prompt"), "add_special": True, "parse_special": True},
                "repeat_tokenize_response": repeat_tokens,
                "witness_replay": replay}
        elif profile["runtime"]["engine"]["name"] == "llama.cpp":
            probe = {"messages": [{"role": "user", "content": "WELP preflight template rendering only."}],
                     **profile["reasoning"]["controls"]}
            rendered = metadata("/apply-template", probe)
            tokens = metadata("/tokenize", {"content": rendered.get("prompt"), "add_special": True, "parse_special": True})
            echo.update(props=raw, template_probe={"request": probe, "response": rendered}, tokenizer_probe=tokens)
            contrast = profile["reasoning"].get("controls_contrast")
            if contrast is not None:
                # Recorded pair evidence for the prospective model-agnostic
                # reasoning gate: render the DECLARED contrast controls too,
                # metadata only; protocol_defects fails closed unless the two
                # renders differ (an ignoring server cannot pass).
                contrast_probe = {"messages": [{"role": "user", "content": "WELP preflight template rendering only."}],
                                  **contrast}
                contrast_rendered = metadata("/apply-template", contrast_probe)
                echo["contrast_probe"] = {"request": contrast_probe,
                                          "response": contrast_rendered}
        else:
            echo["configuration"] = raw
        evidence["echo"] = echo
        defects = policy.protocol_defects(profile, echo)
        evidence["checks"].append(_check("serve.protocol", "FAIL" if defects else "PASS", {"defects": defects}))
    except _HttpFailure as exc:
        evidence["checks"].append(_check(exc.name, "FAIL", exc.detail))
    evidence["admission"] = {"endpoint": base, "observations": observed, "timestamp": _now()}
    if any(c["status"] == "FAIL" for c in evidence["checks"]):
        _fail_closed(evidence)
    return evidence
