# Run store (SQLite)

Use `policybench.runstore.RunStore` to import a predictions CSV, inspect gaps,
record retries and export the current predictions. The evaluation pipeline
still writes CSV files. Importing a run creates a separate SQLite database
(`run.db` by default) and leaves the CSV alone.

## Import and export

```bash
policybench runstore import --run-dir <dir> [--db <path>] [--run-id <id>]
policybench runstore status --db <path> [--run-id <id>]
policybench runstore export --db <path> --run-id <id> -o <csv>
```

Import prefers `predictions.csv.gz` over `predictions.csv`. If available, it
reads the country from `scenarios.csv.meta.json` and records the SHA-256
digest of `scenarios.csv`. The store uses a separate digest of the exact
predictions file bytes to recognize repeated imports.

- Supply a single run per file, with one row per `(model, scenario_id, variable)`.
  RunStore rejects duplicate keys and mixed `run_id` values even with
  `--run-id`. It treats identifiers as text, so `0` and `00` stay distinct.
- By default, RunStore uses the CSV run ID or falls back to the directory
  name. An override assigns a different ID in the database. Export writes
  that ID into the original `run_id` column if present. It adds no column
  when the input lacks one.
- Import commits the run, responses and predictions together. Importing
  the same bytes under the same ID again leaves all rows and subsequent
  repairs untouched. RunStore refuses a different digest or an existing
  run with no verifiable source digest. Use a new ID for a changed file.
  Recompressing a file can change its digest even for identical CSV text.

### What export preserves

RunStore reconstructs the original column order and uses the recorded
prediction keys to restore row order. It keeps the source text of prediction
and explanation fields in `predictions.extra_json` and response fields in
`responses.usage_json["_csv"]`. This avoids reformatting those numeric fields
from floating-point values. Other columns can pass through pandas type
inference and conversion.

A clean import can reproduce the uncompressed bytes of a CSV that uses the
same formatting as pandas `to_csv(index=False)`. Export reconstructs CSV
from current rows, so quoting, line endings, type conversion, run ID
overrides and repairs can all change the bytes. A `.gz` output path requests
fresh compression. Keep the original file if you need exact bytes.

## Coverage and resume

`status` counts response attempts and prediction rows by model and status.
For the missing-case count it uses models that occur in predictions and
the union of output IDs that any model has for each observed scenario.
Even a null prediction contributes its output ID to that union. Zero missing
cases cannot rule out a model, scenario or output that never appears.
Use explicit expected sets for a check against a manifest.

`missing_cases` checks every combination of the supplied models, scenarios
and outputs. `missing_responses` returns model and scenario pairs with at
least one missing expected output. Pass `output_ids_by_scenario` when
different scenarios require different outputs.

Both SQL checks require a non-null prediction and exclude rows with
`parse_status` of `error` or `replaced`. CSV resume in
`eval_no_tools._load_existing_rows` can accept a null prediction. It checks
for all expected variables, the explanation column when requested and
the absence of infrastructure errors in the group.

## Replacement and history

Call `replace_response` for one run, model and scenario. RunStore assigns
the next attempt number unless you supply a higher number.
A failed attempt (`llm_error` or `parse_error`) adds a response and leaves
prior predictions intact.

For `status="ok"`, supply a nonempty set of replacement outputs together.
Pass response metadata such as `raw_response` as keyword arguments.
RunStore checks the output keys and any `run_id`, `model`, `scenario_id`
or `source_attempt` in the rows before superseding earlier attempts.
It commits the response and its predictions in the same transaction.
If a write fails, the previous state survives.

- `responses` retains earlier attempts, including their raw text, with
  status `replaced`.
- `predictions` holds one value per run, model, scenario and output.
  Writing the same key overwrites its previous value. Omitted outputs
  retain their old rows with `parse_status="replaced"` and no longer
  count toward resume or appear in exports. Keep a separate copy if you
  need the previous parsed values.

On CSV import, RunStore groups rows by their response fields within a
model and scenario. Unless the CSV specifies `source_attempt`, each new
combination gets the next chunk index in order of first appearance.
`predictions.source_attempt` links each output to its response.

## Python API

