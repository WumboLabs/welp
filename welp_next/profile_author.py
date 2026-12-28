"""Concise operator deployment profile authoring and freezing.

Reuses existing runtime discovery helpers (`preflight._http_get_json`) and
profile validation (`policy.validate_profile`) to turn a short operator spec
(or a base profile/admission artifact plus small overrides) into a complete,
reproducible, schema-valid frozen deployment profile.

Does not add qualification layers or require live endpoint contact offline.
"""
import copy
from datetime import date
import json
from pathlib import Path
import re
from urllib.parse import urljoin

from . import policy, preflight

DEFAULT_METHODOLOGY = policy.METHODOLOGY_M6
DEFAULT_BUDGETS = {
    "max_tokens": 4096,
    "timeout_seconds": 180,
    "note": "Standard preselected Core token ceilings and deadlines.",
}
DEFAULT_SAMPLING = {
    "temperature": 0.2,
    "top_p": 0.95,
    "seed": 42,
}


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def _fill_file_binding(binding) -> None:
    """Populate missing sha256 (and bytes if requested) for a local {path} binding."""
    if not isinstance(binding, dict):
        return
    raw_path = binding.get("path")
    if not isinstance(raw_path, str) or not raw_path:
        return
    path = Path(raw_path)
    if not path.is_file():
        return
    if not binding.get("sha256"):
        binding["sha256"] = policy.file_sha(path)
    if "bytes" in binding and binding["bytes"] is None:
        binding["bytes"] = path.stat().st_size


def _hydrate_evidence_digests(profile: dict) -> None:
    """Compute missing SHA-256 digests for referenced local evidence files."""
    model = profile.get("model") or {}
    if isinstance(model, dict):
        art = model.get("artifact")
        if isinstance(art, dict) and art.get("path"):
            p = Path(art["path"])
            if p.is_file():
                if not art.get("sha256"):
                    art["sha256"] = policy.file_sha(p)
                if art.get("bytes") is None:
                    art["bytes"] = p.stat().st_size
        _fill_file_binding(model.get("tokenizer_chat_template"))
    deployment = profile.get("deployment") or {}
    if isinstance(deployment, dict):
        _fill_file_binding(deployment.get("adapter"))
        _fill_file_binding(deployment.get("bridge_config"))
    caps = profile.get("capabilities") or {}
    meter = caps.get("context_meter") if isinstance(caps, dict) else None
    if isinstance(meter, dict):
        _fill_file_binding(meter.get("adapter"))
        _fill_file_binding(meter.get("geometry_evidence"))
        _fill_file_binding(meter.get("deployment_identity"))
        for witness in meter.get("witnesses") or ():
            if isinstance(witness, dict):
                _fill_file_binding(witness.get("request"))
                _fill_file_binding(witness.get("response"))


