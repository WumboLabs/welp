# Evaluation publication operating contract (WELP v1.0 successor)

This contract governs how finalized WELP evaluations become public scientific
records. Publication is a deterministic, offline transformation plus an
established central-registry workflow — never an evaluation step, and never a
gate on the evaluation core.

**Owner website-publication policy (2026-12-03):** The November 28 blanket
hold is lifted. For scientifically accepted, publicly registered events, use
the existing verified pin, derivative sync, publisher review, deploy and
live verification workflow. Preserve historical `DEFERRED_BY_OWNER`
dispositions and immutable scientific records; do not report a backlog event
as published on the website without event-specific live verification.
Section-specific privacy, licensing, evidence integrity and acceptance gates
still apply. Unaccepted results remain `NOT_FOR_PUBLICATION`.

> **Hosted API evaluation family (`WELP v1.12.0`):** `hosted-baseline/1`,
> `hosted-coding-advanced/1`, `hosted-reasoning-advanced/1`, and
> `hosted-long-context-advanced/1` (`evaluation_family: "Hosted API"`)
> are explicitly selectable, independent evaluation methodologies whose
> denominators (`58` capability identities + `2` separate API performance
> workloads for baseline; `3` coding tasks; `3` reasoning tasks; `4` long-context
> tasks), client-observed API timings, pricing schedules, derived expenditure
> estimates, and `UNKNOWN` backend properties must never be merged into shared
> rankings or aggregates with local `model-baseline/*`, `model-baseline-text/*`,
> or local Advanced records (nor across Hosted baseline and Hosted Advanced).
> Synthetic tests (`SYNTHETIC_HOSTED_TEST`) are permanently ineligible for
> scientific acceptance or disclosure (`NOT_FOR_PUBLICATION`), and production
> `HOSTED_API` profiles forbid `inprocess_handler`, `memory_provider`, and RFC
> 2606/6761 reserved test origins. Authentic Hosted campaigns use the dedicated
> append-only Hosted acceptance and disclosure workflow in
> `welp_next/hosted_publication.py` (`welp-hosted-scientific-acceptance/1`,
> `welp-hosted-disclosure-authorization/1`, and `welp.hosted-public-export/2`),
> requiring section-specific acceptance-grade replay assurance (never diagnostic
> `MANIFEST_AND_STORED_SCORER_ONLY`) and supporting single-section and combined
> multi-section derivatives (`--combined-spec`): scientific acceptance binds exact
> sealed evidence and review digests while remaining privately held
> (`ACCEPTED_PRIVATE`, eligible as a historical baseline for Hosted Advanced
> execution without public disclosure); a single-section `PUBLICATION_READY`
> derivative requires separate explicit disclosure authorization, and a
> multi-section `PUBLICATION_READY` combined derivative (`>1` section) requires
> an explicit `combined_disclosure` (`authorization_mode: "COMBINED_MULTI_SECTION"`,
> prepared via `hosted disclosure-prepare --combined-spec`) binding exact
> `included_sections`, exact per-section manifests & acceptances, and the exact
> combined `derivative_content_sha256` (separate per-section disclosures alone
> cannot assemble a `PUBLICATION_READY` multi-section derivative), plus immutable
> exporter attribution bound by `derivative_envelope_sha256`, independent
> cross-version verification, and strict `hosted_public_safe` isolation; see
> [`docs/hosted-api.md`](hosted-api.md#9-hosted-scientific-acceptance-disclosure-authorization--public-safe-derivatives-development-prospective-att112).

## Four layers

| Layer | Authority and use |
|---|---|
| [wumbolabs.dev/evaluations](https://wumbolabs.dev/evaluations/) | Human-facing discovery, model summaries, and ordinary sharing. A deterministic derivative of the central registry. |
| [WumboLabs/evaluations](https://github.com/WumboLabs/evaluations) | Canonical public scientific registry: event reports, profile metadata, and public-safe supporting evidence. Exact citations use repository + full commit SHA + relative file path. |
| Local `research/model-evaluations/` tree | Working science, authoritative campaign reports, raw evidence, and internal audit material. Scientific conflicts resolve here; publish an attributed correction rather than rewriting a frozen public event. |
| External model archive | Large model artifacts and verified archive manifests; weights are never Git evidence. Formal evaluation uses a verified local artifact copy. |

A profile is a scientific surface, **not a repository boundary**. Never create
a new `eval-*` repository for a model, profile, campaign, or event. Historical
repositories are immutable provenance, not future publication targets.

## Identity

- `model_id`: stable model identity and one human-facing Evaluation page.
- `profile_id`: materially distinct artifact/quantization, runtime, or
  deployment topology. Multiple events can characterize the same profile.
- `event_id`: globally unique scientific/publication event; WELP campaigns
  export with `event_id = campaign_id` and `event_type =
  welp-recharacterization`. A context-only event cannot supersede unrelated
  model-role findings.

Registry paths: `models/<model_id>/model.json`,
`models/<model_id>/profiles/<profile_id>/profile.json` (schema
`wumbolabs-eval-profile/2`, explicit `event_ids`), and ordinary events at
`models/<model_id>/events/<event_id>/REPORT.md` with the structured export.
`registry.json` in the central repository owns model/profile/event
relationships; generated indexes and the website's `data/labs-registry.json`
are reproducible derivatives, never a second hand-maintained registry.

## Standing closeout flow

**Evaluation → verify → review → HUMAN_ACCEPTED → automatic public-safe
publication, with no second approval.**

1. **Evaluate.** Complete the authorized WELP campaign. Never start a
   benchmark, inference, or download merely to satisfy publication work.
2. **Verify.** Every section must finalize and replay-verify:
   `python3 -m welp_next validate --campaign CAMPAIGN` exits 0. Then export:
   `python3 -m welp_next.publication CAMPAIGN DEST` produces the canonical
   `wumbolabs-labs-publication/1` envelope with independent `welp_sections`
   and `profile_conditions` facets. The export keeps every finalized section,
   and validation covers all original manifests. Section facets retain the
   original runtime performance summary (`overall`, `workloads`,
   `timing_interpretation`: native/cache timing distinctions, missing metrics
   and memory limits as recorded), artifact shard `bytes`/`sha256`
   provenance, `serve_model_id` in `profile_conditions`, and
   `capability_advancement` decisions reconstructed from the exact original
   saved decision inputs (a decision that does not reproduce fails the
   export closed). Configured context is `context.configured_capacity_tokens`,
   not a validated practical default; `practical_default_tokens` stays null
   without a separate supported practical-profile finding. Bounded context
   task results retain their original measured geometry. The export requires
   an existing disposition in `summaries/website-publication.json` and retains it:
   `WEBSITE_READY`, `WEBSITE_PUBLISHED`, `WEBSITE_BLOCKED`, or
   `NOT_FOR_PUBLICATION`. Unreviewed exports stay at
   `PENDING_HUMAN_GATE` evidence state and cannot invent a public citation.
   Excluded and missing identities remain explicit rows: `NOT_RUN`, no numeric
   score, frozen exclusion reason, technical applicability, coverage impact,
   attempted/not-attempted and original outcome where present. Valid but
   non-evaluable attempts retain their original facets; they are not zeros or
   semantic failures. A partial export is technical reporting, not permission
   to publish. Missing performance metrics are explicit by workload and repeat;
   on a partial baseline, the public measurement fields use null (or the
   existing unknown sentinel) for unavailability. Client elapsed time is
   still retained as an observation, not substituted for TTFT or a native rate.
   Verified ordered-check errata appear in the baseline's `scoring_errata`
   facet and public-safe limitations. They show the recorded outcome and the
   interpretation under the pinned source check separately. All original
   rows, totals, review outcomes and advancement decisions remain unchanged.
   A missing erratum for a demonstrated discrepancy is reported separately
   from original manifest verification and blocks acceptance.
3. **Review.** A human scientific review of the finalized, verified record is
   performed outside the framework. The operator records the decision as a
   receipt, schema `welp-scientific-acceptance/1`:
   - `decision`: exactly `HUMAN_ACCEPTED`;
   - `campaign_id`: the reviewed campaign (must match the export);
   - `reviewed_at`: `YYYY-MM-DD`;
   - `basis`: public-safe prose describing the scientific acceptance basis;
   - `review_source_sha256`: SHA-256 of the private original decision source,
     bound by hash. Source bytes are never exported;
   - `section_manifests`: `{section: manifest_sha256}` covering exactly the
     accepted section subset; every named hash must equal the export's
     finalized-section manifest hash.
   - For a reconciled baseline, `scoring_errata_sha256`: `{unit_id:
     erratum_sha256}` covering exactly that baseline's verified sidecars.
     The owner's review basis must acknowledge the correction, its original
     recorded outcome and its scope. Omit this field for unaffected baselines.
   - Optional `excluded_sections`: when the owner defers optional specialist
     sections from this acceptance, every omitted finalized section appears
     here, mapped to `{manifest_sha256, status: "DEFERRED_BY_OWNER",
     reason}` — the original manifest hash plus a non-empty, public-safe,
     owner-directed basis. Only optional specialist sections may be
     excluded; `baseline` and `runtime-performance` cannot be omitted when
     present, and required baseline dependencies remain verified in place.
     A receipt without this key keeps the
     historical full-scope meaning: `section_manifests` must then cover
     every finalized section.
   - For `helicopterbench/3` only, `helicopterbench_human_review_sha256`: the
     exact completed, reconciled human-review sidecar digest. This additional
     binding prevents replacing a review while retaining the same automated
     section manifest. Historical /1 and /2 receipts do not gain this requirement.
4. **Apply acceptance.** Export again with
   `--acceptance RECEIPT.json --review-source DECISION_SOURCE`. The module
   binds the decision to the evidence and fails closed unless: the receipt is
   a recognized `HUMAN_ACCEPTED` receipt for this campaign with a valid date
   and non-empty basis; the decision source hash matches; every accepted
   section is `REAL_MODEL` (only actual model findings enter public
   closeout); the receipt's section manifests equal the accepted sections'
   manifest hashes, with every omitted finalized section carrying an
   explicit owner deferral; no unit carries an unresolved technical
   `INVALID` outcome; and the export passes the public-safety scan.
   A baseline with an unresolved ordered-check discrepancy cannot be accepted.
   A reconciled baseline requires a receipt binding each exact verified erratum
   in addition to the original section manifest and private decision source.
   Acceptance covers exactly the receipt's `section_manifests` subset. The
   accepted overlay `welp_sections` then contains only accepted sections;
   when exclusions exist it is marked `acceptance_scope: "SELECTED_SECTIONS_ONLY"`, and
   each accepted section keeps every original row including FAILs; deferred
   sections move to an `excluded_sections` facet retaining section,
   methodology, profile/manifest and report provenance, `accepted: false`
   and the deferral reason — never scores, and never a reclassification of the
   original outcomes (a deferral is owner scheduling, not FAIL/INVALID/
   NOT_RUN). Exclusions never bypass validation: the export still verifies
   every original manifest. The normal baseline gate requires complete
   applicable evidence, including required performance measurements, with no
   exclusions when `full` was precommitted. Under the owner-approved
   documented-limitations policy, a `COMPLETE_WITH_DOCUMENTED_LIMITATIONS`
   baseline may include indeterminate capability outcomes only when each is
   an individually replayed, finalized and actually attempted `VALID`
   execution with `NOT_EVALUABLE / UNSCORABLE_ANSWER`, `NOT_SCOREABLE`,
   and limits `NONE`. Pending adjudication, missing attempts and invalid or
   interrupted evidence do not qualify. The manifest-bound acceptance must
   acknowledge the limitation: the receipt basis describes the unscorable
   outcome(s), and the retained owner decision names each identity and reason
   explicitly (for example, `task-id: NOT_EVALUABLE / UNSCORABLE_ANSWER` or
   “The indeterminate Core outcome was task-id, with an unscorable answer.”).
   Retain the original coverage status and per-identity facets, disclose the
   actual outcome breakdown and report the applicable and definitively
   scored denominators separately. Indeterminate identities remain applicable
   but earn no capability credit and are not failures. The separate
   [partial-baseline path](#partial-baseline-acceptance) still does not waive
   any mandatory capability evidence, other review or publication gate.
   An accepted `helicopterbench/3` section
   keeps the attributed-human-review binding below; a deferred section
   keeps its recorded state.
   There is no approval flag: a plain export of a
   held or unreviewed campaign can never publish. Existing explicit holds do
   not disappear through acceptance — `WEBSITE_BLOCKED` requires resolving
   the exceptional website hold first. Only the default NOT_FOR_PUBLICATION
   development hold may advance through acceptance; an explicit nonpublication
   reason requires separate correction. An accepted export gains disposition
   `WEBSITE_READY` with the embedded `scientific_acceptance` receipt (which
   carries any `excluded_sections` deferral records) and
   reason "HUMAN_ACCEPTED scientific review; routine public-safe publication
   is standing-authorized."
   HelicopterBench /3 additionally requires the separately attributed human review
   to be finalized, with all questions answered and material disagreements
   resolved. Its independent /100 score remains separate from the automated /100
   result; the acceptance overlay never averages or replaces either result.
   If generation produced no admissible submission, the human channel is
   `NOT_APPLICABLE_NO_SUBMISSION`: no game was played and neither a human
   score nor a gameplay score is invented. Scientific acceptance still binds
   the original generation/budget finding and section manifest. This exception
   cannot conceal an existing scored game or waive review of a submitted game.
5. **Publish to the central registry.** Under the standing automatic-closeout
   authorization, commit public-safe evidence to `WumboLabs/evaluations`
   (record native `publication_provenance`; never invent legacy provenance).
   Update central `registry.json` with the immutable
   `{state: "published", repo, commit, path}` citation and run the central
   validator twice plus its checks. Inspect scoped diffs at each commit.
6. **Website derivative (only when not held).** If the owner website hold is
   active, stop after registry publication and record `DEFERRED_BY_OWNER` for
   the website, with immutable registry and event references. Otherwise pin
   the registry commit, run `sync_labs.py` twice plus `--check`, selftest,
   `zola build` and site checks. Model pages and charts are generated by the
   shared website renderer. Use the [website publisher review checklist](https://github.com/RIPPERONInCHEEZ/wumbolabs/blob/main/docs/labs-publication-workflow.md#publisher-review)
   to verify chart values, denominators, conditions, event/profile attribution,
   and supporting evidence. Do not author per-model charts.
   Deploy only under existing authorization and verify the live model page
   and immutable links before closing the local website disposition.

   Website v0.22 is the HUMAN_ACCEPTED presentation standard. The
   [website publication guide](https://github.com/RIPPERONInCHEEZ/wumbolabs/blob/main/docs/labs-publication-workflow.md)
   governs website synchronization, shared rendering, and presentation review.
   Continue to produce the existing structured scientific export; do not add
   website-only visualization datasets or another pipeline. The proposed
   `context_measurement` field is unimplemented and not required.

### Ordinary Core

Evaluate ordinary `/4` and `/3` results with independent replay and exact
manifest-bound scientific acceptance. Use the original campaign path and
its pinned implementation, not a detached export or a visibility label.
An ordinary authorization capture must verify against retained evidence;
a live grant does not establish publication eligibility. Public Advanced
credit additionally requires a scientifically compatible, ordinarily
publication-eligible source Baseline. Qualification-era evidence and the
separate `/4` robustness study stay private. Continuity-based qualification
of WELP itself is not scientific acceptance of any model result.

Mandatory capability exclusions, missing evidence and technical INVALID
remain publication blockers. Keep the existing explicitly documented
unscorable and partial-performance controls; supplemental coding findings
cannot satisfy canonical coverage. Separate owner authorization is required
for actual publication even when a public-safe export is ready.

### Prospective Text Core

`model-baseline-text/1` and `model-baseline-text/2` (`v1.10.0`)
may enter the same offline, manifest-bound review
flow only for a real-model run whose recorded authorization names
`text-core/1`. Replay the original campaign; a detached export, an ordinary
Core authorization, a SOFTWARE_TEST run, or a historical private Text
qualification cannot confer eligibility. Explicitly held private campaigns
remain private and are not exported. This eligibility does not authorize
registry or website publication, which requires separate owner authorization.

Text coverage retains its actual status and all 60 planned identities: 58
capabilities and two separate performance workloads. The public coverage
category **textual tool proxies** contains the two textual `tool_use` tasks;
they do not establish native tool use. Report applicable and definitively
scored capability denominators and original outcomes, without folding the
performance workloads into capability results or adding the omitted native
tool-recovery task (`tool-recovery-01`, which is unmeasured — never reported as
`PASS`, `FAIL`, or zero). Full mandatory inventory and complete performance
measurements are required; the partial-performance acceptance path does not
apply to Text. The ordinary documented-limitations contract applies to
individually replayed unscorable answers, while unresolved rubric
indeterminacy remains pending review and blocks acceptance. Scientific FAIL
and budget-limited outcomes remain findings, not technical failures.

For `model-baseline-text/2` campaigns, eligible non-tool Advanced sections
(`coding`, `advanced-reasoning`, `advanced-long-context`) authorized by
`capability-witness/2` may be exported alongside (or by manifest-bound reuse
from an eligible, accepted/published `model-baseline-text/2` Baseline),
retaining `advancement.baseline_methodology: "model-baseline-text/2"` and
explicit guardrails. Historical `model-baseline-text/1` remains Baseline-only,
and native `advanced-tool-use` and `agentic`/`agentic-readiness` cannot be
exported or accepted from any Text Core methodology. Ordinary `model-baseline/6`
and `tool-use-advanced/2` (plus explicit `model-baseline/5` and
`tool-use-advanced/1`) retain their exact methodology
identities and recovery `strategy` attribution in exports without altering
`model-baseline-text/2` (which matches `/5` and `/6` minus `tool-recovery-01`).

### LocalMaxxing for routine model testing

Local LLM Testing accounts for the dedicated LocalMaxxing benchmark and eligible
submission for every routine tested deployment. This is a parallel reporting
lane, not WELP science or a gate on otherwise authorized registry/site
publication. Follow the [official current agent contract](https://www.localmaxxing.com/api/agent-context)
and [established CLI authentication](../../local-llm/localmaxxing/docs/localmaxxing-auth-fix-2026-08-25.md).
Use the authorized deployment's exact artifact and revision, quantization,
runtime/build, backend, hardware and measurement conditions. Do not substitute
WELP timing observations unless their evidence satisfies the current official
benchmark contract. Using the installed `lmx` and saved native auth, verify
`lmx auth whoami` and `lmx speed-test submissions list` before sending. Check
local receipts and actual service records for an exact duplicate, then use
`lmx speed-test validate-local PAYLOAD` and `lmx speed-test dry-run PAYLOAD`
before authorized `lmx speed-test submit PAYLOAD`. Preserve actual public
service state; `APPROVED` alone is not the service's `verifiedRun` badge.
Preserve the exact validated submission input before calling `submit`: the
CLI updates the local payload with returned submission metadata. Keep that
input, the actual service receipt, and an independently verified public URL
and run ID. Check the service before retrying an ambiguous response. Do not
export credentials or raw payloads to the scientific registry.

At closeout, update the canonical campaign record and the existing Results
row in [Models to Test.xlsx](../../local-llm/docs/Models%20to%20Test.xlsx).
Record the exact deployment and accepted section scope (or why it is not
accepted), immutable registry citation and verified website event URL (or
separate hold/blocker), and the independent LocalMaxxing disposition. Include
the benchmark's material limitations and any remaining action. Distinguish
not measured, measured but not submitted, catalog or service blocked, and
submitted (including pending/rejected, or approved with or without the
verified-run badge). Cite the service run ID and checked public URL when
available. Preserve historical dispositions and sealed evidence; record
later outcomes as closeout updates, not changes to original results.
If duplicate lookup or another required check is inconclusive, record it and
do not submit. Retained evidence may be sent only within authorized scope and
after privacy, licensing and contract checks. Publication alone does not
authorize a new benchmark.

When separately authorized, publish approved, publicly verified speed records
as supplemental `benchmark-only` events in `WumboLabs/evaluations`. Pin the
public-safe report and link to the exact LocalMaxxing run. Use `localmaxxing`
scope and the normal website sync; do not attach the measurements to accepted
WELP exports or use them to fill missing WELP coverage. A deployment with
materially different runtime conditions needs its own attributable profile.

### Captured HelicopterBench gameplay

When genuine captured footage exists, provide `--gameplay-media DESCRIPTOR`.
The descriptor includes `video_path` (private local input only), complete `sha256`,
`event_id`, `profile_id`, `methodology`, `game_sha256` and `model_artifact_sha256`.
The producer binds these to the finalized event and extraction record, verifies
the complete checksum, and uses ffprobe to require positive-duration H.264 MP4.
Copy those exact bytes to website
`static/media/evaluations/<event_id>/gameplay.mp4`; the public export contains the
event-specific URL/hash, dimensions and duration, never the private input path.
The website verifies bytes and attribution and renders a controls-enabled player.
Verify actual browser playback before promotion. Footage is supplementary to
objective scoring and must be actual independent execution of the evaluated game,
not repaired, reference or synthetic footage. Historical /1 remains separate.
If genuine footage is unavailable, record `--gameplay-unavailable-reason` instead.
Never replace missing footage with another event's video.

The operator executes this finite closeout using the existing registry and,
when authorized, website commands, returns the verified public references
and stops. There is no daemon, second registry or new approval service.

### Partial baseline acceptance

The owner may explicitly accept a finalized `PARTIALLY_COMPLETE` Model/Core
record when every planned capability and workload identity was attempted and
resolved, and the only gap is missing measurements on valid, replay-verified
performance observations. There may be no exclusions, missing capability
evidence, unresolved scores or technical `INVALID` outcomes in the accepted
scope. Missing original timing records or required repetitions do not qualify.
A completed scored workload with an unavailable required metric or a finalized
budget-limited observation with replayed repeats can qualify. This does not
change planning, test budgets, scoring, or the original coverage status.

Use the same `welp-scientific-acceptance/1` receipt and private decision source.
For this path only, add `partial_coverage` with these exact keys:

| Key | Required content |
|---|---|
| `status` | Original baseline `coverage.status`: `PARTIALLY_COMPLETE`. |
| `profile_id`, `profile_revision` | Exact baseline profile ID and revision from the held export. |
| `measurement_gaps` | Exact copy of `coverage.categories.performance.measurement_gaps`: workload IDs mapped to ordered gap codes. |
| `unavailable_because` | The same workload IDs, each mapped to the owner's nonempty, evidence-backed explanation. An observed deadline does not establish its root cause. |
| `supported_conclusions`, `unsupported_conclusions` | Nonempty public-safe prose identifying the conclusions accepted and what the record does not establish. |

**Owner-authorized maintenance correction, December 22:** the prose route was
introduced in operational Stable v1.7.5 and remains supported in `v1.10.0` (and `v1.9.2`). The historical
v1.7.4 release retains its original input-format restriction.

The owner may authorize this exact scope in ordinary prose or in structured
JSON. The operator retains the authenticated original decision bytes unchanged
as `--review-source` and records their SHA-256 in `review_source_sha256`.
The operator transcribes the approved scope into the existing structured
receipt, including the exact gaps, evidence-backed reasons, conclusions,
manifest bindings, and any deferrals or errata. A valid structured original
decision continues to match the receipt exactly, excluding `schema`,
`reviewed_at` and `review_source_sha256`.

For a prose decision the operator must verify actual authorship, affirmative
authorization of the exact scope and interpretation limits, and any reply
linkage before recording HUMAN_ACCEPTED. If the owner explicitly approves a
prior reviewed report or message, retain that original reviewed context and
its provenance privately alongside the original reply; supply its exact
bytes with `--review-context` and their SHA-256 as the optional
`review_context_sha256` receipt field. This is the same decision, not a new
approval. Either the original decision itself or its linked reviewed context
must cite the exact profile revision, all section manifest digests and any
applicable errata or human-review digests, and `PARTIALLY_COMPLETE`.
The exporter checks these anchors and hashes, not natural-language intent or
authorship. The operator must not substitute a newly generated draft for the
original source/context, infer acceptance from ambiguous or unrelated prose,
or broaden the approved interpretation. An unlinked generic approval is
insufficient. Preserve both the original decision and reviewed context when
applicable; only digests and the structured receipt enter the public export.
Keep the baseline; an accepted specialist remains separately attributed and
does not fill a Core gap.
The public envelope is still `wumbolabs-labs-publication/1`; it keeps the original
coverage, rows, observed repeat data, and the partial receipt facet, with
limitations in existing `quality.key_guardrails`. Historical complete receipts
need no new field. Licensing, public-safety and owner holds still apply.

## What never enters an export

Credentials, private host paths/usernames or home directories, raw
prompt/debug payloads, model weights, internal filesystem paths, loopback
URLs, GPU serials/UUIDs, or any key-like material. `publication.public_safe`
rejects such values outright instead of silently redacting; a rejected value
requires operator review, not suppression. Exports retain measured values,
limitations, classifications, dates, attribution, manifest/profile references
and report hashes. Missing metrics remain unknown, never zero; negative and
budget-limited outcomes remain explicit. No composite or universal model
score is fabricated.

## Compatibility and corrections

Frozen `wumbolabs-publication/1` exports remain valid without optional
identity; legacy identity fields retain their original meaning. Never
reinterpret legacy repository names as central paths, and never rewrite
frozen scientific exports to make them current. Retain old immutable events;
append corrections with explicit supersession scope and an attributed,
citable correction event. Optional/null metrics mean unmeasured, not zero.
A `main`-branch URL is discovery, never an immutable scientific citation —
cite the central full-commit blob URL for an exact claim.