```python
from policybench.runstore import open_store

with open_store("run.db") as store:
    run_id = store.import_run_csv("predictions.csv.gz")
    counts = store.status_counts(run_id)
    gaps = store.missing_cases_observed(run_id)
    store.export_predictions_csv(run_id, "out.csv")
```

For programmatic writes, use `create_run`, `record_response` and
`upsert_predictions`. These lower-level methods update matching keys.
Use `import_run_csv` for digest checks and `replace_response` for a retry
that preserves attempt history.

## Schema

```sql
CREATE TABLE runs (
    run_id                   TEXT PRIMARY KEY,
    country                  TEXT,
    condition                TEXT,
    created_at               TEXT,
    scenario_manifest_sha256 TEXT,
    model_set_json           TEXT,   -- models targeted (list or {name: id})
    output_set_json          TEXT,   -- {"schema": <csv schema>, "outputs": [...]}
    meta_json                TEXT     -- csv_schema, row_order, source sha, sidecars
);

CREATE TABLE responses (
    run_id          TEXT NOT NULL,
    model           TEXT NOT NULL,
    scenario_id     TEXT NOT NULL,
    attempt         INTEGER NOT NULL,   -- chunk/call index within the response;
                                        -- retries take higher attempt numbers
    status          TEXT CHECK(status IN ('ok','parse_error','llm_error','replaced')),
    call_id         TEXT,               -- "{model}:{scenario_id}" in the CSV
    raw_response    TEXT,
    error           TEXT,
    usage_json      TEXT,               -- token usage (+ reserved "_csv" blob, see export)
    cost_usd        REAL,
    latency_s       REAL,
    provider_response_id        TEXT,
    provider_system_fingerprint TEXT,
    provider_resolved_model     TEXT,
    created_at      TEXT,
    PRIMARY KEY (run_id, model, scenario_id, attempt)
);

CREATE TABLE predictions (
    run_id          TEXT NOT NULL,
    model           TEXT NOT NULL,
    scenario_id     TEXT NOT NULL,
    output_id       TEXT NOT NULL,      -- the CSV "variable" column
    condition       TEXT,
    prediction      REAL,               -- NULL when the row was a parse miss
    explanation     TEXT,
    parse_status    TEXT,               -- ok | missing | error | replaced
    source_attempt  INTEGER,            -- which response attempt produced the row
    extra_json      TEXT,               -- any additional CSV columns
    PRIMARY KEY (run_id, model, scenario_id, output_id)
);
```

### CSV columns

| CSV column | store location |
| --- | --- |
| `call_id` (`"{model}:{scenario_id}"`) | `responses.call_id` |
| `model`, `scenario_id` | key columns on both tables |
| `variable` | `predictions.output_id` |
| `prediction`, `explanation` | `predictions.prediction` / `.explanation` |
| `raw_response`, `error` | `responses.raw_response` / `.error` |
| `elapsed_seconds` | `responses.latency_s` |
| `prompt_tokens`, `completion_tokens`, `total_tokens`, `reasoning_tokens`, `cached_prompt_tokens`, `cache_write_prompt_tokens` | `responses.usage_json` |
| `provider_reported_cost_usd`, `reconstructed_cost_usd`, `total_cost_usd`, `cost_is_estimated`, `estimated_cost_usd` | `responses.cost_usd` for the total, plus the response fields in `usage_json["_csv"]` |
| `provider_response_id`, `provider_system_fingerprint`, `provider_resolved_model` | dedicated `responses` columns |
| `live_calls`, `cache_hit_calls`, `live_elapsed_seconds` | `responses.usage_json` |
| any future/unknown column | `predictions.extra_json` |

## Cutover plan

Before switching the evaluation loop to RunStore, compare exports with
the source CSV and check coverage against the expected cases. A future
cutover would need to address three differences.

1. Chunk writers would call `record_response` and `upsert_predictions`.
   Switching to `missing_responses` would change how nulls affect resume.
2. Retry and repair tools would need to retain separate audit files
   wherever consumers need previous prediction values.
3. Analysis could read `build_predictions_frame(run_id)` directly.
   Keep CSV export available to downstream consumers and check any
   workflows that depend on exact bytes.
