# WELP Hosted API Evaluation (`hosted-baseline/1` & Hosted Advanced)

> **Release Scope (`WELP v1.12.0`):** `WELP v1.11.0` introduced **WELP Hosted API** (`hosted-baseline/1`) as an explicitly selectable, independent evaluation family alongside Ordinary Model/Core (`model-baseline/6`, default) and Text Core (`model-baseline-text/2`); `WELP v1.11.1` hardened strict credit-only contractual financial enforcement; and **`WELP v1.12.0`** completes the four-section Hosted API lifecycle (`hosted-baseline/1`, `hosted-coding-advanced/1`, `hosted-reasoning-advanced/1`, `hosted-long-context-advanced/1`), historical baseline advancement, shared-credit suite pool enforcement, deployment continuity, acceptance-grade offline replay, and separate scientific acceptance vs combined disclosure publication (`welp.hosted-public-export/2`). Hosted Advanced Tool Use and Hosted Agentic remain future scope.

## 1. Scientific Subject and Methodology Boundaries

WELP preserves **three independent evaluation families**:

| Evaluation Family | Methodology | Identities | Completion Budget Contract | Native Tokenizer/Template Required |
|---|---|---:|---|---|
| **Ordinary Model/Core** | `model-baseline/6` (`v1.10.0`+ default) | 61 (59 cap + 2 perf) | `4,096` standard/reasoning, `12,288` coding | Yes (`context-meter/*`, ATT86 native tools) |
| **Text Core** | `model-baseline-text/2` (`v1.10.0`+) | 60 (58 cap + 2 perf) | `4,096` standard/reasoning, `12,288` coding | Yes (`context-meter/*`, `text-core/1`) |
| **Hosted API** | `hosted-baseline/1` (`v1.11.0`, explicit) | 60 (58 cap + 2 perf) | `hosted-core-equivalent-budgets/1` (`4,096` standard/reasoning, `12,288` coding) | No (opaque remote backend explicitly labeled `UNKNOWN`) |

**Pinned Fixture Identity (`hosted-baseline/1`):**
- **Current canonical SHA-256:** `06e8683999a6d44ed54fa8e2386d05a12551f702cf2d0ad43b0c4e5a4baa2d3c` (includes `completion_budget_contract: hosted-core-equivalent-budgets/1`, frozen prior to authentic outputs).
- **Superseded ATT109 preliminary SHA-256:** `1bb538721adee6cde485aae27d72895fb4f18dc22ed2f0e77b98161f6f0b6fb3` (retained for historical reference only).

**Non-negotiable separation invariants:**
- No automatic fallback from local Core/Text Core into Hosted API.
- Native deployment qualification (`context-meter/*`, ATT86 native render/token correlation, device-memory observation) is never weakened or fabricated for hosted endpoints.
- Backend `hardware`, `weights`, `parameter_count`, `quantization`, `inference_engine`, and `tokenizer` remain explicitly `UNKNOWN` unless independently verified.
- Hosted denominators (`58` capability identities + `2` separate API performance workloads, `65` response samples, `66` nominal dispatches) are independent of local `model-baseline/6` and `model-baseline-text/2` and must never be silently merged into shared aggregates or rankings.
- Offline replay (`welp hosted validate`) verifies recorded requests, responses, SSE stream assembly, hosted context bytes, pricing/ledger arithmetic, deterministic scoring, and blinded review bindings; it does **not** claim reproducibility of an inaccessible remote provider backend.

## 2. Architecture & Module Responsibilities

Hosted API support reuses WELP's existing frozen task content, deterministic scorers (`welp_next/baseline.py`, `welp_next/scorers/`), isolated `bwrap` coding sandbox (`welp_next/sandbox.py`), blinded 15-case v2 qualitative reviewer workflow (`welp_next/review.py`), and `publication.public_safe` verifier, adding seven stdlib-only modules:

