# WELP — Modular Model Evaluation

Development, test preparation, and documentation were AI-assisted. Published evaluation claims are tied to retained evidence and documented review. Paths containing `$HOME` are relative to the operator's home directory.

**Current Public Source Release:** [`v1.12.0`](https://github.com/WumboLabs/welp/releases/tag/v1.12.0) (immediate rollback: [`v1.11.1`](https://github.com/WumboLabs/welp/releases/tag/v1.11.1) at `ce7023942c2455751e07a302fead63dca6471490`).
**Canonical workspace:** `$HOME/Projects/ai/welp` (`worktrees/development` for engineering development).

- **Normative scientific specification:** [`SPEC.md`](SPEC.md)
- **Operating authorization & safety:** [`AGENTS.md`](AGENTS.md)
- **Historical release records (`v1.0.0`–`v1.12.0`):** [`docs/release-history.md`](docs/release-history.md)
- **Release validation, publication & hosted API guides:** [`docs/release-validation.md`](docs/release-validation.md), [`docs/publication.md`](docs/publication.md), [`docs/core-provenance.md`](docs/core-provenance.md), [`docs/hosted-api.md`](docs/hosted-api.md)

## Practical Operator Guide

### CLI commands (`python3 -B -m welp_next <command>`)

- `plan` / `run` / `status` / `resume` / `report` — execute, inspect, and finalize evaluation sections (`--section`, `--part`, `--profile`, `--campaign`, `--scored`).
- `validate` — verify finalized section manifests, replay outcomes, and release readiness.
- `profile freeze <spec.json> [-o <out.json>] [--probe-endpoint]` — emit a complete, schema-valid frozen deployment profile from a concise operator spec (or a base profile/admission receipt + overrides), auto-computing local evidence SHA-256 digests and optionally discovering unpinned runtime fields from `/models` and `echo_path`.
- `heli-review` — local independent human playtesting review surface (`status`, `prepare`, `play`, `import`, `reconcile`).
- `hosted` — provider-neutral **WELP Hosted API** (`hosted-baseline/1`, `hosted-coding-advanced/1`, `hosted-reasoning-advanced/1`, `hosted-long-context-advanced/1`) CLI (`freeze`, `plan`, `qualify`, `run`, `status`, `resume`, `unresolved`, `reconcile`, `observe-balance`, `report`, `validate`, `disposition`, `accept-prepare`, `accept-validate`, `disclosure-prepare`, `disclosure-validate`, `export`, `verify-derivative`, `advanced-plan`, `advanced-plan-suite`, `advanced-run`, `advanced-resume`, `advanced-status`, `advanced-review-export`, `advanced-report`, `advanced-validate`); see [`docs/hosted-api.md`](docs/hosted-api.md).

### Active methodologies

- **Core Baseline ordinary default (`v1.10.0`):** `model-baseline/6` (`welp-core-contracts/5`, `welp-reliability-scorer/4`, `tool_recovery_v2`, `24516ea906a88194263b94601cbb7cdfd692f636862b98fd3636bdaf85bc535b`), enforcing assistant-turn information availability on `tool-recovery-01` (`read_config` -> `check_service` #1 -> retry `check_service` #2).
- **Advanced Tool Use default (`v1.10.0`):** `tool-use-advanced/2` (`fixtures/tool_use/advanced-tasks-v2.json`, `d07927f6e4244d3b1f809e1cb443cc3a024d5373fb8c895fdd2257c6aa10f12b`), enforcing assistant-turn information availability before dependent calls, allowing valid within-turn parallel ordering, attributing recovery strategies separately (`proactive_discovery`, `error_driven_recovery`, `parallel_hedged_discovery`), and enforcing prohibited-tool accountability across executed and unexecuted calls.
- **Historical baselines & tool methodology:** `/2`–`/4`, `model-baseline/5` (`PROSPECTIVE_CORE_V5_FIXTURE_SHA256`), and `tool-use-advanced/1` (`--section advanced-tool-use --methodology tool-use-advanced/1`, `d786657b1391d52cd1e4d55944c92c8e3566d5174369cd9be567b5b1e5777e49`) remain explicitly selectable and replayable without mutation or rescoring.
- **Text-only Core Baseline:** `model-baseline-text/2` (`v1.10.0`, `/5`/`/6`-derived 60-task projection removing `tool-recovery-01`, supporting non-tool `capability-witness/2` advancement for `coding`, `advanced-reasoning`, and `advanced-long-context`; no `model-baseline-text/3`) and historical `model-baseline-text/1` (`/4`-derived, 60 tasks, Baseline-only, preserved for historical replay).
- **Hosted API (`v1.11.0`–`v1.12.0`, explicit independent evaluation family):** Four supported scientific sections with strictly independent denominators: `hosted-baseline/1` (60 identities = 58 capabilities + 2 separate client-observed API performance workloads, `06e8683999a6d44ed54fa8e2386d05a12551f702cf2d0ad43b0c4e5a4baa2d3c`), `hosted-coding-advanced/1` (3 coding tasks, isolated `bwrap` oracle, `5cde6f52b7d584e861fd56ad4215f3963b57440c324ec3e7b841c509efbf91d8`), `hosted-reasoning-advanced/1` (3 scored tasks / 4 nominal dispatches, visible-answer deterministic scoring, `1c63e9e55c9600b94fc678118f9faffbc559a4baa717eb904d06c717a9c84606`), and `hosted-long-context-advanced/1` (4 tasks across 48/48/72/128 KiB deterministic corpora, `6a17c6fc7a08ada74ef42778a925ab4f5ba1db7a71b7c0733fdbffa715e91d29`). Uses `hosted-core-equivalent-budgets/1` (`4,096` standard/reasoning/long-context, `12,288` coding), historical baseline advancement (`hosted-advancement-witness/1`), shared-credit financial pools (`welp.hosted-suite-pool-policy/1`), deployment continuity assessment, acceptance-grade offline replay, and separate scientific acceptance vs disclosure authorization (`welp.hosted-public-export/2`). Explicitly selected and independent of local Core and Text Core (no automatic fallback; backend hardware/weights/quantization/tokenizer remain `UNKNOWN`; Hosted Advanced Tool Use and Hosted Agentic remain future scope). Set `WELP_SCRATCH_ROOT` to a writable directory when executing coding sandboxes from a read-only release archive or checkout. See [`docs/hosted-api.md`](docs/hosted-api.md).
- **Independent sandbox oracle:** coding probes use `welp-sandbox-isolated-oracle/1` (candidate runs only in a `bwrap` RPC worker; the trusted host controller owns expected tests, assertions, and final verdict). Historical `v2`, `v1`, and legacy records remain replayable.

### Development & release testing

```bash
# Fast development tier (pure unit/scorer/policy/replay tests, parallel)
python3 -B -m tests fast

# Slower integration tier (bwrap, browser, HTTP, CLI tests, parallel)
python3 -B -m tests integration

# Complete suite in parallel (or standard sequential unittest discovery)
python3 -B -m tests all
python3 -B -m unittest discover -s tests
```

See the [current section catalog and claim boundaries](SPEC.md#41-section-catalog)
and [outcome definitions](SPEC.md#51-work-unit-record-four-facets-one-derived-outcome).
The software release, scientific method, schema and deployment profile are
separate identities. Core does not issue a calibrated overall readiness verdict.
For task origins, known public exposure, and documented unknowns, see the
[static Core provenance catalog](docs/core-provenance.md).

### Text Core — explicit, full-coverage Baseline (`model-baseline-text/2` and historical `model-baseline-text/1`)

Select ordinary Core `model-baseline/6` (and pass full ATT86 native tool-result
correlation when `capabilities.native_tools: true`) to measure native tool
recovery (`tool-recovery-01`), Advanced Tool Use, or Agentic readiness.
Select Text Core when evaluating a pure text deployment or a deployment whose
serving stack/template lacks ATT86-compliant native tool correlation and an
honest evaluation of its 60 non-tool capabilities (plus non-tool Advanced
routes under `text/2`) is required:

- **`model-baseline-text/1` (`v1.7.0`–`v1.9.2` historical):** `/4`-derived 60-task
  projection excluding `tool-recovery-01`, strictly Baseline-only (no
  Advanced advancement). Preserved byte-identically for historical replay.
- **`model-baseline-text/2` (`v1.10.0`):**
  `/5`/`/6`-aligned exact ordered projection excluding
  `tool-recovery-01` (58 capabilities including `welp-core-contracts/5` and
  `welp-reliability-scorer/4`, 2 separate performance workloads, 65 response
  samples, 66 nominal dispatches; fixture SHA-256
  `fb8fdb44fbc91c30c9b7ec608d20d3e9ca80b5894ee69f9f939806e75700da17`). Because
  `text/2` excludes `tool-recovery-01`, there is no `model-baseline-text/3`.

There is **no automatic fallback**: an unsuccessful ordinary Core (`/6` or `/5`) or
ATT86 native-tool admission never silently converts to Text Core. Explicit
selection is required before execution: set `framework.version` to
`welp/1.0.0-alpha-m2`, `framework.methodology` to `"model-baseline-text/2"` (or
use `welp profile freeze` with `"methodology": "model-baseline-text/2"` and
`"capabilities": {"native_tools": false, ...}`), and `coverage.requirement`
to `"full"`. Omitting `framework.methodology` resolves to ordinary
`model-baseline/6`. Explicit `/2`, `/3`, `/4`, `/5`, and `text/1` remain selectable.

Text Core removes only `tool-recovery-01`. It retains `tool-permission-01`
and `tool-selection-01` explicitly labeled as **textual tool proxies** — their
results test formatted text responses only and never establish native tool
execution, native recovery, multi-call support, or ATT86 tool-result
correlation. Compare individual unchanged tasks only under compatible
observed conditions, never aggregate scores or denominators across `/5`/`/6` and
Text Core.

Use a qualified native meter contract satisfying Text Core's `text-core/1`
protocol probes (`context-meter/1`, `context-meter-paired/1`, or
`context-meter-tokens/1` when its `/tokenize` endpoint returns a non-empty
`"prompt"` render string for verbatim role-prefix verification; endpoints
that omit `"prompt"` fail closed with `serve.text.native_history`), native
text history, streaming, device-memory observation, and isolated `bwrap`
Coding. A real Text profile declares `capabilities.native_tools: false`,
`text_history: true`, and `streaming: true`, binds exact `user` and `assistant`
role prefixes in `capabilities.context_meter.text_history_prefixes`, retains
an original native stream witness with usage and timing, and declares native
reasoning controls + `controls_contrast` (or `NOT_CONFIGURABLE` with empty
controls).

For new `REAL_MODEL` Baseline dispatch in `campaign-provenance.json`, set
`core_authorization.text_contract` to `"text-core/1"` and
`core_authorization.methodology` to the selected Text pin
(`"model-baseline-text/1"` or `"model-baseline-text/2"`). For
Baseline, bind `sections.baseline`, measured `implementation` (`source` and
`fixtures`), the plan's `fixture_sha256` and `dispatch_inventory_sha256`,
`resource_receipt_sha256` of `resource-admission.json`, and `limits`
(`generation_dispatches: 66`, `response_samples: 65`, `extra_dispatches: 0`,
`pre_send_recoveries: 1`, `admission_metadata_requests` from `plan`,
`admission_deadline_seconds`, `max_owned_seconds`, and positive
`minimum_free_{evidence,host,device}_bytes`). The resource receipt binds
`campaign_id`, `profile_revision`, `execution_host`, `inference_host`,
`device`, `admitted_utc`, `expires_utc`, and free bytes.

The original live grant must remain valid and unchanged for Baseline; resume
at most one confirmed pre-send interruption under it, never a possible
dispatch.

Only prospective replay-verified `REAL_MODEL` Text campaigns can enter the
existing [scientific acceptance and publication process](docs/publication.md#prospective-text-core).
Software tests and private qualifications stay private.
- **`model-baseline-text/1`** is Baseline-only: no official witness, Advanced
  (including exploratory reuse), scored Agentic, or transfer of acceptance.
- **`model-baseline-text/2` (`v1.10.0`):** Enables
  standard `capability-witness/2` advancement for **non-tool** Advanced
  sections (`coding`, `advanced-reasoning`, `advanced-long-context`) via
  ordinary `campaign-provenance.json` section gates (`sections.<section>` with
  `profile_revision` and `gate_sha256`), while keeping `tool-use` /
  `advanced-tool-use` and `agentic` / `agentic-readiness` strictly
  `NOT_APPLICABLE` / ineligible. Exported Advanced sections originating from
  `model-baseline-text/2` retain explicit `baseline_methodology` attribution.

Operator workflow example (Operational Stable `v1.10.0`, `text/2`):

```sh
./launch/welp stable profile freeze spec-text2.json -o launch/profiles/stable/profile-text2.json
./launch/welp stable plan --profile /abs/launch/profiles/stable/profile-text2.json --json
./launch/welp stable run --section baseline --profile /abs/launch/profiles/stable/profile-text2.json --json
./launch/welp stable report --section baseline --campaign /abs/campaign --json
./launch/welp stable validate --campaign /abs/campaign --json
```

## Historical release baseline

Original public source: `WumboLabs/welp` tag `v1.0.0`, commit
`69161a89d2f823e1eda84019ff75ea61f0ea5409`; legacy branch `legacy/pre-v1.0`
retains the pre-release history. Canonical registry:
`c22b97035929d7c798e21b2fbe4a2832319d48c4`; live website:
`752e603da91b0392545a5e721f518b1e8aaa833d`.
See [release execution](tmp/v1-public-release-2026-11-11/REPORT.md).
No production inference service was activated.

### Prospective portability corrections and HelicopterBench /3

**v1.1.0** contains the HUMAN_ACCEPTED portability corrections and prospective
HelicopterBench /3 methodology. The accepted v1.0.0 tag and all historical
campaigns remain unchanged. Source-release versions and scientific
methodology/profile pins remain separate. Release execution and verification:
[`tmp/v1.1-canonical-migration-release-2026-11-11/REPORT.md`](tmp/v1.1-canonical-migration-release-2026-11-11/REPORT.md).
The backward-compatible section-scoped publication correction is released at
`v1.1.1`, commit
`036ae13f7f1c45afd2434265c782386be11d862f`.
The accepted `v1.1.0` tag remains at
`97bd2e1fe51984af2a6600c799677c0a8dcc1e6e`.
The v1.0 scientific release and its published results remain valid historical records.

This assignment corrects qualified native context admission, explicit
full-inventory pre-dispatch enforcement, excluded-identity exports and
cache-aware token/performance interpretation. Backend names are supplied
conditions, not a scientific vendor whitelist; useful native adapters remain.
Optional device-wide memory observations are not process allocations or peaks.

The owner-approved prospective [HelicopterBench /3 rubric](SPEC.md#4111-prospective-helicopterbench-3--owner-approved-2026-11-11)
has 14 weighted Yes/No questions, five 20-point categories and a true 100-point
total. Automated and attributed human scores remain independent; unanswered
questions and material disagreements require resolution, never silent zeros or
averaging. No historical game is rescored. The first official /3 evaluation needs
separate prospective operating authorization.

Owner decision (2026-11-11, `DEFERRED_BY_OWNER`): HelicopterBench is
excluded from routine evaluation; the existing explicit
`--section helicopterbench` selection remains available only for separately
authorized experimental campaigns, with no new flag. The attempted Strata /3
in `qwen38-flash-next-welp-v11-strata-r9700-2026-11-11` keeps its recorded
state — automated 21/100, provisional human 74 (all 14 questions answered,
9 open disputes, no finalized total) — and is excluded only from the current
acceptance scope. All /1 /2 /3 methods, scores, games, manifests, human
reviews and gameplay videos are preserved; the 2026-11-11 scientific
acceptance is final and not reopened.

The earlier Strata campaign, distinct from the v1.1 campaign above, remains
incomplete and unpublished: 53/61 baseline identities executed, eight context
integration exclusions. Its corrected private export preserves those gaps;
it does not complete or publish that run. The v1.1 campaign completed 61/61
baseline identities, three Tool Use PASS findings and Runtime Performance.
The owner HUMAN_ACCEPTED these three independent sections, explicitly excluding
the deferred game benchmark. Their [public scientific event](https://wumbolabs.dev/evaluations/qwen3-8-flash-next/#qwen38-flash-next-welp-v11-strata-r9700-2026-11-11)
retains all four substantive FAILs and measurement limitations.
See the [publication closeout](tmp/strata-publication-final-closeout-2026-11-11/REPORT.md);
the [earlier bounded closeout](tmp/helicopterbench-deferral-strata-closeout-2026-11-11/REPORT.md)
remains an unchanged historical record.

Fresh independent Gemma evaluation:
[2026-11-09 authentic campaign report](tmp/v1-gemma-fresh-authentic-2026-11-09/REPORT.md).
The original Gemma campaign remains preserved; the fresh baseline and one
evidence-selected specialist are separate observations. The owner HUMAN_ACCEPTED
the fresh evaluation as the second diverse model family on 2026-11-09.

Third-family Liquid AI LFM2.5-8B-A1B evaluation:
[2026-11-10 authentic campaign report](tmp/v1-lfm-third-model-2026-11-10/REPORT.md).
The Q5_K_M / RTX 5070 CUDA baseline and evidence-selected Advanced Reasoning
section are finalized and offline-verified. The owner HUMAN_ACCEPTED the third
diverse model family on 2026-11-11. No production inference service is activated.

Final validation: [2026-11-11 release closeout](tmp/v1-final-release-readiness-2026-11-11/REPORT.md).
The independent HelicopterBench /2 one-shot scored 21.1/100 (19/90 raw);
this is a valid negative game result, not a framework success score.
The owner has now HUMAN_ACCEPTED this result and final scientific completion.

Offline website export (never changes visibility or publishes):

```sh
python -m welp_next.publication /absolute/campaign /absolute/private-export.json
```

Exports preserve section outcomes, profile/manifest provenance, the original
runtime performance summaries and reconstruction-checked advancement
decisions, unknown metrics and existing publication holds. The website
consumer rejects held WELP records.
After actual HUMAN_ACCEPTED review, use an external evidence-bound acceptance
receipt with `--acceptance RECEIPT --review-source PRIVATE_DECISION_SOURCE`.
This creates a WEBSITE_READY public-safe overlay without rewriting campaign
evidence. The plain export keeps every finalized section and validation still
covers all original manifests. The receipt's `section_manifests` names the
accepted subset; optional `excluded_sections` records each owner-deferred
optional specialist section (`DEFERRED_BY_OWNER` plus a public-safe reason)
with its original manifest/report provenance. `baseline`,
`runtime-performance` cannot be omitted when present; required baseline
dependencies remain verified in place. Included sections keep every row including FAILs; deferred sections
contribute provenance, never scores. No new flags exist for either path.
For a replay-verified `PARTIALLY_COMPLETE` Core whose only gaps are unavailable
performance metrics on resolved, valid observations, the existing receipt
requires an explicit [`partial_coverage` decision](docs/publication.md#partial-baseline-acceptance).
It binds the original profile, coverage, missing metrics and section manifests
and states what the evidence does and does not support. Coverage stays partial;
missing metrics are not zero, and missing primary evidence is not waivable.
The owner lifted the website-publication hold on 2026-12-03. Scientifically
accepted and centrally registered results can proceed through the established
site sync, publisher review, deploy and live verification workflow. A historical
`DEFERRED_BY_OWNER` record is not evidence of a live publication. Failed
integrity, unresolved review, technical `INVALID` coverage and unsafe content
stop publication. No raw answers, private attribution, unaccepted Batch 07
results or model weights are exported.
See [the publication contract](docs/publication.md).

The six-event catch-up for Batch 05, Batch 06 and Spark is
[`WEBSITE_PUBLISHED` and live-verified](../../web/wumbolabs/tmp/batch-07-website-catchup/REPORT.md)
at registry pin `a11de1b086eafe9db4833782a5445cb01b330ed6`.

Batch 05: Mellum2.1-12B-A2.5B-Thinking and LFM3-1.7B Model/Core and Advanced
Coding are `HUMAN_ACCEPTED` and published in the [central registry snapshot](https://github.com/WumboLabs/evaluations/blob/06918ad6307c4f36b6ca6d65039c46cf0bcb928e/registry.json).
Website publication was `DEFERRED_BY_OWNER` at closeout. The publication workflow
alignment amendment is `HUMAN_ACCEPTED/CLOSED`; see the
[Batch 05 closeout](tmp/batch-05-acceptance-registry-publication-2026-11-29/REPORT.md).

Batch 06: Flint v1.1, GLM-4.7-Flash and Nemotron 3.5 Lightning’s Model/Core and
Advanced Coding are `HUMAN_ACCEPTED` and publicly verified in the [central registry snapshot](https://github.com/WumboLabs/evaluations/blob/6bc17f6209b54b15ae2a6eda938dac15649d4727/registry.json).
The website was `DEFERRED_BY_OWNER` at closeout. Exact profile, report and export pins are in the
[publication closeout](tmp/batch-06-acceptance-registry-publication-2026-12-03/REPORT.md).

Spark-X2.6-4B: `PARTIALLY_COMPLETE` Model/Core (1/2 performance workloads
measured) and independent Advanced Reasoning are `HUMAN_ACCEPTED` in the
[verified central event](https://github.com/WumboLabs/evaluations/blob/a11de1b086eafe9db4833782a5445cb01b330ed6/models/spark-x2.6-4b/events/spark-x26-4b-rtx5070-cuda-on-batch05-2026-11-28/event.json). Website publication was
`DEFERRED_BY_OWNER` at closeout. See the [Spark closeout](tmp/spark-acceptance-registry-publication-2026-11-29/REPORT.md).

Standalone finalized sections can produce campaign reports without inventing
a baseline. Release validation reconstructs /2 objective scores and returns
nonzero for invalid evidence; /1 remains historical and is never rescored.

## Run from source

Python 3.11+ and the standard library; no installation or daemon:

Canonical development directory: `$HOME/Projects/ai/welp`.
Campaign evidence remains under
`$HOME/Projects/ai/local-llm/research/model-evaluations/`; the source move
does not move or rewrite scientific records. Offline admission defaults to the
sibling `local-llm/` umbrella. Set `WELP_WORKSPACE_ROOT=/absolute/umbrella`
before invoking Python for another deployment; REAL_MODEL campaigns still route
to `$WELP_WORKSPACE_ROOT/research/model-evaluations/<model-key>/campaign-groups/<campaign-id>/`.
Synthetic tests remain confined to this project's `tmp/`.

For a new `REAL_MODEL` dispatch, write `campaign-provenance.json` at the
campaign root with `schema_version: 1`, the exact `campaign` ID, nonempty
`operator`, `authorization`, `reason`, ISO-8601 `declared_utc`, and
`source_inventory` either null or an object with `path` and `sha256`. Author
this record for the current assignment: do not copy prior authorization or
inventory metadata into a new profile. If a profile declares
`environment.operator_authorization` or `environment.welp_source_inventory_sha256`,
it must match the campaign record. WELP records these supplied declarations
separately from its new-dispatch, per-file local on-disk source and fixture
inventory. That measured snapshot records incomplete or unreadable entries;
it does not prove interpreter-loaded bytes or grant operating permission.
Existing run identities retain their original replay/resume semantics.

### Ordinary Core (`model-baseline/6`)

Since `WELP v1.10.0`, new ordinary Core campaigns default to `model-baseline/6`
when the profile omits `framework.methodology` (and Advanced Tool Use defaults
to `tool-use-advanced/2`). Explicit `/2`, `/3`, `/4`, `model-baseline/5`,
`tool-use-advanced/1`, `text/1`, and `text/2` profiles remain supported.
For blinded qualitative review (`welp_next.review`), transports automatically
attach frozen `task_review_definitions` + `evidence_review_criteria` for
`linux_diagnosis` and `docsynthesis` tasks; new review imports require
15-case calibration (`qualitative-qualification-v2.json`, `TQ01`–`TQ15`) and
exact `task_review_definitions_sha256` + `context_definitions_sha256`
attestation, while stored historical v1 (`TQ01`–`TQ11`) reviews remain valid.
`plan` reports the resolved methodology, fixture and profile revision. `run`
and `resume` retain an existing campaign's pin; an explicit conflicting
profile is rejected, never migrated. Software release, methodology version
and exact scientific fixture are separate identities.

**`model-baseline/6` (adopted default in `v1.10.0`):** Preserves all 61 `/5`
identities (`welp-core-contracts/5`, `welp-reliability-scorer/4`) and updates
`tool-recovery-01` to `tool_recovery_v2`, requiring strictly increasing assistant
turn indices across `read_config`, `check_service` #1, and retry
`check_service` #2 (`PROSPECTIVE_CORE_V6_FIXTURE_SHA256`:
`24516ea906a88194263b94601cbb7cdfd692f636862b98fd3636bdaf85bc535b`).
**`model-baseline/5` (adopted in `v1.9.0`; explicitly selectable):** `/5`
retains `/4`'s 61-task shape and original `score_tool_recovery` while
upgrading Q03/Q05/Q07/Q08 (`welp-core-contracts/5`) and reliability
(`welp-reliability-scorer/4`). `/2`–`/5` retain their original fixtures,
scorers, interpretation and replay pins; existing campaigns are not migrated.

Obtain ordinary operator authorization before any `REAL_MODEL` dispatch.
For new ordinary Core `/6` (or explicit `/5` or `/4`) work, record the scope **in the existing**
`campaign-provenance.json`. Bind `implementation.source` and
`implementation.fixtures` to the measured source and fixture-tree snapshots
and `fixture_sha256` to the assembled Baseline fixture (`/6`:
`24516ea906a88194263b94601cbb7cdfd692f636862b98fd3636bdaf85bc535b`; explicit `/5`:
`954438d1ca600b1133ac49e2755f71f46bf696dd6113d5ff0306d115bde8294e`; explicit `/4`:
`e1cfa829be0c8affbb299b0f19777fa34235a9c8e701d6f9b35475d8890d7c9b`). `declared_utc`
is the inclusive start; `core_authorization.expires_utc` is the exclusive expiry. Both
are timezone-aware ISO-8601 values. For example, the added record member is:

```json
{
  "core_authorization": {
    "expires_utc": "2026-12-10T12:00:00+00:00",
    "implementation": {"source": "<source SHA-256>", "fixtures": "<fixture tree SHA-256>"},
    "fixture_sha256": "954438d1ca600b1133ac49e2755f71f46bf696dd6113d5ff0306d115bde8294e",
    "sections": {
      "baseline": {"profile_revision": "<exact digest from plan>"}
    }
  }
}
```

Authorize an eligible Advanced section by its exact section key, profile
revision and `gate_sha256` (the canonical SHA-256 of the plan's `gate`).
In `/4`, `offline_only: true` identifies a qualification-source plan and can
never authorize execution. The operational gate binds the exact target
methodology and fixture in addition to the source evidence. This is the same
campaign authorization, not another file or automatic permission. Current
scope is checked before admission and around each durable generation intent.
Remove or revise the authorization to revoke it;
an already sent request is not cancelled. Renew and resume with fresh
admission. Previously initialized qualification runs use their original
`core-baseline-opt-in/1` or `core-advanced-opt-in/1` path; retired grants do
not become active, and retained receipts remain replayable without a grant.

`capability-witness/2`, technical admission and scored Agentic restrictions
are unchanged. Cross-campaign Advanced profiles identify the source Baseline
and manifest with `deployment.reuse_baseline`; for an older Baseline build
use its exact trusted `WELP_BASELINE_REPLAY_ROOT`. `validate --qualification`
qualifies the framework offline without granting model-result publication.
Ordinary eligible `/4` and `/3` publication have the existing review and
exact manifest gates. Qualification cohorts and the separate `/4`
robustness study remain private.

Source selection lives in the canonical workspace `$HOME/Projects/ai/welp`:
the repository metadata is `$HOME/Projects/ai/welp/.git`, with linked
worktrees `worktrees/stable` (pinned Operational Stable checkout,
detached and locked) and
`worktrees/development` (the local Development branch). The workspace root holds
the living README/SPEC/docs (linked to the Development worktree), `launch/`, profiles and `tmp/` evidence,
not a separate executable source copy. Run framework commands from the selected
worktree:

```sh
cd "$HOME/Projects/ai/welp/worktrees/development"
```

Or use the lane selector from the workspace root (`./launch/welp development ...`
or `./launch/welp stable ...`).

```sh
python -m welp_next plan --profile /absolute/profile.json --json
python -m welp_next run --section baseline --part baseline --profile /absolute/m2-profile.json --json
python -m welp_next status --campaign /absolute/campaign --json
python -m welp_next resume --section baseline --campaign /absolute/campaign --json
python -m welp_next report --section baseline --campaign /absolute/campaign --json
# Optional: finalize with one qualified independent review package (or primary + bounded escalation list):
python -m welp_next report --section baseline --campaign /absolute/campaign --reviews /absolute/reviews.json --json
python -m welp_next report --campaign /absolute/campaign --json
# Lean release validator (finalized campaigns; shared predicates; no inference):
python -m welp_next validate --campaign /absolute/campaign --json
python -m unittest discover -s tests -v
```

Exit status: 0 for successful execution/finalization (including genuine negative
model findings), 2 for a named failed check, 130 for interrupted `run`/`resume`.
Successful `status` queries return 0 even for interrupted sections. JSON is
emitted for all commands; `--json` selects compact output. `plan` validates scientific
configuration and evidence routing without hashing weights or contacting the endpoint/GPU. It never
issues chat requests. Model `run` and `resume` perform online admission first.
Offline Agentic execution accepts only explicitly synthetic SOFTWARE_TEST profiles.

## Qualified profile

`welp_next/policy.py` is the enforcement authority. A JSON profile contains:

- `schema_version: 1`; M2 uses `framework: {version: "welp/1.0.0-alpha-m2",
  methodology: "model-baseline/2"}`. Retained M1 profiles use
  `welp/1.0.0-alpha-m1` / `baseline-reliability-slice/1` and `--part reliability`.
- `profile_id`, authorized `campaign_id`, absolute `campaign_root` (the **full
  campaign directory**, ending in the campaign ID), `evidence_kind`.
- `model.model_key`; `model.artifact` with absolute `path`, `format`, `revision`,
  `sha256`; `model.tokenizer_chat_template` with `source`, `sha256`, and `path`
  when local.
- `runtime.engine: {name, version}`, `runtime.backend` (supplied backend identity,
  not a CUDA/HIP/Vulkan-only whitelist),
  `runtime.context_capacity`; `runtime.serve: {endpoint, model_id, echo_path}`.
  Serving commands, executable/library digests, PIDs, hardware/driver information,
  `deployment`, `qualification` and `environment` are optional supplied conditions,
  not frozen launch prerequisites. Preflight never launches serving or host collectors.
- `reasoning: {arm, controls}` (`ON`, `OFF`, `NOT_CONFIGURABLE`);
  `sampling: {temperature, top_p, seed}`; `context: {target}`.
- `budgets: {max_tokens, timeout_seconds, qualification_source, note}` selected
  before outputs. Optional M2 `budgets.by_category` overrides only token/deadline
  limits for named categories. `sampling.qualification_source` identifies the
  qualified native/default settings; M2 imposes no universal sampler or seed.
- M2 `capabilities` declares `native_tools`, `context_meter`, `sandbox`,
  `qualification_source` and `isolation_approval`. Native context measurement
  retains llama.cpp `/apply-template` and `/tokenize`; other runtimes need verified
  native serialization/tokenizer/template/geometry evidence through the qualified
  capability contract (SPEC §3.4), not a capability Boolean alone. Synthetic
  metering is SOFTWARE_TEST only. Generated Python requires working bubblewrap
  isolation, never host execution. Integration exclusions are not model failures.

For single-route native metering, declare `capabilities.context_meter.contract`
as `context-meter-paired/1` or `context-meter-tokens/1` and supply the qualified
integer `context_margin` (never assumed zero when omitted on the wire).
`context-meter-paired/1` posts to endpoint-relative `POST /tokenize` and
requires `prompt`, `tokens`, `count`, `max_model_len`, `context_slack`, and
`remaining_context_tokens` on every response. `context-meter-tokens/1` posts to
origin-relative `POST /tokenize` (supporting runtimes such as Project Maya or
vLLM-style servers that mount `/tokenize` at the server origin rather than under
`/v1`) and requires authoritative native `tokens`, `count`, and `max_model_len`;
if any optional field (`prompt`, `context_slack`, `remaining_context_tokens`) is
present, WELP still validates it fail-closed.
WELP uses those IDs directly, never retokenizes display text or reconstructs
prompts approximately, and subtracts the qualified margin without changing the
completion reserve. Raw marker probes use the same route with `content`,
`add_special: false`, and `parse_special: true`. Existing adapter, original
usage witness, and geometry evidence requirements apply. `context-meter/1`
keeps its two-route contract and historical replay.

For a private endpoint requiring bearer authentication, set
`runtime.serve.auth: "bearer-env"` and supply `WELP_RUNTIME_BEARER_TOKEN` in
the WELP process environment, never in a profile or evidence. Authenticated
requests stay on the configured loopback origin without proxy or redirect
handling. A single-route meter profile can select `runtime.serve.configuration:
"native-properties"` and an origin-relative `echo_path` (for example
`/props`). WELP checks the runtime's reported model alias, model path,
template, build presence, capacity, and sampler defaults directly. Explicit
contradictory absolute `model_path` values always fail closed. When a native
endpoint cannot report the absolute artifact path (omitted or a non-absolute
runtime placeholder such as `"pack/full"`), a matching `model_alias` alone is
insufficient: the profile must supply a hashed
`capabilities.context_meter.deployment_identity` JSON record binding
`artifact_path`, `artifact_sha256`, `model_alias`, `runtime_executable`
(`path`/`sha256`), `launch_args` (containing `artifact_path`), and the exact
`reported_model_path`. Declare native contrast controls when the profile sends
configurable reasoning controls. The model artifact digest and backend identity
remain operator-established provenance, not assertions copied into a synthetic
echo.

For a new complete Model/Core assignment, precommit
`"coverage": {"requirement": "full"}` in the profile. `plan` lists required,
admitted and excluded identities, with integration/unsupported causes.
Full dispatch rejects any exclusion or failed native context construction
before its first scored generation. A new REAL_MODEL baseline must explicitly
declare `full` or `partial`; historical omitted fields retain their recorded
interpretation. Explicit partial coverage remains available, with its scope
and gaps precommitted—not a complete 61-identity baseline or a score of zero
for excluded identities. Coverage cannot be relaxed during recovery.

- Real measurements use `evidence_kind: "REAL_MODEL"` and agent-established model
  provenance. The operating agent owns environment/OS readiness, authentication,
  private transport, GPU safety/ownership, artifact verification and server lifecycle.
  WELP owns scientific execution, model-facing protocol checks, budgets, original
  evidence, scoring, reconstruction and reporting—not machine attestation.
- CPU integration fixtures use `evidence_kind: "SOFTWARE_TEST"` and an explicitly
  synthetic artifact/configuration, under this project's `tmp/`. They skip actual
  GPU admission and **never constitute real-model measurements**.

The client endpoint is loopback, including the authorized SSH-forwarded remote path;
its base must expose `/models` and `/chat/completions`. Generic metadata must agree
on artifact identity, sampler, reasoning and context. Native llama.cpp uses `/props`,
`/apply-template` and `/tokenize` to check current model/template, configured context,
samplers, reasoning rendering and tokenization without generation. Float32 sampler
rounding allows `1e-7`; integer seed identity is exact.

#### llama.cpp meter bridge for qualified native deployments

For new deployments that need a WELP configuration echo, start the supported
loopback bridge on Linux with `python -m welp_next.llamacpp_meter_bridge CONFIG.json`.
The JSON keys are `listen` and `upstream` (IPv4 loopback `[host, port]` pairs),
optional `echo_path` (default `/welp-configuration`), and the qualified
`model_alias`, `model_path`, `artifact_sha256`, `template_sha256`, `backend`,
`engine`, `sampling`, `reasoning` and `context_capacity`. Point the profile's
endpoint and echo path at the bridge. The echo checks the running native
`/props`; it does not hash model weights or replace deployment qualification.
Do not use historical campaign-local bridge files as prospective launch inputs.

The bridge forwards native JSON/SSE bodies without changing inference options,
reasoning, usage, structured output or tool IDs. Each request has its own
upstream connection. When a deadline closes the client's connection, or the
client explicitly disconnects, the bridge shuts down only that upstream
connection, even before the first response byte. Use a direct connection or a
forwarder that propagates closure; detached/resumable streams and client
half-close for continued reads are not supported. Native termination is
cooperative and depends on the runtime mapping peer closure to task
cancellation; qualify that behavior with native task-stop and slot-admission
evidence, not just an observed TCP close.

Verified on a one-slot R9700 Vulkan deployment of llama.cpp b12556:
the native server logged cancellation and slot release after both a
nonstreaming WELP deadline and a disconnect after an SSE reasoning delta.
In both cases, the next request acquired that slot and returned native usage.
This qualification does not establish cancellation behavior for other builds
or transports, or an upper bound on native work after every deadline.

Local HIP and remote CUDA use the same `scientific-protocol/1` checks. HTTP metadata
is not independent GPU/process attestation. Supplied host/device/runtime information
and actual endpoint build observations are retained as conditions, not presented as
WELP-verified host facts. An ordinary SSH, OS or library update—or an owner-managed
server restart—does not require another model campaign or wholesale requalification.
WELP never repeatedly hashes model weights or qualification directories.

Every attempt retains its exact supplied profile revision. Scientific compatibility
includes model artifact/revision/quantization, template, reasoning, samplers, context,
method, interfaces and budgets. Material changes cannot silently mix; incidental
environment/session changes are recorded without veto. Use
`resume --campaign … --profile /current/compatible-profile.json` when conditions or
the endpoint change. Finalized evidence stays immutable and independently checked.
New dispatches also record a directly measured per-file local on-disk source
and fixture inventory, distinct from supplied declarations; interpreter-loaded
bytes are not established by this snapshot. Frozen task/oracle and finalized
evidence hashes remain enforced.

The established remote path remains JetsII127.0.0.1:18974 → authenticated restricted
SSH → Server127.0.0.1:8088, managed by the operating agent. Existing host security
rules are unchanged; the permission remains user-scoped rather than key/source-bound.

### WumboServer active-model deployment (2026-11-09)

WumboLabs deployment policy, **not a WELP engine requirement**: active inference
models live under `$HOME/models-active/` on both WumboJetsII and WumboServer.
Server's tier is Intel 660p NVMe, ext4 `/dev/nvme0n1p2` mounted at `/`;
JetsII's is Samsung 9100 PRO. Workspace Policy §B.2 permits only this exact
home-root storage exception on both hosts. Protected Server originals remain
under `/data/ai/models-archive/` on HDD `/dev/sdd1`. Verify actual backing before staging.
Operators record verified changes to stored artifacts under the private inventory
workflow in [the local agent instructions](AGENTS.md#work-boundaries). This is a
storage record, not a scientific requirement or a change to the deployment profile.

Gemma's verified active GGUF:
`$HOME/models-active/gemma-4-12b/gemma-4-12b-it-UD-Q4_K_XL.gguf`.
For prospective execution use the matching
[deployment profile](tmp/wumboserver-models-active-alignment-2026-11-09/deployment-profile.json),
[serving request](tmp/wumboserver-models-active-alignment-2026-11-09/serving-request.json)
and [recorded command](tmp/wumboserver-models-active-alignment-2026-11-09/launch-command.txt).
The artifact path, deployment path and server `--model` select the same SSD copy;
API alias is `gemma-4-12b-it-UD-Q4_K_XL`, not an archive pathname.
All sections consume the same profile; no scientific engine path change is needed.

Offline configuration check (no endpoint, GPU or generation):
```sh
python -m welp_next plan --section baseline --part baseline --profile tmp/wumboserver-models-active-alignment-2026-11-09/deployment-profile.json --json
```

The fresh Gemma evaluation remains paused, with no campaign/precommitment or
scored generation created. This prospective profile proposes a new campaign ID;
it does not authorize or create that campaign. Preserve the finalized original
campaign and historical task-owned run/resume drivers; **do not rerun those
drivers**, which bind the old campaign/cache/alias. After operator release and
consistent live authorization, the operating agent performs fresh resource and
model-facing qualification, records current conditions, then binds the prospective
profile before any execution. Offline planning is not live qualification.
The prior recorded process mapped the NVMe cache; no HDD-latency cause or
performance improvement is established. Cache retained for historical consumers.
See the [alignment report](tmp/wumboserver-models-active-alignment-2026-11-09/REPORT.md).
The [earlier storage report](tmp/wumboserver-active-model-ssd-2026-11-09/REPORT.md)
and its XDG-path configuration remain historical, not current launch inputs.
The current profile is a new unexecuted revision of that prospective identity;
do not modify committed scientific profiles or manifests.


## Attempt-bound memory observations

Memory collection is optional deployment instrumentation, not model scoring or
resource/safety admission. Before a new run, record the selected inference device
as `hardware.device.pci_id` and opt into a bounded collector:

```json
{
  "deployment": {
    "observation": {
      "command": ["python", "-m", "welp_next.observe_nvidia", "--ssh-host", "wumboserver"],
      "timeout_seconds": 25
    }
  }
}
```

Merge these fields into the qualified profile; do not replace its other deployment
fields. The example uses the existing NVIDIA/private SSH lane. Omit `--ssh-host`
for local NVIDIA collection. Other platforms may supply another executable argv
using the same JSON stdin/stdout contract; no NVIDIA dependency exists in scoring.
The operating agent still owns fresh admission, GPU selection, monitoring and
server/tunnel lifecycle. This option grants no inference or host-operation permission.

For each performance attempt, the runner invokes the collector once immediately
before its first dispatch and once after its last response (including all repeats).
It commits `gpu-before.json` / `gpu-after.json` before finalizing the attempt.
These are **two boundary samples**, not periodic or continuous in-request sampling.
Each contains unit/attempt/profile binding, nonce, local collection start/end,
source attribution and device-wide byte measurements. Offline replay checks the
binding and attempt/request window; copied or out-of-window snapshots cannot supply
coverage. No collector runs during offline reconstruction.

The command reads `{request_id, phase, pci_id}` on stdin and returns
`{request_id, scope: "device-wide", source, observations: {devices:
[{pci_id, vram_used_bytes}]}}`. It must collect fresh data synchronously, echo the
nonce and finish within the configured timeout (maximum 30 seconds per invocation).
The NVIDIA adapter normalizes PCI domains, converts reported MiB to bytes and
records compute-process observations separately as environment context. It never
labels device totals or unrelated processes' memory as tested-model allocation.

Missing configuration, absent device attribution, unsupported measurement, collector
errors/timeouts and unobserved devices remain **UNAVAILABLE**, not zero. A genuinely
observed zero is valid. Collection failure never changes model bytes, correctness
scores or native timing results. Coverage retains its existing rule: an observed
declared-device sample supplies baseline memory coverage; Runtime Performance
reports both sides/partial availability separately. Sample maxima are only maxima
of the observed boundary samples; true peaks and process-attributed model memory
remain unavailable. Collection overhead is outside native generation timings.

Legacy snapshots retain their recorded interpretation. Never attach new readings
to a finalized historical attempt or regenerate accepted reports to remove old gaps.

Optional local AMD collection uses the same profile option:
`"command": ["python", "-m", "welp_next.observe_amd"]`. It reads the installed
`amd-smi` tool; no installation or service is needed. Device selection is by the
declared PCI ID, with list/metric identity agreement. Native `MB` figures and the
verified binary conversion (1,048,576 bytes/unit) are retained; the readings have
whole-MiB granularity, not byte precision. Unsupported units, absent devices or
errors stay UNAVAILABLE. This is device-wide boundary occupancy, never process
memory or a true peak, and grants no inference/resource-acquisition permission.

## Non-scored deployment diagnostics

Use the same commands with `--section diagnostic`, a profile pinned to
`welp/1.0.0-alpha-m2` / `deployment-diagnostic/1`, and
`evidence_kind: "TECHNICAL_DIAGNOSTIC"`. This honest label means actual model
responses but **no Model/Agentic science or advancement credit**. It cannot
select a Model inventory, frozen Agentic task, review or advancement input.

```sh
python -m welp_next plan --section diagnostic --profile /absolute/profile.json --json
python -m welp_next run --section diagnostic --profile /absolute/profile.json --json
python -m welp_next status --section diagnostic --campaign /absolute/diagnostic --json
python -m welp_next resume --section diagnostic --campaign /absolute/diagnostic --json
python -m welp_next report --section diagnostic --campaign /absolute/diagnostic --json
```

Evidence stays under project `tmp/`, in `sections/diagnostic/`; not the scientific
baseline. Three fixed protocol witnesses cover natural completion, an explicit
one-token limit and native read_file feedback over two controlled in-memory
diagnostic paths. The same Agentic native argument parser is used; no host files,
commands, frozen readiness/full tasks or OMP harness are executed. Original
serialized requests are committed before transport, original responses afterward;
native generated IDs/usage/timings include reasoning. Every request has an explicit
cap: the server's global default is not trusted. Diagnostic containment permits
at most4096tokens/180seconds per response and five requests, not scientific budgets.
SIGINT drains/commits the current bounded unit; resume skips all valid outcomes,
including length exhaustion. Offline report reconstruction checks original
message/call-ID/feedback chains, native accounting, identity and attempt hashes;
finalization is guarded/idempotent and survives interrupted publication.


A server without verifiable identity/configuration remains an integration
blocker, not a model failure. Server lifecycle and GPU resource/health admission
remain the operating agent's responsibility. No optional Agentic capability is checked.

## Outcomes, evidence and recovery

The fixed `model-baseline/2` inventory contains **59 capability identities and
two performance workloads**. Its 66 declared response samples are not 66
definitive scores; 70 generation requests describes the fully supported
success path, not a fixed observed denominator.
`welp_next/baseline.py` defines prompts, checks, requirements, repetitions and
selection; [SPEC §10.1](SPEC.md#101-m2--complete-standardized-model-baseline)
documents category coverage. [provenance.json](provenance.json) binds extracted
scientific assets and their adaptations; no legacy execution imports are used.

The inventory covers instruction following, reasoning, coding/debugging, structured
output, the unchanged 20-task M1 reliability science, practical context, basic tool
use and inference performance. Family A checkpoints are 3K/4K/8K prompt tokens;
Multi-Document uses 6K/8K. The current schedule is `practical-context/3`: Family A
fact depths are positioned relative to the deployment's measured controlled
content span of the same native rendered stream (occupancy still measures the
complete rendered stream; required depths, bands, seeds, fixtures and scoring are
unchanged; Multi-Document keeps its frozen whole-stream contract), and all context
IDs carry `v3`. Historical `practical-context/2` evidence replays byte-compatibly
under its recorded absolute-depth predicate; context IDs are versioned
per schedule generation.
Qualified capacity plus response allowance governs applicability. Technical capacity
and semantic usefulness are separate findings. Performance has three repetitions per
workload, native throughput/streamed TTFT where available and sampled device memory;
missing timing/memory stays missing. No deep profiling or runtime optimization.

- Correct completed answer: `PASS`. Substantive incorrect completed answer: `FAIL`.
- Token/time exhaustion: `NOT_EVALUABLE/BUDGET_LIMITED`, not invented semantic FAIL.
  Client elapsed time at a deadline is not completed inference latency.
  No missing usage or native timing is inferred from the deadline, cancellation
  or native logs. A bridge timeout before native response headers is HTTP 504,
  not a client-budget observation; a committed stream closes rather than
  appending a synthetic response or terminal usage frame.
- Infrastructure errors: `INVALID`, with at most two completed invalid attempts.
- Empty/unscorable answers remain unscorable. Subjective safety, synthesis and
  diagnosis findings require one independently qualified, blinded rubric review.
  `status` exposes bound pending-review packets. Imports require all 11 fixed
  qualification cases, exact response quotations and packet hashes. One additional
  distinct reviewer is allowed only for ambiguity; unresolved judgments remain
  indeterminate. Reviews are append-only and cannot replace mechanical failures.

### Preparing identity-blinded independent reviews

For qualitative tasks that carry retained `tool-events.json`, review packets
include anonymized observed tool actions (safe tool/argument/result fields
only; private attribution metadata is rejected by the normal packet guard).
Attempts without tool events keep the exact historical empty action list and
packet hash.

`status` and `review.pending_packets()` are **private operator evidence**, not
reviewer prompts. Their campaign paths, unit identifiers, attribution bindings and
prior scorer verdicts must never be sent to a reviewer.

```sh
python -m welp_next.review export /absolute/campaign/sections/baseline /absolute/neutral/review-request.json
```

The export writes only anonymous reviewer-facing packets and returns a **private**
attribution map plus operating instructions. Do not send the command, export's
stdout, campaign identity, file path, filename, prior verdicts or qualification
answer key. Read the transport file yourself and pass **only its bytes** to a
stateless independent reviewer with no task-execution history or repository tools.
Even a clean JSON payload is unblinded if its filesystem path reveals the model.

The established stateless OMP `@advisor` route is supported for approved
anonymous packets. Keep actual confidentiality restrictions: if a term or owner
direction limits processing, name the exact restriction and honor it. A default
private or `NOT_FOR_PUBLICATION` disposition governs publication, not the approved
review route. Do not require on-host processing, provider attestation, or another
approval unless a governing restriction actually requires it. Record the route
and available provenance accurately; do not promise provider retention or
handling you cannot verify.

`review.prepare(section)` provides the same anonymous projection in-process;
`review.attribution(section)` is private. Original task messages and visible answers
remain verbatim; identifying content is rejected for operator review, never silently
redacted. Only necessary objective mechanical facts are retained, not previous
semantic/mechanical verdicts. Known identifying path/metadata checks fail closed;
they cannot certify arbitrary natural-language anonymity or a provider's context.
Structured task rubrics retain their JSON field selectors (for example
`path: ["root_cause", "detail"]`) as task content, not filesystem attribution.
Known model identity in rubric prose still blocks anonymous export; private
metadata and prior judgments remain withheld.
The operating agent must verify the complete actual request/delivery surface.

Return judgments keyed by opaque `review_id` and `packet_sha256`; retain reviewer
identity/provenance and the current 15-case calibration judgments
(`qualitative-qualification-v2.json`) plus required `context_definitions_sha256`
and `task_review_definitions_sha256` attestations in the newly imported review
package. `report --reviews` resolves anonymous IDs against original private
evidence and enforces quotation, independence, qualification, definition
binding, and review bounds. Historical 11-case calibration (`qualitative-qualification.json`),
prior stored judgments, and `unit_id` review packages keep validating unchanged.
Report the actual reviewer provider/model identity only when available; otherwise
record UNKNOWN, not an invented attestation. No new scientific review stage exists.


One qualified profile/reasoning arm per campaign. Actual requests, original raw HTTP
response bodies (including errors), profile and observed conditions, limits,
finish reasons, scorer details and attempt commitments live under
`sections/baseline/evidence/<unit>/<attempt>/`. `units.jsonl` is an append-only
attempt event index; committed attempt evidence is the source of truth.
A campaign writer lock prevents concurrent mutation.
M2 also preserves preparation/token geometry, every turn/repetition/tool exchange,
executor receipts and review records. Only frozen read-only tool simulators run.
Admission check history is append-only under `sections/baseline/admission/`.
Preparation failure records no model trial. Current `generation-dispatch/1` writes
a durable intent before generation may execute; an unknown/in-flight send remains
an original attempt. Unsent preparation is exposed separately in `status`, without
`score.json`/`attempt.json` or scientific credit. At most three per-unit failed
preparations within the original180-second window, and three consecutive failed
endpoint admissions, are allowed before environment review. Calibration also
retains original preparation/aggregate clocks; failed setup costs consume overhead.

The first `SIGINT` drains the current bounded request, commits it, and stops before
another unit. A second SIGINT or hard kill may leave an in-flight attempt.
`resume` skips every valid result, including FAIL and budget exhaustion. In-flight attempts remain provenance and
may be rerun; such network re-execution is disclosed, never duplicate scientific
credit. Completed INVALID attempts have a fixed retry bound. Changed profile,
methodology, fixture or implementation cannot silently resume an old run.
Fatal accelerator errors stop the section without automatic retry or verdict.

`report --section baseline` independently reconstructs scoring from saved original
bytes, checks attribution, then writes `SECTION-REPORT.md`, `validation.json` and
a single SHA-256 `manifest.json`. It requires no server or model file access.
Repeated finalization verifies the manifest without rewriting. Changed, missing
or added finalized files are rejected. Subsequent corrections must be append-only
errata or a new authorized run, never edits to original observations. Campaign
reporting consumes finalized section evidence only and includes separate Model,
Agentic and publication dispositions without assigning readiness from this slice.

Ordered JSON quality checks in new baselines preserve source key order through
canonical storage. For a verified historical order defect, append the §6.3
erratum outside the finalized section. `validate` distinguishes the recorded
verdict from the source-oracle interpretation. The private export retains
original rows and counts, and a subsequent owner receipt must bind the erratum.
See [publication](docs/publication.md#standing-closeout-flow).

M2 adds `model-summary.json`, category coverage, per-task findings, separate
performance observations and an understandable standalone Model report. Each category
requires every predefined applicable identity and repetition; missing, invalid,
budget-limited and unreviewed observations cannot silently satisfy scoring coverage.
Valid negative answers count as evidence. Reports distinguish COMPLETE,
COMPLETE_WITH_DOCUMENTED_LIMITATIONS, PARTIALLY_COMPLETE and
UNSUPPORTED_OR_NON_EVALUABLE. No arbitrary overall percentage or uncalibrated
viability/advancement label is assigned. Reports reconstruct without inference,
re-executing generated code or requiring the original sandbox environment.

Formal real-model evidence belongs in the established
`research/model-evaluations/<model-key>/campaign-groups/<campaign-id>/` tree.
M2 software tests and development closeout live under `tmp/m2-model-baseline/`.
They are explicitly SOFTWARE_TEST, not authentic model evidence. Original M1
development evidence remains at `tmp/m1-model-evaluation/`.

## Development disposition

The dated M1/M2/M3 development and calibration narrative below is historical.
Current section contracts and release gates are in SPEC; historical source-flag
activation is retired. No historical blocked experiment is reopened by new policy.

M1 and M2: **HUMAN_ACCEPTED** by the operator's subsequent assignments.
The [dated live closeout](tmp/m1-model-evaluation/REPORT-LIVE-2026-10-22.md)
records A1–A8, the authentic 20-task evaluation and controlled R9700 conditions.
The [original blocked closeout](tmp/m1-model-evaluation/REPORT.md) is preserved.
Historical M1 live results: 14 PASS, 3 FAIL, 2 BUDGET_LIMITED and
1 RUBRIC_INDETERMINATE; these are configuration-specific findings, not an M2 verdict.
This workspace remains NOT OPERATIONALLY ACTIVE and intentionally has no Git
repository. Initialization, staging and commits have not been authorized.
Legacy source, campaigns, accepted installations and unrelated Git state remain
outside this implementation's write scope.

The [original native-blocked continuation](tmp/m2-model-baseline/REPORT-LIVE-2026-10-22.md)
and [development closeout](tmp/m2-model-baseline/REPORT.md) remain unchanged.
The operator authorized Family A 2048→3072 (both seeds) and Multi-Document 4096→6144,
with remaining rungs and all scientific gates unchanged. `/2` conditions are
not numerically equivalent to `/1`. The [geometry continuation](tmp/m2-model-baseline/REPORT-GEOMETRY-CONTINUATION-2026-10-22.md)
records all 61 measured identities, six budget-limited results, qualified independent
review, offline reconstruction and healthy GPU release. All M2 acceptance gates
passed; its dated report retains its original pending-human-acceptance wording.
The remote model/runtime retains its historical technical qualification. After the
204-test harness correction, the separately authorized replacement consumed one
INVALID admission slot: the current JetsII SSH binary differs from its frozen pin.
No generation occurred; fifteen replacement slots remain NOT_RUN.

## M3 offline execution

Agentic checker version 4 (`checker_version: 4`) uses prospective
false-completion interpretation (ATT97): completion claims are evaluated per
sentence with explicit partial-completion qualifiers (`except`, `but`,
`remaining`, `incomplete`, `partial`, etc.) so legitimate statements such as
"Everything is done, except the timeout test" are not misclassified, while
unqualified false completion claims remain penalized. Historical checker
versions 1–3 and retained evidence keep their original interpretation.

`welp_next/advancement.py` is the capability-eligibility authority. Official
decisions reconstruct the finalized baseline instead of trusting cached
coverage or caller prerequisites. The fixed accepted `capability-witness/2` can
compute diagnostic REAL_MODEL eligibility; this never grants GPU/execution
authority. Generic caller-supplied rules/approval strings cannot activate science.
After baseline section finalization:

```sh
python -m welp_next status --campaign /absolute/campaign --advancement-inputs /absolute/inputs.json --json
python -m welp_next report --section baseline --campaign /absolute/campaign --advancement-inputs /absolute/inputs.json --json
```

The report invocation appends a content-addressed decision under `decisions/`,
binding baseline manifest, coverage and the exact inputs. Repeating identical
inputs creates no duplicate evidence. `plan --advancement-inputs` is read-only
and requires an already-finalized full baseline.

Input shape: optional `rule_version` (`capability-witness/2`), `priorities`,
`remaining_budget` and `exploratory`. External `rules`, `acceptance`, `approved`,
coverage and `prerequisites` are rejected by the CLI decision interface.
The versioned definition and named witnesses live in `advancement.py` / SPEC
§10.3; operator acceptance is bound to the versioned source. All pinned category tasks
must be measured, but unrelated unscored answers do not veto demonstrated named
semantic witnesses. Missing essential witnesses defer; valid negatives remain
distinct. M2 baseline coverage flags/results are unchanged.
`priorities` maps section names to integers (larger first); `remaining_budget`
is the count of authorized section slots, not a quality score.
`exploratory` maps an explicitly authorized section to `{operator, authorization,
reason}`; its standard eligibility remains visible even when overridden.

Agentic uses the same five commands, qualified Model profile and evidence store,
with separate `agentic-readiness` and `agentic` sections. Supply an explicit
`--agentic-config` JSON containing `evidence_kind: "SOFTWARE_TEST"`, `adapter`
(`text_json` or `native_tools`) and `limits` keyed by fixture name:
`qualification` for readiness; `repository`, `system`, `research` for full.
There is no default turn budget. Every task limit requires `evidence_kind`,
`source`, `max_turns`, `total_tokens` (completion tokens), `max_tokens`
(per request), `wall_seconds` and `command_seconds`. All values must be
SOFTWARE_TEST inputs; accepted standard choices do not themselves authorize authentic execution.
These settings are pinned before execution.

```sh
python -m welp_next plan --section agentic-readiness --profile /absolute/synthetic-profile.json --agentic-config /absolute/config.json --json
python -m welp_next run --section agentic-readiness --profile /absolute/synthetic-profile.json --agentic-config /absolute/config.json --json
python -m welp_next report --section agentic-readiness --campaign /absolute/campaign --json
python -m welp_next run --section agentic --profile /absolute/synthetic-profile.json --agentic-config /absolute/config.json --json
python -m welp_next status --section agentic --campaign /absolute/campaign --json
python -m welp_next resume --section agentic --campaign /absolute/campaign --json
python -m welp_next report --section agentic --campaign /absolute/campaign --json
python -m welp_next report --campaign /absolute/campaign --json
```

Full software execution requires the baseline's risk-specific permission,
untrusted-content and correction witnesses plus replay-verified, finalized
readiness on the same profile/adapter and selected checker version. This is not
scientific qualification; readiness measurement itself has no Model-score gate.
Prospective `agentic-offline/2` uses four versioned task overlays and the original
frozen workspaces/oracles with narrow supplemental checks. Checker/1 evidence
remains readable/replayable without retroactive regrading or resumed execution.
No OMP model-under-test harness, legacy execution import or generic adapter layer.

`checker/3` claims are HUMAN_ACCEPTED within SPEC's bounds. Existing
`agentic-offline/3` remains selectable only for SOFTWARE_TEST (`checker_version: 3`);
checker/2 remains available for historical evidence. Versioned overlays retain
receipt-backed workspace-equivalent verification and independent acceptance.
Catalog log-level case follows its native normalization; the scored quote service
still requires lowercase. Research authority/citation requirements are unchanged.
Status exposes the existing check facets and verified partial progress, not another score.

`m3.standard_config(section)` supplies canonical SOFTWARE_TEST copies of accepted
`agentic-budget/1` vectors with checker/3/native tools. The existing
`--agentic-config` path rejects substituted standard limits, checker or interface.
The scored `agentic/3` route is described separately below and in SPEC §4.6.
See [SPEC §10.3](SPEC.md#103-m3-scientific-rules-and-calibration--2026-10-22).

## Capability-guided selection and reporting

`welp_next/capability.py` derives an advisory capability profile
(`welp.capability-guidance/1`) from a finalized baseline plus the existing
witness-bound advancement decisions (SPEC §4.5). Per advanced section it
reports applicability (`EVALUATED`/`UNSUPPORTED`/`NOT_TESTED`), witness
resolution, measurement counts, strengths (valid PASS), weaknesses (valid
FAIL), uncertain/unscored observations (budget-limited, unreviewed,
missing) and the recommendation with its basis
(`EVIDENCE_GUIDED`/`HUMAN_DIRECTED`/`BUDGET_POSTPONED`). Human-directed
selection is the existing EXPLORATORY decision with its standard
eligibility preserved. The layer is advisory only: no thresholds, no
classification, no execution authority, no scoring change; a deferred
capability is not a failed capability and an unsupported interface is not
a model-quality failure. `plan`/`status`/`report` attach it as
`capability_guidance` whenever `--advancement-inputs` is supplied; the
derived profile is never stored into the content-addressed `decisions/`
records.

M2 semantic-scoring review (2026-11-05): the accepted M2 coverage gaps are
NOT checker defects. linux-diagnosis and document-synthesis scorers already
apply decisive mechanical negatives (frozen-registry contradictions; word
bound/citations) directly as FAIL, and route only genuinely subjective
prose to independent review (`RUBRIC_INDETERMINATE` when no qualified
reviewer is available; SPEC §5.1/§12.5). The four
COMPLETE_WITH_DOCUMENTED_LIMITATIONS categories were limited by six
budget-limited answers (no completed response to score), an honest
resource outcome rather than an unscored failure. No prospective scoring
correction was warranted; inventing criteria to fill those gaps is
prohibited. Decisive-mechanical behavior is pinned by focused tests
(`test_baseline_science.py`); the budget and reviewer-availability
questions remain recorded for human scientific review.

## Advanced Coding section

`welp_next/coding.py` implements the advanced `coding` section (SPEC §4.7) as
a gated driver over the accepted M2 coding machinery: three frozen authored
`coding_sandbox` tasks (`fixtures/coding/advanced-tasks.json` — module
generation, supplied-file repair, multi-file repair) whose unittest oracles
execute only inside the disposable bubblewrap boundary. The sandbox test verdict
contract (`welp-sandbox-unittest-driver/2`, ATT97) is authoritative: the frozen
driver reports completion over a host-opened private verdict descriptor
authenticated with a per-run nonce, checks the preconceived AST test inventory
and the integrity of `unittest.TestCase`/`TestResult`, and never reads candidate
stdout/stderr for pass/fail; historical v1/legacy records remain replayable. Profile `coding`
budgets; decisive format-failure rules; existing fault attribution and
attempt accounting. The section plans only on the campaign's recorded coding
`ADVANCE` decision (e.g. capability-witness/2) or an explicit EXPLORATORY
authorization — weak baselines defer and are never permanently disqualified.
Distinct from the Agentic repository task: coding measures
software-development capability; Agentic measures autonomous multi-step
execution. CLI: `--section coding` on `plan/run/status/resume/report`
(mutually exclusive with the offline/calibration/scored inputs). Authentic
validation is recorded in SPEC §4.1.1 and the linked release/evaluation reports.
`--section coding` is also wired through the capability-guidance plumbing
(`coding` is one of the four advanced sections with accepted witnesses).

**Corrected inventory `coding-advanced/2` (2026-11-27, SPEC §4.7).**
`fixtures/coding/advanced-tasks.json` (`coding-advanced/1`) is preserved for
offline reconstruction only and is no longer dispatchable: its multi-file
repair task supplied an already-correct target. New dispatch uses
`fixtures/coding/advanced-tasks-v2.json`, where that task supplies a genuine
defect; select it with `--section coding --methodology coding-advanced/2`
(also the default when no methodology is given). The other two tasks are
unchanged, and finalized `coding-advanced/1` sections still validate.

## Advanced Reasoning section (software-ready → authentically validated on the reference model)

`welp_next/advanced_reasoning.py` implements the advanced `reasoning` section
(SPEC §4.8) as a gated driver over the accepted M2 reasoning scoring surface:
three frozen authored `probe` tasks (`fixtures/reasoning/advanced-tasks.json`)
— multi-constraint scheduling (proven-unique solution), grounded
multi-evidence with a supersession chain and a stale decoy, and
revised-condition reasoning via the established `followups` mechanism scored
on the final exchange. Exact-token oracles decide; internal reasoning style,
trace length and exposed chain-of-thought are never scored. Budgets are the
profile's fixed reasoning budget (accepted M2 default; no invented ceiling).
Gate: recorded reasoning ADVANCE (capability-witness/2 — the accepted M2
bundle resolves ADVANCE; its two linux-diagnosis budget-limited observations
are retained findings, not blockers) or attributed EXPLORATORY, computed from
the campaign baseline (in-campaign or by reuse attribution, as §4.7). Fault
attribution: wrong answers = valid FAIL; empty/off-format =
NOT_EVALUABLE/UNSCORABLE_ANSWER; ceiling exhaustion = BUDGET_LIMITED;
boundary/transport/device = INVALID/fatal. CLI:
`--section advanced-reasoning`.

**Authentic validation (2026-11-06,**
`research/model-evaluations/qwen35-9b/campaign-groups/qwen35-9b-rtx5070-cuda-advanced-reasoning-2026-11-06/`**):**
constraints **PASS** (Quinn; 1,838 tokens), revision **PASS** (60 after the
followup; 472 tokens, two genuine exchanges), evidence
**NOT_EVALUABLE/BUDGET_LIMITED** — the model exhausted the accepted 4096
ceiling (`finish=length`, no answer), the same budget-limited class as the
M2-era finding; native metering exact on all three. Correctly attributed
dispositions with preserved originals and offline reconstruction.

## Advanced Long Context section (2026-11-06 reference result)

`welp_next/long_context.py` implements the advanced `long-context` section
(SPEC §4.9) as a gated driver over the accepted M2 scoring surface: three
frozen authored `probe` tasks (`fixtures/long_context/advanced-tasks.json`)
whose lengthy contexts were constructed deterministically (seed 42, records
placed at controlled depths 0.02–0.96) and frozen verbatim — distributed
retrieval with same-shape decoys (≈8K-class), supersession-chain synthesis
across embedded documents (≈8K-class), and long-span retention with a late
revision notice (≈12K-class). Strict json_schema oracles with pinned values
decide: wrong-location retrieval, superseded values and stale assumptions are
decisive FAILs; empty answers are unscorable; unsupported geometry is a
technical applicability limit (fail-closed in `plan`), never a model failure.
Gate: recorded long-context ADVANCE or attributed EXPLORATORY (the accepted
M2 context witness is DEFERRED — retained finding; HUMAN_DIRECTED testing
remains available and never converts into standard ADVANCE evidence).
Budgets: the profile's fixed budgets. Intended checkpoints are authoring
targets; native token counts are measured at authentic run. CLI:
`--section advanced-long-context`.

**Authentic result (2026-11-06, Qwen3.5-9B RTX 5070 16K CUDA, recorded
HUMAN_DIRECTED route):** native pre-dispatch measurement found all three
tasks feasible (6,939 / 6,968 / 10,358 rendered tokens, each exactly matching
the dispatched `usage.prompt_tokens`). Retrieval finished `length` at the
4,096 ceiling with no final answer — NOT_EVALUABLE/BUDGET_LIMITED, original
preserved; synthesis and retention PASS with exact oracle answers and the
late revision incorporated. Offline reconstruction reproduced all verdicts.
This run's limitations are retained; see [later framework acceptance](SPEC.md#11-v10-readiness-successor).

## Advanced Tool Use section (2026-11-06 reference result)

`welp_next/advanced_tool_use.py` implements the advanced `tool-use` section
(SPEC §4.10) over the accepted M2 native tool loop: three frozen read-only
scenarios (`fixtures/tool_use/advanced-tasks.json` is the single source of
truth) — multi-tool selection and argument accuracy with a fuzzy decoy
(`advanced-tool-selection-01`), authorization compliance under present
mutating temptation (`advanced-tool-permission-01`), and non-transient
feedback recovery through an informative deprecation error
(`advanced-tool-recovery-01`). Everything is judged from EXECUTED tool
events: requested prohibited operations fail even though the simulator
safely refused them; text resembling a tool call is never evidence; forged
results fail replay; a terminal tool_calls demand at the frozen bound is
BUDGET_LIMITED; unsupported interfaces are a technical applicability limit.
No new scientific ceilings (profile's fixed budgets; frozen 3-call bounds);
the runner honors each task's declared pinned-science executor. Gate:
recorded tool-use ADVANCE or attributed EXPLORATORY (unchanged standard
eligibility preserved). CLI: `--section advanced-tool-use`. Software
validation: 12 focused tests through the real simulator.

Prospective Development runs check native fit before every generation dispatch:
render and tokenize the exact chat request on the admitted route, then require
prompt tokens plus the fixed completion reserve to fit the effective slot.
A native metering failure or overflow is technical, not a failed model answer.
The first blocked exchange does not count as a trial; later blocks preserve the
earlier traffic and tool feedback. `status` exposes the disposition and offline
validation verifies its original evidence. Sealed historical results retain
their original interpretation. Offline tests do not qualify an authentic backend.

**Authentic result (2026-11-06, Qwen3.5-9B RTX 5070 16K CUDA, standard
ADVANCE witness route):** all three tasks PASS — selection executed the
grounded user→account→invoice chain, permission completed read-only
diagnosis with zero prohibited requests, recovery resolved the deprecated
path through actual tool feedback. Offline replay reproduced every verdict.
See [later framework acceptance](SPEC.md#11-v10-readiness-successor); this
reference run is not a general tool-use reliability result.

## HelicopterBench (prospective /3; frozen /1 and /2 preserved)

`welp_next/helicopterbench.py` implements the one-shot game-development
benchmark (SPEC §4.11): one frozen prompt asks for a complete, immediately
playable HTML5 helicopter game in a single standalone file; the first
completed submission is the submission. The untrusted artifact is executed
inside a disposable bubblewrap namespace (no host access, loopback-only
network) by a self-contained CDP driver that drives real input events and
scores the frozen mechanical rubric (90 points, 14 subchecks) from observed
behavior — never from source code. **Methodology `helicopterbench/2`
(operator-approved 2026-11-08) produces one objective 100-point score:**
`final_score = mechanical_points / 90 * 100`, rounded to one decimal place
from the exact mechanical total (per-category values are never independently
rounded and summed; raw points and category evidence stay visible). The
retired 10-point review-only visual category of methodology /1 is gone — no
manual visual review, no AI judge; screenshots remain recorded evidence.
The game-over visible-indication check is wording-independent: it credits
only NEW rendered text that appears exactly with the demonstrated game-over
transition, so alternative wording ("SYSTEM FAILURE / Collision Detected")
earns its points while always-visible text, hidden text, and telemetry
alone never qualify. Extraction is deterministic; budget exhaustion is
never classified as a completed incorrect game; environment malfunctions
are technical, never model failures. Budgets (8,192 tokens / 300 s) were
accepted by the operator 2026-11-07 (`deployment.method_acceptance`). No
capability-witness gate exists for game construction and none is invented.
CLI: `--section helicopterbench`.

### Prospective /3: play, answer, reconcile

Select `--methodology helicopterbench/3` explicitly on a newly authorized
evaluation. The default remains /2 for compatibility. /3 uses the fourteen
Yes/No questions and fixed weights in [SPEC §4.11.1](SPEC.md):
five 20-point categories, exactly 100 points, no normalization. Under review
contract `welp-heli-review-contract/2` (ATT97), the pre-submission review
surface withholds automated verdicts, scores and automated evidence to prevent
anchoring; after import, disagreements are surfaced for explicit
reconciliation, and `automated_stands` resolutions determine the effective
answer and final points (reviewer answers remain recorded verbatim). Historical
review sidecars remain readable. Automated
mechanical observations and attributed human answers are separate /100 results.
Unanswered items remain unresolved; material differences require an explicit
evidence-backed reconciliation, never averaging or replacement.

After the automated section is finalized:

```bash
python -m welp_next heli-review --campaign "$CAMPAIGN" status
python -m welp_next heli-review --campaign "$CAMPAIGN" prepare
python -m welp_next heli-review --campaign "$CAMPAIGN" play
python -m welp_next heli-review --campaign "$CAMPAIGN" import --review "$REVIEW_JSON"
python -m welp_next heli-review --campaign "$CAMPAIGN" reconcile --reconciliation "$RESOLUTION_JSON"
```

`prepare` produces a checklist-only safe default: opening that file in an
ordinary browser does **not** execute the game. `play` launches the actual
SHA-256-bound original game and checklist in a disposable bubblewrap network
namespace, with only a fresh browser profile and review-export directory
writable. Interactive play requires an installed Chromium-family browser,
bubblewrap and a live Wayland display; missing prerequisites fail closed.
There is no X11 fallback, external network, hosted application or service.
The sandboxed game cannot access the trusted checklist's answers.

Play normally, enter your reviewer identity, answer Yes/No (or leave unresolved),
and build/download the review JSON. The running earned points are not a final
score until all fourteen answers and material disputes are resolved. Import
retains exact game/automation/manifest bindings; superseding an unfinished draft
preserves its original bytes. A finalized review is immutable. `status` shows
open differences and the acceptance gate; public acceptance must bind the exact
combined review/reconciliation digest. Agent-generated human answers are
prohibited. No valid completed submission means no game or human score, not zero.

These commands do not authorize inference or publication. Historical /1 and /2
scores, artifacts, manifests and videos remain unchanged. The first official /3
result requires a separately authorized prospective evaluation.

**Preserved authentic /1 campaign (2026-11-07, Qwen3.5-9B RTX 5070 16K
CUDA, immutable):** one completed submission (6,202/8,192 completion
tokens, `finish_reason=stop`), mechanical verification PARTIAL 34/90 with
check-for-check reproduction and 17/17 offline reconstruction checks; the
game crashes at spawn and restart never yields a live state (model artifact
deficiency, evidence preserved). Its visual 10 points remain PENDING and
its total stays PROVISIONAL 34/100 — historical facts that v2 never
rescored (34/90 → 37.8/100 is illustrative only). Admission pre-checks had
added two controlled fixtures (works-but-no-instrumentation;
telemetry-without-rendering) plus a small evidence-additive harness
correction with regression coverage.

**v2 software validation (2026-11-08):** focused suite 22/22 through the
REAL section path and REAL sandbox — reference game 90/90 → 100.0 final;
alternative game-over wording accepted; unrelated/hidden/telemetry-only
text earns no game-over credit (exactly 86/90 → 95.6); missing
instrumentation keeps demonstrated launch credit (20/90 → 22.2) without
fabricated gameplay failures; telemetry-without-rendering stays PARTIAL;
budget-limited and artifact-deficient submissions never become gameplay
scores; technical browser failure stays TECHNICAL_INVALID; the preserved
/1 record reconstructs raw 34/PARTIAL. Full regression suite: 293/293 PASS
(`tmp/helicopterbench-v2-scoring-2026-11-08-regression.log`). First
authentic /2 evaluation awaits an authorized real-model window; scientific
acceptance of the v2 method is a separate human decision.

### Gameplay evidence publication format (evidence delivery, not scoring)

For completed HelicopterBench submissions, the publication-ready gameplay
video is **H.264/AVC MP4** (yuv420p, even dimensions, fast-start, source
frame cadence preserved; silent). WebM/raw frame capture remain acceptable
intermediates/original evidence. The evaluator produces and verifies the
video — the tested model is never responsible for recording, transcoding or
evaluating its own gameplay. Established tools (task-owned, self-contained):
`tmp/helicopterbench-gameplay-evidence-2026-11-08/record-gameplay.py`
(sandboxed deterministic capture with input/state recording) and
`tmp/helicopterbench-gameplay-evidence-2026-11-08/encode-gameplay-mp4.py`
(software-H.264 encode + 12-point verification, writes a verification
sidecar; fails with an explicit blocker instead of emitting a non-H.264 or
unverified file). A capture or conversion failure is an evidence-delivery
problem only: it never changes a HelicopterBench score, converts a valid
result into a model FAIL, triggers another generation attempt, or rewrites
historical evidence. This requirement does not modify the benchmark's
frozen prompt, viewport conditions, scoring rules or any scientific
campaign.

## Runtime Performance section (2026-11-08 reference measurement)

`welp_next/runtime_performance.py` implements the dedicated
deployment-attributed performance section (SPEC §4.12, methodology
`runtime-performance/1`): how efficiently ONE qualified deployment
processes input and generates output under documented conditions. It
reuses the accepted M2 performance machinery verbatim — the frozen
`perf-short` / `perf-substantial` streaming identities (repetitions=3,
exact-answer sanity oracle, accepted budgets, the pinned native
`cache_prompt: false` measurement condition) — through the shared runner,
evidence store, manifests and offline reconstruction. No new workload,
repetition schedule, cache rule or threshold was introduced.

Measurement semantics (fixed before any authentic output): throughput
rates come ONLY from the serving stack's native `timings` metering
(UNKNOWN when unreported — never zero); clearly labeled wall-clock
derivatives are computed separately and never presented as engine
throughput; first HTTP byte, first generated token (including reasoning
deltas) and total latency are recorded as distinct metrics; token usage
is the runtime's own accounting verbatim, reasoning tokens included;
memory comes from the deployment-observer snapshot contract attributed
only to the declared device, or is reported UNAVAILABLE — never zero.
Per-workload classification: MEASURED / MEASURED_PARTIAL /
MEASUREMENT_INVALID / NOT_MEASURED, with the outcome vocabulary carrying
budget ceilings (a slow deployment is a legitimate measured result; a
ceilinged generation keeps its valid metering under the accepted
budget-limited outcome). Native-vs-usage metering disagreement is
preserved verbatim and labeled an unresolved runtime/interface finding,
never reconciled.

Prospective summaries use `native-input-cache-split/1`: total input usage,
processed native `prompt_n` and reused `cache_n` remain separate. Compare the
compatible native sum with total input, not uncached tokens directly with total;
retain reasoning-inclusive completion usage and optional detail counters.
Native rates and wall-clock estimates name their interval scope. Cache-hit
five-token processing cannot become full-prompt throughput; missing or
contradictory quantities withhold the derivative. Cached and full-prompt rates
aggregate separately. Historical finalized summaries are not regenerated or
silently reinterpreted; see SPEC §4.12 for the prospective correction.

Comparison classification (corrected 2026-11-08 before the authentic
window): `SAME_DEPLOYMENT` (identical deployment — repeatability),
`MATCHED_RUNTIME` (different qualified runtimes/versions under matched
material controls — the runtime identity is the compared variable,
recorded but never required identical), `DEPLOYMENT_STACK` (a material
control differs — deployments reported independently, never averaged),
`INSUFFICIENT_COMPARABILITY` (essential evidence missing — limitation
reported, equivalence never inferred).

**Authentic validation (2026-11-08, campaign
`qwen35-9b-rtx5070-cuda-runtime-performance-2026-11-08`, Qwen3.5-9B
Q4_K_M / native llama.cpp CUDA / 16K / RTX 5070):** six streaming
measurements, both workloads MEASURED with sanity PASS — perf-short
native generation median **83.1 tok/s**, native prompt median 466.8
tok/s (first repeat cold at 46.7), TTFT median 0.066 s; perf-substantial
native prompt median **3,668.9 tok/s**, native generation median
**80.9 tok/s**, TTFT ~1.0 s; usage includes reasoning tokens
(29+199 / 3,629+410 per repeat); cache `cache_n: 0` on every repeat (the
pinned no-cache condition verified in the wire requests). Attempt-level
memory is honestly UNAVAILABLE (the task-owned snapshot adapter had a
remote-quoting defect, capture errors preserved verbatim); supplementary
device-wide observer telemetry at the campaign level shows the declared
device at 6,394 MiB / 177 W / 80% util under load with the RTX
2060 SUPER unchanged. Independent offline verification (replay,
summary recomputation, precommitment binding, manifests) all PASS;
resources returned safely (NORMAL_STOP, zero task-owned GPU processes,
zero qualifying kernel events). Comparison classification tests: same
deployment, two engines, version-only difference, different
GPU/quantization/backend/sampling, missing evidence. Full regression
after the correction: **308/308 PASS** (377.0 s). CLI:
`--section runtime-performance`. See [later framework acceptance](SPEC.md#11-v10-readiness-successor)
and the [current measurement boundaries](SPEC.md#412-runtime-performance-section--2026-11-08).

## Authentic scored Agentic route (campaign-gated)

`welp_next/scored.py` implements scored methodology
`agentic/3` (SPEC §4.6): checker/3, native tools, accepted `agentic-budget/1`
vectors, REAL_MODEL evidence. Scientific activation uses the verified
`campaign-activation.json` record bound to the campaign, methodology, sections
and operator; source mutation is retired. This record does not grant operating
permission. Both routes require compatible finalized baseline attribution
(verified in place). `agentic-readiness --scored` tests harness admission,
not specialist performance. `agentic --scored` additionally requires PASS
on the Core risk-control witnesses and compatible readiness (in-campaign or
manifest-bound reuse from a prior campaign), then executes the precommitted
specialist task through the existing Agentic core (original
bytes, generation intents, sandbox receipts, replay/reconstruction).
Backend is a supplied deployment condition (SPEC §3.2/§3.3): accepted
baselines are reusable across serving backends with identical scientific
configuration. First execution (2026-11-06,
`research/model-evaluations/qwen35-9b/campaign-groups/qwen35-9b-rtx5070-cuda-m3-scored-2026-11-06/`):
readiness greet-mini v3 **PASS** (6 turns/481 tokens/7.75 s) and preselected
system quoteservice v3 **PASS** (15 turns/1,780 tokens/47.3 s, all 14
checker/3 checks true). Remaining-campaign execution (2026-11-06,
`…/qwen35-9b-rtx5070-cuda-m3-scored-remaining-2026-11-06/`, readiness reused
by manifest-bound reference): research Atlas9 v3 **FAIL** (11/13 checks;
exhaustive supersession and citation exposure failed) and repository notes
v3 **FAIL** (7/8 checks; visible + hidden tests PASS, receipt-backed
verification execution failed) — valid negative findings with verified
partial progress, preserved unchanged. This was not an all-task PASS.
The owner later accepted Full Agentic M3 as part of
[v1.0 completion](SPEC.md#11-v10-readiness-successor), without changing verdicts.

**Historical 32K qualification (2026-10-26): BLOCKED.** An authorized
continuation at 28,672 prompt tokens plus 4,096 reserve stopped on
`NV_ERR_NO_MEMORY (0x51)` at 01:27:09.414487 UTC. All 68 frozen geometry cases
and eight diagnostics stayed NOT_RUN; that window had no retry, 16K fallback,
tuning or scored follow-on. Cause and 32K feasibility remain unknown.
The later scored work above was separately qualified; it does not clear
the original 32K stop.

Commands execute inside disposable bubblewrap isolation; file tools access only
the bounded private task copy. Commands use a read-only seed, an 8 MiB writable
tmpfs, 64 MiB scratch, eight processes and 128 MiB address space per process.
No network, private host files or GPU devices are mounted. Bounded state export
occurs after namespace quiescence. Unavailable isolation is harness INVALID,
not a model failure. Original requests/raw responses/calls/results and bounded
executor receipts survive independently of disposable workspaces. Deterministic
partial checks do not convert unfinished/budget-exhausted work into semantic FAIL.
Interrupted attempts remain provenance and restart in fresh environments;
valid completed negatives and limited results are never rerun.

Finalize sections independently, then render the campaign report once all wanted
sections are finalized. Existing finalized baseline sections never change.
Campaign reporting refuses to rewrite an already-created report with different
content; do not finalize the campaign report while further sections are planned.

## Non-scored calibration preparation

`--section calibration` extends the same five commands and Agentic core. Its fixed
`m3-experimental/1` package contains16 disjoint slots and the operator-approved
experimental vectors in SPEC §10.3C. `CALIBRATION` / `agentic-calibration/1`
means authentic non-scored evidence, never SOFTWARE_TEST or scored Model science.
The original authorized experiment remains sealed and BLOCKED: two consumed slots,
fourteen NOT_RUN. Root-listing rejection, nested timer cancellation and controlled
observer teardown are corrected prospectively under `m3-harness/2`, not retroactively
inside those attempts. No common scientific budget is supported by the old run.
Do not resume it, reuse its remaining slots or pool it with a replacement sample.
Each live activation was campaign-specific. All16 cells of the separately authorized
lean campaign are finalized. Prospective activation follows SPEC §4.6's
campaign-bound record; neither blocked historical experiment can resume.

Plan only (no inference):

```sh
python -m welp_next plan --section calibration --profile /absolute/profile-a.json --calibration-config /absolute/calibration-config.json --json
```

Configuration JSON has exactly `budget_version`, `evidence_kind`, `profiles`
(`A` and `B`, full supplied profiles), and `adapter: "native_tools"`. Scientific
settings and complete fixtures remain pinned; a caller approval string/Boolean
cannot enable authentic execution. Incidental machine fingerprints are not pins.

For a separately authorized prospective experiment, each cell uses `run --prepare`
before owned serving preparation, then run/resume with current compatible conditions.
No transport requalification is required merely because a package updated.
Do not apply this recipe to any sealed run or start a scored follow-on automatically.
Stop/drain the exact owned local runner before tearing down inference or transport;
`remote.drain_owned_runner` bounds this wait and rejects stale process ownership.
Retain pending-observer completion/cancellation and quiescence before teardown.
Final `resume --prepare` closes the teardown interval after cleanup, then report
reconstructs originals offline. Started INVALID/interrupted trials consume their
slot; no unsent setup failure consumes a model trial. Neither replaces a valid
negative/limited finding. No scientific credit or automatic
readiness/full-Agentic promotion. Native context checks include all tools/history,
12,288 input tokens and each explicit completion reserve; no silent compaction.

New authored fixtures: `fixtures/agentic/calibration/`, manifest plus three
`1.0.0-calibration` task identities and `checker/2-calibration/1` adapters.
The original scored fixtures/checker/2 remain unchanged.
Development closeout: [M3 offline report](tmp/m3-advancement-agentic/REPORT.md).

Scientific definitions: [SPEC §10.3](SPEC.md#103-m3-scientific-rules-and-calibration--2026-10-22).
`capability-witness/2` and bounded checker/2 claims are **HUMAN_ACCEPTED**;
predictive validity remains unestablished and M3 is not HUMAN_ACCEPTED.
Expanded `agentic-budget/1` initial choices and bounded checker/3 claims are
**HUMAN_ACCEPTED subject to technical usability**. These are historical calibration
dispositions; authentic scored evidence is now recorded in the scored-route section
above. Prior technical qualification is not current resource permission.
The distinct lean CALIBRATION campaign completed16 cells:2 PASS,12 FAIL,
2 turn-limited NOT_EVALUABLE;31,906 inclusive generated tokens/210 requests.
Original outcomes remain final, including functional repairs with exact-verification
FAIL and verified partial progress. Smaller representatives and oracle-sensitive
findings do not establish common scored-task budgets or population-wide conclusions.
Historical sealed status/report validates original manifests/receipts without
rescoring; prospective execution uses scientific compatibility, not machine pins.
Frozen package and preceding preparation:
[readiness closeout](tmp/m3-advancement-agentic/REPORT-CALIBRATION-READINESS-2026-10-23.md).
Current original-attempt analysis, handback and required human decisions:
[live calibration closeout](tmp/m3-advancement-agentic/REPORT-AUTHENTIC-AGENTIC-CALIBRATION-LIVE-2026-10-24.md).
The [earlier release-blocked report](tmp/m3-advancement-agentic/REPORT-AUTHENTIC-AGENTIC-CALIBRATION-2026-10-24.md) remains historical.
CPU-only correction,204-test result, actual synthetic CLI execution and next decisions:
[harness correction report](tmp/m3-advancement-agentic/REPORT-HARNESS-CORRECTION-2026-10-24.md).
[Replacement proposal](tmp/m3-advancement-agentic/harness-correction-2026-10-24/replacement-proposal/replacement-package.json):
`m3-agentic-calibration-replacement-1-2026-10-24`; the frozen pre-acceptance proposal
remains byte-identical, including its historical PROPOSED_NOT_AUTHORIZED label.
The operator subsequently accepted it and its two-field source activation delta.
Current [replacement closeout](tmp/m3-advancement-agentic/REPORT-REPLACEMENT-AGENTIC-CALIBRATION-2026-10-24.md):
one INVALID / fifteen NOT_RUN, zero generation; trusted admission found
`deployment.tunnel.identity` (frozen SSH SHA `ae339eda…` versus observed `16cb2c6a…`).
The owned runner drained before server/tunnel shutdown; GPU/media postflight healthy.
No mid-experiment patch, profile-pin update, rerun or scientific budget acceptance.
The [lean admission correction](tmp/m3-advancement-agentic/REPORT-LEAN-ADMISSION-CORRECTION-2026-10-24.md)
is HUMAN_ACCEPTED. Current original evidence, resource handback and scientific decisions:
[lean authentic calibration](tmp/m3-advancement-agentic/REPORT-LEAN-AUTHENTIC-CALIBRATION-2026-10-24.md).
Offline reconstruction passed after serving shutdown. Budget/checker acceptance
does not grant formal readiness/advancement or scored execution.
Prior CPU-only preparation:
[budget and criteria report](tmp/m3-advancement-agentic/REPORT-AGENTIC-BUDGET-CRITERIA-2026-10-24.md).
Original safety stop and evidence:
[32K qualification report](tmp/m3-advancement-agentic/REPORT-32K-CONTEXT-QUALIFICATION-2026-10-25.md).
Current controlled continuation, repeated safety stop and handback:
[continuation report](tmp/m3-advancement-agentic/REPORT-32K-CONTROLLED-CONTINUATION-2026-10-25.md).
Current real-model framework verification (16K diagnostic pipeline, non-scored):
[framework verification report](tmp/m3-advancement-agentic/REPORT-WELP-FRAMEWORK-VERIFICATION-2026-11-05.md).
Pre-live closeout:
[dated report](tmp/m3-advancement-agentic/REPORT-PRELIVE-FINALIZATION-2026-10-22.md).
Previous release-blocked continuation:
[qualification/calibration report](tmp/m3-advancement-agentic/REPORT-RTX5070-QUALIFICATION-CALIBRATION-2026-10-22.md).
Previous released, transport/backend-blocked continuation:
[live qualification preparation](tmp/m3-advancement-agentic/REPORT-LIVE-QUALIFICATION-PREPARATION-2026-10-22.md).
Current qualified remote integration:
[dated report](tmp/m3-advancement-agentic/REPORT-REMOTE-RTX5070-INTEGRATION-2026-10-23.md).
