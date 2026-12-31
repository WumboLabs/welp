# WELP release validation

This document records how WELP release sources are validated. It is not itself
a claim that remote release deployment has completed.

## Scientific acceptance basis (v1.0, 2026-11-11)

Scientific/operational completion was HUMAN_ACCEPTED by the owner on
2026-11-11. Three distinct accepted model families: Qwen3.5-9B, fresh
Gemma 4 12B and Liquid AI LFM2.5-8B-A1B. The accepted release aggregate
covers 11 campaigns, 14 independently finalized sections and 204
runner-backed unit replays. All eight sections are implemented; Advanced
Coding, Advanced Reasoning and Full Agentic M3 are accepted with their
original limitations.

Valid negatives are retained: Qwen specialist budget limits, Agentic
Research/Repository FAILs, LFM reasoning FAIL and the broken LFM
HelicopterBench /2 game (19/90 raw, 21.1/100 normalized, PARTIAL). Generation
completion is not gameplay success. Historical HelicopterBench /1 remains
separately attributed and is never rescored under /2 or /3.

The lean validator verifies original manifests and shared runner-backed
replay predicates. Its Agentic manifest checks do not claim to rerun the
historical independent Agentic checker. Finite inventories, fixed budgets and
configuration-specific observations do not establish universal model
capability.

## v1.1.0 source release scope

The v1.1.0 source release (2026-11-11) adds no new campaign evidence and
changes no accepted v1.0 result, methodology pin or frozen fixture. It
carries the owner-accepted prospective corrections only:

- capability-based native context admission and explicit full-inventory
  pre-dispatch enforcement (SPEC §3.4), with a `context.meter.evidence`
  preflight check;
- supplied-backend neutrality (SPEC §3.1): backend names are recorded
  conditions, not a vendor-name admission whitelist;
- excluded/missing-identity export rows that stay distinct from scored
  failures (SPEC §9.3, `docs/publication.md`);
- cache-aware native timing interpretation (`native-input-cache-split/1`)
  and optional device-wide AMD boundary observations via
  `python -m welp_next.observe_amd` (SPEC §4.12);
- the portable `WELP_WORKSPACE_ROOT` deployment root (SPEC §9.1);
- the prospective `helicopterbench/3` rubric (SPEC §4.11.1) with the
  independent attributed human review workflow (`welp_next.heli_review`).
  No historical game is rescored as /3; the first official /3 result requires
  a separately authorized prospective evaluation.

## v1.2.0 source release scope

The framework release version is not a methodology pin. New Advanced Coding
uses `coding-advanced/2`; new Model/Core context preparations use
`practical-context/3`. Historical `/1` Coding and `/2` context results replay
under their original methods, without regrading. Ordered JSON checks retain
their required key order in new snapshots. For older affected snapshots,
validation reconstructs the recorded verdict and a separate verified
source-oracle interpretation without changing original evidence.

Regression covers the unchanged defective Coding submission failing and the
reference repair passing; historical and prospective context geometry; native
reasoning contrast and reasoning-inclusive diagnostic accounting; conflicting
campaign provenance and capture of the readable local inventory; and complete
blinded grading definitions, digest attestation and sealed review replay.
Historical private campaigns are not distributed with the source release.

Spark's full-coverage technical admission was not a scored model-quality
result. Model agnosticism does not establish universal runtime compatibility.
Local on-disk measurement does not establish interpreter-loaded bytes or
independently attest unavailable remote source.

## v1.3.0 source release scope

The publication regressions exercise the existing complete-coverage path
and the narrowly scoped partial Model/Core path, including exact structured
decision, profile, manifest and repeat-gap bindings. Missing observations,
technical `INVALID` outcomes and unresolved review still block acceptance.
Unavailable measurements stay unavailable. No methodology, schema or
historical evaluation was changed.

