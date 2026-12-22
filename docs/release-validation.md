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

Ordinary Core defaults to `model-baseline/4`; `/2`, `/3` and historical
pins remain available. Nine revised response contracts and their bounded
interpretation are in SPEC §11.2. Ordinary authorization, scientific
acceptance, native admission, and publication permission remain separate.

The Baseline-only continuity provision verifies two separately attributed
historical Advanced mechanisms against exact candidate and same-deployment
`/4` bindings; it records zero authentic `/4` Advanced executions. Synthetic
software controls do not create model observations. The exact-package CPU
regression and private evidence remain separate from the immutable public
manifest and are not included in the package.

## v1.7.5 maintenance candidate

Partial-baseline acceptance accepts an authorized original prose decision or
a linked reviewed scope using the existing scientific acceptance receipt.
The original decision digest and science, evidence, publication and safety
requirements stay unchanged. This is publication-only software maintenance;
qualification checks the exact package and historical replay, without new
model inference or scientific execution.

## v1.7.4 maintenance candidate

The opt-in paired meter preserves literal-token handling and native geometry.
Authenticated loopback transport and direct native properties support runtimes
that do not implement the legacy configuration echo. The maintenance scope
does not change fixtures, scoring, completion reserves, evidence ownership, or
scientific and operating authorization. Technical admission is not scored
execution or a substitute for the formal release qualification record.

## v1.7.2 maintenance candidate

For a campaign spanning builds, select the trusted local verifier for each
pinned section. Verify release provenance independently before use: a match
to recorded hashes is not authority to run an unknown implementation.
Use absolute paths outside the campaign containing `welp_next/` and
`fixtures/`. Omit a root only if the running build is the correct verifier.
For example, from the original working directory with this package on the
Python import path and `WELP_WORKSPACE_ROOT` set to the evidence workspace:

```sh
export WELP_BASELINE_REPLAY_ROOT=/absolute/trusted-core-build
export WELP_CODING_REPLAY_ROOT=/absolute/trusted-coding-build
python3 -m welp_next validate --campaign "$campaign" --section coding --json
python3 -m welp_next validate --campaign "$campaign" --json
python3 -m welp_next.publication "$campaign" "$destination"
```

Other pinned Advanced targets use `WELP_ADVANCED_REASONING_REPLAY_ROOT`,
`WELP_ADVANCED_LONG_CONTEXT_REPLAY_ROOT` or `WELP_ADVANCED_TOOL_USE_REPLAY_ROOT`.
The source and fixture inventories must match before import. A selected
Advanced section still requires its bound Baseline, witness and authorization.
`--section` checks only the named section of one campaign; omit it for
whole-campaign verification. It cannot be combined with `--qualification`.

Export checks the whole campaign again. For a `NOT_FOR_PUBLICATION` campaign
without `summaries/classification.json`, the verified Baseline supplies its
original classification (null means `NOT_ASSIGNED`), including when applying
a scientific receipt. The visibility record remains mandatory; no summary
is created. All [acceptance and hold requirements](publication.md) still apply.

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

Baseline verification and Advanced planning reproduce the sealed summary
using its original campaign path spelling. For a relative seal, replay from
the original working directory. The path must identify the same campaign
and Baseline; every summary field must match. For historical Advanced plans,
set `WELP_BASELINE_REPLAY_ROOT` to a trusted extraction of the recorded
implementation and fixtures. Do not rewrite the seal or profile.

The explicit `model-baseline-text/1` Baseline retains 58 capabilities and two
separate performance workloads. Its textual tool proxies are not native tool
execution. Ordinary Core remains `/4`; historical methods and results retain
their original pins. Text cannot provide canonical release scientific credit
or Advanced or Agentic advancement. Prospective Text acceptance and publication
are separately governed.

An exact newly extracted candidate requires its own complete CPU regression,
with the external historical controls and no package or evidence mutation,
and a separately evaluated formal scientific qualification. The existing
`welp validate --qualification` command uses the
`welp-core-release-qualification/1` operator record for ordinary `/4`
qualification. SPEC §11.1 requires three independently reconstructed canonical
Baselines from distinct model artifacts and their three reproduced witnesses.
The two Baselines sourcing definitive Advanced executions must have ordinary
origin; a reviewed, verified qualification-origin Baseline may count as the
third only when it does not source Advanced execution. Advanced executions
must be reconstructed from exact evidence and standard gates across two
distinct eligible deployments and two distinct routes, with owner-reviewed
diversity and any technical limitations. Definitive scientific FAIL is valid
release evidence. Qualification grants and private holds remain unchanged.

Local lane-aware execution can select a trusted frozen candidate explicitly.

The v1.6.0 SPEC §11.2 continuity provision is historical and does not transfer
to this candidate. Software qualification, scientific release validation,
public release and operational promotion are separate decisions.

## Advanced Tool Use native-fit qualification

Prospective exchanges require the exact native prompt and unchanged reserve
to fit the qualified slot before generation intent. The separate technical
qualification route is for a bound private first request, correlated tool
continuation, exact-capacity request, and one-token overflow denial. It does
not use ordinary Advanced authorization. The operator binds the original
deployment, technical profile, request inventory, resource admission,
implementation digests, and limits to an independent authority digest.
No tool is invoked by this route; representative feedback is precommitted
input, not a new observation attributed to the model.

Use `python3 -m welp_next.native_fit_qualification run <private-bundle>
--authority-sha256 <digest>` only after fresh deployment and device admission.
Use `verify <evidence-root>` with the same digest offline. Retire the live
authority and independently reconcile metadata, native starts, original
responses, and handback. Do not resume an interrupted qualification or count
it as scored work. An engineering or historical replay result does not
substitute for candidate-specific scientific execution.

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
