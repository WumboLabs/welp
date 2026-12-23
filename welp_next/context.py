"""Practical-context unit preparation and offline validation (M2 baseline).

Prepares the two frozen controlled-context families (Family A 1.3.0-draft,
Multi-Document 0.1.0-draft) under practical-context/3: Family A at
3072 / 4096 / 8192 and Multi-Document at 6144 / 8192 prompt tokens.
Validates observed construction offline, rigorously, before inference.

Schedule generations: ``practical-context/3`` (current) positions Family A
fact depths relative to the controlled content span of the same native
rendered stream — measured per deployment, model-agnostically, with no
template assumptions — because the 2026-11-27 Spark-X2.6-4B evidence showed
the /2 whole-stream anchoring is structurally unreachable when a
deployment's rendered lead-in alone exceeds the first fact's hard band.
Every frozen gate constant (required depths, preferred/hard bands,
occupancy 97–100 % on the complete rendered stream, seeds, attempt budget)
is unchanged, and historical ``practical-context/2`` evidence replays
unchanged through its frozen absolute-depth predicate. Multi-Document keeps
its frozen whole-stream placement contract in both generations.

Scientific honesty rules implemented here:
- No approximate word counts are ever presented as tokenized context: the
  construction uses a caller-supplied ``measure`` callback backed by the
  native /apply-template + /tokenize metadata (identical special-token
  behavior to inference), and every retained measurement lands in the
  construction evidence the runner saves.
- Construction geometry is hard-gated before inference: occupancy 97–100 %
  and per-fact/document placement error <= 0.5 pp; any failure aborts the
  context unit with a CheckError before a request exists.
- Seeds are FILLER-construction seeds only; the qualified inference sampling
  configuration is the profile's and is never touched here.
- Family A seeds are the fixture-authorized {42, 314159}; the multidocument
  fixture pins construction.seed=42 and no second seed is authorized — a
  second multidocument seed is infeasible by fixture, never silently skipped.
- Offline validation byte-reconstructs the final context from the recorded
  filler geometry and seed, re-derives depths/occupancy/placement from the
  recorded token evidence, and checks the question block byte-identity; /3
  Family A additionally re-derives the controlled-span boundaries from the
  retained head-probe and final native token streams.
Stdlib only (hashlib, json, math); raises welp_next.policy.CheckError.
"""
import hashlib
import http.client
import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request

from . import policy, preflight
from .scorers import context_family_a, context_multidocument

SCHEDULE_VERSION = "practical-context/3"
HISTORICAL_SCHEDULES = ("practical-context/2",)
SCHEDULE_TAG = "v" + SCHEDULE_VERSION.rsplit("/", 1)[1]
FAMILY_A_SEEDS = (42, 314159)
MULTIDOCUMENT_SEEDS = (42,)
FAMILIES = {
    "family_a": {
        "fixture": "fixtures/useful_context/family-a.json",
        "checkpoints": (3072, 4096, 8192),
        "seeds": FAMILY_A_SEEDS,
        "seed_rationale": "fixture seeds: [42, 314159] (authorized pair)",
    },
    "multidocument": {
        "fixture": "fixtures/useful_context/multidocument.json",
        "checkpoints": (6144, 8192),
        "seeds": MULTIDOCUMENT_SEEDS,
        "seed_rationale": ("fixture pins construction.seed=42; no second seed is "
                           "authorized by the frozen fixture"),
    },
}
_MEASURE_METHOD = "native_apply_template_tokenize"
_MARKER_PREFIX = " "  # legacy-frozen locate prefix for marker token probes
_TAIL_ANCHOR_KEY = "content_tail"  # /3 Family A controlled-span tail probe
_CONTENT_HEAD_KEY = "content_head"  # /3 Family A controlled-span head probe
_MEASURE_TIMEOUT_SECONDS = 30


def _post_json(profile: dict, path: str, payload: dict, *, deadline=None, same_origin=False):
    """One metadata POST to the qualified serving endpoint (no inference).

    /apply-template renders and /tokenize counts; both are native metadata
    paths with identical special-token behavior to inference. This runs at
    execution time only, never offline.
    """
    base = profile["runtime"]["serve"]["endpoint"].rstrip("/")
    url = urllib.parse.urljoin(base, path) if policy.meter_origin_relative(profile) else base + path
    body = policy.canonical(payload)
    headers = preflight.runtime_headers(profile)
    request = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json", **headers}, method="POST")
    timeout = _MEASURE_TIMEOUT_SECONDS if deadline is None else min(
        _MEASURE_TIMEOUT_SECONDS, deadline-time.monotonic())
    if timeout <= 0:
        raise TimeoutError("task deadline exhausted before native metadata")
    open_request = preflight.open_request if same_origin or headers else urllib.request.urlopen
    with open_request(request, timeout=timeout) as response:
        raw = response.read()
    if deadline is not None and time.monotonic() >= deadline:
        raise TimeoutError("task deadline exhausted during native metadata")
    return json.loads(raw.decode("utf-8"))


def _locate(ids: list, target: list) -> int:
    """Legacy-frozen marker location: first subsequence match of the marker
    token ids in the final rendered stream, tolerant of a tokenizer fusing
    the leading space (up to three dropped leading ids)."""
    width = len(target)
    for skip in range(min(3, width - 1) + 1):
        needle = target[skip:]
        if not needle:
            continue
        matches = [i for i in range(len(ids) - len(needle) + 1)
                   if ids[i:i + len(needle)] == needle]
        if len(matches) == 1:
            return matches[0] - skip
    raise policy.CheckError(
        "measure: marker token ids not found in the final rendered stream")