- [`welp_next/hosted_policy.py`](../welp_next/hosted_policy.py) — Frozen profile validation & authoring (`freeze_hosted_profile`), provenance & bound confidence classes, `hosted-core-equivalent-budgets/1` enforcement, `COMPLETION_TERMINATION_CLASSES`, `reasoning.supported_efforts` & `reasoning.contrast_controls` validation, 7 capability states across 11 dimensions, endpoint-origin and outbound-data safety guards, identity-drift detection, pinned 60-identity fixture loader, and `hosted_advancement_eligibility`.
- [`welp_next/hosted_budget.py`](../welp_next/hosted_budget.py) — Exact `decimal.Decimal` pricing (`1e-12` USD precision, zero floats), inclusive vs separate-rate reasoning billing, cached input (subset of `prompt_tokens`, explicit `cached_tokens_reported` provenance, conservative maximum input rate bounds), extra billable rates, minimum-charge floors, exact global combined-context contractual pre-dispatch reservation (`documented_combined_context_tokens` / `documented_max_input_tokens`) with unused-reserve release on settlement, ledger-derived financial protection bound classes (`DOCUMENTED_CONTRACTUAL_LIMIT`, `PROVIDER_ENFORCED_LIMIT`, `CONSERVATIVE_OPERATIONAL_ESTIMATE`, `UNKNOWN_MAXIMUM_EXPOSURE`, or `MIXED_RESERVATION_BOUNDS`), crash-safe `reserve -> dispatch_start -> settle/release/unresolved -> reconcile` state machine, EOF-only incomplete-tail quarantine, optional shared `credit_pool_path` multi-campaign lock coordination, external balance tightening, and offline ledger reconstruction.
- [`welp_next/hosted_transport.py`](../welp_next/hosted_transport.py) — Provider-neutral OpenAI-compatible Chat Completions (`openai-chat-completions/1`) transport, `CredentialProvider` (`env`, `0600`/`0700` `O_NOFOLLOW` `file`, `memory_provider`), HTTP `3xx` redirect blocking, evidence-based HTTP error settlement (`pricing.billing_policy`), explicit provider truncation/credit-exhaustion extraction, response-header allowlisting, credential scrubbing & echo-leak rejection, incremental UTF-8 SSE decoding, and offline `replay_sse_events`.
- [`welp_next/hosted_context.py`](../welp_next/hosted_context.py) — Deterministic `hosted-practical-context/1` UTF-8 byte-band construction (`12288B`, `16384B`, `24576B`, `32768B`) over frozen Family A & Multi-Document fixtures, offline byte-exact validation, explicit 6-class context integrity taxonomy, and `usable_context_ceiling: UNKNOWN`.
- [`welp_next/hosted_tools.py`](../welp_next/hosted_tools.py) — Behavioral tool-correlation qualification (`hosted-tool-correlation/1`, `evidence_basis: HOSTED_BEHAVIORAL_ONLY`, `native_render_verified: false`), deterministic synthetic probes (single call, same-function pair, reversed opaque results, discriminating ID-only counterfactual, strict call-ID validation, honest `INCONCLUSIVE` on single-call-only endpoints, explicit `run_parallel_tool_diagnostic` covering `tool_choice` and `parallel_tool_calls` without asserting unverified hidden provider prompts/grammars), and ATT107 turn-aware multi-turn transcript scoring wrapper.
- [`welp_next/hosted_qualify.py`](../welp_next/hosted_qualify.py) — Budget-gated technical qualification probes across all 11 capability dimensions (including matched technical reasoning-control contrast holding prompt, model, sampling, cap, and streaming identical while varying only reasoning controls, and `INCONCLUSIVE` when parameter acceptance lacks observable behavioral contrast), immutable `qualification/manifest.json`, and offline `reconstruct_qualification`.
- [`welp_next/hosted_runner.py`](../welp_next/hosted_runner.py) — Full lifecycle: `plan_hosted`, `run_hosted`, `resume_hosted`, `status_hosted`, `unresolved_hosted`, `reconcile_hosted`, `observe_hosted_balance`, `export_hosted_reviews`, `import_hosted_reviews`, `report_hosted`, `validate_hosted_campaign`, and `export_hosted_public` (delegating to `hosted_publication.py`), including 6-class completion termination classification, probe failed-predicate diagnostics (`diagnose_probe_check`), independent practical-context byte vs token maxima (`context_summary`), explicit dispatch accounting (`dispatch_accounting`), derived non-reasoning completion usage, and clear separation between provider-reported usage, calculated expenditure, ledger settlement, and provider-confirmed billing (`$0` provider-confirmed means unconfirmed, never zero consumption).
- [`welp_next/hosted_publication.py`](../welp_next/hosted_publication.py) *(`WELP v1.12.0`)* — Six-axis Hosted disposition inspection (`inspect_hosted_disposition`), append-only Hosted scientific acceptance (`welp-hosted-scientific-acceptance/1`), separate disclosure authorization (`welp-hosted-disclosure-authorization/1`) with profile-declared hold enforcement, structured/anchored `rights_record` and `authorization_source` consistency, non-circular `prepare_hosted_disclosure_preview` and `prepare_hosted_combined_disclosure_preview`, independent Hosted Advanced section acceptance/disclosure/export (`welp.hosted-public-export/2`), explicit `combined_disclosure` enforcement for multi-section `PUBLICATION_READY` combined derivatives (`hosted-baseline`, `hosted-advanced-coding`, `hosted-advanced-reasoning`, `hosted-advanced-long-context`), cross-version derivative verification preserving `original_derivative_prepared_by` inside `derivative_envelope_sha256`, strict `hosted_public_safe` isolation, phase-split expenditure reconstruction, and canonical bytecode-cache- and write-bit-invariant implementation attribution (`runner.canonical_implementation_inventory()`).
- [`welp_next/hosted_advanced_fixtures.py`](../welp_next/hosted_advanced_fixtures.py) & [`welp_next/hosted_advanced.py`](../welp_next/hosted_advanced.py) *(`WELP v1.12.0`)* — Shared Hosted Advanced lifecycle (`plan_hosted_advanced`, `plan_hosted_advanced_suite`, `run_hosted_continuity_probe`, `run_hosted_advanced`, `resume_hosted_advanced`, `status_hosted_advanced`, `export_hosted_advanced_reviews`, `report_hosted_advanced`, `validate_hosted_advanced`, `require_acceptance_grade_replay`), historical baseline advancement gate (`evaluate_hosted_advancement_gate`, `welp.hosted-advancement-gate/1`), five-class provider & deployment continuity (`assess_deployment_continuity`) + mid-section identity-drift halting, and all three earned non-tool Hosted Advanced methodologies: **`hosted-coding-advanced/1`** (`5cde6f52b7d584e861fd56ad4215f3963b57440c324ec3e7b841c509efbf91d8`), **`hosted-reasoning-advanced/1`** (`1c63e9e55c9600b94fc678118f9faffbc559a4baa717eb904d06c717a9c84606`), and **`hosted-long-context-advanced/1`** (`6a17c6fc7a08ada74ef42778a925ab4f5ba1db7a71b7c0733fdbffa715e91d29`).

## 3. Input Billing Provenance & Financial Guarantees

WELP explicitly distinguishes **eight bound and usage classes** and never represents a byte-count heuristic as a guaranteed mathematical upper bound for an opaque provider:

