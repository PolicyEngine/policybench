# Amazon Ergo 1.0 release: driver design

The release driver is `scripts/finish_ergo.py`; `scripts/freeze_ergo.py` freezes its bound stage, and `scripts/date_ergo_judge_verdicts.py` dates the verdicts the frozen record names. The release adds one supervised run to release `dashboard-data-20261203` (PR #326, squash `b4984059`): Amazon Ergo 1.0 (`openrouter/amazon/ergo-1.0`), pinned to Amazon Bedrock's US endpoint (`amazon-bedrock/us`, `allow_fallbacks: false`, `require_parameters: true`) under Max's `d3730` ruling (2026-12-06, `$28` cap, `--max-workers 2`, `d3310`/`d3413`).

After the publication check found two scored Wisconsin outputs moved on `policyengine-us 2.172.0`/`2.173.0` (`scenario_064` and `scenario_091` `state_income_tax_before_refundable_credits` via `PolicyEngine/policyengine-us#11695`, adding Wisconsin's statutory medical care insurance subtraction under Wis. Stat. § 71.05(6)(b)), Max approved upgrading US scored references inside this release from `policyengine-us 2.165.7` to `policyengine-us 2.173.0` (`reference_audit/2026-12-06-engine-upgrade/`) with zero exclusion changes (all 50 exclusions stay unchanged; 1,934 scored outputs per model). The board has 58 models.

## Inputs and pins

| Input | Pin |
|---|---|
| Base release | `dashboard-data-20261203`; payload sha256 `f75dba763d7fb8ee91e9f4effd640b919a16cfef495258458fca45692abe2e39` (154,070,667 bytes); `BASE_COMMIT` `b49840595777eadeeddacbb59c5d95596d77c149` |
| Base references | release `20261203`'s five files (`policyengine-us 2.165.7`, 50 exclusions) |
| Upgraded references | `reference_audit/2026-12-06-engine-upgrade/reference-build/` (`policyengine-us 2.173.0`: `reference_outputs.csv` `8da32dae…`, `reference_outputs.csv.meta.json` `1f512a10…`, `reference_exclusions.json` `f697f535…`, retaining all 50 exclusion records unchanged) |
| Publication record | `reference_audit/2026-12-06-engine-upgrade/verification/sweep_timing.json` (`policyengine-us 2.173.0`, 22,874 wheel files verified, newest on PyPI at sweep; checked bit-identical against `policyengine-us 2.175.0` on 2026-12-07 at 00:07 UTC, 1,984/1,984 outputs same) |
| Seed | the 681 judged cases of release `20261203`'s audit (`docs/ergo/seed_digest.csv`, sha256 `6eab822d…`) |
| Grounding | `PB/results/local/unified_audit/grounding.csv`, sha256 `b1e4a9bc…` |
| Run folder | `ergo-runs/ergo/run` (head `dc393dc8`, tool contract, `65,536 → 128,000`, `amazon-bedrock/us`, `d3730` `$28` cap; verified bound `$12.811683`) |
| Run gates & pins | `docs/ergo/run_gates.json` (11 gates passing), `docs/ergo/input_pins.json` |

## Run-folder gates (`scripts/run_gates_ergo.py`)

Adapted from `scripts/run_gates_adds1125.py` for OpenRouter Amazon Bedrock US routing:
- **Gate 1 (supervisor):** Checks the single start/exit (`rc=0`, head `dc393dc8`, no resumes or stops) and empty `failed_counts`; `supervisor_tree_unlogged: true` explicitly records that the start line omitted clean/dirty tree status.
- **Gate 2 (spend):** Reconciles `run_state.spent_usd` (`$12.2895`, OpenRouter `/api/v1/credits` settlement lag on final call `scenario_098` L2 `$0.114644`, scoped strictly to OpenRouter-routed runs) against the live ledger total (`$12.404128`, exact match to settled `/api/v1/credits` delta) and total repriced cost (`$12.546137`).
- **Gate 3 (ledger & cache replays):** Allows only the two code-pinned (`PINNED_SMOKE_CACHE_HITS`), independently audited sequential smoke cache hits (`scenario_000` `gen-1796586715-ozgMqynPXoHIeEEzym2N` `$0.091926` and `scenario_001` `gen-1796586785-AKMwOaIwkNV7r2menTGy` `$0.050083`, both verified `Amazon Bedrock` US endpoint `220505d8-40e5-4148-94f9-3807580db074` under identical commit `dc393dc8` — Muse Wonder precedent). All 114 calls comprise 98 live initial calls, 2 cached smoke calls, 5 budget escalations, and 9 format repairs.
- **Gate 4 & Gate 8 (identity & routing):** Checks `provider_resolved_model == "amazon/ergo-1.0"` on all 114 records and `openrouter_provider == {"only": ["amazon-bedrock/us"], "allow_fallbacks": false, "require_parameters": true}` in `run_state.json`'s treatment fingerprint (verified externally across all 114 `/api/v1/generation` records in `board-run-audit.json`).
- **Gate 5 (transport):** Checks tool arguments against the harness schemas with only `additionalProperties: false` relaxed (scoped to models with `responses_with_extra_properties > 0`; Bedrock yielded 18 responses with auxiliary extra keys such as `explanation_extra`, `reasoning`, `explanation_amount_check`, and `name`, 0 stray output variables, and 0 other schema errors; the parser ignores extra keys) and verifies exact prediction/explanation equality and 0 text beside calls.
- **Gate 9 & Gate 10 (pricing & cap):** Reprices all 114 records within `$1e-6` (`$12.546137`), plus `$0.265546` outside-run probe spend = `$12.811683 <= $28.00` (`d3730`).
