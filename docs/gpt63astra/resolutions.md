# Review the two corrected cases

Only the fresh copy of the December 17 stage may be installed. Judging is
complete. The new prompts are evidence for a developer review. Neither
prompt has a judge verdict.

| Output | Authority | Reference change | Wrong models |
|---|---|---:|---:|
| 077 Louisiana SNAP | d4418, Max, 2026-12-18, 3becd14d | $0 to $288 | 5 to 59 |
| 095 NJ refundable credits | d4254, Max, 2026-12-16, 5a3402ee | $0 to $265.60 | 10 to 59 |

## Evidence

The installer checks 680 pairs of prompt and verdict files against v2 before
rebuilding the audit. The inventory hash in `scripts/finish_gpt63astra.py`
covers the 1,360 sorted lines formed by each file's lowercase SHA-256, two
spaces, its path relative to `audit/cases/`, and a line feed. The 584 seed
judgments must still match the published digest. The 96 retained Astra
judgments must pass the original identity, sidecar, template, isolation
and transcript checks. Those 96 are the only entries in the new judge
provenance file.

Installation archives the original 077 prompt, verdict and sidecar in
`rejected-verdicts/` in the new stage. The superseded 095 judgment was
already archived there. Its sidecar binds the original prompt and the
archived transcript contains that prompt. The source evidence hashes are
pinned in `policybench/developer_resolutions.py`. The candidate at
`$S/audit/developer_resolutions.json` records the prior judgment hashes,
dates and wrong models, both references, each new prompt hash, the
developer's diagnosis for each miss and the decision authority. The driver
independently rescores the staged predictions to check both grids.

## Independent approval

Review both rebuilt prompts and the full candidate against the original
judgments, saved answers and the new trace before adjudication. In
particular, check the Louisiana amount against #11908 and the held schedule.
For New Jersey confirm 40% of $664 and the one blank prediction by
`kimi-k2.6`. The blank remains a parse failure. No numeric miss retains the
superseded age diagnosis. Stop on any other changed prompt.

An independent reviewer supplies `$E/resolutions-review.json` after examining
those bytes. The five required fields are below.

| Field | Value |
|---|---|
| `approved` | Boolean true |
| `independent` | Boolean true |
| `reviewed_by` | Public reviewer identifier, independent of the developer and Astra |
| `reviewed_on` | Actual UTC date in YYYY-MM-DD form, no later than the snapshot |
| `candidate_sha256` | SHA-256 of the exact candidate file |

The reviewer attests to independence. The hub verifies reviewer identity
and keeps the external review record. The driver checks the attestation,
date and digest. It cannot authenticate the reviewer.

After Fleet GO, using the same stage and interpreter as the install, bind
the approval before running `adjudicate`.

```sh
"$PY" -B "$F" --step review-resolutions --stage-dir "$S" \
  --review "$E/resolutions-review.json"
```

This writes the stage approval and `docs/gpt63astra/developer_resolutions.json`.
Strict export binds the candidate, approval, historical files, corrected
prompts and public record. Freeze checks them again. Dating retains the two
developer resolutions separately from the judge evidence. A changed
candidate requires fresh review.