- `OBSERVED_USAGE` / `PROVIDER_REPORTED_USAGE`: post-response metered usage.
- `PLANNING_ESTIMATE`: approximate planning expectation.
- `CONSERVATIVE_OPERATIONAL_ESTIMATE`: `UTF-8 request bytes + 256` operational pacing reserve + full requested completion/reasoning caps (`guaranteed_upper_bound: false`, because opaque providers may inject hidden system prompts, chat templates, tool schema expansion, or custom tokenization).
- `DOCUMENTED_CONTRACTUAL_LIMIT`: ceiling derived from a provider-documented combined context window (`pricing.documented_combined_context_tokens`, solved at the exact global worst-case `(input, output)` allocation) or separate maximum input window (`pricing.documented_max_input_tokens`) + completion/reasoning caps and fee floors. On strict credit-only `HOSTED_API` profiles (`credit_only_required: true`), contractual pre-dispatch reservation is **mandatory** (`use_contractual_reservation: false` and `allow_operational_estimate_bounds: true` are rejected fail-closed across profile validation, planning, qualification, execution, and `ExpenditureLedger.reserve()`); unused reserve is released upon verified `settle()` for sequential reuse.
- `INDEPENDENTLY_VERIFIED_BOUND`: authoritative provider token-counting endpoint bound.
- `PROVIDER_ENFORCED_LIMIT`: verified provider-side prepaid hard cap or verified per-request spend ceiling (`provider_enforced_request_max_usd` requires `provider_prepaid_enforcement.verified: true` on `HOSTED_API`).
- `UNKNOWN_MAXIMUM_EXPOSURE`: no contractual ceiling, counting endpoint, or verified provider cap exists; strict credit-only `HOSTED_API` profiles **always fail closed** with no heuristic override. Frozen `authorization` and `pricing` snapshots are enforced immutably across qualification, active ledger reservations, and resume.

**Four independent expenditure protections (never conflated):**
1. **Account credit protection (`provider_prepaid_enforcement` + `minimum_starting_credit_usd`):** prevents overdraft/debt beyond prepaid balance and enforces the verified starting credit floor; does **not** independently enforce a smaller `campaign_max_usd` or `per_request_max_usd`.
2. **Campaign authorization (`campaign_max_usd`):** client-enforced via atomic `ledger.jsonl` pre-dispatch contractual reservations.
3. **Per-request authorization (`per_request_max_usd`):** client-enforced pre-dispatch contractual gate; an actual charge exceeding its reserve still writes the audit event and immediately halts the campaign (`budget.reservation_overrun`).
4. **Protected credit reserve (`protected_reserve_usd`):** client-enforced across a single campaign or shared across concurrent independent campaigns via `authorization.credit_pool_path` (`pool.lock` + `pool-ledger.jsonl`). Concurrent external spend outside WELP (e.g., web playground or another API key) cannot be observed between explicit balance checks; operators may record observed balances with `welp hosted observe-balance` to tighten remaining spendable limits immediately.

## 4. Evidence-Based HTTP Error Settlement & Operator Reconciliation