def measure_factory(profile: dict, messages: list, markers: dict, client=None,
                    probe_prefixes: dict | None = None, *, request=None):
    """Build the native measure callback and its retained identity metadata.

    ``messages`` is the task's frozen message list with the LAST user entry
    carrying the placeholder content; ``markers`` maps each construction
    marker (fact target / document id) to its offset-marker string.
    ``probe_prefixes`` optionally overrides the legacy-frozen ``" "``
    locate prefix per marker (the /3 Family A content-tail anchor is
    probed raw because the fixture's own newline precedes it in content).
    The returned measure(content) meters the native stream and returns
    (total_tokens, {marker: token_start}). Paired metering gets the full
    generation request with only the constructed content substituted.
    ``client`` optionally substitutes the legacy render/tokenize pair.

    measure_meta is bound to the profile HERE — engine identity, artifact
    sha-256 and template sha-256 are copied from the profile, so construction
    evidence can never claim a tokenizer the qualified deployment does not
    use. validate_construction re-checks that equality offline.
    """
    engine = profile["runtime"]["engine"]
    paired = policy.paired_meter(profile)
    if paired:
        def post(path, payload):
            return _post_json(profile, path, payload, same_origin=True)

        def tokenize(text, add_special=False):
            response = post("/tokenize", policy.meter_token_request(text, add_special=add_special))
            ids = policy.paired_token_ids(profile, response)
            if not ids:
                raise policy.CheckError("measure: native marker token IDs unavailable")
            return ids
    else:
        render, tokenize = client if client is not None else token_client(profile)
    prefix_ids = {name: tokenize((probe_prefixes or {}).get(name, _MARKER_PREFIX) + marker,
                                 add_special=False)
                  for name, marker in markers.items()}

    def measure(content: str):
        rendered_messages = [dict(m) for m in messages]
        rendered_messages[-1] = {**rendered_messages[-1], "content": content}
        if paired:
            observation = observe_prompt(profile, {**request, "messages": rendered_messages}, post)
            ids = policy.meter_observation_ids(profile, observation)
            if ids is None:
                raise policy.CheckError("measure: paired native prompt or token geometry unavailable")
        else:
            prompt = render(rendered_messages)
            ids = tokenize(prompt)
            observation = {
                "render_request": {"messages": rendered_messages, **profile["reasoning"]["controls"]},
                "render_response": {"prompt": prompt},
                "tokenize_request": policy.meter_token_request(prompt),
                "tokenize_response": {"tokens": ids}}
        offsets = {name: _locate(ids, target) for name, target in prefix_ids.items()}
        meta["final_measurement"] = {**observation, "marker_tokens": prefix_ids}
        return len(ids), offsets

    meta = {
        "method": policy.meter_contract(profile) if paired else _MEASURE_METHOD,
        "engine": f"{engine['name']}/{engine['version']}",
        "model_sha256": profile["model"]["artifact"]["sha256"],
        "template_sha256": profile["model"]["tokenizer_chat_template"]["sha256"],
        "apply_template_path": None if paired else "/apply-template",
        "tokenize_path": "/tokenize",
        "tokenize_add_special": not paired,
        "tokenize_parse_special": True,
        "marker_locate_prefix": _MARKER_PREFIX,
        "marker_probe_ids": dict(prefix_ids),
    }
    return measure, meta


def measure_factory_controlled(profile: dict, messages: list, client=None, *, request=None):
    """Build the practical-context/3 Family A controlled-span measure callback.

    Identical native metadata discipline as :func:`measure_factory` (the
    profile's reasoning controls ride along; /apply-template + /tokenize;
    marker ids located as exact single subsequence matches in the final
    stream), extended by the controlled-content-span measurement:

    - content HEAD: the first fact sentence's own text WITHOUT its terminal
      punctuation (mirroring the legacy marker probes, which carry no
      terminal punctuation) is located in the rendered stream. In the
      construction's head probe — where that sentence IS the content's
      first bytes — its located index is the first rendered token carrying
      controlled bytes, the true content boundary rather than a marker's
      earliest feasible offset. In attempt renders the same needle simply
      locates the sentence wherever it sits and is not used for gates.
    - content TAIL: the frozen question block's final line is located as
      the content-tail anchor; its located index plus its probe token
      length minus one is the last rendered token carrying controlled
      bytes.

    Every call returns the anchor's located index, probe length, head
    located index and full retained observation alongside the fact offsets,
    so the construction can normalize placement depths to the controlled
    span measured from the deployment's own renders.
    """
    facts = context_family_a._load_fixture()["construction"]["inserted_facts"]
    markers = {fact["target"]: fact["target"] for fact in facts}
    anchor = context_family_a.content_tail_anchor()
    head_probe_text = facts[0]["text"].rstrip(".")
    if not head_probe_text or head_probe_text == facts[0]["text"]:
        raise policy.CheckError(
            "measure: the content-head probe must strip exactly the fact "
            "sentence's terminal punctuation")
    measure, meta = measure_factory(
        profile, messages,
        {**markers, _TAIL_ANCHOR_KEY: anchor, _CONTENT_HEAD_KEY: head_probe_text},
        client=client, probe_prefixes={_TAIL_ANCHOR_KEY: "", _CONTENT_HEAD_KEY: " "}, request=request)
    prefix_ids = meta["marker_probe_ids"]
    anchor_ids = prefix_ids[_TAIL_ANCHOR_KEY]
    head_ids = prefix_ids[_CONTENT_HEAD_KEY]
    meta["span_measurement"] = {
        "basis": context_family_a.SPAN_BASIS,
        "content_head_probe": head_probe_text,
        "content_head_probe_token_ids": list(head_ids),
        "content_tail_anchor": anchor,
        "content_tail_anchor_token_ids": list(anchor_ids),
    }
    anchor_len = len(anchor_ids)

    def measure_controlled(content: str):
        total, offsets = measure(content)
        return (total, {name: offsets[name] for name in markers},
                offsets[_TAIL_ANCHOR_KEY], anchor_len,
                offsets[_CONTENT_HEAD_KEY], meta["final_measurement"])

    return measure_controlled, meta


