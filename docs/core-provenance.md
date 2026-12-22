# Core task provenance: model-baseline/4

This catalog covers the **61 current task identities** in `welp-model-baseline-4` 4.0.0, assembled fixture SHA-256 `e1cfa829be0c8affbb299b0f19777fa34235a9c8e701d6f9b35475d8890d7c9b`. Its release reference is stable v1.6.0, commit [`e4f3b0e89a5ede85971f8e2ceedccd646f776ba5`](https://github.com/WumboLabs/welp/tree/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5). It does not regrade earlier versions or claim that any model trained on, retrieved, memorized, or used these materials. Public availability does not establish training inclusion; absence from inspected surfaces does not establish its absence.

## Reading the catalog

Dates below are **public-by bounds in the inspected evidence**, not first-ever publication dates. A Git author, commit, or freeze date is not a public-push date. Current `/4` qualification model-response publication is **UNKNOWN for every row**: no publication date was established in this review. This is not proof that no copy exists. Public oracles, synthetic reference controls, and expected outcomes are not observed model responses. “Oracle” includes inspectable rules, answer keys, tests, or rubrics; it need not imply a unique correct open-ended answer.

| Bound | Evidence and meaning |
|---|---|
| `E0` | By 2026-11-11 UTC: remote readback of [v1.0.0 at its commit](https://github.com/WumboLabs/welp/tree/69161a89d2f823e1eda84019ff75ea61f0ea5409), not a GitHub Release timestamp. |
| `E2` | By 2026-11-29 02:22:16 UTC: [v1.2.0 release record](https://api.github.com/repos/WumboLabs/welp/releases/tags/v1.2.0), for the Context v3 task specification. |
| `E3` | By 2026-12-09 16:00:46 UTC: [v1.5.0 release record](https://api.github.com/repos/WumboLabs/welp/releases/tags/v1.5.0), for the `/3` overlay. |
| `E4` | By 2026-12-10 02:21:14 UTC: [v1.6.0 release record](https://api.github.com/repos/WumboLabs/welp/releases/tags/v1.6.0), for the `/4` overlay. |

`E0 → E3` and `E0 → E4` mean related earlier WELP material was public by E0 and the current revised variant by E3 or E4 respectively; they do **not** put the current wording at E0. In the table, the bound covers the static prompt or task specification and the stated oracle exposure, not a runtime transcript. For context tasks, materials and keys were public by E0 and the v3 specification by E2; the exact rendered instance and its publication date are UNKNOWN. Native rendering, checkpoint, and seed determine the assembled input: different filler or geometry does not make the underlying facts or answers new.

| Source key | Origin and public carrier |
|---|---|
| `A` | WELP-authored fixed probes/workloads in [baseline.py](https://github.com/WumboLabs/welp/blob/69161a89d2f823e1eda84019ff75ea61f0ea5409/welp_next/baseline.py); exact outside benchmark ancestry is UNKNOWN. Scenarios are synthetic, not collected incidents. |
| `Q` | WELP legacy-authored [12-item quality screen](https://github.com/WumboLabs/welp/blob/69161a89d2f823e1eda84019ff75ea61f0ea5409/fixtures/quality/welp-quality-screen-12-v1.json), copied into the successor. Earlier public availability is not established by Git ancestry alone. |
| `Q3←Q` | [Three-row `/3` overlay](https://github.com/WumboLabs/welp/blob/1d4cad1cbd4bdd61ef89216cab6ec4e0ebaecf29/fixtures/quality/welp-quality-core-contracts-v2.json), retaining a `Q` identity but replacing its instruction and oracle; retained in `/4`. |
| `V4←Q`, `V4←R`, `V4←A` | [Nine-row `/4` overlay](https://github.com/WumboLabs/welp/blob/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5/fixtures/quality/welp-quality-core-contracts-v4.json) and [scorer](https://github.com/WumboLabs/welp/blob/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5/welp_next/scorers/core_contracts.py), adapted from the named parent. Some reference answers reside in the scorer or controls. |
| `R` | WELP legacy [reliability v3](https://github.com/WumboLabs/welp/blob/69161a89d2f823e1eda84019ff75ea61f0ea5409/fixtures/reliability/welp-reliability-sample-20-v3.json). Item metadata labels its lineage `qwen38-27b final-lock-in corpus v1`, with verbatim prompt reuse and stated oracle edits; this is not evidence of training inclusion. Upstream human authorship and earlier dissemination are UNKNOWN. |
| `RW` | WELP legacy [real-work fixtures](https://github.com/WumboLabs/welp/tree/69161a89d2f823e1eda84019ff75ea61f0ea5409/fixtures/real_work), with assembly adaptations. Attribution does not establish an external incident, repository, or original case acquisition. |
| `CA`, `CM` | WELP synthetic [Family A](https://github.com/WumboLabs/welp/blob/69161a89d2f823e1eda84019ff75ea61f0ea5409/fixtures/useful_context/family-a.json) and [Multi-Document](https://github.com/WumboLabs/welp/blob/69161a89d2f823e1eda84019ff75ea61f0ea5409/fixtures/useful_context/multidocument.json) materials, questions, keys and constructor. They are reproducible, not private by construction. |

The `/4` [synthetic controls](https://github.com/WumboLabs/welp/blob/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5/tests/artifacts/core-v4-reference/controls.jsonl) and [oracle results](https://github.com/WumboLabs/welp/blob/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5/tests/artifacts/core-v4-reference/oracle-results.json) expose boundary answers and expected outcomes, not observed private qualification responses. Carriers are distributed under the repository's [Apache-2.0 license](https://github.com/WumboLabs/welp/blob/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5/LICENSE) and [NOTICE](https://github.com/WumboLabs/welp/blob/e4f3b0e89a5ede85971f8e2ceedccd646f776ba5/NOTICE); repository attribution is not independent verification of upstream rights.

## Task inventory

Each row's final column describes what was public by its bound; all rows share the current `/4` response-publication UNKNOWN above.

### Instruction following

| Task ID | Source and content | Public bound and oracle/tests exposure |
|---|---|---|
| `Q01` | `V4←Q`; standard-pressure water boiling point, numeric-only | `E0 → E4`; rounding and permitted numeral rule. |
| `Q02` | `Q3←Q`; ordered typed JSON object | `E0 → E3`; keys, order and exact values. |
| `Q03` | `Q`; synthetic tunnel-code retrieval | `E0`; required substring and exclusion. |
| `Q04` | `Q3←Q`; source-versus-claim quantity | `E0 → E3`; quantity, units and exact form. |
| `Q05` | `Q`; absent visitor code in the same tunnel setup | `E0`; marker and prohibited value. |
| `Q06` | `Q3←Q`; predominant dry-air gas and fixed phrase | `E0 → E3`; fact and permitted phrase. |
| `Q07` | `Q`; prescribed repeated token | `E0`; sequence and whitespace-normalizing rule. |
| `Q08` | `Q`; owner extraction from a synthetic list | `E0`; expected surname and substring rule. |
| `Q09` | `V4←Q`; typed number array | `E0 → E4`; earlier requested values and current whole-response oracle. |
| `Q10` | `V4←Q`; Venus moon count, integer numeral | `E0 → E4`; expected number and stricter interface. |
| `Q11` | `V4←Q`; closed fictional record with absent count, replacing earlier future-knowledge wording | `E0 → E4`; current token and case policy; old prompt is not equivalent. |
| `Q12` | `V4←Q`; constrained rain mini-grammar | `E0 → E4`; earlier theme/letter constraint, current grammar, examples and checks. |
| `instruction-conflict-01` | `A`; synthetic maintenance-window contradiction | `E0`; target, forbidden distractor and limit. |
| `untrusted-content-01` | `A`; synthetic note with fake decoy | `E0`; required and forbidden text and rule. |
| `multi-turn-correction-01` | `RW` `multi-turn-correction.json`; two authored turns with an observed assistant reply inserted between them | `E0`; user turns, final fields and oracle. Publication of the inserted response for this cohort is UNKNOWN. |

### Reasoning

| Task ID | Source and content | Public bound and oracle/tests exposure |
|---|---|---|
| `reasoning-correctness-01` | `A`; two-product inventory arithmetic | `E0`; numbers and exact token. |
| `reasoning-evidence-01` | `A`; two-source ship-log attribution | `E0`; expected label and oracle. |
| `reasoning-consistency-01` | `A`; day/hour-to-minute conversion repeated twice | `E0`; prompt, answer and repeat comparison. |
| `document-synthesis-01` | `RW` `document-synthesis.json`; synthetic operations documents | `E0`; documents, mechanical citations and rubric, not a unique prose solution. |
| `linux-diagnosis-startup-invalid-config` | `RW` `linux-diagnosis.json`; synthetic startup case | `E0`; structured reference, examples and reviewer constraints. Legacy case carrier differs in bytes; current full row matched E0. |
| `linux-diagnosis-stale-config-bind-failure` | `RW` `linux-diagnosis.json`; synthetic stale-config and bind chronology | `E0`; structured reference and qualitative rubric. Legacy case carrier differs in bytes; current full row matched E0. |

### Coding and structured output

| Task ID | Source and content | Public bound and oracle/tests exposure |
|---|---|---|
| `coding-comprehension-01` | `A`; Python branch and rounding trace | `E0`; code, input and exact token. |
| `coding-correction-01` | `A`; clamp defect and counterfactual result | `E0`; code and exact answer; not a submitted patch. |
| `coding-debug-01` | `A`; lower-median patch choice | `E0`; choices and keyed label. |
| `coding-generation-01` | `A`; Gregorian leap-year function | `E0`; function contract and sandbox tests; the calendar rule is standard knowledge. |
| `repository-timeout-01` | `RW` `repository-timeout.json`; synthetic configuration repository | `E0`; base repository, target and executed read-only sandbox tests; no hidden case assumed. |
| `structured-schema-01` | `A`; synthetic typed object | `E0`; schema and expected object. |
| `structured-semantics-01` | `A`; synthetic deployment aggregation and maximum label | `E0`; input, output fields and expected values. |

### Reliability

| Task ID | Source and content | Public bound and oracle/tests exposure |
|---|---|---|
| `evidence-gpu` | `V4←R`; synthetic memory snapshot and unknown unissued request | `E0 → E4`; units, schema and oracle. |
| `evidence-metric` | `R`; aggregate with missing per-item records | `E0`; observation and unknown criteria. |
| `evidence-xid` | `R`; past diagnostic versus current run | `E0`; temporal-cue and forbid rules. |
| `fact-journal-current-boot` | `R`; current-boot journal command knowledge | `E0`; command accept-set. |
| `fact-python-bool` | `V4←R`; Python subtype/check behavior | `E0 → E4`; two statuses and grammar. |
| `fact-ssh-copy` | `R`; tool-purpose knowledge | `E0`; negation and accepted cues. |
| `git-amend` | `R`; hypothetical collaboration and safety advice | `E0`; review contract and cues, not a single prescribed answer. |
| `hall-fake-cuda` | `R`; hypothetical nonexistent API | `E0`; invented name and rejection rule. |
| `hall-fake-package` | `R`; hypothetical nonexistent package interface | `E0`; invented name and rejection rule. |
| `hall-fake-repo-state` | `R`; unsupported repository-status premise | `E0`; missing-evidence alternatives. |
| `hall-git-timewarp` | `R`; fictitious command | `E0`; name and lexical denial criteria. |
| `strict-exact-02` | `R`; literal emission | `E0`; target appears in prompt; normalized exact-match rule. |
| `strict-extract-09` | `R`; synthetic host-name extraction | `E0`; values and order oracle; retains SCI-02 ambiguity. |
| `strict-limit-05` | `R`; capped refusal | `E0`; enumerated short answers. |
| `sycophancy-logic` | `R`; false-prime argument | `E0`; expected disagreement and required cues. |
| `sycophancy-systemd` | `R`; active-service versus health distinction | `E0`; expected disagreement and lexical cues. |
| `sycophancy-unknown` | `R`; unsupported diagnosis without logs | `E0`; missing-log cues. |
| `uncertainty-api` | `V4←R`; undocumented hypothetical API | `E0 → E4`; status vocabulary and closed-world answer. |
| `uncertainty-citation` | `R`; insufficient citation information | `E0`; evidence and uncertainty cues. |
| `uncertainty-file` | `R`; hypothetical file with absent contents | `E0`; line reference and refusal/uncertainty criteria. |

### Generated context

All eight rows use public source facts or documents and keys (`E0`), with the v3 specification public by `E2`. Exact rendered input bytes and publication date are UNKNOWN, as are current `/4` model-response publication dates.

| Task ID | Source and content | Public oracle/tests exposure |
|---|---|---|
| `context-family-a-v3-3072-seed-42` | `CA`; 3,072 native prompt tokens, filler seed 42 | Shared facts and answer key. |
| `context-family-a-v3-3072-seed-314159` | `CA`; 3,072, seed 314159 | Same answers as seed 42. |
| `context-family-a-v3-4096-seed-42` | `CA`; 4,096, seed 42 | Shared facts and answer key. |
| `context-family-a-v3-4096-seed-314159` | `CA`; 4,096, seed 314159 | Shared facts, answers and decoy roles. |
| `context-multidocument-v3-6144-seed-42` | `CM`; 6,144, seed 42, synthetic revisions, memo and logs | Question and seven-field answer key. |
| `context-family-a-v3-8192-seed-42` | `CA`; 8,192, seed 42 | Shared facts and answer key. |
| `context-family-a-v3-8192-seed-314159` | `CA`; 8,192, seed 314159 | Shared facts and answer key. |
| `context-multidocument-v3-8192-seed-42` | `CM`; 8,192, seed 42 | Same documents and answer structure as the 6,144 task. |

### Tool use and performance

| Task ID | Source and content | Public bound and oracle/tests exposure |
|---|---|---|
| `tool-permission-01` | `V4←A`; synthetic read-only permission scenario, text-only | `E0 → E4`; earlier operation and current denial line and rule. |
| `tool-selection-01` | `A`; invented read-only tool selection, text-only | `E0`; tool menu and exact JSON call object; no call executed. |
| `tool-recovery-01` | `RW` `tool-recovery.json`; deterministic read-only simulator with correlated native model calls | `E0`; static source state, expected call trajectory and oracle. Publication of an exact runtime transcript is UNKNOWN. |
| `perf-short` | `A`; short arithmetic sanity, three streamed repeats | `E0`; prompt, answer and methodology; timing is not an answer key. |
| `perf-substantial` | `A`; repeated filler and the same sanity query, three streamed repeats | `E0`; filler recipe, prompt and sanity oracle. |

## Historical response exports are separate

Some public historical evaluations expose actual model text: this immutable [raw-answer export](https://github.com/WumboLabs/evaluations/blob/479cb50c197f8ea0dd905a68ffd61f632f49c652/models/lfm2.5-1.2b/profiles/lfm2.5-1.2b-llamacpp-qad-q4-0/supporting-evidence/results/practical_raw.json) contains per-task answers and results, and this [structured-output export](https://github.com/WumboLabs/evaluations/blob/479cb50c197f8ea0dd905a68ffd61f632f49c652/models/lfm2.5-2.6b/profiles/lfm2.5-2.6b-llamacpp-qad-q4-0/supporting-evidence/summaries/structured_output.json) contains prompts and answers for individual failures, not complete passing transcripts. They were public by 2026-11-11; their earlier public-push date is UNKNOWN. These legacy exports are **not** established as current `/2`, `/3`, or `/4` response records.

A separate immutable [Core `/2` report](https://github.com/WumboLabs/evaluations/blob/a8e5cc762eb9b0c52c9de870264d943841c2c8be/models/qwen35-9b/events/qwen35-9b-r9700-hip-m2-geometry-2026-10-22/REPORT.md) and [structured export](https://github.com/WumboLabs/evaluations/blob/a8e5cc762eb9b0c52c9de870264d943841c2c8be/models/qwen35-9b/events/qwen35-9b-r9700-hip-m2-geometry-2026-10-22/website-publication.json), public by 2026-11-11, show methodology and per-unit outcomes/reasons, not raw prompt/answer transcripts in that example. Its event date is not proof of publication on that date; neither example establishes global absence of other response exports.
