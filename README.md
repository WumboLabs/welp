# WELP — Deployment-scoped diagnostic evaluation

WELP is an eight-section, model/runtime/backend/GPU/host-independent framework
for evidence-backed evaluation of language models. It produces one
model-facing research record per evaluation: standardized, reproducible,
original-evidence-backed findings for text, coding, reasoning, tool-use, and
Agentic models. There are no cross-model leaderboards or rankings; comparisons
appear only where a section explicitly compares configurations for one model.
`SPEC.md` is the authoritative scientific specification.

WELP v1.0 was HUMAN_ACCEPTED on 2026-11-11 after end-to-end validation with three
diverse real-model families and is published as `WumboLabs/welp` tag `v1.0.0`.
This is the **v1.7.5 maintenance candidate**, subject to release qualification and owner approval. It defaults new Core campaigns to
`model-baseline/4`; `/2` and `/3` remain explicitly selectable and historical
campaigns retain their pinned method. WELP produces reproducible findings
for a tested deployment, not comprehensive measures or rankings of general
model capability. Software versions, scientific methodology versions and
exact fixtures are distinct. See [scientific scope and roadmap](SPEC.md#121-scientific-development-roadmap-after-v150),
[publication policy](docs/publication.md) and [release validation](docs/release-validation.md).

Admission depends on the qualified deployment's actual tokenizer, template
and protocol, not the model family. Model agnosticism is not universal
runtime compatibility. Integration failures are not model failures.
Results are deployment-specific; valid negatives and budget limits are
first-class findings. This release authorizes no model campaign.

New Advanced Tool Use exchanges require the exact native prompt plus the
unchanged completion reserve to fit the qualified slot before dispatch.
Insufficient context or an unavailable meter is a technical disposition, not
a scored failure; sealed historical runs retain their recorded verifier.

## Paired native metering and authenticated runtimes

An eligible profile can select `capabilities.context_meter.contract:
"context-meter-paired/1"` with an integer `context_margin`. The serving
endpoint's `POST /tokenize` takes the OpenAI chat request and returns its
native `prompt`, `tokens`, `count`, `max_model_len`, `context_slack`, and
`remaining_context_tokens`. WELP uses those exact IDs, not a retokenization of
the displayed prompt. Raw marker probes send `content`, `add_special: false`,
and `parse_special: true` to the same route. The verified margin is subtracted
from native capacity without changing the completion reserve. The existing
two-route `context-meter/1` contract and historical replay remain supported.

For bearer authentication set `runtime.serve.auth` to `bearer-env` and supply
`WELP_RUNTIME_BEARER_TOKEN` in the process environment, not in a profile or
evidence. Authenticated requests use the configured loopback origin without
proxies or redirects. A paired profile can select
`runtime.serve.configuration: "native-properties"` and an origin-relative
`echo_path`, such as `/props`. WELP verifies the reported model alias and path,
template, context, sampler defaults, and presence of build information. Declare
native contrast controls when using configurable reasoning. The model artifact
digest and backend identity remain operator-established provenance.

## Text Core — explicit, full-coverage Baseline

Select ordinary Core `/4` to measure the native tool recovery contract. Select
`model-baseline-text/1` for a qualified text deployment or text-only scope:
set `framework.version` to `welp/1.0.0-alpha-m2`, `framework.methodology` to
the Text pin, and `coverage.requirement` to `full`. Omission still selects `/4`;
`/2` and `/3` remain explicitly selectable.

Text Core removes only `tool-recovery-01`. It keeps 58 capabilities and two
separate performance workloads, 65 response samples and 66 nominal
generations. Its two textual tool proxies do not measure native Tool Use.
Compare individual unchanged tasks only under compatible observed conditions,
not aggregate scores or scientific credit across methods.

Use the existing qualified `context-meter/1` (including the native llama.cpp
meter bridge where applicable), native text history, streaming, device-memory
observation and isolated Coding. A real Text profile declares
`capabilities.native_tools: false`, `text_history: true`, and `streaming: true`.
Bind the qualified render's exact `user` and `assistant` role prefixes in
`capabilities.context_meter.text_history_prefixes`. Retain an original native
stream witness with usage and timing. For configurable reasoning, declare
supported native controls and `controls_contrast`; when genuinely
`NOT_CONFIGURABLE`, use empty controls and no contrast.

Use ordinary `plan`, `run`, `status`, `resume`, `report`, and `validate`.
For new REAL_MODEL dispatch, add `core_authorization.text_contract:
"text-core/1"` and `methodology: "model-baseline-text/1"` to the existing
time-limited `campaign-provenance.json` scope. Use only `sections.baseline`,
with the `profile_revision` and Text `fixture_sha256` reported by `plan`.
Bind measured source and fixture inventories, the plan's
`dispatch_inventory_sha256`, and `resource_receipt_sha256` of
`resource-admission.json`. `limits` includes `generation_dispatches: 66`,
`response_samples: 65`, `extra_dispatches: 0`, and `pre_send_recoveries: 1`;
set `admission_metadata_requests` from `plan`, and bound
`admission_deadline_seconds`, `max_owned_seconds`, and positive
`minimum_free_evidence_bytes`, `minimum_free_host_bytes`, `minimum_free_device_bytes`.
The resource receipt binds `campaign_id`, `profile_revision`, the profile's
`deployment.execution_host`, `deployment.inference_host`, and `hardware.device`
(as `execution_host`, `inference_host`, `device`), `admitted_utc` no later than
grant declaration, `expires_utc` covering expiry, and the actually admitted
`free_evidence_bytes`, `free_host_bytes`, `free_device_bytes`. The operator
owns platform safety and physical resource admission; scientific metadata does
not attest a GPU. Supported Text is not permission to run inference.

The original live grant must remain valid and unchanged. Resume at most one
confirmed pre-send interruption under it, never a possible dispatch. Older
private qualifications are not resumed or accepted through the supported
route; use their exact retained validator roots for offline reconstruction.

Only prospective replay-verified REAL_MODEL Text campaigns can enter the
[scientific acceptance and publication process](docs/publication.md#text-core).
Software tests and private qualifications stay private. Text is Baseline only:
no official witness, Advanced (including exploratory reuse), scored Agentic,
or transfer of acceptance. Text does not supply canonical release credit.

This candidate does not authorize a model campaign or establish scientific
validity, deployment compatibility, publication or release readiness.

## Sections

Eight scientific sections, independently finalized and reported:

- **Model/Core baseline** (`baseline`) — the standardized reliability, coding,
  reasoning, context and real-work inventory; the anchor for advancement.
- **Advanced Coding** (`coding`) — predefined fixed eligibility, frozen tasks
  and budgets.
- **Advanced Reasoning** (`advanced-reasoning`)
- **Advanced Long Context** (`advanced-long-context`)
- **Advanced Tool Use** (`advanced-tool-use`)
- **HelicopterBench** (`helicopterbench`) — objective playable-game benchmark
  with frozen mechanical scoring; the prospective `helicopterbench/3`
  methodology adds a true 100-point rubric and an independent attributed
  human playtesting review channel (the default remains the frozen `/2`;
  historical /1 and /2 campaigns are never rescored). Owner decision
  (2026-11-11, `DEFERRED_BY_OWNER`): excluded from routine evaluation
  scheduling; the existing explicit `--section helicopterbench` selection
  remains for separately authorized experimental campaigns, with no new
  flag. A deferral is a scheduling decision, never a reclassification: all
  /1 /2 /3 methods, scores, games, manifests, human reviews and gameplay
  videos are preserved verbatim. Future direction (owner-directed, no
  implementation now): separate **Build** and **Play** capabilities with
  independent eligibility and scoring; no combined Build+Play total is
  authorized.
- **Runtime Performance** (`runtime-performance`) — measured serving
  conditions (tokens/s, latency, boundary memory), always reported separately
  from quality and never mixed into scoring.
- **Agentic** (`agentic-readiness`, `agentic`) — offline readiness plus the
  campaign-gated authentic scored route; Agentic findings are independent of
  Model findings and never averaged with them.

Non-scored `diagnostic` and `calibration` sections support deployment
diagnostics and fixed calibration pairs.

## Requirements

- Python **3.11+** (only the standard library; no third-party packages).
- Optional external tools, only for the sections that use them:
  - `bwrap` (bubblewrap) — isolated execution probes for coding/Agentic
    sandbox checks and the HelicopterBench /3 human play session;
  - a Chromium-family browser — independent HelicopterBench artifact
    verification and the /3 human play session;
  - a live Wayland display — interactive /3 play sessions only (no X11
    fallback; missing isolation/display prerequisites fail closed);
  - `ffprobe` (FFmpeg) — verify captured H.264 MP4 publication assets;
  - `nvidia-smi` — optional NVIDIA GPU/environment observations;
  - `amd-smi` — optional AMD GPU/environment observations (device-wide
    boundary samples; never process allocations or true peaks);
  - a qualified OpenAI-compatible serving endpoint (e.g. `llama-server`) for
    `REAL_MODEL` measurements.

Download and extract a [source release](https://github.com/WumboLabs/welp/releases)
or clone the repository and check out a release tag. Run the commands below
from that source directory. There is no package installation or build step.
WELP does not install or supervise any background service.

## Layout

```
welp_next/    framework library and CLI implementation
fixtures/     frozen scientific fixtures (tasks, corpora, oracles)
tests/        behavioral test suite (software validation, no model calls)
docs/         publication contract
SPEC.md       scientific specification: methodology, limits, evidence rules
```

## CLI

The evaluation CLI emits JSON (`--json` selects compact output) and
fails closed with a `BLOCKED` record on failed scientific admission.

```
python3 -m welp_next plan   --profile PROFILE.json --section baseline
python3 -m welp_next run    --profile PROFILE.json --section baseline
python3 -m welp_next status --campaign CAMPAIGN --section baseline
python3 -m welp_next resume --campaign CAMPAIGN --profile PROFILE.json
python3 -m welp_next report --campaign CAMPAIGN --section baseline
python3 -m welp_next validate --campaign CAMPAIGN [--section SECTION]
python3 -m welp_next validate --campaign CAMPAIGN --campaign ANOTHER_CAMPAIGN
```

- `plan` checks the qualified deployment profile (§3 of SPEC) and freezes the
  section plan; `run` executes it with preflight fail-closed admission,
  original-evidence recording, append-only manifests and interruption/resume
  integrity; `report` renders the section report and finalizes the section;
  `validate` is the lean release validator: it replays finalized campaigns
  from original evidence (manifest verification, attempt reconstruction,
  lifecycle and activation predicates) without any inference.
- Agentic sections run offline against fixed SOFTWARE_TEST configurations via
  `--agentic-config`; the authentic scored route activates only from a
  recorded campaign-bound activation file (`--scored`), never from a source
  flag.
- For `--section coding`, `--methodology coding-advanced/2` selects the new
  default for dispatch. The defective supplied target fails unchanged and
  the reference repair passes. Historical `coding-advanced/1` is retained
  for reconstruction, not retroactively replaced or selectable for new runs.
- `plan`/`run`/`resume` accept `--methodology helicopterbench/3` to select
  the prospective /3 scoring methodology for the helicopterbench section;
  the default remains the frozen `/2`. Methodology selections are
  section-specific.
- HelicopterBench /3 human review (`welp_next.heli_review`, SPEC §4.11.1) is
  a local, self-contained surface that never alters finalized automated
  evidence and never invents human answers:

  ```
  python3 -m welp_next heli-review --campaign CAMPAIGN status
  python3 -m welp_next heli-review --campaign CAMPAIGN prepare
  python3 -m welp_next heli-review --campaign CAMPAIGN play \
      [--browser BROWSER] [--timeout SECONDS] [--headless]
  python3 -m welp_next heli-review --campaign CAMPAIGN import --review REVIEW.json
  python3 -m welp_next heli-review --campaign CAMPAIGN reconcile --reconciliation RESOLUTION.json
  ```

  `prepare` writes a checklist-only document that cannot execute the game in
  an ordinary browser. `play` launches the exact SHA-256-bound game plus the
  checklist inside a disposable bubblewrap network namespace with only a
  fresh browser profile and the review-export directory writable — narrow
  Wayland socket only, no X11 fallback; missing bubblewrap, browser or
  display prerequisites fail closed. `import` binds an attributed human
  reviewer's 14 answers to the exact game/automation bytes (superseding an
  unfinished draft preserves the original bytes; a finalized review is
  immutable); `reconcile` appends explicit evidence-backed resolutions for
  material disagreements; `status` reports open differences and the
  acceptance gate. Unanswered items stay unresolved — a running earned-points
  total is never a final score. These commands authorize no inference and no
  publication.
- Publication export (offline, no network):
  `python3 -m welp_next.publication CAMPAIGN DEST
  [--acceptance RECEIPT.json --review-source DECISION_SOURCE]` — see
  `docs/publication.md`.

`tests/support.py` builds valid SOFTWARE_TEST profiles and a counting
synthetic OpenAI-compatible endpoint, so the whole workflow can be exercised
without any model: see the test suite for complete worked examples.

### Ordinary Core methodology

WELP v1.6.0 defaults to `model-baseline/4` for new Core campaigns whose
profile omits `framework.methodology`. Explicit `model-baseline/2` and `/3`
profiles remain supported. `plan` reports the resolved methodology, fixture
and profile revision. `run` and `resume` retain an existing campaign's pin;
an explicit conflicting profile is rejected, never migrated. Software release,
methodology version and exact scientific fixture are separate identities.

Obtain ordinary operator authorization before any `REAL_MODEL` dispatch.
For new `/3` or `/4` work, record the scope **in the existing**
`campaign-provenance.json`: `declared_utc` is the inclusive authorization
start and `core_authorization.expires_utc` is the exclusive expiry. Both
are timezone-aware ISO-8601 values. For example, the added record member is:

```json
{
  "core_authorization": {
    "expires_utc": "2026-12-10T12:00:00+00:00",
    "sections": {
      "baseline": {"profile_revision": "<exact digest from plan>"}
    }
  }
}
```

For `/4`, the ordinary authorization additionally binds `core_authorization.implementation`
with exact `source` and `fixtures` inventory digests and `fixture_sha256`
for the assembled scientific fixture. Derive these from the final package;
do not transplant a historical campaign pin.

Authorize an eligible Advanced section by its exact section key, profile
revision and `gate_sha256` (the canonical SHA-256 of the plan's `gate`).
This is the same campaign authorization, not another file or automatic
permission. Current scope is checked before admission and before sending
each durable intent. Remove or revise the authorization to revoke it;
an already sent request is not cancelled. Renew and resume with fresh
admission. Previously initialized qualification runs use their original
`core-baseline-opt-in/1` or `core-advanced-opt-in/1` path; retired grants do
not become active, and retained receipts remain replayable without a grant.

`capability-witness/2`, technical admission and scored Agentic restrictions
are unchanged. Cross-campaign Advanced profiles identify the source Baseline
and manifest with `deployment.reuse_baseline`; for an older Baseline build
use its exact trusted `WELP_BASELINE_REPLAY_ROOT`. For campaigns spanning
builds, select each [historical verifier](docs/release-validation.md#v172-maintenance-candidate)
explicitly. Section-only verification is not whole-campaign validation.
`validate --qualification`
qualifies the framework offline without granting model-result publication.
Ordinary `/3` and `/4` publication has the existing review and exact manifest gates;
the qualification cohort remains private.


## Qualified evaluation

Every measurement records a qualified deployment profile first: model
artifact identity (path/format/revision/SHA-256), runtime/engine identity and
context capacity, reasoning controls, fixed sampler and budgets with recorded
qualification sources, hardware and environment, plus required capability
qualifications (native tool interface, rendered-token context meter, approved
isolated executor). `REAL_MODEL` campaigns route under the established
`research/model-evaluations/<model-key>/campaign-groups/<campaign-id>/`
convention; `SOFTWARE_TEST` work stays inside the project `tmp/` tree.
The evidence umbrella root defaults to the source checkout's sibling
`local-llm/` directory and can be pointed at any deployment location with
`WELP_WORKSPACE_ROOT=/absolute/umbrella`; it is never the source directory
itself, and the required routing under the selected root is still enforced.
Methodology, budgets and scoring are fixed before measurement.

New `REAL_MODEL` dispatches require `campaign-provenance.json` at the campaign
root: `schema_version: 1`, the exact `campaign` ID, `operator`, `authorization`,
`reason`, ISO-8601 `declared_utc`, and `source_inventory` (null or an object
with `path` and `sha256`). Inherited profile authorization or inventory
hashes must match. A separate per-file measurement records local on-disk
source and fixtures and any incomplete or unreadable inventory. It does not
independently attest interpreter-loaded bytes or unavailable remote source,
and a declaration is not permission to run. Historical replay is unchanged.

Verify the model's original publisher and any conversion publisher, license,
immutable revision and expected per-file or per-shard SHA-256 before using it.
Measure against verified local artifact bytes and record identity and
quantization in the profile. A checksum computed from the local copy alone
does not establish its upstream identity. Do not distribute the weights
as release or evaluation evidence.

Qualified native deployments can declare `reasoning.controls_contrast`.
Admission checks for distinct native template renders; generation-time
reasoning behavior still requires deployment qualification (SPEC §3.3).
The current `practical-context/3` schedule places Family A markers within
controlled content at the original tolerances, while occupancy still covers
the complete native-rendered input. `practical-context/2` retains its
original whole-stream placement predicate for historical reconstruction.

### llama.cpp meter bridge

For a qualified native deployment that needs a WELP configuration echo,
run the canonical bridge on Linux:

```sh
python3 -m welp_next.llamacpp_meter_bridge CONFIG.json
```

Supply `listen` and `upstream` as IPv4 loopback `[host, port]` pairs,
and `model_alias`, `model_path`, `artifact_sha256`, `template_sha256`,
`backend`, `engine`, `sampling`, `reasoning` and `context_capacity` from the
qualified deployment. Use optional `echo_path` to override
`/welp-configuration`. Point the profile's endpoint and echo path at the
bridge. The echo checks native `/props`; it does not hash weights or replace
deployment qualification. Use this entry point rather than historical
campaign-local helper copies.

The bridge preserves native HTTP status, content type and JSON or SSE bodies,
including reasoning, usage and tool-call IDs. Closing the client connection
shuts down only that request's upstream connection, including before response
headers. A bridge upstream I/O timeout before headers returns HTTP 504;
a WELP client deadline is a separate observation. Detached streams and
half-closing a request while continuing to read are not supported.

Native task cancellation and slot reuse were demonstrated over direct
loopback HTTP with one slot on llama.cpp b12556 (Vulkan): after a nonstreaming
deadline and after an SSE disconnect, the next request obtained the slot and
returned native usage. This is cooperative runtime cancellation, not kernel
preemption or a latency guarantee. Qualify the behavior for the actual build
and transport, including whether intermediaries propagate closure.

## Outcomes, evidence and validation

Each work unit records one derived outcome from six facets (outcome, reason,
execution, completion, scoring, limits). Poor performance is a legitimate
scientific result: `FAIL`, `BUDGET_LIMITED`, `NOT_EVALUABLE`, invalid and
indeterminate findings are preserved verbatim — never re-rolled, regraded or
averaged. Every attempt keeps original request/response evidence under a
SHA-256 manifest; corrections are errata, never rewrites. Interruption is
recoverable attempt history, not an evaluated answer.

For blinded review, deliver only the anonymous transport from
`python3 -m welp_next.review export SECTION DEST`. Applicable context packets
include the pinned grading definitions; new judgments must attest
`context_definitions_sha256`. The attribution map stays private. Previously
sealed judgments remain replayable without the new attestation.

Software validation: `python3 -B -m unittest discover -s tests` runs the
behavioral suite (self-contained; it creates its own scratch space under
`tmp/` and skips optional evidence-dependent checks when that evidence is not
reachable). Release validation: `welp validate --campaign ...` verifies
finalized campaigns by reconstruction.

## Publication

Publication is a deterministic offline transformation, never an evaluation
step. A finalized campaign exports with its existing visibility disposition;
held or unreviewed records cannot enter the website consumer. A separately
recorded, evidence-bound `HUMAN_ACCEPTED` scientific review receipt
(`welp-scientific-acceptance/1`) — bound to the exact campaign, review date,
public-safe basis and the reviewed section manifests — admits routine
public-safe publication to the central registry (`WumboLabs/evaluations`) and
site (wumbolabs.dev/evaluations) through the standing closeout flow, with no
additional approval. The receipt's `section_manifests` names the accepted
section subset; optional `excluded_sections` records each owner-deferred
optional specialist section (`DEFERRED_BY_OWNER` plus a public-safe reason)
with its original manifest and report provenance. `baseline` and
`runtime-performance` cannot be omitted when present, and required baseline
dependencies stay verified in place. Exclusions never bypass validation;
accepted sections keep every original row including FAILs; deferred
sections contribute provenance, never scores. The receipt contains neither
private decision-source bytes nor reviewer identity. Exports never contain
credentials, private paths, raw prompts, or model weights; unsafe values
fail closed. The full
contract, including the evaluation → verify → review → HUMAN_ACCEPTED →
automatic publication flow, is in `docs/publication.md`.
For an affected ordered-JSON check, acceptance must also bind its verified
erratum, while exported rows and totals continue to show the original outcome.

[Partial baseline acceptance](docs/publication.md#partial-baseline-acceptance)
requires an explicit `partial_coverage` facet bound to the original structured
owner decision. It applies only when all planned identities are resolved and
the sole gaps are unavailable performance metrics on replay-verified valid
observations. Coverage remains partial; missing metrics are not zero and
missing evidence or unresolved technical invalidity cannot be waived.

WumboLabs tracks [dedicated LocalMaxxing benchmarks](docs/publication.md#localmaxxing-for-routine-model-testing)
and eligible submissions separately for its routine tests. Supplemental speed
records never fill gaps in WELP coverage or count toward WELP scientific scores.

## License, provenance and limits

Released under the Apache License, Version 2.0 — see `LICENSE` and `NOTICE`.
WELP v1.4.0 builds on the successor to the legacy WumboLabs WELP framework:
reused scientific fixtures listed in `SPEC.md` §8 carry recorded provenance
(source + SHA-256), and the framework itself was authored fresh under this
specification. Bounded claims: diagnostic advancement is a bounded evidence
claim, not a population predictor; measured performance is
deployment-attributed; context envelope completion is not claimed; all
scientific limits and open calibration items are recorded in `SPEC.md`
(§4, §10, §12).

The published [`v1.0.0` tag](https://github.com/WumboLabs/welp/tree/v1.0.0) and
the [pre-v1.0 public snapshot](https://github.com/WumboLabs/welp/tree/228dfe6cd0785470d7e4f778f0e3f08ca413bbc7)
remain discoverable historical references; promotion must preserve their ancestry.
`provenance.json` records public-safe historical extraction hashes.
See [release validation](docs/release-validation.md) for acceptance and software
verification, including valid negative results and remaining comparison limits.