def token_client(profile: dict):
    """The two native metadata callables (render, tokenize) for a profile.

    ``tokenize(text, add_special=True)`` mirrors the native /tokenize
    contract; marker prefix probes call it with add_special=False.
    """
    controls = profile["reasoning"]["controls"]

    def render(rendered_messages):
        return _post_json(profile, "/apply-template",
                          {"messages": rendered_messages, **controls})["prompt"]

    def tokenize(text, add_special=True):
        return _post_json(profile, "/tokenize",
                          {"content": text, "add_special": add_special, "parse_special": True})["tokens"]

    return render, tokenize


def observe_prompt(profile: dict, payload: dict, post, *, observation=None, strict=True):
    """Retain the paired response once, or the two legacy metadata exchanges."""
    if observation is None:
        observation = {"render_request": payload, "render_response": None,
                       "tokenize_request": None, "tokenize_response": None}
    rendered = observation["render_response"] = post(policy.meter_prompt_path(profile), payload)
    if not policy.paired_meter(profile) and isinstance(rendered, dict) and isinstance(rendered.get("prompt"), str):
        if not strict or (rendered["prompt"] and "error" not in rendered):
            token_request = observation["tokenize_request"] = policy.meter_token_request(rendered["prompt"])
            observation["tokenize_response"] = post("/tokenize", token_request)
    return observation


def measure_native_request(profile: dict, body: dict, *, deadline=None, exact=False,
                           before_metadata=None) -> dict:
    """Meter a native request without generation.

    Paired or exact metering sends the actual generation body. The legacy
    non-exact path retains its historical projection. Exact mode preserves
    partial evidence for fit-failure replay.
    """
    paired = policy.paired_meter(profile)
    if exact or paired:
        payload = body
    else:
        payload = {"messages": body["messages"], "add_generation_prompt": True,
                   **profile["reasoning"]["controls"]}
        for key in ("tools", "tool_choice"):
            if key in body:
                payload[key] = body[key]
    transport = {} if deadline is None else {"deadline": deadline}
    if exact or paired:
        transport["same_origin"] = True
    evidence = {"method": policy.meter_contract(profile) if paired else "native_apply_template_tokenize_with_tools",
                "request_sha256": policy.digest(body), "render_request": payload,
                "render_response": None, "tokenize_request": None,
                "tokenize_response": None, "input_tokens": None,
                "context_capacity": profile["runtime"]["context_capacity"]}

    def post(path, value):
        if before_metadata is not None:
            before_metadata(path, value, _MEASURE_TIMEOUT_SECONDS)
        return _post_json(profile, path, value, **transport)

    try:
        observe_prompt(profile, payload, post, observation=evidence, strict=exact)
    except (OSError, http.client.HTTPException, UnicodeDecodeError, json.JSONDecodeError) as exc:
        if exact:
            exc.native_measurement = evidence
            exc.native_stage = "tokenize" if evidence["tokenize_request"] is not None else "render"
        raise
    ids = policy.meter_observation_ids(profile, evidence)
    tokenized = evidence["tokenize_response"]
    if ids is None or (exact and (not ids or isinstance(tokenized, dict) and "error" in tokenized)):
        if exact:
            return evidence
        raise policy.CheckError("calibration.context: native token IDs unavailable")
    evidence["input_tokens"] = len(ids)
    return evidence


def _fixture_digest(relpath: str) -> str:
    return policy.file_sha(policy.PROJECT_ROOT / relpath)


def family_fixture(family: str) -> dict:
    """Load the frozen family fixture (single source of the question block)."""
    path = policy.PROJECT_ROOT / FAMILIES[family]["fixture"]
    return json.loads(path.read_text(encoding="utf-8"))


def question_block(family: str) -> str:
    fixture = family_fixture(family)
    return fixture["construction"]["question_block"]


def construct_context_unit(family: str, checkpoint_tokens: int, seed: int,
                           measure, max_attempts: int = 30) -> dict:
    """Run the current-schedule deterministic construction at one checkpoint.

    ``measure`` for Family A must be the practical-context/3 controlled-span
    callback from :func:`measure_factory_controlled` — it returns
    ``(total_tokens, {marker: token_start}, tail_index, anchor_len,
    observation)`` from the native /apply-template + /tokenize metadata
    path. The returned dict carries the final content and the full attempt
    ledger; geometry failures raise before any inference exists. The
    frozen /2 mechanism (``context_family_a.construct_family_a``) is
    retained for historical methodology and /2 evidence reproduction; new
    constructions always use the controlled-span placement.
    """
    if family == "family_a":
        return context_family_a.construct_family_a_controlled(
            checkpoint_tokens, seed, measure, max_attempts=max_attempts)
    if family == "multidocument":
        return context_multidocument.construct_multidocument(
            checkpoint_tokens, measure, max_attempts=max_attempts, seed=seed)
    raise policy.CheckError(f"unknown context family: {family!r}")


def _char_offsets(content: str, markers: list[str]) -> dict[str, int]:
    offsets = {}
    for marker in markers:
        count = content.count(marker)
        if count != 1:
            raise policy.CheckError(
                f"context marker {marker!r} appears {count} times in the constructed "
                "context (expected exactly once)")
        offsets[marker] = content.index(marker)
    return offsets


