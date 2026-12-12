# Dashboard data artifacts

The dashboard payload (`data.json`, ~127MB at 46 models) is a generated
artifact, not source. The manuscript snapshot keeps the frozen per-country
copy as a deterministic gzip (`paper/snapshot/<id>/runs/<run>/data.json.gz`,
read through `policybench.snapshot_payload`) because the plain export passed
GitHub's 100MB file limit with the 39-model board. Committing each refresh as a repo blob bloats history, invites
lockfile-style merge conflicts, and — because the file is written by tooling —
leaves no gate between "an export produced something" and "the site ships it".
This contract closes that gap.

## The contract

Every write of a dashboard payload validates first:

- `policybench.dashboard_schema` checks the combined `{"countries": {...}}`
  shape, per-country required keys, scenario cross-references, and finite
  numbers. The most common historical failure — copying a per-country
  `<run>/<country>/data.json` to `app/src/data.json` — produces a specific,
  named error.
- Serialization uses `allow_nan=False`: Python's `json` will happily emit
  `NaN` literals that `JSON.parse` in the browser rejects.
- `policybench validate-dashboard [path]` checks any existing file.

The app applies the same shape guard at build time
(`app/src/lib/dataArtifact.ts`), so a bad payload fails the build with a
readable message instead of crashing the site at runtime.

## Publishing

```bash
policybench publish-dashboard --tag dashboard-data-YYYYMMDD
```

validates `app/src/data.json`, uploads it as a GitHub release asset, and
writes the committed pointer `app/src/data.artifact.json`:

```json
{
  "version": 1,
  "repo": "PolicyEngine/policybench",
  "tag": "dashboard-data-20260520",
  "asset": "dashboard-data.json",
  "url": "https://github.com/PolicyEngine/policybench/releases/download/...",
  "sha256": "...",
  "bytes": 57432435
}
```

Use a fresh tag per data refresh; the tag is the artifact's identity and the
sha256 is its integrity check. `--dry-run` validates and writes the pointer
without uploading. The command creates the release before its PR merges and
does not mark it Latest. GitHub puts the new tag on main as it stands then;
when the PR merges, the Seal release workflow moves the tag to the merge
commit and marks the release Latest (`docs/runbook.md`, section 9).

## Consuming

`app/scripts/prepare-data.ts` resolves the payload in order:

1. `app/src/data.json` if present (local exports keep working unchanged), else
2. `app/src/data.artifact.json` — download the asset, verify its sha256,
   cache under `app/.cache/`, and refuse hash mismatches.

## Refresh flow (post-cutover)

`app/src/data.json` is no longer committed (and is gitignored); builds resolve
the pointer. A data refresh is:

1. [Collect audit annotations](audit.md) for each country. For the US, run
   `policybench audit-collect --country-dir <run>/us --audit-dir <run>/us/audit --output-dir <run>/annotations`.
   Run `policybench export-full-run --run-dir <run>`. The app uses local `app/src/data.json`
   only for the default version and loads each archive from its pinned artifact.
2. Run `policybench publish-dashboard --tag dashboard-data-<date>`. It requires `failureSource` on every miss,
   checks scenario IDs (the app's shape guard skips this), uploads the asset and writes the pointer.
3. Commit the pointer and updated manifest. Tests check the pointer against `live_dashboard_artifact`
   and the combined frozen exports' SHA-256 against `published_dashboard_artifact.sha256`.
4. Merge the PR. The Seal release workflow then moves the tag to the merge
   commit, so `git checkout dashboard-data-<date>` gives the release's tree.
   `policybench release-commit dashboard-data-<date>` prints that commit.

`paper/snapshot/<date>/` copies stay committed and frozen — they are the
manuscript's evidence base, and the integrity tests rebuild the published
payload from them.

History rewriting to reclaim the existing ~250MB of data.json blobs is
intentionally out of scope: it would invalidate every open fork and PR, and
needs an explicit owner decision.