The canonical [llama.cpp meter bridge](../README.md#llamacpp-meter-bridge)
regressions exercise loopback HTTP, deadlines and explicit disconnects,
per-request cancellation and slot reuse in a fixture, native streaming and
nonstreaming payloads and usage, and error handling. Prior native qualification
demonstrated cooperative cancellation and slot reuse on llama.cpp b12556
over direct loopback HTTP. Software regressions do not requalify a deployment,
and the native observation does not establish a universal guarantee.

## v1.3.1 source release scope

The Advanced Long Context finalizer and offline campaign validator use the
same evidence check for terminal technical geometry. The recorded native
prompt plus required output reserve must exceed admitted capacity, and the
manifest-bound receipt and lifecycle must show that generation was not
dispatched. An unexplained missing attempt, a changed receipt, feasible
recorded geometry or contradictory dispatch evidence still fails validation.

Replay reports the verified non-dispatch separately from reconstructed
generation attempts. Partial scientific coverage stays partial; no score or
generation attempt is inferred. Existing valid sealed results retain their
original methodology, outcomes and execution provenance.

## v1.4.0 source release scope

The release adds an owner-approved publication policy for valid, finalized
`NOT_EVALUABLE / UNSCORABLE_ANSWER` mandatory Core outcomes in a fully
evidenced `COMPLETE_WITH_DOCUMENTED_LIMITATIONS` baseline. Canonical replay,
exact manifest binding and authentic owner acknowledgment of each identity
remain required. The published result preserves each outcome and provides both
the applicable and definitively scored counts, without granting credit or
treating the limitation as failure.

The gate still rejects incomplete or unresolved evidence, pending adjudication,
invalid or interrupted executions, tampering and publication holds. The
existing partial-performance path and terminal geometry verification are
unchanged. This amendment changes publication eligibility, not scientific
methodology or prior execution provenance. v1.3.1 correctly enforced its
original publication restriction.

## v1.5.0 source release scope

New ordinary Core profiles default to `model-baseline/3`; historical `/2`
methods, evidence and SCI-01 handling stay available. The Core revision binds
an exact scientific fixture and uses ordinary campaign authorization with a
scoped record and durable intents. Qualified campaign evidence remains
private. Eligible ordinary `/3` results use the existing scientific acceptance
and privacy controls; public release is not permission to publish a result.

The offline `welp validate --qualification <reviewed-record.json>` gate
separates canonical Baselines, capability decisions, authentic Advanced
execution and explicitly accepted scientific limitations (SPEC §11.1).
A verified negative result is not a defect in framework execution. The
operational release check and exact portable CPU regression are recorded
separately from the package's immutable byte/mode manifest. Private historical
compatibility controls use external evidence and are not shipped.

## v1.6.0 source release scope

Ordinary Core progressed from `model-baseline/4` through `model-baseline/5` (`v1.9.0`–`v1.9.2`) to `model-baseline/6` (`v1.10.0`); `/2`, `/3`, `/4`, `/5`, and historical
pins remain available. Nine revised response contracts and their bounded
interpretation are in SPEC §11.2. Ordinary authorization, scientific
acceptance, native admission, and publication permission remain separate.

The Baseline-only continuity provision verifies two separately attributed
historical Advanced mechanisms against exact candidate and same-deployment
`/4` bindings; it records zero authentic `/4` Advanced executions. Synthetic
software controls do not create model observations. The exact-package CPU
regression and private evidence remain separate from the immutable public
manifest and are not included in the package.

## v1.7.0 source release scope

The explicit `model-baseline-text/1` (`/4`-derived) and `v1.10.0`
`model-baseline-text/2` (`/5`/`/6`-derived) Baselines each retain
58 capabilities and two separate performance workloads. Their textual tool
proxies are not native tool execution. Ordinary Core defaults to
`model-baseline/6` (`v1.10.0`) and Advanced Tool Use defaults to
`tool-use-advanced/2`, while explicit `model-baseline/5`, `tool-use-advanced/1`,
and historical methods/results retain their original pins. Text cannot provide canonical
release scientific credit, `advanced-tool-use`, or Agentic advancement
(historical `text/1` stays Baseline-only; `text/2` permits
non-tool `capability-witness/2` advancement for `coding`, `advanced-reasoning`,
and `advanced-long-context`). For new review imports, `qualitative-qualification-v2.json`
(15 cases) and `task_review_definitions_sha256` attestation are required, while
stored historical v1 reviews keep validating. Text acceptance and publication are
separately governed; private qualifications are not canonical evidence.

An exact newly extracted candidate requires its own complete CPU regression,
including the external historical controls, and a separately evaluated formal
scientific qualification. The v1.6.0 SPEC §11.2 continuity decision is
candidate-specific and does not silently carry over to v1.7.0. SPEC §11.1
requires three independently reconstructed canonical Baselines from distinct
model artifacts and their three reproduced witnesses, plus definitive
Advanced execution across two eligible deployments and two routes, with
owner-reviewed scientific diversity and any specific technical limitations.

The original frozen v1.7.0 package passed 599/599 CPU tests, but its formal
source-release qualification was blocked. The existing §11.2 verifier is
scoped to the v1.6.0 manifest. Its unchanged historical-contract check also
rejects the candidate's shared `request_body` and `reconstruct_response`
changes. The old v1.6.0 decision and the private Text results supply no new
release credit.

The revised candidate accepts ordinary `/4` Advanced evidence through the
existing `welp validate --qualification` aggregate. It verifies a single
Core methodology, the originating Baseline and standard `ADVANCE` witness,
the exact deployment, target gate and pinned Advanced inventory, original
ordinary authority and admission, and definitive replay of every Advanced
identity. Valid scientific FAIL counts; technical invalidity, missing or
unresolved evidence, duplicate diversity and qualification-only plans do not.
The historical §11.2 v1.6.0 verifier and its inputs are unchanged.

Canonical `/4` coverage includes verified qualification-origin Baselines in
the operator-reviewed cohort. The result reports ordinary-origin coverage
separately without requiring three ordinary origins. A qualification-origin
Baseline cannot supply a live Advanced gate, even with a destination grant.

The previous frozen candidate passed 605/605 CPU tests for its bytes. The
[pre-dispatch review](../../../tmp/core-v4-canonical-authentic-release-qualification/REPORT.md)
found that it incorrectly required three ordinary origins; it was not used
for authentic execution. The retained Liquid `/4` Baseline and witness
supplied Baseline-only coverage under the original hold; only the Qwen Tool
Use and MiniCPM5 Reasoning routes required new ordinary source Baselines.

Use the existing workspace launcher for pinned Development execution:

```sh
launch/welp development --candidate-root /absolute/verified/extraction \
  --manifest-sha256 "$qualified_manifest_sha256" plan --profile /absolute/lane-profile.json --json
```

Use the SHA-256 from the independently verified qualification receipt, not
from the extraction being checked. The launcher verifies the published file
inventory, hashes and modes before imports, including the source and fixtures.
Only the normal top-level `tmp/` scratch directory is outside that check; it
cannot be a symlink. Keep published files unchanged during execution. Use the same
leading options for `run`, `status`, `resume`, `report`, and `validate`.
Omitting them selects the usual Development checkout, not the candidate.
Candidate mode also sets the Python module path for child collectors to the
verified root; the caller's working directory is unchanged.
Ordinary live authority still binds the actual imported source/fixture
inventories, profile, section and time window. Candidate selection is not
execution authority; the Stable pin and launcher mode are unchanged.

The corrected package passed 606/606 CPU tests on a fresh verified
extraction. At cohort correction, formal `/4` qualification returned
`ready: false`: three historical canonical Baselines and witnesses, zero
ordinary-origin Baselines, and no authentic Advanced executions. The
[correction report](../../../tmp/core-v4-release-cohort-correction/REPORT.md)
records the exact package, verified entrypoint and outstanding scope.

ATT59 completed and independently replayed both authorized Advanced sections:
Qwen Tool Use recorded three definitive scientific FAILs; MiniCPM5 Reasoning
recorded three definitive PASSes. In ATT60, the owner accepted that exact
mixed-origin cohort for private release qualification. The corrected frozen
v1.7.0 candidate returned exit `0`, `ready: true`: three canonical Baselines,
three reproduced standard witnesses, and two definitive Advanced executions
across distinct ordinary-origin deployments and routes. The accepted 606/606
exact-package receipt still applies. The
[final validation report](../../../tmp/v1.7.0-final-release-validation/REPORT.md)
records the candidate, owner decision and machine-readable result. Public
release, publication of individual campaigns and Stable promotion remain
separate; all publication holds remain in force.

ATT61 publicly released [WELP v1.7.0](https://github.com/WumboLabs/welp/releases/tag/v1.7.0).
Independent public readback matched `main`, the annotated tag's peeled
commit, all 217 public files and their Git modes, the release notes, and the
uploaded archive byte-for-byte. See the
[public release verification](../../../tmp/v1.7.0-public-source-release/REPORT.md).
ATT62 promoted operational Stable to exact public v1.7.0 commit
`382d455d4d7c99790843a7a579ddfc5fa0839823`. The
[Stable promotion report](../../../tmp/v1.7.0-stable-promotion/REPORT.md)
records offline launcher and replay verification and the retained v1.6.0
rollback. Campaign publication holds remain unchanged.

Historical evidence is replayed in place; it is not migrated or rescored.
Software qualification, scientific readiness, public release and Stable
promotion remain separate.

## Stable — sealed Baseline paths

The v1.7.0 verifier can validate a Baseline yet reject Advanced planning when
`report` used a relative campaign path and the profile uses an absolute one.
Use absolute campaign paths for new Stable finalizations. Never rewrite a seal
or change a profile to make a summary match.

For a relative seal, replay from the original working directory. Stable v1.7.1
checks that the recorded spelling identifies the same campaign and Baseline,
then reproduces the full summary in that spelling, retaining witness hashes.
For an older build, set `WELP_BASELINE_REPLAY_ROOT` to its trusted exact
source and fixtures. The original verifier still performs the replay.
When a historical profile references the retired root-level
`welp_next/llamacpp_meter_bridge.py` adapter path, keep the profile bytes
unchanged and set `WELP_HISTORICAL_ADAPTER_ROOT` to an absolute directory
holding the exact adapter file (SHA-256 verified against the profile pin);
the workspace archive `tmp/repository-consolidation-stabilization/root-stale-snapshot/`
also satisfies the nine retained historical development profiles. A mismatched
or unreadable historical adapter fails closed.
The [Batch 12 offline recovery](../../../tmp/sealed-summary-path-compatibility/REPORT.md)
established Sage Coding eligibility, not execution authority.

## v1.7.1 maintenance qualification — formally qualified

The [isolated patch candidate](../../../tmp/v1.7.1-patch-release-qualification/REPORT.md)
passed 609/609 exact-package tests and reproduced the Sage and Flint Coding
gates. All three accepted `/4` Baselines and witnesses replayed under their
recorded pins. The initial formal validation exited 2: both historical Advanced executions
used v1.7.0 source, not the candidate. The Baseline replay root does not
override the ordinary Advanced execution inventory check.

The [ATT66 continuation](../../../tmp/v1.7.1-authentic-advanced-qualification/REPORT.md#authorized-continuation)
verified the two new candidate-specific Advanced sections after maintenance
clearance. Qwen Tool Use produced three definitive FAILs and MiniCPM5
Reasoning three PASSes. All six identities replayed independently.

The owner accepted the exact ATT66 cohort for private qualification.
[ATT67 final validation](../../../tmp/v1.7.1-final-release-validation/REPORT.md)
exited 0 with `ready: true` using the frozen v1.7.1 archive, three original
Baselines and witnesses, and the two new Advanced executions. No continuity
exception was used.

[WELP v1.7.1](https://github.com/WumboLabs/welp/releases/tag/v1.7.1) was
published at `18275ce1ecaaa7b1c787ae6eb7576a4db8bd72d2`. [ATT68](../../../tmp/v1.7.1-public-source-release/REPORT.md)
independently verified the public commit, annotated tag, all 217 files and
the byte-identical uploaded archive. [ATT69](../../../tmp/v1.7.1-stable-promotion/REPORT.md)
promoted that commit to Stable, verified Sage and Flint planning under their
original replay pins, and retained immediate rollback to v1.7.0.

## Mixed-version campaign replay

Stable v1.7.2 includes the [Batch 12 correction](../../../tmp/mixed-version-campaign-verification/REPORT.md).
[Promoted Stable verification](../../../tmp/v1.7.2-stable-promotion/REPORT.md)
reproduced Sage's relative-sealed v1.7.0 Core and v1.7.1 Coding together,
plus Flint's two v1.7.0 sections. Both offline exports remained
`NOT_FOR_PUBLICATION` / `PENDING_HUMAN_GATE`.

Use the original working directory for relative seals. Select trusted local
builds independently of the evidence. Verify release provenance first; the
inventory check proves a match, not that an unknown build is trustworthy.
Supply absolute extraction roots outside the campaign, each containing
`welp_next/` and `fixtures/`. For example, with the Development package on
`PYTHONPATH`, `WELP_WORKSPACE_ROOT` set to the evidence workspace and a new
destination outside the campaign:

```sh
export WELP_BASELINE_REPLAY_ROOT=/absolute/trusted-core-build
export WELP_CODING_REPLAY_ROOT=/absolute/trusted-coding-build
python3 -P -B -m welp_next validate --campaign "$campaign" --section coding --json
python3 -P -B -m welp_next validate --campaign "$campaign" --json
python3 -P -B -m welp_next.publication "$campaign" "$destination"
```

Omit a selector only when the running build is the correct verifier. Other
pinned Advanced targets use `WELP_ADVANCED_REASONING_REPLAY_ROOT`,
`WELP_ADVANCED_LONG_CONTEXT_REPLAY_ROOT` or `WELP_ADVANCED_TOOL_USE_REPLAY_ROOT`.
A selected build must match the section's recorded source and fixture inventories
before import. No automatic search or fallback. Advanced replay still verifies
its source Baseline, witness, gate and recorded authorization.

`--section` returns just that section's receipt, not a campaign verdict.
It requires one campaign and cannot be combined with `--qualification`.
Omit `--section` to check the whole campaign. Export repeats whole-campaign
validation; it neither finalizes missing sections nor grants acceptance.
For `NOT_FOR_PUBLICATION` campaigns without a campaign classification file,
the verified Baseline's classification is used (null means `NOT_ASSIGNED`),
including when applying a legitimate acceptance receipt. The visibility
record, manifest binding, scientific coverage and hold checks remain
mandatory. See [publication](publication.md).

For `/4` source qualification (SPEC §11.2), use the existing reviewed record.
An Advanced row with `replay_root` names the exact trusted execution build.
`validate --qualification` verifies the original there and checks that the
candidate reconstructs the same result. The receipt distinguishes historical
Advanced execution from candidate replay and identifies both implementations.
Without `replay_root`, the original execution must match the candidate build.
Campaign replay environment selectors alone do not select release evidence.

Review the actual change scope: use the candidate software suite for software
compatibility, authentic technical evidence for changed runtime behavior, and
fresh science only where a material impact on the affected observations cannot
be ruled out. A passing replay cannot establish equivalence of unobserved live
behavior. Preserve the original scientific evidence and its limitations.
Release and Stable promotion remain separate.

## ATT72 — v1.7.2 frozen maintenance candidate

[Offline qualification](../../../tmp/v1.7.2-maintenance-qualification/REPORT.md)
passed 612/612 exact-package tests with no skips or warnings. The frozen
archive SHA-256 is `98e41918c128f57f6e1d11ff22add5af5b47536948f8d0647ffee4ba4a3d77fd`.
Sage and Flint each verified 64/64 with unchanged private exports. Select
the retained `tmp/core-v4-release-cohort-correction/formal-extraction` for
both Baselines and Flint Coding, and `tmp/v1.7.1-final-release-validation/formal-extraction`
for Sage Coding (absolute paths under the canonical WELP workspace).
Do not rely on Stable continuing to point at the historical verifier.

At ATT72, the three ATT67 `/4` Baselines and witnesses reproduced, but prior
Advanced results replay as history, not as v1.7.2 executions. The older `/3`
qualification record also fails the candidate source check; use the
retained v1.7.1 verifier to reproduce that historical receipt. No continuity
exception applies.

## ATT73 — authentic v1.7.2 Advanced component verification

[ATT73](../../../tmp/v1.7.2-authentic-advanced-qualification/REPORT.md)
independently verified six definitive observations under the frozen ATT72
candidate: Qwen Tool Use 0 PASS / 3 FAIL and MiniCPM5 Reasoning 3 PASS /
0 FAIL. Both standard gates bind original ordinary `/4` Baselines; the
third, Liquid, remains qualification-only. Both grants retired and the
RTX 5070 was verified released. The private cohort was subsequently
accepted and formally verified at ATT74.

## ATT74 — v1.7.2 formally qualified

[Formal validation](../../../tmp/v1.7.2-final-release-validation/REPORT.md)
exited 0 with `ready: true` against the owner-accepted ATT73 cohort and
the unchanged ATT72 archive. Coverage: three canonical `/4` Baselines
and witnesses, two ordinary-origin deployments, two authentic Advanced
routes, and six definitive outcomes. This decision qualified source only
and did not change any campaign publication hold.

## ATT75 — v1.7.2 public source release

[WELP v1.7.2](https://github.com/WumboLabs/welp/releases/tag/v1.7.2)
is published at commit `856ff134a92daf54f24151f9ce7c061bb80e5e75`.
[Independent public verification](../../../tmp/v1.7.2-public-source-release/REPORT.md)
matched public main, the annotated tag, all 217 source files and modes,
and the original 773,431-byte archive
(`98e41918c128f57f6e1d11ff22add5af5b47536948f8d0647ffee4ba4a3d77fd`).
Source publication did not itself move the operational lane.

## ATT76 — v1.7.2 operational Stable

[ATT76](../../../tmp/v1.7.2-stable-promotion/REPORT.md) installed the exact
public commit and changed only the launcher pin. The launcher SHA-256 is
`9e05397efe2abb3d20ac9929024fff972cf6cd39a95c43826d477b683121ae99`.
Default `/4`, explicit `/2` and `/3`, and opt-in Text Core planning passed.
Immediate rollback is v1.7.1; the historical replay roots are independent
of the moving Stable checkout. Use the exact tested commands and replay
roots in ATT76 from the original Local LLM working directory. Publication
holds and testing authority are unchanged. No scientific acceptance or
Local LLM Testing handback occurred. Website synchronization remains separate.

## ATT79 — native-fit qualification blocked before dispatch

[ATT78](../../../tmp/advanced-tool-use-native-fit/REPORT.md) is accepted for
Development implementation and offline verification. [ATT79](../../../tmp/advanced-tool-use-native-fit-qualification/REPORT.md)
found no supported non-scored route through that dispatch guard. The Advanced
section runs the frozen scored fixture; the separate deployment diagnostic
does not apply the guard to each tool exchange. A standalone token count,
diagnostic run, or offline test does not establish authentic guarded dispatch.

No GPU claim, inference, package freeze, or new qualification credit. Keep
Stable on v1.7.2 and Local LLM Testing paused at Batch 14. Review a scoped
non-scored path through the same guard before retrying qualification.

## ATT80 — technical native-fit qualification

The separate `native-fit-qualification/1` path shares the guarded Advanced
Tool Use dispatch. Use `python3 -m welp_next.native_fit_qualification run
<private-bundle> --authority-sha256 <digest>` only after independent resource
admission. The bundle binds the original deployment, technical profile,
exact inventory, implementation and limits. Replay via `verify <evidence-root>`
with the same digest, without the endpoint or active authority. The fixed
representative feedback is request data, not a new model observation. No
scoring, witness, scientific cohort credit or publication eligibility.

[ATT80](../../../tmp/advanced-tool-use-native-fit-closeout/REPORT.md)
verified the original Qwen3-8B Q5_K_M, CUDA b12556, 16K slot with reasoning
off. Native usage matched the 166-, 213- and 12,288-token prompts. With the
same 4,096-token reserve, the 12,289-token control did not create a generation
intent or native generation start. All four technical receipts reproduced
offline, and the RTX 5070 was released. This does not qualify another model,
runtime, configuration or scored campaign. Stable remains v1.7.2;
Local LLM Testing remains paused at Batch 14.

The isolated v1.7.3 candidate kept the same authentically qualified source
and passed 628/628 offline software tests, with no skips. Technical
qualification and historical compatibility do not transfer candidate-specific
scientific execution credit.

## ATT81 — authentic v1.7.3 scientific qualification

[ATT81](../../../tmp/v1.7.3-authentic-advanced-qualification/REPORT.md)
independently verified both frozen-candidate routes: Qwen3-4B Tool Use
three definitive FAILs; MiniCPM5 Reasoning three PASSes. All ten Qwen
generation prompts matched the preceding native-fit receipts and native
generation accounting; neither route had a technical INVALID or a reroll.
Both sections replayed 3/3 with the original three Baselines and witnesses.
The RTX 5070 was released and both campaigns remain `NOT_FOR_PUBLICATION`.

ATT81 retained the exact private proposal as `PENDING_OWNER_ACCEPTANCE`.
That original record remains unchanged.

## ATT82 — formal v1.7.3 release qualification

[ATT82](../../../tmp/v1.7.3-final-release-validation/REPORT.md) records the
owner's acceptance of the exact ATT81 cohort and component receipt for
source-release qualification only. The frozen candidate's offline
`validate --qualification` exited 0 with `ready: true`; all five formal
component rows matched ATT81. Neither historical Advanced execution nor
technical qualification supplied candidate-specific credit.

ATT82 did not authorize publication. Both successor campaigns remain
`NOT_FOR_PUBLICATION`.

## ATT83 — v1.7.3 public source release

[WELP v1.7.3](https://github.com/WumboLabs/welp/releases/tag/v1.7.3) was
published from the exact ATT80 source package after separate owner
authorization. [ATT83](../../../tmp/v1.7.3-public-source-release/REPORT.md)
verified public `main`, the annotated tag, all 220 source files and modes,
and a byte-identical anonymous download of the qualified archive.

The release commit is `fb30da59427acf47d023d07b881ab52cf7edd5bb`.
ATT83 did not authorize Stable promotion or website synchronization.

## ATT84 — v1.7.3 operational Stable

[ATT84](../../../tmp/v1.7.3-stable-promotion/REPORT.md) installed the exact
public commit in the existing locked, detached worktree. The launcher refuses
a checkout/pin mismatch; v1.7.2 is the immediate rollback. Read-only offline
checks verified historical and mixed-version replay, an incomplete historical
cohort that remained incomplete, and the retained non-scored native-fit
receipt. Accepted software (628/628) and formal qualification were not rerun.

The original Batch 14 Qwen3-8B standard Advanced Tool Use gate still returns
`ADVANCE` under the original `/4` verifier, and v1.7.3 checks native fit
before each generation intent. Planning does not guarantee that future tool
histories will fit. The section remains `NOT_RUN`; website synchronization,
testing handback and any live execution require separate approval.

## v1.12.0 public source release

Consolidates the complete four-section **WELP Hosted API** lifecycle alongside
all local evaluation families (`model-baseline/6`, `model-baseline-text/2`,
`tool-use-advanced/2`, and historical `/2`–`/5` and `/1` replay):

- Adds Hosted scientific acceptance (`welp-hosted-scientific-acceptance/1`),
  separate single-section and combined multi-section disclosure authorization
  (`welp-hosted-disclosure-authorization/1`), and `welp.hosted-public-export/2`
  derivatives with immutable original-exporter attribution and mandatory
  acceptance-grade replay (`require_acceptance_grade_replay()`).
- Adds historical Hosted Baseline advancement (`welp.hosted-advancement-gate/1`),
  five-class deployment continuity (`assess_deployment_continuity()`), and all
  three earned non-tool Hosted Advanced sections: `hosted-coding-advanced/1`
  (`5cde6f52...`, isolated `bwrap` oracle), `hosted-reasoning-advanced/1`
  (`1c63e9e5...`, visible-answer deterministic scoring + multi-turn threading),
  and `hosted-long-context-advanced/1` (`6a17c6fc...`, 48/48/72/128 KiB
  deterministic corpora, extended corpus `5bf58696...`).
- Adds shared-credit suite pool enforcement (`welp.hosted-suite-pool-policy/1`,
  first-event `pool_init` genesis binding, filesystem directory validation,
  bidirectional campaign-vs-pool consistency), pre-dispatch coding sandbox &
  scratch readiness (`sandbox.coding_sandbox_readiness()` + `WELP_SCRATCH_ROOT`),
  strict separation of demonstrable `TECHNICAL_INFEASIBLE_NOT_RUN` vs
  operational `ESTIMATED_HEADROOM_NOT_RUN`, and portable bytecode-cache- and
  write-bit-invariant canonical implementation identity
  (`runner.canonical_implementation_inventory()`).
- Preserves all local methodologies, ATT86 native qualification, ATT93 formal
  release qualification, and historical local/Hosted replay unchanged. Immediate
  rollback is `v1.11.1` (`ce7023942c2455751e07a302fead63dca6471490`).

## v1.11.1 operational release (Previous Stable / Rollback)

Maintenance release hardening strict credit-only `HOSTED_API` financial
authorization (rejecting `use_contractual_reservation: false`,
`allow_operational_estimate_bounds: true`, unverified
`provider_enforced_request_max_usd`, and `UNKNOWN_MAXIMUM_EXPOSURE` fail-closed;
binding frozen `authorization`/`pricing` immutably across qualification, active
ledgers, and resume; enforcing shared credit-pool `pool-policy.json` reserve
protection) and separating semantic tool association from bare-JSON format
compliance in `run_parallel_tool_diagnostic()`, while preserving all
methodologies (`model-baseline/6`, `model-baseline-text/2`, `hosted-baseline/1`,
`tool-use-advanced/2`), ATT86 native qualification, ATT93 formal release
qualification, and historical replay unchanged. Immediate rollback is `v1.11.0`
(`974b3ca13451dc62114ae30475fc1eefe05bc792`).

## v1.11.0 operational release (Previous Stable / Rollback)

Introduces independent **WELP Hosted API** evaluation (`hosted-baseline/1`,
`hosted-practical-context/1`, `hosted-tool-correlation/1`,
`hosted-core-equivalent-budgets/1`) backed by authentic private commercial API
qualification, matched synthetic provider testing, exact `Decimal` expenditure
accounting with contractual pre-dispatch reservations, offline manifest and SSE
replay, and public-safe held export verification, while preserving local
`model-baseline/6` and `tool-use-advanced/2` defaults, explicit
`model-baseline-text/2`, ATT86 native tool correlation, and historical local
cohort qualification/replay unchanged (`974b3ca13451dc62114ae30475fc1eefe05bc792`).

## v1.10.0 operational release

Adopts turn-aware `model-baseline/6` and `tool-use-advanced/2` defaults,
`/5`-aligned explicit `model-baseline-text/2` with non-tool
`capability-witness/2` advancement, and 15-case `qualitative-qualification-v2.json`
+ required `task_review_definitions_sha256` on new imports; preserves explicit
`/2`–`/5`, `tool-use-advanced/1`, `text/1`, and historical replay (`708/708`
software checks, ATT93 formal qualification `ready: true`).

## v1.9.2 operational release

Maintenance release adding generic capability-selected `context-meter-tokens/1`
single-route token-ID metering and hashed `deployment_identity` verification;
preserves llama.cpp `/props`, `context-meter/1`, Strata `context-meter-paired/1`,
Core `/5` ordinary default, and historical replay (`d2c4247053770faf2dd56bc25a3ebd55261f8645`).

## v1.9.1 operational release

Maintenance release classifying pinned historical verifier replay evidence from
explicit bound observations so accepted v1.7.4/v1.7.5 historical replay roots
remain publication-compatible without relaxing replay requirements. See
[`tmp/historical-publication-compatibility/REPORT.md`](../../../tmp/historical-publication-compatibility/REPORT.md).

## v1.9.0 operational release

Adopts `model-baseline/5` (`welp-core-contracts/5`, `welp-reliability-scorer/4`)
as the ordinary Core default following diverse authentic RTX 5070 + R9700
qualification and fixes collector `PYTHONPATH` for attempt-bound memory
observation (674/674 software checks). See
[`tmp/core-v5-adoption-release/REPORT.md`](../../../tmp/core-v5-adoption-release/REPORT.md).

## v1.8.0 operational release

Repository consolidation, ATT96 integrity stabilization, ATT97 scientific
scoring & reviewer blinding, process-isolated sandbox oracle
(`welp-sandbox-isolated-oracle/1`), `welp profile freeze`, and full
prospective `model-baseline/5` integration (662/662 software checks). See
[`tmp/v1.8.0-release-closeout/REPORT.md`](../../../tmp/v1.8.0-release-closeout/REPORT.md).

## v1.7.5 historical operational release

The historical [v1.7.5 release](https://github.com/WumboLabs/welp/releases/tag/v1.7.5)
passed 635/635 exact-package software checks and formal offline qualification
(historical commit `888d680550b1f29e2aa16e0a2d92347ecb40cfc6`).
Authenticated scoped prose and linked reviewed context are supported by the
existing acceptance receipt; no change to evidence, scientific methodology
or existing accepted results. See the [release report](../../../tmp/partial-baseline-prose-acceptance/REPORT.md).

## v1.7.4 operational release

The [v1.7.4 release](https://github.com/WumboLabs/welp/releases/tag/v1.7.4)
passed 631/631 exact-package software checks and formal offline qualification.
Historical scientific execution retains its original attribution. Paired
native metering and authenticated runtime properties are opt-in. Operational
Stable is pinned to `03b7d11ebb5fa5732aafc901d4238bf0f4d34ce9`; v1.7.3 is
the immediate rollback. The [release closeout](../../../tmp/v1.7.4-release-closeout/REPORT.md)
records public and operational verification. No new testing authorization or
individual result publication follows from this release.

## Software verification

From a prepared source tree (standard library only):

```sh
python3 -B -m unittest discover -s tests
```

The suite builds its own scratch space and uses canned native metadata and
responses, including synthetic profiles exercising real-model policy. A clean
public source tree has three intentional skips: one check using an unshipped
HelicopterBench reference record and two checks using an unshipped authentic
historical campaign. The suite covers
scientific acceptance binding, changed-manifest/source rejection, preservation
of negative/budget-limited outcomes, exclusion-row export semantics,
refusal of unresolved INVALID coverage, software evidence and private review
material, HelicopterBench /2 and /3 scoring and review-surface behavior, and
the observe_amd unit-conversion contract.

The release validator verifies finalized campaigns by reconstruction without
any inference:

```sh
python3 -m welp_next validate --campaign /absolute/campaign --json
```

Exit status 0 means the checks passed; 2 names the failed check. Genuine
negative model findings are valid results and never a validation failure.

`PUBLICATION-MANIFEST.json` records each delivered file's size, SHA-256 and
POSIX permission mode. Fixture executable bits are part of the scientific
workspace identity: preserve them when copying or checking out the release.
Release verification checks bytes and modes before publication; Git preserves
the executable bit. Private campaigns and generated test scratch are excluded.

## Publication verification

The offline export adapter is tested against synthetic campaigns: missing
scientific acceptance, another event's media attribution and incorrect asset
hashes are rejected; excluded/missing identities export as explicit
`NOT_RUN` rows without invented scores. The full publication contract,
including the evaluation → verify → review → HUMAN_ACCEPTED → automatic
publication flow, is in `docs/publication.md`.

Preparing this source tree does not run or authorize model inference, model
acquisition, accelerator workloads or production-service activation. Public
repository, event and website promotion are separately verified steps, never
inferred from local checks.
