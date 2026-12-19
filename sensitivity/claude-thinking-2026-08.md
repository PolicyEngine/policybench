# Claude thinking sensitivity (August 2026)

The leaderboard's canonical condition sends every model the same household
facts and requested outputs and forces the answer tool call
(`tool_choice: {type: "tool", name: "submit_outputs"}`) for every row on the
tool contract, with no reasoning-control parameters
for any provider. Ten models answer in one- or three-output subsets per
request. Rows whose model card or its family default selects JSON answer as a
JSON object. For most of them the card records that the provider rejects a
forced tool call; the cards of DeepSeek V4 Pro, Gemini 4 Carbon and GLM-5.2 select JSON without
recording a rejection, and the older Gemini rows answer as JSON by the Gemini
family default. The per-model treatment is the manuscript's
serving-configuration table. Claude Fable 5.1, a JSON-transport row, and
Claude Haiku 5.5, a forced-tool row onboarded in October, each have their own
re-run (see their sections below). A
reader reviewing the run artifacts noticed that every Claude row with
recorded usage logged zero reasoning tokens while the other
reasoning-by-default providers spent most of their tokens on reasoning.
Claude Fable 5's rows in the board's predictions file record no usage.

PolicyBench reached two findings and verified the first with live requests
from the harness's own request builder:

1. **Forcing the tool suppresses Claude's thinking in practice.** The same
   Claude Opus 5 request three ways: forced tool with no thinking parameter
   produced no thinking blocks (611 completion tokens); `tool_choice:
   "auto"` produced thinking blocks (2,370 tokens) and still ended in the
   tool call; forced tool with thinking explicitly set to `adaptive` again
   produced none. Anthropic's documentation permits forced tool use with
   adaptive thinking — the request is valid — but the model answers
   directly. Other providers reason regardless of tool forcing, so under
   the canonical condition the thinking-by-default Claude models (Claude
   Fable 5, Claude Opus 5, Claude Sonnet 5) effectively ran without
   thinking. The Claude 4.x models default to no thinking on any request
   shape, so their rows reflect provider defaults faithfully.
2. **The usage CSVs would have hidden it regardless.** The harness took a
   Claude row's reasoning tokens from litellm, which counts them from the
   thinking text a response returns. litellm does not read Anthropic's own
   thinking-token count. Every row of the five sensitivity runs below
   records 0 reasoning tokens, and that 0 does not show that a response
   held no thinking. For example, PolicyBench recorded a Claude Haiku 5.5
   onboarding probe on October 8, 2026
   (`tests/fixtures/anthropic_haiku55_probe_responses.json`). Anthropic
   counted 119 of that response's 123 output tokens as thinking but
   returned the thinking block with empty text, and litellm counts 0 for
   it (`tests/test_anthropic_thinking_tokens.py`).
   Since [#261](https://github.com/PolicyEngine/policybench/pull/261),
   merged on November 13, 2026, the harness records Anthropic's own count
   as `reasoning_tokens` when a new response reports a whole number no
   larger than its output-token count. It leaves `reasoning_tokens` empty
   for any other reported count. For a response that reports no count, it
   still records litellm's count on the sync path and none on the batch
   path. When it replays a response from a cache entry that predates the
   change, it keeps litellm's count (`docs/runbook.md`, section 8b,
   "Reasoning tokens"). Every run in this note came before the change, so
   read a 0 in these runs' `reasoning_tokens` as "not counted".

## Sensitivity runs

All three thinking-by-default Claude models over the full benchmark — all
100 households, identical prompt, identical parse pipeline — with
`tool_choice: "auto"` instead of forced (via the
`POLICYBENCH_TOOL_CHOICE=auto` escape hatch in
`policybench/eval_no_tools.py`). Claude Fable 5 and Claude Sonnet 5 run
chunked (one output per request) on the leaderboard, so their sensitivity
runs also use the canonical whole-scenario request
(`POLICYBENCH_CHUNK_OVERRIDE=none`); their deltas therefore combine two
shape changes, while Claude Opus 5's isolates thinking alone.

All ranks are on the 59-model board (2026-12-19). Scores are on the
1,841 outputs the board scores; the 143 outputs `reference_exclusions.json`
lists (engine defects, references that depend on an input the prompt never
states, and references that rest on an amount a state published after the
freeze) are excluded for every model, sensitivity runs included. On
all 1,984 outputs the thinking runs scored 87.1, 86.1 and 80.1.

