# December 18 corrected board key

This audit prepares a seventh engine upgrade directly from
`dashboard-data-20261206` at `4246d1217d4a58cdf409789c03567c9a30a80fdd`.
The December 12 and 17 builds are unpublished comparisons. The committed
[decisions](decisions.json) describe the r5f sweep and 93 ruled exclusions.
The hub must still pin the newest wheel, confirm the evidence against the
fresh draft, review any additions, and generate final actions before building.

## Two comparisons

The published references change at four outputs. [Rulings](rulings.json)
records the exact values, approval bases and all 18 historical rechecks.

| Key | December 6 | Reviewed | Authority | Scoring |
|---|---:|---:|---|---|
| 064 WI state tax | $4,500.59 | $4,499.41 | d4067 | Excluded by d4418 |
| 091 WI state tax | $789.81 | $790.98 | d4067 | Excluded by d4418 |
| 095 NJ refundable credits | $0 | $265.60 | d4254 | Scored |
| 077 LA SNAP | $0 | $288 | d4418 | Scored |

The NJ phase-in is $298.49 and the phase-out is $338.66. The childless
credit uses 40% of the $664 maximum, or `265.6000061035156` in the file.
Compare all four hand narratives against the final traces before installation.
For 077, confirm the monthly amount and explain the eligibility change from
the new trace and upstream #11908. The writer has no model fallback.

Against the 50 retained historical **decision values**, the saved engine
differs at 21 excluded outputs. Eighteen exceed tolerance. State tax in
051 and 077 and SSI in 057 differ by at most $1. Against the December 17
**engine values**, no excluded output moved. Only 077 SNAP changed in the
entire grid. A draft with any other difference requires owner review.

The [parameter holds](verification/fix_ports.md) preserve the $48,000
Minnesota threshold, $145 Arizona medical deduction, $663 California
utility allowance and inherited FY2026 SNAP rules. Arizona 079 stays at
$2,376. The strict sweep adapter rechecks the pinned builder, importer,
modules and sales-tax support file before using the same reform.

## Evidence and decisions

Max's d4418 ruling of December 18 (key `3becd14d`) requires the newest
engine, covers the 91 r5f drops and both NC flags, and accepts 077.
The importer replays runner 768b4a5's 56 readings using the pinned r5e
study definitions and the two new readings. The earlier r5e run stays
pinned as history. Each `sweep.evidence` list gives the mechanism, reading
and alternative value in that order. The first ruled match is primary
unless the ruling names a different ruled mechanism for that key.
The 19 overlapping drops include California 005 and 022. State tax tables
remain open under d4425. Any drop with only unruled mechanisms goes into
`held_drops` and stays scored. There are none in r5f.
For Idaho 007, the additional SSDI duration and Part B reading comes
from #196 on the published engine. The two scoped keeps apply only to the
farm operating loss mechanism on 064 self-employment tax and the state
supplement mechanism on 118 SSI. Ohio 025 keeps the held $1,916.61 value.
d4418 supersedes d1252 for scoring. The prompt leaves open whether two
premiums are separate and whether over-the-counter costs count as medical
expenses. Counting separate premiums gives the primary alternative of $1,737.86.
Virginia 039 remains scored. The held registry stays intact.

[Additions](additions.json) keeps the hub's evidence with portable paths.
The importer checks both the original and portable hashes. Each addition
requires a ruling ID, its exact ruling key and permission for that
mechanism on that output. The two NC flags take the value 1.0 under
NCGS 108A-66.1. The 022 row becomes `sweep_confirmation`. It corroborates
the r5f employee-expense alternative of $2,462.21. Adding any sweep key
a second time stops the import. The pinned [public wording](public_text.json)
supplies the input and reading for all 93 records, including 022.

## Import

Run from the repository root. `Q` is the private wave-2 runs directory.
`V` is the exact newest usable wheel version selected by the hub.
Supply ISO dates in UTC. Keep the original r5e and r5f files read-only.

```sh
N=reference_audit/2026-12-18-engine-upgrade
B="$N/scripts/board_exclusions.py"
A="$Q/board-release-2.238.11/additions-20261218-r5f.json"
"$PY" -B "$B" --verify --runs "$Q" --additions "$A"
"$PY" -B "$B" --pin "$V" --date "$DRAFT_DATE"
# Run the authorized draft, chronology check and defect review.
"$PY" -B "$B" --runs "$Q" --additions "$A" \
  --draft "$N/reference-build/computed.csv" --date "$BUILD_DATE"
```

`--verify` checks the current catalog against its matching additions file
without writing. Use the committed copy if proposed additions are pending.
`--pin` creates empty draft actions. The draft importer verifies the
receipt and 1,984 full-precision values, writes the normalized additions,
updates decisions and creates `final_actions.json`. Review and pin all
three before the rehearsal.

If the selected engine differs from the saved sweep, add
`--review "$E/review.json" --review-evidence "$E/review.md"`. Supply
`engine` (including the `policyengine-us ` prefix), `reviewer`, ISO `date`,
`basis`, `applicable: true`, `sweep_sha256` (the importer's
`SWEEP_SHA256`), and `evidence_sha256` (the supporting file's SHA-256).
Review targeted alternative calculations wherever the engine update could
affect a reading. Stop for a revised decision if the saved alternatives no
longer apply. The final sidecar binds the importer, actions and decisions
before both publication checks.