def _probe_runtime(profile: dict) -> dict:
    """Optionally query /models and echo_path via preflight's HTTP helper to fill
    unpinned runtime identity and effective settings without overriding explicit
    operator values."""
    serve = (profile.get("runtime") or {}).get("serve") or {}
    endpoint = serve.get("endpoint")
    if not isinstance(endpoint, str) or not endpoint:
        raise policy.CheckError("profile.probe: runtime.serve.endpoint is required for --probe-endpoint")
    base = endpoint.rstrip("/")
    headers = preflight.runtime_headers(profile)
    discovered = {}

    _, models_body, _, _ = preflight._http_get_json(base + "/models", headers=headers)
    model_ids = [row.get("id") for row in (models_body.get("data") or [])
                 if isinstance(row, dict) and isinstance(row.get("id"), str)]
    if not serve.get("model_id") and len(model_ids) == 1:
        serve["model_id"] = model_ids[0]
    discovered["models"] = model_ids

    echo_path = serve.get("echo_path") or "/props"
    serve["echo_path"] = echo_path
    origin_relative = echo_path.startswith("/") and not echo_path.startswith("/v1/")
    echo_url = urljoin(base, echo_path) if origin_relative else base + echo_path
    _, echo_body, echo_sha, _ = preflight._http_get_json(echo_url, headers=headers)
    discovered["echo_path"] = echo_path
    discovered["echo_sha256"] = echo_sha

    runtime = profile.setdefault("runtime", {})
    engine = runtime.setdefault("engine", {})
    if isinstance(echo_body, dict):
        if not engine.get("version"):
            build = echo_body.get("build_info") or (echo_body.get("engine") or {}).get("version")
            if isinstance(build, str) and build:
                engine["version"] = build
        dgs = echo_body.get("default_generation_settings")
        if isinstance(dgs, dict):
            if not runtime.get("context_capacity") and isinstance(dgs.get("n_ctx"), int):
                runtime["context_capacity"] = dgs["n_ctx"]
            params = dgs.get("params") if isinstance(dgs.get("params"), dict) else dgs
            sampling = profile.setdefault("sampling", {})
            for dst, src in (
                ("temperature", "temperature"),
                ("top_p", "top_p"),
                ("top_k", "top_k"),
                ("min_p", "min_p"),
                ("repeat_penalty", "repeat_penalty"),
                ("presence_penalty", "presence_penalty"),
                ("seed", "seed"),
            ):
                if dst not in sampling and src in params:
                    sampling[dst] = params[src]
        elif isinstance(echo_body.get("sampling"), dict):
            sampling = profile.setdefault("sampling", {})
            for key, val in echo_body["sampling"].items():
                sampling.setdefault(key, val)
        if not runtime.get("context_capacity") and isinstance(echo_body.get("context_capacity"), int):
            runtime["context_capacity"] = echo_body["context_capacity"]
    return discovered