def _reconstruct_content(family: str, seed: int, filler_count: int,
                         positions: dict[str, int]) -> str:
    """Byte-exact offline rebuild of the constructed context.

    The constructions are pure functions of (seed, filler_count, positions):
    filler generation consumes random.Random(seed) in a fixed order and the
    frozen facts/documents are overlaid at the recorded slots. Recorded by
    prepare_task exactly so validate_preparation never needs a tokenizer.
    """
    import random

    if family == "family_a":
        fixture = context_family_a._load_fixture()
        construction = fixture["construction"]
        facts = construction["inserted_facts"]
        pool = construction["word_pool"]
        rng = random.Random(seed)
        words = [rng.choice(pool) for _ in range(filler_count)]
        for fact in facts:
            words[positions[fact["target"]]] = fact["text"]
        return " ".join(words) + "\n" + construction["question_block"]
    fixture = context_multidocument._load_fixture()
    construction = fixture["construction"]
    doc_targets = construction["documents"]
    doc_text = {d["id"]: f"[document: {d['id']}]\n{d['text']}" for d in fixture["documents"]}
    forbidden = construction.get("filler_forbidden_substrings", [])
    rng = random.Random(seed)
    templates = context_multidocument._MULTIDOC_FILLER_TEMPLATES
    filler = []
    for i in range(filler_count):
        template = templates[i % len(templates)]
        for _try in range(100):
            line = template.format(w=rng.randint(1, 16), n=rng.randint(100000, 999999),
                                   s=rng.randint(0, 9), t=rng.randint(0, 9),
                                   k=rng.randint(100, 999))
            if not any(bad in line for bad in forbidden):
                break
        else:
            raise policy.CheckError("offline filler reconstruction hit the forbidden redraw bound")
        filler.append(line)
    doc_at = {positions[d["id"]]: d["id"] for d in doc_targets}
    lines = []
    fill = iter(filler)
    for i in range(filler_count):
        if i in doc_at:
            lines.extend(doc_text[doc_at[i]].split("\n"))
        else:
            lines.append(next(fill))
    return "\n".join(lines) + "\n" + construction["question_block"]


def _markers(family: str) -> list[str]:
    if family == "family_a":
        return [f["target"] for f in
                context_family_a._load_fixture()["construction"]["inserted_facts"]]
    return [d["offset_marker"] for d in
            context_multidocument._load_fixture()["construction"]["documents"]]


def build_construction_evidence(family: str, checkpoint_tokens: int, seed: int,
                                result: dict, measure_meta: dict | None) -> dict:
    """Assemble the retained construction evidence for the runner to save."""
    spec = FAMILIES[family]
    content = result["content"]
    filler_key = "filler_words" if family == "family_a" else "filler_lines"
    if family == "family_a":
        positions = {fact["target"]: pos for fact, pos in zip(
            context_family_a._load_fixture()["construction"]["inserted_facts"],
            result["positions"])}
    else:
        positions = dict(result["slots"])
    final = result["attempts"][-1]
    token_offsets = {str(k): int(v) for k, v in result["token_offsets"].items()}
    depths = final["depths_pct"]
    evidence = {
        "kind": "constructed_context",
        "schedule": SCHEDULE_VERSION,
        "family": family,
        "fixture": spec["fixture"],
        "fixture_sha256": _fixture_digest(spec["fixture"]),
        "checkpoint_tokens": checkpoint_tokens,
        "usable_tokens": checkpoint_tokens,
        "seed": seed,
        "seed_scope": "filler-construction seed only; inference sampling remains "
                      "profile-defined and is never overridden",
        "max_attempts": len(result["attempts"]),
        "construction": {
            "reconstruction": {"filler_count": result[filler_key], "positions": positions},
            "filler_count": result[filler_key],
        },
        "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "content_bytes": len(content.encode("utf-8")),
        "char_offsets": _char_offsets(content, _markers(family)),
        "rendered_tokens": final["rendered_tokens"],
        "token_offsets": token_offsets,
        "depths_pct": depths,
        "occupancy_pct": final["occupancy_pct"],
        "placement": final["placement"],
        "attempts": result["attempts"],
        "gates": {
            "occupancy": {
                "value_pct": final["occupancy_pct"],
                "hard_pass": 97.0 <= final["occupancy_pct"] <= 100.0,
                "preferred": final["occupancy_pct"] >= 99.0,
                "hard_band": [97.0, 100.0],
            },
            "placement": final["placement"],
        },
    }
    if family == "family_a":
        # practical-context/3 placement basis: the controlled content span,
        # measured natively (see context_family_a.SPAN_DEFINITION) and
        # re-derivable offline from the retained head-probe and final token
        # streams.
        span = result["controlled_span"]
        probe = span["head_probe"]
        evidence["placement_basis"] = context_family_a.SPAN_BASIS
        evidence["controlled_span"] = {
            "basis": span["basis"],
            "lead_in_tokens": int(span["lead_in_tokens"]),
            "last_controlled_token": int(span["last_controlled_token"]),
            "span_tokens": int(span["span_tokens"]),
            "definition": span["definition"],
            "head_probe": {
                "content_sha256": probe["content_sha256"],
                "reconstruction": {"filler_count": probe["filler_count"],
                                   "positions": probe["positions"]},
                "total_tokens": int(probe["total_tokens"]),
                "tail_index": int(probe["tail_index"]),
                "anchor_len": int(probe["anchor_len"]),
                "observation": probe["observation"],
            },
        }
    meta = dict(measure_meta or {})
    meta.setdefault("method", _MEASURE_METHOD)
    evidence["measure_meta"] = meta
    return evidence


