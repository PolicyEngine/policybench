# Gemini Helium board release (`dashboard-data-20261220`)

Adds **Gemini Helium** (`gemini/gemini-helium`, supervised run under Max ruling
`d4438` / `d8fa9f9c`) to `dashboard-data-20261219`'s 59-model board (60 models
total), upgrades US scored references from `policyengine-us 2.238.19` to
`policyengine-us 2.239.12` (`reference_audit/2026-12-20-engine-upgrade/`; zero
moves beyond `$1`, one within-`$1` move on `scenario_100` Montana TANF from
`$6,064.96` to `$6,063.96` via `PolicyEngine/policyengine-us#11419`, zero
exclusion changes — all 143 exclusions unchanged, `1,841` scored outputs per
model), and applies the twelve queued wording-only amendments in
`docs/queued_wording.json`.

## Command sequence

All commands run from the release worktree on local branch
`task/board-release-d4438` under `env -i` with `OPENBLAS_NUM_THREADS=1` and
`PYTHONDONTWRITEBYTECODE=1`, with no paid LLM API keys exported.

1. **Gate and pin the supervised run:**
   ```bash
   .venv/bin/python scripts/finish_helium.py --step run-gates --runs-root results/local/runs-root
   .venv/bin/python scripts/finish_helium.py --step pin-inputs --runs-root results/local/runs-root
   ```
2. **Verify seed & prepare stage:**
   ```bash
   .venv/bin/python scripts/finish_helium.py --step bind-seed \
     --stage-dir results/local/helium-stage \
     --audit-seed <prior-release-stage>/audit \
     --grounding results/local/unified_audit/grounding.csv
   .venv/bin/python scripts/finish_helium.py --step prepare \
     --runs-root results/local/runs-root \
     --stage-dir results/local/helium-stage \
     --audit-seed <prior-release-stage>/audit \
     --grounding results/local/unified_audit/grounding.csv
   ```
3. **Install the `2026-12-20` reference upgrade (`policyengine-us 2.239.12`):**
   ```bash
   .venv/bin/python scripts/finish_helium.py --step install-references \
     --stage-dir results/local/helium-stage \
     --grounding results/local/unified_audit/grounding.csv
   ```
4. **Judge the 96 re-opened / newly-judged cases (isolated `pb-judge-2` OAuth subscription lane, zero paid API spend):**
   `scripts/run_audit_claude.sh` with `CLAUDE_CONFIG_DIR=$HOME/.policybench-judge/pb-judge-2-config`,
   `CLAUDE_CODE_OAUTH_TOKEN` from `agent-secret pb-judge-2`, `AUDIT_MODEL=claude-opus-5-5`,
   `AUDIT_EFFORT=xhigh`, `AUDIT_CLAUDE_BIN=$HOME/.policybench-judge/cli/2.1.284/pkg/claude`.
5. **Record provenance, restate reopened adjudications, triage (staging the 12 queued wording amendments), and strict export:**
   ```bash
   .venv/bin/python scripts/finish_helium.py --step provenance --stage-dir results/local/helium-stage
   .venv/bin/python scripts/restate_gpt61sol_adjudications.py \
     --stage-dir results/local/helium-stage \
     --audit-seed <prior-release-stage>/audit
   .venv/bin/python scripts/finish_helium.py --step triage --stage-dir results/local/helium-stage
   .venv/bin/python scripts/finish_helium.py --step export --stage-dir results/local/helium-stage
   ```
6. **Freeze, date judge verdicts, recheck PyPI, render paper, and finalize:**
   ```bash
   .venv/bin/python scripts/freeze_helium.py --stage-dir results/local/helium-stage --dry-run
   .venv/bin/python scripts/freeze_helium.py --stage-dir results/local/helium-stage
   .venv/bin/python scripts/date_helium_judge_verdicts.py --stage-dir results/local/helium-stage
   .venv/bin/python reference_audit/2026-12-20-engine-upgrade/scripts/sweep_timing.py check \
     --build reference_audit/2026-12-20-engine-upgrade/reference-build
   .venv/bin/python paper/render_paper.py
   .venv/bin/python scripts/freeze_snapshot.py --rendered-only
   .venv/bin/python scripts/freeze_helium.py --stage-dir results/local/helium-stage --finalize
   ```
