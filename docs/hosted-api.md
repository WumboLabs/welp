# WELP Hosted API Evaluation (`hosted-baseline/1`)

> **Status: Operational Stable (`WELP v1.11.1`).** `WELP v1.11.0` introduced **WELP Hosted API** (`hosted-baseline/1`) as an explicitly selectable, independent evaluation family alongside Ordinary Model/Core (`model-baseline/6`, default) and Text Core (`model-baseline-text/2`), and `WELP v1.11.1` hardens strict credit-only contractual financial enforcement and immutable authorization/shared-pool binding. Hosted Advanced section execution runners and Hosted Agentic remain future scope beyond `hosted-baseline/1`.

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
- [`welp_next/hosted_runner.py`](../welp_next/hosted_runner.py) — Full lifecycle: `plan_hosted`, `run_hosted`, `resume_hosted`, `status_hosted`, `unresolved_hosted`, `reconcile_hosted`, `observe_hosted_balance`, `export_hosted_reviews`, `import_hosted_reviews`, `report_hosted`, `validate_hosted_campaign`, and `export_hosted_public`, including 6-class completion termination classification, probe failed-predicate diagnostics (`diagnose_probe_check`), independent practical-context byte vs token maxima (`context_summary`), explicit dispatch accounting (`dispatch_accounting`), derived non-reasoning completion usage, and clear separation between provider-reported usage, calculated expenditure, ledger settlement, and provider-confirmed billing (`$0` provider-confirmed means unconfirmed, never zero consumption).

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
- **Documented non-billable provider errors:** released as zero charge ONLY when explicitly declared in `pricing.billing_policy` (`non_billable_http_statuses` / `non_billable_error_codes`) with non-`UNKNOWN` provenance (e.g., Nipux's documented `PROVIDER_REPORTED` policy that failed requests cost nothing).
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

# Report, 100% offline replay, and public-safe export
python3 -B -m welp_next hosted report --campaign <campaign_root> [--reviews review-pkg.json]
python3 -B -m welp_next hosted validate --campaign <campaign_root>
python3 -B -m welp_next hosted export --campaign <campaign_root>
```

## 9. CPU-Only Verification Suite

```bash
PYTHONPATH=.:tests python3 -B -m unittest -v \
  tests/test_hosted_budget.py \
  tests/test_hosted_transport_and_security.py \
  tests/test_hosted_context_and_tools.py \
  tests/test_hosted_campaign_e2e.py \
  tests/test_hosted_integrity_and_recovery.py \
  tests/test_hosted_att111_closeout.py
```