def validate_construction(profile: dict, original_task: dict, prepared_task: dict,
                          evidence: dict) -> None:
    """Rigorous offline validation of an observed context construction.

    Raises policy.CheckError on any defect; returns None when the prepared
    task is byte-justified by the evidence. No endpoint, no tokenizer.
    """
    name = "validate_preparation"
    if not isinstance(evidence, dict) or evidence.get("kind") != "constructed_context":
        raise policy.CheckError(f"{name}: evidence is not a constructed_context record")
    family = evidence.get("family")
    if family not in FAMILIES:
        raise policy.CheckError(f"{name}: unknown family {family!r}")
    spec = FAMILIES[family]
    checkpoint = evidence.get("checkpoint_tokens")
    checkpoints = spec["checkpoints"]
    schedule = evidence.get("schedule")
    if (checkpoint not in checkpoints or schedule not in (SCHEDULE_VERSION,) + HISTORICAL_SCHEDULES
            or original_task.get("context_schedule") != schedule):
        raise policy.CheckError(f"{name}: family/checkpoint/schedule outside the fixed "
                                f"{SCHEDULE_VERSION} schedule for {family}: {checkpoints}")
    # Frozen generations: /2 evidence replays under its recorded absolute
    # whole-stream depth predicate, byte-identically; /3 Family A evidence
    # carries the controlled-content-span basis. A generation mix (evidence
    # from one schedule pinned to a task of another) is a defect.
    historical = schedule == HISTORICAL_SCHEDULES[0]
    span_relative = family == "family_a" and not historical
    if (family != original_task.get("family") or
            checkpoint != original_task.get("context_checkpoint") or
            evidence.get("seed") != original_task.get("seed")):
        raise policy.CheckError(f"{name}: construction is not the pinned family/checkpoint/seed")
    if evidence.get("usable_tokens") != checkpoint:
        raise policy.CheckError(f"{name}: usable_tokens must equal the checkpoint target")
    seed = evidence.get("seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed not in spec["seeds"]:
        raise policy.CheckError(
            f"{name}: seed {seed!r} not authorized for {family} ({spec['seed_rationale']})")
    if evidence.get("seed_scope") is None:
        raise policy.CheckError(f"{name}: seed_scope must record the filler-only seed rule")
    if evidence.get("fixture") != spec["fixture"] or evidence.get("fixture_sha256") != \
            _fixture_digest(spec["fixture"]):
        raise policy.CheckError(f"{name}: fixture identity mismatch for {family}")

    meta = evidence.get("measure_meta") or {}
    paired = policy.paired_meter(profile)
    method = policy.meter_contract(profile) if paired else _MEASURE_METHOD
    if meta.get("method") != method:
        raise policy.CheckError(f"{name}: measure_meta.method must be {method}")
    if paired:
        from . import runner
        request_body = runner.request_body(profile, original_task)
    for field in ("engine", "model_sha256", "template_sha256"):
        value = meta.get(field)
        if not isinstance(value, str) or not value.strip():
            raise policy.CheckError(f"{name}: measure_meta.{field} missing — the retained "
                                    "tokenizer identity is mandatory evidence")
    for field in ("model_sha256", "template_sha256"):
        value = meta.get(field)
        if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise policy.CheckError(f"{name}: measure_meta.{field} is not a sha-256 hex digest")
    # The retained tokenizer identity must BE the qualified deployment's, not
    # merely well-formed: engine, artifact and template bind to the profile.
    engine = profile["runtime"]["engine"]
    expected_meta = {
        "engine": f"{engine['name']}/{engine['version']}",
        "model_sha256": profile["model"]["artifact"]["sha256"],
        "template_sha256": profile["model"]["tokenizer_chat_template"]["sha256"],
    }
    for field, expected in expected_meta.items():
        if meta.get(field) != expected:
            raise policy.CheckError(
                f"{name}: measure_meta.{field} does not match the qualified profile "
                f"(expected {expected!r}, got {meta.get(field)!r})")

    # Byte-exact offline reconstruction from (seed, filler_count, positions).
    reconstruction = (evidence.get("construction") or {}).get("reconstruction") or {}
    filler_count = reconstruction.get("filler_count")
    positions = reconstruction.get("positions")
    if not isinstance(filler_count, int) or filler_count < 1 or not isinstance(positions, dict):
        raise policy.CheckError(f"{name}: construction.reconstruction geometry missing")
    expected_content = _reconstruct_content(family, seed, filler_count, positions)
    digest = hashlib.sha256(expected_content.encode("utf-8")).hexdigest()
    if digest != evidence.get("content_sha256"):
        raise policy.CheckError(f"{name}: evidence content_sha256 does not match the "
                                "deterministic offline reconstruction")
    prepared_content = _prepared_user_content(prepared_task)
    if hashlib.sha256(prepared_content.encode("utf-8")).hexdigest() != digest:
        raise policy.CheckError(f"{name}: prepared task content does not match the "
                                "validated construction bytes")
    if evidence.get("content_bytes") != len(prepared_content.encode("utf-8")):
        raise policy.CheckError(f"{name}: content_bytes mismatch")

    # Frozen question block byte-identity and single-occurrence markers.
    qb = question_block(family)
    if not prepared_content.endswith(qb):
        raise policy.CheckError(f"{name}: constructed context does not end with the frozen "
                                "question block byte-identically")
    for marker in _markers(family):
        count = prepared_content.count(marker)
        if count != 1:
            raise policy.CheckError(f"{name}: marker {marker!r} occurs {count} times "
                                    "(expected exactly once)")
    char_offsets = evidence.get("char_offsets") or {}
    if set(char_offsets) != set(_markers(family)):
        raise policy.CheckError(f"{name}: char_offsets inventory mismatch")
    for marker, offset in char_offsets.items():
        if not isinstance(offset, int) or prepared_content.index(marker) != offset:
            raise policy.CheckError(f"{name}: char offset for {marker!r} does not match "
                                    "the prepared content")

    # Geometry re-derivation from the recorded token evidence. Every recorded
    # numeric must be present and finite: a NaN/inf silently passes
    # difference comparisons, so finiteness is checked explicitly, first.
    def _finite(value, what):
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value):
            raise policy.CheckError(f"{name}: {what} must be a finite number, "
                                    f"got {value!r}")
        return value

    rendered = _finite(evidence.get("rendered_tokens"), "rendered_tokens")
    if not isinstance(rendered, int) or rendered <= 0:
        raise policy.CheckError(f"{name}: rendered_tokens must be a positive measured count")
    token_offsets = evidence.get("token_offsets") or {}
    marker_keys = (_markers(family) if family == "family_a" else
                   [d["id"] for d in context_multidocument._load_fixture()["construction"]["documents"]])
    if set(token_offsets) != set(marker_keys):
        raise policy.CheckError(f"{name}: token_offsets inventory mismatch")
    for marker, offset in token_offsets.items():
        _finite(offset, f"token offset for {marker!r}")
        if not isinstance(offset, int) or not 0 <= offset < rendered:
            raise policy.CheckError(f"{name}: token offset for {marker!r} outside the "
                                    "measured stream")
    if span_relative:
        # practical-context/3 Family A: re-derive the controlled content span
        # offline from the retained native token streams and normalize the
        # depths to it. The complete rendered stream remains the occupancy
        # basis; the depth numbers stay native token offsets of that stream.
        span = evidence.get("controlled_span") or {}
        if span.get("basis") != context_family_a.SPAN_BASIS:
            raise policy.CheckError(
                f"{name}: controlled_span.basis must be "
                f"{context_family_a.SPAN_BASIS!r} for the {schedule} schedule")
        if span.get("definition") != context_family_a.SPAN_DEFINITION:
            raise policy.CheckError(f"{name}: controlled_span.definition mismatch")
        lead_in = _finite(span.get("lead_in_tokens"), "controlled_span.lead_in_tokens")
        last_controlled = _finite(span.get("last_controlled_token"),
                                  "controlled_span.last_controlled_token")
        span_tokens = _finite(span.get("span_tokens"), "controlled_span.span_tokens")
        for value, what in ((lead_in, "lead_in"), (last_controlled, "last_controlled_token"),
                            (span_tokens, "span_tokens")):
            if not isinstance(value, int):
                raise policy.CheckError(f"{name}: controlled_span.{what} must be a "
                                        "measured integer token index")
        if not 0 <= lead_in < rendered or not lead_in <= last_controlled < rendered:
            raise policy.CheckError(f"{name}: controlled span bounds are outside the "
                                    "measured stream")
        if span_tokens != last_controlled - lead_in + 1:
            raise policy.CheckError(f"{name}: controlled_span.span_tokens inconsistent "
                                    "with the recorded boundaries")
        if any(offset < lead_in or offset > last_controlled
               for offset in token_offsets.values()):
            raise policy.CheckError(f"{name}: a fact marker sits outside the recorded "
                                    "controlled content span")
        anchor_text = (meta.get("span_measurement") or {}).get("content_tail_anchor")
        if anchor_text is None or not qb.endswith(anchor_text) or \
                qb.count(anchor_text) != 1 or \
                qb.rstrip("\n").splitlines()[-1] != anchor_text:
            raise policy.CheckError(f"{name}: the recorded content-tail anchor is not the "
                                    "frozen question block's unique final line")
        anchor_ids = (meta.get("span_measurement") or {}).get(
            "content_tail_anchor_token_ids")
        if (not isinstance(anchor_ids, list) or not anchor_ids
                or any(type(token) is not int or token < 0 for token in anchor_ids)):
            raise policy.CheckError(f"{name}: the content-tail anchor token ids are "
                                    "missing or malformed")
        head_text = (meta.get("span_measurement") or {}).get("content_head_probe")
        head_ids = (meta.get("span_measurement") or {}).get(
            "content_head_probe_token_ids")
        fixture_facts = context_family_a._load_fixture()["construction"]["inserted_facts"]
        if head_text != fixture_facts[0]["text"].rstrip("."):
            raise policy.CheckError(f"{name}: the recorded content-head probe is not the "
                                    "first fact sentence's text without its terminal "
                                    "punctuation")
        if (not isinstance(head_ids, list) or not head_ids
                or any(type(token) is not int or token < 0 for token in head_ids)):
            raise policy.CheckError(f"{name}: the content-head probe token ids are "
                                    "missing or malformed")
        # The last controlled token is the anchor's last id in the FINAL
        # retained stream: an exact subsequence match of the full probe —
        # including its final id — is required, so any fusion of the
        # content's final bytes with deployment suffix text fails closed.
        # The stream-level reproduction check runs on the final observation
        # below, where the retained final token stream is available.
        depths = context_family_a.controlled_depths_pct(
            token_offsets, lead_in, last_controlled)
    else:
        depths = {marker: 100.0 * offset / rendered for marker, offset in token_offsets.items()}
    recorded_depths = evidence.get("depths_pct") or {}
    if set(recorded_depths) != set(marker_keys):
        raise policy.CheckError(f"{name}: depths_pct inventory mismatch")
    for marker, value in depths.items():
        recorded = _finite(recorded_depths.get(marker), f"recorded depth for {marker!r}")
        if abs(recorded - value) > 1e-6:
            raise policy.CheckError(f"{name}: recorded depth for {marker!r} inconsistent with "
                                    "token offsets")
    occupancy = 100.0 * rendered / checkpoint
    recorded_occupancy = _finite(evidence.get("occupancy_pct"), "occupancy_pct")
    if abs(recorded_occupancy - occupancy) > 1e-6:
        raise policy.CheckError(f"{name}: recorded occupancy inconsistent with "
                                f"rendered_tokens/checkpoint ({occupancy:.3f}%)")
    if not 97.0 <= occupancy <= 100.0:
        raise policy.CheckError(f"{name}: occupancy {occupancy:.3f}% outside the hard band "
                                "[97, 100] — construction must abort before inference")
    if family == "family_a":
        placement = context_family_a.placement_preflight(depths)
    else:
        targets = {d["id"]: 100.0 * d["target_depth"] for d in
                   context_multidocument._load_fixture()["construction"]["documents"]}
        placement = context_multidocument._multidoc_placement(depths, targets)
    if not placement["pass"]:
        raise policy.CheckError(f"{name}: placement gate failed ({placement}) — construction "
                                "must abort before inference")
    recorded_placement = evidence.get("placement") or {}
    recorded_error = _finite(recorded_placement.get("max_error_pp"),
                             "recorded placement max_error_pp")
    if abs(recorded_error - placement["max_error_pp"]) > 1e-3:
        raise policy.CheckError(f"{name}: recorded placement error inconsistent with token "
                                "offsets")
    attempts = evidence.get("attempts")
    if not isinstance(attempts, list) or not attempts or \
            attempts[-1].get("rendered_tokens") != rendered:
        raise policy.CheckError(f"{name}: attempt ledger must be non-empty and end at the "
                                "rendered measurement")
    if span_relative:
        # The controlled span is a deployment property: its lead-in must be
        # identical in every attempt, and the final attempt must be the
        # recorded span and recorded depths.
        for index, attempt in enumerate(attempts):
            attempt_span = attempt.get("controlled_span") or {}
            if attempt_span.get("lead_in_tokens") != lead_in:
                raise policy.CheckError(f"{name}: attempt {index} controlled-span "
                                        "lead-in differs from the measured lead-in")
            if not isinstance(attempt_span.get("span_tokens"), int) or \
                    not isinstance(attempt_span.get("last_controlled_token"), int):
                raise policy.CheckError(f"{name}: attempt {index} lacks its measured "
                                        "controlled-span geometry")
        final_span = attempts[-1].get("controlled_span") or {}
        if final_span.get("span_tokens") != span_tokens or \
                final_span.get("last_controlled_token") != last_controlled:
            raise policy.CheckError(f"{name}: the final attempt's controlled span differs "
                                    "from the recorded evidence span")
        if attempts[-1].get("depths_pct") != recorded_depths:
            raise policy.CheckError(f"{name}: the final attempt's depths differ from the "
                                    "recorded depths_pct")
        # Head probe: offline byte-reconstruction of the probe content and
        # re-derivation of the lead-in from its retained native stream.
        probe = span.get("head_probe") or {}
        probe_reconstruction = probe.get("reconstruction") or {}
        probe_positions = probe_reconstruction.get("positions")
        probe_filler = probe_reconstruction.get("filler_count")
        if not isinstance(probe_filler, int) or probe_filler < 1 or \
                not isinstance(probe_positions, dict):
            raise policy.CheckError(f"{name}: controlled_span.head_probe reconstruction "
                                    "geometry missing")
        expected_probe = _reconstruct_content(family, seed, probe_filler, probe_positions)
        if hashlib.sha256(expected_probe.encode("utf-8")).hexdigest() != \
                probe.get("content_sha256"):
            raise policy.CheckError(f"{name}: the head-probe content does not reproduce "
                                    "from its recorded reconstruction")
        # The probe geometry is a pure function of the seed: the recorded
        # positions must be the frozen initial positions with the first fact
        # moved to the first word — deterministically checked, never trusted.
        probe_facts = context_family_a._load_fixture()["construction"]["inserted_facts"]
        expected_probe_positions = {
            fact["target"]: max(0, min(probe_filler - 1, int(fact["depth"] * probe_filler)))
            for fact in probe_facts}
        expected_probe_positions[probe_facts[0]["target"]] = 0
        if probe_positions != expected_probe_positions:
            raise policy.CheckError(f"{name}: the head-probe positions are not the frozen "
                                    "initial geometry with the first fact at word 0")
        probe_observation = probe.get("observation") or {}
        probe_messages = [dict(m) for m in original_task.get("messages") or []]
        if not probe_messages:
            raise policy.CheckError(f"{name}: head-probe render request missing messages")
        probe_messages[-1] = {**probe_messages[-1], "content": expected_probe}
        expected_probe_request = ({"messages": probe_messages, **profile["reasoning"]["controls"]}
                                  if not paired else {**request_body, "messages": probe_messages})
        probe_ids = policy.meter_observation_ids(profile, probe_observation)
        if (probe_observation.get("render_request") != expected_probe_request
                or probe_ids is None or len(probe_ids) != probe.get("total_tokens")):
            raise policy.CheckError(f"{name}: the head-probe native observation is missing "
                                    "or inconsistent")
        fact_probes = probe_observation.get("marker_tokens") or {}
        if not isinstance(fact_probes.get(_CONTENT_HEAD_KEY), list) or \
                _locate(probe_ids, fact_probes[_CONTENT_HEAD_KEY]) != lead_in:
            raise policy.CheckError(f"{name}: the measured content-boundary lead-in does "
                                    "not reproduce from the retained head-probe token "
                                    "stream")
        first_fact = marker_keys[0]
        first_fact_offset = next(offset for marker, offset in token_offsets.items()
                                 if marker == first_fact)
        if not lead_in <= first_fact_offset:
            raise policy.CheckError(f"{name}: the first fact marker sits before the "
                                    "measured content boundary")
        probe_tail = probe.get("tail_index")
        if not isinstance(probe_tail, int) or \
                not 0 <= probe_tail < len(probe_ids) or \
                _locate(probe_ids, anchor_ids) != probe_tail:
            raise policy.CheckError(f"{name}: the head-probe content-tail anchor does not "
                                    "reproduce from its retained token stream")
    gates = evidence.get("gates") or {}
    if not (gates.get("occupancy") or {}).get("hard_pass") or \
            not (gates.get("placement") or {}).get("pass"):
        raise policy.CheckError(f"{name}: recorded gates must both pass")

    # Prepared task identity: everything except the context message content
    # and the added construction block is byte-identical to the original.
    _validate_prepared_identity(original_task, prepared_task)
    construction_block = prepared_task.get("construction")
    if not isinstance(construction_block, dict):
        raise policy.CheckError(f"{name}: prepared context task must carry its construction "
                                "metadata block")
    expected_block = {"family": family, "checkpoint_tokens": checkpoint, "seed": seed,
                      "filler_count": filler_count, "rendered_tokens": rendered}
    if construction_block != expected_block:
        raise policy.CheckError(f"{name}: prepared construction metadata differs from observed geometry")
    observed = meta.get("final_measurement", {})
    ids = policy.meter_observation_ids(profile, observed)
    render_request = ({"messages": prepared_task["messages"], **profile["reasoning"]["controls"]}
                      if not paired else {**request_body, "messages": prepared_task["messages"]})
    if observed.get("render_request") != render_request or ids is None or len(ids) != rendered:
        raise policy.CheckError(f"{name}: original final rendered/tokenized observation missing or inconsistent")
    if paired and rendered + request_body["max_tokens"] > policy.usable_context_capacity(profile):
        raise policy.CheckError(f"{name}: native prompt plus fixed generation reserve exceeds usable capacity")
    targets = observed.get("marker_tokens", {})
    if span_relative:
        # The retained probes must cover every fact, the content-tail anchor
        # and the content-head probe; the anchor's last id IS the last
        # controlled token, so an exact full-probe match pins the span tail
        # against deployment suffix fusion.
        if set(targets) != set(marker_keys) | {_TAIL_ANCHOR_KEY, _CONTENT_HEAD_KEY}:
            raise policy.CheckError(f"{name}: token positions do not reproduce from saved token stream")
        if any(_locate(ids, targets[key]) != offset for key, offset in token_offsets.items()):
            raise policy.CheckError(f"{name}: token positions do not reproduce from saved token stream")
        if _locate(ids, targets[_TAIL_ANCHOR_KEY]) != last_controlled - len(targets[_TAIL_ANCHOR_KEY]) + 1 \
                or targets[_TAIL_ANCHOR_KEY] != anchor_ids:
            raise policy.CheckError(f"{name}: the content-tail anchor does not reproduce from "
                                    "the saved final token stream")
        if not isinstance(targets[_CONTENT_HEAD_KEY], list) or \
                targets[_CONTENT_HEAD_KEY] != head_ids or \
                not 0 <= _locate(ids, targets[_CONTENT_HEAD_KEY]) < rendered:
            raise policy.CheckError(f"{name}: the content-head probe does not reproduce from "
                                    "the saved final token stream")
    elif set(targets) != set(marker_keys) or any(
            _locate(ids, targets[key]) != offset for key, offset in token_offsets.items()):
        raise policy.CheckError(f"{name}: token positions do not reproduce from saved token stream")


