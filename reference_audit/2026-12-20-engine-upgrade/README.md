# Reference upgrade, December 20, 2026

This directory records how PolicyBench's US references move from `policyengine-us 2.238.19`
to `policyengine-us 2.239.12` (the eighth engine upgrade) for release
`dashboard-data-20261220` (adding Gemini Helium and applying the twelve queued
wording-only amendments in `docs/queued_wording.json`). `2.239.12` was the newest
PyPI release when PolicyBench began sweeping the references
(`verification/sweep_timing.json`): installed at 14:46:04 UTC on 2026-12-20, with
the first sweep output written at 14:47:32 UTC (`18,523` wheel files verified).

The base is release `dashboard-data-20261219` (PR #425, `842eaa57`): the `2.238.19`
references and the 143-record exclusion record.

Of the 1,984 outputs:
- 0 scored outputs move beyond $1.
- 1 scored output moves within $1 (`engine_upgrade_within_1`): `scenario_100` (MT)
  `tanf` moves by -$0.9995, from `$6,064.96` (`6064.958984375`) to `$6,063.96`
  (`6063.95947265625`), because `PolicyEngine/policyengine-us#11419` replaces a
  synthetic ~$725.0833 monthly payment standard with Montana DPHHS TANF 001's
  published `$725` monthly payment standard (effective July 1, 2023, pre-freeze law).
  Two incumbents (`claude-fable-5.2` and `gpt-6-astra`) predicted `$6,063.75` using
  the published `$725` standard and move from -$1.21 (miss) to -$0.21 (exact hit).
- 18 excluded outputs differ from the values they were decided on by more than $1.
  Each was rechecked and stays excluded at its decided value (all 18 are unchanged
  from `2.238.19`; excluded `scenario_057` SSI shifts by -$0.0005 from `7231.0005`
  to `7231.0`, within $1 of its decided value).
- No exclusion is regenerated, and nothing is newly excluded.

The exclusion record keeps all 143 records, so every model stays scored on the
same 1,841 outputs.