| | board exact | thinking exact | delta | would rank | cost/hh | median s/hh | parsed |
|---|---|---|---|---|---|---|---|
| Claude Fable 5 | 90.1 (#40) | **95.9** | +5.8 | **#14** | $0.541 → $0.323 | 54 | 1,984/1,984 |
| Claude Opus 5 | 91.4 (#35) | **94.8** | +3.4 | #18 | $0.067 → $0.152 | 51 | 1,984/1,984 |
| Claude Sonnet 5 | 80.4 (#57) | **92.2** | +11.9 | #33 | $0.172 → $0.086 | 64 | 1,928/1,984 |

In this table and the tables below, deltas are differences of the
unrounded scores, so a delta can differ by 0.1 from the difference of the
rounded scores shown; the per-program tables subtract the rounded rates.
Each would-rank places the unrounded score on the board, so a score that
rounds level with a board row's can rank on either side of it: Claude Fable
5's 95.918 rounds level with Muse Wonder's 95.937 and ranks below it, and
Claude Opus 5's 94.804 rounds level with Inkling's 94.795 and ranks above it.

Under `auto`, Fable 5 and Opus 5 chose to call the answer tool on every
response; Sonnet 5 failed to produce a parseable tool call on 56 of its
1,984 answers (54 on scored outputs and two on excluded outputs), and the 54
on scored outputs count as misses inside its 92.2. Fable 5's
sensitivity run also costs less than its leaderboard run: whole-scenario
requests drop its per-household spend from $0.541 to $0.323 even with
thinking on.

## Status

The leaderboard is unchanged: the frozen board holds every model to the
request shape its model card records, and this run sits beside it as a
labeled sensitivity outside it. Each run's predictions are committed under
`sensitivity/data/` (and attached to the `dashboard-data-20260805` release)
as `sensitivity-claude-{fable,opus,sonnet}-5-thinking-predictions.csv.gz`. The
manuscript's serving-configuration table documents the interaction. The next
board version moves every model to
`tool_choice: "auto"` so each provider's default reasoning posture engages
under the recorded request shapes — expedited, gated on roster-wide
probes confirming reliable tool calling under `auto`, and shipped as a
versioned re-run, never an edit to existing scores; the plan is
[policybench#139](https://github.com/PolicyEngine/policybench/issues/139).

## Where thinking helps (Claude Fable 5, per program)

Per-variable within-$1 rates, board (forced) vs `auto`, on the 1,841
scored outputs. These are unweighted leaf rates from the heatmap; the
headline weights by dollar magnitude, so these do not average to 95.9.

| program | board | auto | delta |
|---|---|---|---|
| federal_income_tax_before_refundable_credits | 78.2 | 90.9 | +12.7 |
| state_income_tax_before_refundable_credits | 76.5 | 86.8 | +10.3 |
| federal_refundable_credits | 89.5 | 97.9 | +8.4 |
| person_medicare_eligible | 91.3 | 99.4 | +8.1 |
| payroll_tax | 88.7 | 94.4 | +5.7 |
| state_refundable_credits | 85.1 | 90.4 | +5.3 |
| snap | 82.6 | 85.9 | +3.3 |
| ssi | 96.9 | 100.0 | +3.1 |
| self_employment_tax | 96.9 | 99.0 | +2.1 |
| person_medicaid_eligible | 95.3 | 96.5 | +1.2 |
| person_wic_eligible | 99.4 | 100.0 | +0.6 |
| local_income_tax | 100.0 | 100.0 | +0.0 |
| person_early_head_start_eligible | 100.0 | 100.0 | +0.0 |
| person_head_start_eligible | 100.0 | 100.0 | +0.0 |
| reduced_price_school_meals_eligible | 99.0 | 99.0 | +0.0 |
| tanf | 99.0 | 99.0 | +0.0 |
| free_school_meals_eligible | 96.0 | 95.0 | -1.0 |
| person_chip_eligible | 98.9 | 97.2 | -1.7 |

Thinking pays off on the hardest arithmetic: the two income-tax lines,
refundable credits, and payroll tax. Near-ceiling programs stay flat;
the two small negatives sit at noise scale for n=100-177. Per-variable
CSVs for all three models are committed under `sensitivity/data/` as
`sensitivity-claude-*-thinking-by-variable.csv.gz`, regenerated on the
scored outputs by `scripts/sensitivity_by_variable.py` and pinned in
`sensitivity/data/claude-thinking-2026-08.json`; the copies attached to the
`dashboard-data-20260805` release predate the exclusion and score all 1,984.

## Claude Fable 5.1 (September 2026)

Claude Fable 5.1, released September 1, 2026, closes the interaction from
the API side. It rejects forced tool use with a 400 (`tool_choice` of type
`tool` or `any`), and Anthropic's documentation gives the reason this page
found in August: thinking is always on for the model, and a forced call
would skip it. The leaderboard therefore cannot send it the forced-tool
request. Its board row runs the JSON contract, the accommodation Kimi K3
and Qwen 3.8 Max already have; under litellm that request carries the
prompt alone (`response_format: json_object` maps to no Anthropic
parameter), so the board row reasons at the API default.

The sensitivity run for this model isolates request shape under thinking: the answer tool declared with `tool_choice:
"auto"` (`POLICYBENCH_CONTRACT_OVERRIDE=tool` together with
`POLICYBENCH_TOOL_CHOICE=auto`), against the JSON board row. Both rows
reason. The ranks are on the 59-model board (2026-12-19).

| | board exact | auto exact | delta | would rank | cost/hh | median s/hh | parsed |
|---|---|---|---|---|---|---|---|
| Claude Fable 5.1 | 95.6 (#15) | **96.3** | +0.7 | #11 | $0.257 → $0.348 | 49 → 53 | 1,984/1,984 |

The two rows sit 0.7 points apart, and no program moves more than 2.9
points between them (table below). Read against Claude Fable 5, the
picture matches August: Fable 5.1's JSON board row (95.6) is 5.5 points
above Fable 5's forced-tool board row (90.1) and 0.3 below Fable 5's
`auto` run (95.9); Fable 5.1's own `auto` run (96.3) is 0.3 above Fable
5's under the identical request. Scores are on the 1,841 scored outputs;
on all 1,984 the auto run scored 88.0. The model called the answer tool on every
one of its 1,984 answers under `auto`.

Per-variable within-$1 rates for Claude Fable 5.1, board (JSON) vs `auto`
(tool declared); unweighted leaf rates on the scored outputs, as above.

| program | board (JSON) | auto (tool declared) | delta |
|---|---|---|---|
| state_income_tax_before_refundable_credits | 85.3 | 88.2 | +2.9 |
| federal_income_tax_before_refundable_credits | 92.7 | 94.5 | +1.8 |
| person_medicare_eligible | 96.5 | 98.3 | +1.8 |
| free_school_meals_eligible | 95.0 | 96.0 | +1.0 |
| reduced_price_school_meals_eligible | 99.0 | 100.0 | +1.0 |
| ssi | 99.0 | 100.0 | +1.0 |
| person_medicaid_eligible | 97.1 | 97.7 | +0.6 |
| local_income_tax | 100.0 | 100.0 | +0.0 |
| payroll_tax | 94.4 | 94.4 | +0.0 |
| person_early_head_start_eligible | 100.0 | 100.0 | +0.0 |
| person_head_start_eligible | 100.0 | 100.0 | +0.0 |
| person_wic_eligible | 100.0 | 100.0 | +0.0 |
| self_employment_tax | 100.0 | 100.0 | +0.0 |
| snap | 87.0 | 87.0 | +0.0 |
| tanf | 99.0 | 99.0 | +0.0 |
| federal_refundable_credits | 100.0 | 98.9 | -1.1 |
| state_refundable_credits | 92.6 | 91.5 | -1.1 |
| person_chip_eligible | 97.2 | 96.0 | -1.2 |

The run's predictions and per-variable rates are committed under
`sensitivity/data/` as `sensitivity-claude-fable-5-1-thinking-predictions.csv.gz`
and `sensitivity-claude-fable-5-1-thinking-by-variable.csv.gz` (pinned in
`claude-fable-5-1-thinking.json`; the rates are on the scored outputs). The
copies attached to the `dashboard-data-20260901c` release predate the
exclusion.

## Claude Haiku 5.5 (October 2026)

Claude Haiku 5.5, onboarded on October 8, 2026, the day after its release,
reasons by default like the Claude 5 models above: a request with no
thinking parameter returned a thinking block. Unlike Claude Sonnet 5.5 and
Claude Opus 5.5, its API accepts forced tool use, so its board row takes
the board's forced answer tool, and the forced-tool probe returned no
thinking block: the row answers without extended thinking, as Claude Opus
5's does (its model card's notes). Its sensitivity run is the August
condition: the answer tool declared with `tool_choice: "auto"`, over the
whole scenario, as the board row also requests it. The ranks are on the
59-model board (2026-12-19).

| | board exact | auto exact | delta | would rank | cost/hh | median s/hh | parsed |
|---|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | 88.8 (#44) | **93.6** | +4.8 | #27 | $0.0013 → $0.0027 | 5.1 → 17.4 | 1,984/1,984 |

The model called the answer tool on every one of its 1,984 answers under
`auto`. Its median household used 3,743 completion tokens against the board
row's 1,199 and took 17.4 seconds against 5.1, as when thinking engages.
The harness did not yet read Anthropic's thinking-token count (above), so
the run records 0 reasoning tokens. Scores are on the 1,841
scored outputs; on all 1,984 the auto run scored 85.2. Among the Claude rows
only Claude Sonnet 5 and Claude Fable 5 gain more under `auto`. Most of the gain is in
federal income tax and payroll tax; SNAP, state refundable credits, CHIP
eligibility and state income tax fall by one to seven and a third points.

Per-variable within-$1 rates for Claude Haiku 5.5, board (forced tool) vs
`auto`; unweighted leaf rates on the scored outputs, as above.

| program | board (forced tool) | auto (tool declared) | delta |
|---|---|---|---|
| federal_income_tax_before_refundable_credits | 78.2 | 96.4 | +18.2 |
| payroll_tax | 77.5 | 94.4 | +16.9 |
| person_head_start_eligible | 89.5 | 94.7 | +5.2 |
| federal_refundable_credits | 90.5 | 94.7 | +4.2 |
| self_employment_tax | 95.9 | 100.0 | +4.1 |
| person_medicaid_eligible | 89.5 | 92.4 | +2.9 |
| person_medicare_eligible | 97.1 | 100.0 | +2.9 |
| local_income_tax | 98.0 | 100.0 | +2.0 |
| person_wic_eligible | 97.7 | 98.9 | +1.2 |
| ssi | 97.9 | 99.0 | +1.1 |
| free_school_meals_eligible | 96.0 | 96.0 | +0.0 |
| person_early_head_start_eligible | 100.0 | 100.0 | +0.0 |
| reduced_price_school_meals_eligible | 100.0 | 100.0 | +0.0 |
| tanf | 99.0 | 99.0 | +0.0 |
| snap | 83.7 | 82.6 | -1.1 |
| state_refundable_credits | 83.0 | 81.9 | -1.1 |
| person_chip_eligible | 98.3 | 94.9 | -3.4 |
| state_income_tax_before_refundable_credits | 83.8 | 76.5 | -7.3 |

The run's predictions and per-variable rates are committed under
`sensitivity/data/` as `sensitivity-claude-haiku-5-5-thinking-predictions.csv.gz`
and `sensitivity-claude-haiku-5-5-thinking-by-variable.csv.gz` (pinned in
`claude-haiku-5-5-thinking.json`; the rates are on the scored outputs).

## Reproducing

```
POLICYBENCH_TOOL_CHOICE=auto python -m policybench.cli run \
  --model claude-opus-5 \
  --scenario-manifest paper/snapshot/20260501/us_scenarios.csv \
  --run-dir results/local/opus5_thinking/run \
  --budget-usd 40 --max-workers 6
```

For a JSON-contract model such as Claude Fable 5.1, add
`POLICYBENCH_CONTRACT_OVERRIDE=tool` so the answer tool is declared for
`auto` to act on.

The three-request probe that isolated the mechanism builds the harness's
exact request via `_chat_completion_request_kwargs` and varies only
`tool_choice` and the `thinking` parameter.

## Correction (November 2026)

PolicyBench corrected this note's account of Claude rows' reasoning-token
counts. litellm fills the reasoning-token field for an Anthropic response
from a count of the thinking text the response returns. Anthropic can
return a thinking block with empty text, as it did for the Claude Haiku 5.5
probe in the second finding, and litellm then counts 0. The second finding
had said that litellm "does not populate reasoning-token fields for
Anthropic even when thinking blocks are present", and the Claude Haiku 5.5
section that "litellm reports no reasoning tokens for Anthropic". The
introduction had said that "every Claude row logged zero reasoning tokens",
but Claude Fable 5's rows in the board's predictions file record no usage.
No score, rank or cost in this note changed.

The first table's cost cell for Claude Sonnet 5 gave only the thinking
run's $0.086 a household. It now gives the board's $0.172 first, as the
other two rows do. No score or rank changed.