HTTP status codes alone never establish zero charge universally:
- **Demonstrably never transmitted** (pre-send validation/secret failure, `ConnectionRefusedError`, DNS failure): `CONFIRMED_ZERO_NON_TRANSMITTED` -> released as zero charge (`settlement_basis: "never_transmitted"`, `provenance: "MEASURED"`).
- **Authoritative usage present** (even on an error response): `USAGE_REPORTED` -> settled from exact usage while preserving technical/scientific error disposition.
- **Documented non-billable provider errors:** released as zero charge ONLY when explicitly declared in `pricing.billing_policy` (`non_billable_http_statuses` / `non_billable_error_codes`) with non-`UNKNOWN` provenance (e.g., a provider's documented `PROVIDER_REPORTED` policy that failed requests cost nothing).
- **Undocumented HTTP errors (`400`/`429`/etc. absent from `billing_policy`), blocked `3xx` redirects, `5xx`, ambiguous timeouts, truncated streams, post-200 parse failures, missing/invalid usage:** held as `UNRESOLVED` with full reserve locked and `auto_retry_allowed: false` until reconciled through `welp hosted reconcile`.

## 5. Crash Recovery & Concurrent Multi-Process Execution

- `budget/ledger.jsonl` is strictly authoritative over mutable `budget/state.json`.
- Every dispatch follows `reserve` -> `dispatch_start` (fsynced immediately before network I/O) -> `settle` | `release_zero_charge` | `unresolved` -> `reconcile`.
- On resume (`run_hosted` / `resume_hosted`), `recover_after_crash` automatically:
  1. Quarantines an incomplete non-newline EOF tail to `budget/corrupt-tail-recovery.json` (while mid-file corruption always fails closed).
  2. Releases `RESERVED` entries (crash before `dispatch_start`, demonstrably never transmitted) as `crash_before_transmission`.
  3. Settles `DISPATCHED` entries once if a valid persisted `exchange.json` + `usage.json` already exists on disk; otherwise marks them `UNRESOLVED` (`auto_retry_allowed: false`) and halts before silently retrying that unit.
  4. Rebuilds `state.json` from authoritative `ledger.jsonl`.
- After operator reconciliation (`welp hosted reconcile`), resumed runs allocate fresh attempt IDs (`0002`, ...) so reconciled reservations never collide or double-charge.
- Multiple independent OS processes sharing a campaign or sharing a common credit allowance (`authorization.credit_pool_path`) coordinate via deterministic `fcntl.flock` ordering (`pool.lock` -> `budget.lock`).

## 6. Context Integrity Taxonomy (`hosted-practical-context/1`)

Because remote tokenizers and templates are opaque, `hosted-practical-context/1` constructs deterministic UTF-8 byte bands (`12288B`, `16384B`, `24576B`, `32768B`) and explicitly separates independent observations:
- `ACCEPTED_NO_DISCREPANCY`: accepted with plausible token count (`usable_context_ceiling` still remains `UNKNOWN`).
- `CONTEXT_REJECTED`: explicit provider context-length rejection (`context_length_exceeded`).
- `TRUNCATION_CONFIRMED`: ONLY when explicit provider metadata confirms input removal (`input_truncated: true`); automatically classified technical `INVALID` (`PROVIDER_INPUT_TRUNCATION_CONFIRMED`) so provider truncation is never charged as a model capability `FAIL`.
- `TRUNCATION_SUSPECTED`: anomalously low `prompt_tokens` corroborated by retrieval failure (not elevated to confirmed without provider proof).
- `USAGE_DISCREPANCY`: anomalously low `prompt_tokens` without corroborating failure (preserves legitimate tokenizer/counting differences and honest scientific `PASS`).
- `RETRIEVAL_FAILURE`: normal acceptance where the model fails the oracle -> legitimate scientific `FAIL`.
- `UNKNOWN`: transport failure or missing usage.

## 7. Completion Budget Contract (`hosted-core-equivalent-budgets/1`)

Inherited `hosted-baseline/1` scientific tasks preserve ordinary Core `/6` completion allowances by default (`4,096` standard/reasoning, `12,288` coding, `180s` standard / `300s` coding timeouts), while non-scored technical qualification probes retain small bounded caps (`16`–`1,024`).
- `HOSTED_API` profiles cannot silently reduce completion budgets below Core-equivalent allowances; a lower provider hard limit must be explicitly declared via `budgets.provider_max_completion_limit` and `budgets.budget_limitation_disposition = "PROVIDER_CAP_BELOW_CORE_EQUIVALENT"`.
- Completion termination is classified into six explicit scientific/technical states (`COMPLETION_TERMINATION_CLASSES`):
  - `NORMAL_STOP`: normal completion stop (`finish_reason` in `stop` / `tool_calls`).
  - `LEGITIMATE_BUDGET_LIMITED`: `finish_reason: "length"` reaching the requested cap (at least 75% of requested cap for caps `>= 128`, or any cap `< 128`) without provider-truncation/credit-exhaustion/context-exhaustion evidence -> scientific `BUDGET_LIMITED`.
  - `PROVIDER_TRUNCATION_CONFIRMED`: explicit provider truncation metadata -> technical `INVALID` (`PROVIDER_TRUNCATION_CONFIRMED`).
  - `CREDIT_EXHAUSTION_CONFIRMED`: explicit provider credit-exhaustion metadata -> technical `INVALID` (`CREDIT_EXHAUSTION_CONFIRMED`).
  - `CONTEXT_CAPACITY_EXHAUSTION`: `prompt_tokens + completion_tokens` exhausting the documented combined context window -> technical `INVALID` (`CONTEXT_CAPACITY_EXHAUSTION`).
  - `UNEXPECTED_EARLY_LENGTH_TERMINATION`: `finish_reason: "length"` materially below the requested cap (`< 75%` of requested cap for caps `>= 128`) without corroborating provider metadata -> technical `INVALID` (`UNEXPECTED_EARLY_LENGTH_TERMINATION`) with `termination_cause: "UNKNOWN"` (an anomaly flag that avoids mischarging a model `BUDGET_LIMITED` without claiming unverified provider clamping).

## 8. Security, Credential Isolation & Operator CLI

- Credentials are resolved solely at dispatch via `env`, `memory_provider`, or owner-only `file` (`0600` regular file inside `0700` dir, `O_NOFOLLOW` rejecting symlinks). Private budget, qualification, evidence, and review transport files are stored with `0600`/`0700` permissions.
- Outbound serialized payloads (including multi-turn follow-ups and synthetic tool results) are scanned against credentials, canaries, private paths (`/home/`, `/data/`, `/mnt/`, `.ssh/`, `.local/state/`, `wumbolabs-nipux-private`, `.env`, `id_ed25519`, `credentials.json`, `file://`), internal hostnames, and RFC1918/IPv6 private addresses.

```bash
# Profile freeze, offline plan, qualification, execution & resume
python3 -B -m welp_next hosted freeze spec.json -o profile.json
python3 -B -m welp_next hosted plan --profile profile.json
python3 -B -m welp_next hosted qualify --profile profile.json [--with-tools]
python3 -B -m welp_next hosted run --profile profile.json
python3 -B -m welp_next hosted status --campaign <campaign_root>
python3 -B -m welp_next hosted resume --campaign <campaign_root>

# Operator expenditure inspection, reconciliation & balance observation
python3 -B -m welp_next hosted unresolved --campaign <campaign_root>
python3 -B -m welp_next hosted reconcile --campaign <campaign_root> \
  --reservation-id <id> --reconciled-by <actor> --note "<basis>" \
  [--confirmed-usd <dec> | --zero-charge | --usage-json <path>]
python3 -B -m welp_next hosted observe-balance --campaign <campaign_root> \
  --balance-usd <dec> --observed-by <actor> --note "<basis>"

# Report, 100% offline replay, disposition inspection, acceptance, disclosure, and export
python3 -B -m welp_next hosted report --campaign <campaign_root> [--reviews review-pkg.json]
python3 -B -m welp_next hosted validate --campaign <campaign_root>
python3 -B -m welp_next hosted disposition --campaign <campaign_root>

# Append-only scientific acceptance (remains ACCEPTED_PRIVATE; never grants disclosure)
python3 -B -m welp_next hosted accept-prepare --campaign <campaign_root> \
  --reviewed-at YYYY-MM-DD --basis "<scientific basis>" --review-source <private_decision_file> \
  -o <acceptance_receipt.json>
python3 -B -m welp_next hosted accept-validate --campaign <campaign_root> \
  --acceptance <acceptance_receipt.json> --review-source <private_decision_file>

# Plain held export / preview (safe by default; always NOT_FOR_PUBLICATION)
python3 -B -m welp_next hosted export --campaign <campaign_root> \
  [--acceptance <acceptance.json> --review-source <decision>] [-o <held_preview.json>]

# Non-circular disclosure preview + draft, validation, publication-ready derivative, and offline verification
python3 -B -m welp_next hosted disclosure-prepare --campaign <campaign_root> \
  --acceptance <acceptance.json> --review-source <decision> \
  --rights-record <rights_doc> --rights-review-json <rights.json> --original-hold-json <hold.json> \
  --preview-out <held_preview.json> --draft-out <disclosure_draft.json>
python3 -B -m welp_next hosted disclosure-validate --campaign <campaign_root> \
  --acceptance <acceptance.json> --review-source <decision> \
  --disclosure <disclosure.json> --authorization-source <auth_doc> --rights-record <rights_doc>
python3 -B -m welp_next hosted export --campaign <campaign_root> \
  --acceptance <acceptance.json> --review-source <decision> \
  --disclosure <disclosure.json> --authorization-source <auth_doc> --rights-record <rights_doc> \
  -o <public_ready_derivative.json>
python3 -B -m welp_next hosted verify-derivative --campaign <campaign_root> \
  --derivative <derivative.json> [--acceptance ... --disclosure ...]

# Hosted Advanced sections (hosted-advanced-coding, hosted-advanced-reasoning, hosted-advanced-long-context)
python3 -B -m welp_next hosted advanced-plan --section <section> --profile <adv_profile.json> \
  --source-baseline <baseline_campaign> [--source-acceptance <acc.json> --source-review-source <decision>]
python3 -B -m welp_next hosted advanced-plan-suite --suite-spec <suite.json> \
  --source-baseline <baseline_campaign> [--source-acceptance <acc.json> --source-review-source <decision>] [--with-continuity-probe]
python3 -B -m welp_next hosted advanced-run --section <section> --profile <adv_profile.json> \
  --source-baseline <baseline_campaign> [--source-acceptance <acc.json> --source-review-source <decision>]
python3 -B -m welp_next hosted advanced-status --section <section> --campaign <adv_campaign>
python3 -B -m welp_next hosted advanced-resume --section <section> --campaign <adv_campaign> --source-baseline <baseline_campaign>
python3 -B -m welp_next hosted advanced-review-export --section <section> --campaign <adv_campaign> -o <review_transport.json>
python3 -B -m welp_next hosted advanced-report --section <section> --campaign <adv_campaign> [--reviews <review_pkg.json>]
python3 -B -m welp_next hosted advanced-validate --section <section> --campaign <adv_campaign> [--source-baseline <baseline_campaign>]

# Hosted Advanced acceptance, single-section or combined multi-section disclosure preview/validation, export & verification
python3 -B -m welp_next hosted accept-prepare --campaign <adv_campaign> --section <section> \
  --source-baseline <baseline_campaign> --source-acceptance <base_acc.json> --source-review-source <base_decision> \
  --reviewed-at YYYY-MM-DD --basis "<scientific basis>" --review-source <adv_decision> -o <adv_acc.json>
python3 -B -m welp_next hosted disclosure-prepare --campaign <baseline_campaign> --combined-spec <combined_spec.json> \
  --acceptance <base_acc.json> --review-source <base_decision> \
  --rights-record <rights_doc> --rights-review-json <rights.json> --original-hold-json <hold.json> \
  --preview-out <combined_preview.json> --draft-out <combined_disc_draft.json>
python3 -B -m welp_next hosted disclosure-validate --campaign <baseline_campaign> --combined-spec <combined_spec.json> \
  --acceptance <base_acc.json> --review-source <base_decision> \
  --disclosure <combined_disc.json> --authorization-source <combined_auth_doc> --rights-record <rights_doc>
python3 -B -m welp_next hosted export --campaign <baseline_campaign> --combined-spec <combined_spec.json> \
  --acceptance <base_acc.json> --review-source <base_decision> \
  --combined-disclosure <combined_disc.json> --combined-authorization-source <combined_auth_doc> --combined-rights-record <rights_doc> \
  -o <combined_derivative.json>
python3 -B -m welp_next hosted verify-derivative --campaign <baseline_campaign> --combined-spec <combined_spec.json> \
  --derivative <combined_derivative.json> --acceptance <base_acc.json> --review-source <base_decision> \
  --combined-disclosure <combined_disc.json> --combined-authorization-source <combined_auth_doc> --combined-rights-record <rights_doc>
```

## 9. Hosted Scientific Acceptance, Disclosure Authorization & Public-Safe Derivatives *(`WELP v1.12.0`)*

`welp_next/hosted_publication.py` establishes the complete offline Hosted publication boundary without mutating sealed campaigns:

- **Six distinct lifecycle axes:** `technical_verification`, `independent_review`, `scientific_acceptance`, `disclosure_eligibility`, `disclosure_authorization`, and `publication_state` (`HELD_PRIVATE`, `ACCEPTED_PRIVATE`, `PUBLICATION_READY`). Plain `hosted export` always yields `disposition: "NOT_FOR_PUBLICATION"` and never writes inside `campaign_root` or mutates external registries.
- **Private scientific acceptance (`welp-hosted-scientific-acceptance/1`):** Binds exact `campaign_id`, subject (`provider_id`, `model_key`, `requested_model_id`, `returned_model_id`, reasoning arm/controls), `profile_id`, `profile_revision`, `profile_file_sha256`, original `execution_implementation` (source-snapshot archive/inventory SHA-256 or recorded provenance — never retroactively attributed to later releases), `methodology`, `fixture_sha256`, `qualification_manifest_sha256`, `budget_ledger_sha256`, `accepted_sections` (manifests + effective outcomes including failed unit IDs), `review_bindings` (review package, calibration fixture, and packet/definition digests), `reviewed_at`, `basis`, `limitations`, and `review_source_sha256`, with `grants_disclosure_authority: false`. Privately accepted authentic baselines (`ACCEPTED_PRIVATE`) are eligible as historical advancement sources without requiring public disclosure. `SYNTHETIC_HOSTED_TEST`, non-finalized, `INVALID`, pending-review, and unresolved-financial (`unresolved_usd > 0`) campaigns fail closed.
- **Separate disclosure authorization (`welp-hosted-disclosure-authorization/1`):** Binds the validated `acceptance_receipt_sha256`, `authorized_sections`, `original_hold` (`disposition`, `hold_class`, `reason`, `resolution_basis`), `rights_review` (`status` in `CLEARED` / `CLEARED_WITH_RESTRICTIONS`, terms URL/effective date, `rights_record_sha256`, benchmarking/naming/pricing flags, required attributions/restrictions), `disclosure_scope` (`authorized_public_fields` allowlist + field toggles), `proposed_derivative_sha256` (exact match to deterministic `derivative_content_sha256`), and `authorization_source_sha256`. Non-resolvable holds (`BINDING_EXTERNAL_RESTRICTION`, `IRREVOCABLE_PRIVATE_RESTRICTION`, `SYNTHETIC_EXCLUSION`, `AMBIGUOUS_AUTHORITY`), missing/pending/denied rights, scope conflicts (e.g., requesting pricing when `pricing_disclosure_permitted: false`), unauthorized fields, and synthetic runs fail closed.
- **Public-safe derivative (`welp.hosted-public-export/2`) & private-data isolation:** Preserves the independent `hosted-baseline/1` denominator (`58` capability + `2` API performance workloads), multi-section `hosted_sections` container (ready for future Hosted Advanced sections without schema redesign), phase-split `DERIVED` expenditure (`qualification_expenditure_usd`, `scientific_expenditure_usd`, `campaign_total_expenditure_usd`, or explicit `disclosure_restricted: true` when pricing is restricted), separate `supplemental_evidence` references (which never alter original scores or qualification records), independent practical-context byte/token maxima, and strict `hosted_public_safe` filtering blocking credentials, project/account/request/tool-call IDs, local paths/hostnames/IPs, raw prompts/responses/reasoning, credit balances/reserves, and reviewer internals across both AST and final canonical JSON.

## 10. Hosted Historical Advancement, Deployment Continuity & Hosted Advanced Sections *(`WELP v1.12.0`)*

- **Synthetic vs authentic evidence trust boundary:** Production `HOSTED_API` profiles structurally forbid `inprocess_handler`, forbid test-only `memory_provider` credentials, forbid loopback/local/private/RFC 2606-reserved test origins (`.test`, `.invalid`, `.example`, `.internal`, `.local`), require `transport_mode: "https_network"` (rejecting `inprocess`/`http_loopback`/`synthetic_transport: true` exchanges), and cross-check qualification/section/frozen profiles. Offline structural checks reject synthetic transport and relabeled campaigns, while external provider authenticity ultimately relies on trusted execution custody plus owner scientific acceptance and disclosure authority (locally generated hashes alone never independently prove an opaque remote provider sent a JSON payload). Portable unit tests exercise acceptance/disclosure logic strictly inside a test-only context manager in `tests/hosted_mock.py` with zero production bypass flags; unpatched CLI rejects the RFC 2606 fixture fail-closed.
- **Historical baseline reuse (`welp.hosted-advancement-gate/1`):** Replays the sealed historical `hosted-baseline/1` campaign offline, independently recomputes `hosted-advancement-witness/1` (never trusting a caller-supplied `"ADVANCE_ELIGIBLE"` string), requires validated `welp-hosted-scientific-acceptance/1` for authentic `HOSTED_API` baselines (privately accepted `ACCEPTED_PRIVATE` baselines are eligible without public disclosure), forbids synthetic-to-authentic crossing, forbids reusing historical `authorization_ref` (normalized) or stale pre-spend credit allowances without a shared `credit_pool_path`, forbids mutating the sealed baseline directory, and seals the prospective section in a separately governed continuation campaign.
- **Five-class deployment continuity & fingerprint semantics (`assess_deployment_continuity`):**
  - `VERIFIED_REVISION_CONTINUITY`: matching provider/origin/model/reasoning/sampling/prompt controls + matching authoritative `exposed_revision` -> admitted (opaque `system_fingerprint` changes alongside a matching immutable revision record a warning without triggering false drift).
  - `OBSERVED_INTERFACE_CONTINUITY`: matching interface/controls with opaque/unavailable backend revision (including newly exposed revisions after an opaque baseline, previously exposed revisions disappearing between windows, or opaque `system_fingerprint` shifts) -> admitted with mandatory uncertainty disclosure and separate evaluation-window attribution.
  - `MATERIAL_CONFIGURATION_DIFFERENCE`: changed reasoning arm/controls, sampling (`temperature`, `top_p`, `seed`), `system_prompt`, or `structured_output` -> blocked (legitimate section deltas such as coding budgets, updated pricing schedules, fresh authorization, and credential rotation are explicitly allowed).
  - `CONFIRMED_REVISION_DRIFT`: mismatched returned model or exposed revision -> blocked (mid-section model drift or disappearing `exposed_revision` immediately halts execution as `HALTED_IDENTITY_DRIFT` while preserving prior attempts and financial settlement; mid-section opaque `system_fingerprint` changes are recorded in `identity-warnings.json`).
  - `UNRESOLVED_IDENTITY`: cross-provider/origin/protocol/model mismatch, or missing/malformed/disagreeing observed `returned_model` -> blocked.
- **Reusable context admission (`hosted_context.assess_hosted_context_admission`):** Explicitly separates provider-advertised context, documented combined/input limits, known completion limits, UTF-8 byte-band operational estimates (`establishes_exact_rendered_tokens: false`, `establishes_usable_context_ceiling: false`), and authoritative provider counts when available. Fails closed only on demonstrably insufficient declared context without silently reducing the `12,288` coding allowance; designed for direct ATT114 Hosted Advanced Long Context reuse.
- **Hosted Advanced Coding (`hosted-coding-advanced/1`, section `hosted-advanced-coding`):** Pinned canonical fixture SHA-256 `5cde6f52b7d584e861fd56ad4215f3963b57440c324ec3e7b841c509efbf91d8` (parent `coding-advanced/2`, `3e28fe82a965649274ff92c3a8d330be9c643c77aedaa18add1932447df9a59f`): exact 3 tasks (`advanced-module-01`, `advanced-repair-supplied-01`, `advanced-repair-multi-01`), `12,288` completion tokens / `300.0s` timeout under `hosted-core-equivalent-budgets/1`, hidden tests strictly local and evaluated exclusively inside isolated `bwrap` (`welp-sandbox-isolated-oracle/1`).
- **Independent coding oracle replay (`validate_hosted_advanced`):** By default (`execute_oracle=True`), offline replay independently re-executes every retained coding submission against the frozen `coding-advanced/2` unittest oracle inside `bwrap`, independently re-derives completion termination and `summary.json` totals, verifies `check_sha256` and repository file hashes, and fails closed (`replay.hosted_advanced.sandbox_unavailable`) if `bwrap` is unavailable — never silently downgrading to manifest-only verification.
- **Crash boundaries, zero-duplicate-inference recovery & shared-credit coordination:** Multi-attempt pre-settlement crash recovery scans all attempt directories matching `reservation_id` in `exchange.json` or `financial.json`, settles complete retained exchanges once, and completes local scoring/recording without re-dispatching already-completed provider calls. Shared `credit_pool_path` locks isolate cross-campaign reservations and external balance reductions so one campaign's crash recovery never releases another live process's reservation.
- **Read-only release archives & coding sandbox preflight (`WELP_SCRATCH_ROOT`):** Before dispatching any billable coding request (`hosted-baseline/1` coding tasks or `hosted-advanced-coding`), `sandbox.coding_sandbox_readiness()` verifies BOTH `bwrap` usability AND actual disposable directory/file creation, readback, and cleanup in the resolved scratch workspace (`$WELP_SCRATCH_ROOT/m2-model-baseline/sandbox`, or `<welp-root>/tmp/m2-model-baseline/sandbox` when unset), rejecting symlinks, files, and protected campaign roots fail-closed with zero host fallback. When executing from a read-only release archive or locked installation, set an explicit writable external scratch directory:
  ```bash
  export WELP_SCRATCH_ROOT=/path/to/writable/welp-scratch
  python3 -B -m welp_next hosted advanced-run --section hosted-advanced-coding --profile <profile.json> ...
  ```
  Independent `hosted-advanced-reasoning` and `hosted-advanced-long-context` do not require `bwrap` or a coding sandbox.
- **Financial planning & accounting semantics:** `plan_hosted_advanced()` and `plan_hosted_advanced_suite()` explicitly distinguish:
  1. *Maximum authorized expenditure* (`campaign_max_usd` / `suite_max_usd`): hard enforced cumulative spending ceiling across the campaign or shared suite pool.
  2. *Maximum contractual per-request exposure* (`per_request_max_usd` vs `max_single_request_contractual_usd`): pre-dispatch worst-case contractual ceiling for one request (e.g., `$0.0311296` for a `12,288`-cap coding task on an illustrative `262,144`-token `$0.10/$0.50` schedule, or `$0.1097728` on an illustrative `1,048,576`-token schedule).
  3. *Combined nominal contractual exposure*: sum of per-dispatch contractual maxima across all planned dispatches (e.g., `$0.0933888` for 3 coding dispatches on an illustrative `262,144`-token `$0.10/$0.50` schedule).
  4. *Sequential reservation reuse*: with `max_concurrency: 1`, each settled request releases its unused contractual reserve back to the spendable ceiling before the next reservation.
  5. *Guaranteed nominal completion coverage*: `true` only when `authorized_spendable_limit_usd >= combined_nominal_contractual_max_usd`; otherwise `false` (explicitly disclosed while still enforcing the hard spending ceiling).
  6. *Expected operational expenditure*: `UTF-8 request bytes + 256` + completion cap pacing estimate (`CONSERVATIVE_OPERATIONAL_ESTIMATE`, never a guaranteed upper bound).
  7. *Calculated expenditure* (`DERIVED`): exact `Decimal` cost computed from `PROVIDER_REPORTED` usage and the frozen schedule; distinct from *provider-confirmed billing* (`$0` means no provider billing-confirmation API was recorded, not zero spend) and *protected credit reserve* (`protected_reserve_usd`).
- **Shared credit-pool directory & consistency contract:** `authorization.credit_pool_path` must point to the shared pool **directory** (never a file such as `pool-ledger.jsonl` or a symlink), validated via filesystem semantics. Initialized suite pools (`welp.hosted-suite-pool-policy/1`) enforce an immutable first-event `pool_init` genesis binding in `pool-ledger.jsonl`, match `pool-policy.json`, and verify bidirectional settlement consistency (`verify_campaign_pool_consistency()`) between each campaign's `budget/ledger.jsonl` and `pool-ledger.jsonl`. Internal consistency checks detect single-file deletion, truncation, reordering, or mid-file corruption; preventing whole-directory replacement of a mutually consistent evidence set still requires independently retained custody digests or external authority.
- **Combined multi-section publication & immutable exporter attribution:** `export_hosted_combined_derivative()` / `verify_hosted_combined_derivative()` combine independently accepted and disclosure-authorized baseline and Advanced sections without pooling denominators or double-counting expenditure (failing closed on conflicting authority across included sections). Every `welp.hosted-public-export/2` derivative binds its original `derivative_prepared_by` inside `derivative_envelope_sha256` so post-export alteration or deletion is always detected while cross-version verifiers record fresh `verified_by`.
- **Refined Hosted tool diagnostics (`welp_next/hosted_tools.py`):** `classify_parallel_tool_diagnostic_stages()` separates all 9 diagnostic stages (`single_call_generation`, `paired_same_function_generation`, `feedback_submission`, `observable_feedback_consumption`, `semantic_association`, `id_only_discrimination`, `continuation_correctness`, `formatting_compliance`, `provider_causation`) without overclaiming backend causation on duplicate-call responses (`UNSUPPORTED` under the tested parallel-call contract; Hosted Advanced Tool Use remains `NOT_ELIGIBLE` / `NOT_APPLICABLE` and Hosted Agentic remains `DEFERRED`, preserving original ATT110 `INCONCLUSIVE` qualification unchanged).
- **Consolidated suite-wide financial enforcement (`welp_next/hosted_budget.py`, ATT115 Stage A3):** `initialize_shared_suite_pool()` binds one immutable `welp.hosted-suite-pool-policy/1` genesis event into `pool-ledger.jsonl` and `pool-policy.json`, enforcing one shared `suite_max_usd`, one `per_request_max_usd`, one shared `max_requests` counter, one `suite_authorization_ref`, and one `protected_reserve_usd` atomically across all participating sections and optional `run_hosted_continuity_probe()` calls.
- **Long Context admission & partial coverage discipline (`welp_next/hosted_context.py`, ATT115 Stage A2):** Strictly separates `BLOCKED_DEMONSTRABLE_TECHNICAL_INFEASIBILITY` (`TECHNICAL_INFEASIBLE_NOT_RUN`, requiring impossible declared geometry or an authoritative provider token count) from `ESTIMATED_INSUFFICIENT_HEADROOM` (`ESTIMATED_HEADROOM_NOT_RUN`, operational byte heuristic only, `proves_provider_incapability: false`, ineligible for full-coverage scientific acceptance) and `ADMITTED_NEAR_BOUNDARY_ESTIMATE`.
- **Hosted Advanced Reasoning (`hosted-reasoning-advanced/1`, section `hosted-advanced-reasoning`, ATT114):** Pinned canonical fixture SHA-256 `1c63e9e55c9600b94fc678118f9faffbc559a4baa717eb904d06c717a9c84606` (parent `reasoning-advanced/1`, `1c3e0ab5a61280d34bab2873e29362b4f55892708bf322a09f0d8c341e206b41`): exact 3 tasks (`advanced-constraints-01`, `advanced-evidence-01`, `advanced-revision-01` with 1 conditional follow-up -> 4 nominal dispatches), `4,096` completion tokens / `180.0s` timeout under `hosted-core-equivalent-budgets/1`, deterministic exact-token oracles scoring ONLY observable final visible answers (never chain-of-thought), multi-turn crash recovery without duplicate Turn 1 dispatches, blinded 15-case v2 review support, zero `bwrap` dependency, and required replay assurance `INDEPENDENT_DETERMINISTIC_SCORER_EXECUTED`.
- **Hosted Advanced Long Context (`hosted-long-context-advanced/1`, section `hosted-advanced-long-context`, ATT114):** Pinned canonical fixture SHA-256 `6a17c6fc7a08ada74ef42778a925ab4f5ba1db7a71b7c0733fdbffa715e91d29` (parent `long-context-advanced/1`, `57c68bbfc71f882634d30b5aebc58c21432237d0334783873ccd2a243f20831b`): 3 exact parent tasks (`48/48/72 KiB`) plus 1 deterministic `128 KiB` extended integration band (`advanced-lc-extended-integration-01`, seed `11401`, `128,934 B` = `98.37%` occupancy, `max_placement_error_pp=0.485 <= 0.50`, testing beginning/middle/end cross-document supersession, draft decoy resistance, and explicit absent-information `"UNKNOWN"`), `4,096` completion tokens / `180.0s` timeout, honest `TECHNICAL_INFEASIBLE_NOT_RUN` partial coverage when larger bands exceed declared provider context geometry (fail closed if 0 bands fit), zero `bwrap` dependency, and required replay assurance `INDEPENDENT_CORPUS_AND_ORACLE_RECONSTRUCTED`.
- **Mandatory acceptance-grade replay assurance & combined multi-section disclosure integrity (ATT114 Stage A2–A3):** `require_acceptance_grade_replay()` unconditionally rejects diagnostic `MANIFEST_AND_STORED_SCORER_ONLY` (`execute_oracle=False`) replays from acceptance, disclosure, export, and verification across all three Hosted Advanced sections. Multi-section `PUBLICATION_READY` combined derivatives (`>1` section, canonical order `hosted-baseline`, `hosted-advanced-coding`, `hosted-advanced-reasoning`, `hosted-advanced-long-context`) require an explicit `combined_disclosure` (`authorization_mode: "COMBINED_MULTI_SECTION"`, prepared via `prepare_hosted_combined_disclosure_preview` / `hosted disclosure-prepare --combined-spec`) binding exact `included_sections`, exact per-section manifests & acceptances, and the exact combined `derivative_content_sha256`; separate per-section disclosures alone cannot assemble a `PUBLICATION_READY` multi-section derivative, and cherry-picked subsets, unauthorized additions, or substituted sections fail closed.
- **Consolidated suite planning (`plan_hosted_advanced_suite`):** Plans multiple earned Hosted Advanced sections together while keeping denominators independent and counting an optional shared 64-token continuity probe ONCE for the evaluation window (on an illustrative `262,144`-token `$0.10/$0.50` schedule: Coding `$0.0933888` [3 dispatches] + Reasoning `$0.1114112` [4 nominal dispatches] + Long Context `$0.1114112` [4 dispatches] = `$0.3162112` across 11 scientific dispatches, or `$0.3424512` with 1 shared `$0.02624` continuity probe).
- **Remaining future Hosted Advanced routes:** Hosted Advanced Tool Use and Hosted Agentic remain future scope.

## 11. CPU-Only Verification Suite

```bash
PYTHONPATH=.:tests python3 -B -m unittest -v \
  tests/test_hosted_budget.py \
  tests/test_hosted_transport_and_security.py \
  tests/test_hosted_context_and_tools.py \
  tests/test_hosted_campaign_e2e.py \
  tests/test_hosted_integrity_and_recovery.py \
  tests/test_hosted_att111_closeout.py \
  tests/test_hosted_financial_enforcement.py \
  tests/test_hosted_publication.py \
  tests/test_hosted_advanced_coding.py \
  tests/test_hosted_att113_1_integrity.py \
  tests/test_hosted_att114_reasoning_long_context.py \
  tests/test_hosted_att115_preflight_integrity.py \
  tests/test_hosted_att116_release_integrity.py
```
