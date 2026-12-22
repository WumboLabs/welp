# Evaluation publication operating contract (WELP v1.0 successor)

This contract governs how finalized WELP evaluations become public scientific
records. Publication is a deterministic, offline transformation plus an
established central-registry workflow — never an evaluation step, and never a
gate on the evaluation core.

The framework creates a public-safe overlay after scientific acceptance; it
does not write to the registry or website. The closeout workflow below
describes WumboLabs publication, subject to the publisher's authorization
and any active hold. Preserve historical `DEFERRED_BY_OWNER` dispositions
and immutable original evidence. A website publication claim requires
verification of the actual deployed event. Unaccepted results do not publish.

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

**WumboLabs workflow: Evaluation → verify → review → HUMAN_ACCEPTED →
authorized public-safe publication.** No second per-campaign approval is
needed under this standing workflow; it does not confer permission to
publish to WumboLabs repositories or override scope and exceptional holds.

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
   shared website renderer. Follow the website repository's publisher
   checklist in `docs/labs-publication-workflow.md`: verify chart values,
   denominators, conditions, event/profile attribution and supporting
   evidence. Do not author per-model charts.
   Deploy only under existing authorization and verify the live model page
   and immutable links before closing the local website disposition.

   The website repository's publication and review instructions govern its
   presentation. Continue to produce the existing structured export; do not
   add website-only visualization datasets or another pipeline.

### Ordinary Core `/3` and `/4`

Evaluate ordinary `/3` and `/4` results with the same independent replay and exact
manifest-bound scientific acceptance workflow. Use the original campaign
path and its pinned implementation for acceptance, not a detached export.
An ordinary authorization capture must verify against the section's retained
evidence; the released exporter does not read a live grant to decide scope.
Qualification-era `/3` evidence remains private, including Advanced evidence
reusing a qualification-only Baseline. A source-release qualification record
does not establish individual scientific acceptance or grant publication.

Mandatory capability exclusions, missing evidence and technical INVALID
remain publication blockers. Keep the existing explicitly documented
unscorable and partial-performance controls; supplemental coding findings
cannot satisfy canonical coverage. Separate owner authorization is required
for actual publication even when a public-safe export is ready. Historical
Advanced mechanism coverage does not turn a `/4` qualification campaign or
its Advanced plan into an ordinary accepted result.

### LocalMaxxing for routine model testing

For its routine model testing, WumboLabs tracks a dedicated LocalMaxxing
benchmark and eligible submission for each exact deployment. This is separate
from WELP science and is not a WELP acceptance or publication gate. Follow
the [current LocalMaxxing contract](https://www.localmaxxing.com/api/agent-context)
and its supported CLI authentication. Use the exact artifact revision,
quantization, runtime build, backend, hardware and benchmark conditions.
WELP timings are not a substitute unless the retained evidence meets the
current benchmark contract. With an authorized account, check the CLI identity
and submission list plus public records and local receipts for exact duplicates.
Validate and dry-run the exact input before an authorized submission.
Preserve actual public service state; `APPROVED` alone is not the service's
`verifiedRun` badge.
Preserve the exact validated submission input before calling `submit`: the
CLI updates the local payload with returned submission metadata. Keep that
input, the actual service receipt, and an independently verified public URL
and run ID. Check the service before retrying an ambiguous response. Do not
export credentials or raw payloads to the scientific registry.

In the deployment's testing ledger, distinguish verified submissions,
eligible retained evidence, missing benchmarks and eligibility or technical
blockers. If duplicate lookup or any required check is inconclusive, record
it and do not submit. Retained evidence may be sent only within authorized scope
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

### Text Core

Prospective REAL_MODEL `model-baseline-text/1` results require a recorded
`core_authorization.text_contract` of `text-core/1`, replay of the original
campaign, an exact manifest-bound owner decision and private review source.
All 58 capability identities and both performance workloads must be complete;
there is no partial-performance route. Unresolved rubric review blocks
acceptance; existing documented-unscorable limitations apply. SOFTWARE_TEST
and historical private qualifications are ineligible; private holds remain
effective. A detached export or `/4` authorization does not confer eligibility.
Acceptance can produce WEBSITE_READY, not authority to publish: a separate owner
authorization is required. Textual proxies do not establish native tool use
or supply witness, Advanced, Agentic or canonical release credit.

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