def freeze_profile(spec: dict, *, spec_dir: Path | None = None,
                   probe_endpoint: bool = False) -> tuple[dict, dict]:
    """Construct, validate, and return ``(frozen_profile, metadata)`` from a
    concise operator spec dictionary."""
    if not isinstance(spec, dict):
        raise policy.CheckError("profile.spec: JSON object required")

    profile: dict = {}
    base_ref = spec.get("base_profile")
    if base_ref is not None:
        base_path = Path(base_ref)
        if not base_path.is_absolute() and spec_dir is not None:
            base_path = (spec_dir / base_path).resolve()
        if not base_path.is_file():
            raise policy.CheckError(f"profile.base_profile: unreadable path {base_ref!r}")
        base_doc = json.loads(base_path.read_bytes())
        # Accept either a full profile JSON or a preflight/admission receipt carrying supplied_conditions.
        if isinstance(base_doc, dict) and "supplied_conditions" in base_doc and "schema_version" not in base_doc:
            profile = copy.deepcopy(base_doc["supplied_conditions"])
        elif isinstance(base_doc, dict):
            profile = copy.deepcopy(base_doc)
        else:
            raise policy.CheckError("profile.base_profile: JSON object required")

    # Apply explicit top-level overrides from spec (skipping author-only keys).
    author_only = {"base_profile", "methodology", "context_target", "endpoint", "model_id", "echo_path", "qualification_source"}
    overrides = {k: v for k, v in spec.items() if k not in author_only}
    profile = _deep_merge(profile, overrides)

    # Shorthand conveniences for concise operator specs.
    profile.setdefault("schema_version", 1)
    profile.setdefault("evidence_kind", "REAL_MODEL")
    methodology = spec.get("methodology") or (profile.get("framework") or {}).get("methodology") or DEFAULT_METHODOLOGY
    profile["framework"] = {
        "version": (profile.get("framework") or {}).get("version") or policy.FRAMEWORK_M2,
        "methodology": methodology,
    }
    profile.setdefault("coverage", {"requirement": "full"})
    profile.setdefault("reasoning", {"arm": "NOT_CONFIGURABLE", "controls": {}})
    profile.setdefault("budgets", copy.deepcopy(DEFAULT_BUDGETS))
    profile.setdefault("capabilities", {})

    # Shorthand endpoint/model_id/echo_path at top level.
    if any(k in spec for k in ("endpoint", "model_id", "echo_path")):
        serve = profile.setdefault("runtime", {}).setdefault("serve", {})
        if "endpoint" in spec:
            serve["endpoint"] = spec["endpoint"]
        if "model_id" in spec:
            serve["model_id"] = spec["model_id"]
        if "echo_path" in spec:
            serve["echo_path"] = spec["echo_path"]

    meta = {"probed": False}
    if probe_endpoint:
        meta["probed"] = True
        meta["discovery"] = _probe_runtime(profile)
    profile.setdefault("sampling", copy.deepcopy(DEFAULT_SAMPLING))
    qual_src = (
        spec.get("qualification_source")
        or (profile.get("sampling") or {}).get("qualification_source")
        or (profile.get("budgets") or {}).get("qualification_source")
        or (str(base_path) if base_ref is not None else None)
    )
    if qual_src:
        if isinstance(profile.get("sampling"), dict):
            profile["sampling"].setdefault("qualification_source", qual_src)
        if isinstance(profile.get("budgets"), dict):
            profile["budgets"].setdefault("qualification_source", qual_src)

    # Shorthand context_target or fallback to runtime.context_capacity.
    if "context_target" in spec:
        profile["context"] = {"target": spec["context_target"]}
    elif "context" not in profile:
        cap = (profile.get("runtime") or {}).get("context_capacity")
        if isinstance(cap, int):
            profile["context"] = {"target": cap}

    # Derive canonical profile_id when omitted.
    if not profile.get("profile_id"):
        model_key = (profile.get("model") or {}).get("model_key")
        backend = (profile.get("runtime") or {}).get("backend")
        arm = ((profile.get("reasoning") or {}).get("arm") or "NOT_CONFIGURABLE").lower().replace("_", "-")
        if isinstance(model_key, str) and model_key and isinstance(backend, str) and backend:
            backend_slug = re.sub(r"[^a-z0-9]+", "-", backend.lower()).strip("-") or "runtime"
            profile["profile_id"] = f"{model_key}-{backend_slug}-{arm}-{date.today().isoformat()}"

    # Re-derive campaign_root when spec overrides campaign_id without an explicit campaign_root.
    if "campaign_id" in spec and "campaign_root" not in spec:
        profile.pop("campaign_root", None)

    # Derive canonical campaign_root when omitted.
    if not profile.get("campaign_root") and profile.get("campaign_id"):
        cid = profile["campaign_id"]
        if profile.get("evidence_kind") == "REAL_MODEL":
            model_key = (profile.get("model") or {}).get("model_key")
            if model_key:
                profile["campaign_root"] = str(
                    preflight.WORKSPACE_ROOT / "research/model-evaluations"
                    / model_key / "campaign-groups" / cid
                )
        else:
            profile["campaign_root"] = str(policy.PROJECT_ROOT / "tmp" / cid)

    _hydrate_evidence_digests(profile)
    policy.validate_profile(profile, core_baseline=policy.is_versioned_core(profile) or policy.is_text_core(profile))
    meta["profile_sha256"] = policy.digest(profile)
    return profile, meta


def cli(args) -> dict:
    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_bytes())
    profile, meta = freeze_profile(
        spec, spec_dir=spec_path.parent, probe_endpoint=bool(args.probe_endpoint)
    )
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(profile, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return {
            "written": str(out_path),
            "profile_id": profile["profile_id"],
            "campaign_id": profile["campaign_id"],
            "methodology": profile["framework"]["methodology"],
            "profile_sha256": meta["profile_sha256"],
            "probed": meta["probed"],
        }
    return profile