def _prepared_user_content(prepared_task: dict) -> str:
    messages = (prepared_task or {}).get("messages")
    if not isinstance(messages, list) or not messages:
        raise policy.CheckError("validate_preparation: prepared task has no messages")
    last = messages[-1]
    if not isinstance(last, dict) or last.get("role") != "user" or not isinstance(
            last.get("content"), str):
        raise policy.CheckError("validate_preparation: prepared task must end with a user "
                                "string message")
    return last["content"]


def _validate_prepared_identity(original_task: dict, prepared_task: dict) -> None:
    for key, value in original_task.items():
        if key == "messages":
            continue
        if prepared_task.get(key) != value:
            raise policy.CheckError(
                f"validate_preparation: prepared task changed field {key!r} — only the "
                "context content and construction metadata may differ")
    extra = set(prepared_task) - set(original_task) - {"construction"}
    if extra:
        raise policy.CheckError(
            f"validate_preparation: prepared task added unexpected fields {sorted(extra)}")
    original_messages = original_task.get("messages") or []
    prepared_messages = prepared_task.get("messages") or []
    if len(original_messages) != len(prepared_messages):
        raise policy.CheckError("validate_preparation: message count changed")
    # Byte-exact message identity: ONLY the last message (the constructed
    # user content) may differ, and only in its content. System bytes and
    # every other message are preserved verbatim.
    for index, (orig, prep) in enumerate(zip(original_messages, prepared_messages)):
        if not isinstance(orig, dict) or not isinstance(prep, dict):
            raise policy.CheckError("validate_preparation: message shapes changed")
        is_last = index == len(original_messages) - 1
        if is_last:
            if (orig.get("role") != "user" or prep.get("role") != "user"
                    or set(prep) - set(orig)
                    or not isinstance(prep.get("content"), str)):
                raise policy.CheckError(
                    "validate_preparation: only the final user message content may "
                    "change for the constructed context")
            continue
        if orig != prep:
            raise policy.CheckError(
                f"validate_preparation: message {index} bytes changed — the system "
                "prompt and all non-final messages are preserved verbatim")
