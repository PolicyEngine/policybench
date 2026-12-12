"""Fold new model prediction sets into an existing board for staging.

Generalizes the one-off fold scripts used for the v1.x releases: takes the
current board's combined predictions plus one predictions CSV per new model,
requires every model to cover the same scenario and variable pairs,
writes a scoring directory, and runs the standard country export so the
staged ``summary_by_model.csv`` is ready to review.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd


class FoldError(ValueError):
    pass


def _read_predictions(path: Path) -> pd.DataFrame:
    # Preserve identifiers such as "001" even when every value looks numeric.
    keys = ["model", "scenario_id", "variable"]
    frame = pd.read_csv(path, dtype=dict.fromkeys(keys, "string"), low_memory=False)
    if not set(keys).issubset(frame.columns) or frame[keys].isna().any().any():
        raise FoldError(f"{path}: missing model, scenario_id or variable")
    return frame


def _grid(frame: pd.DataFrame) -> set[tuple[str, str]]:
    return set(zip(frame["scenario_id"], frame["variable"]))


def _check_grid(name: str, frame: pd.DataFrame, expected: set[tuple[str, str]]) -> None:
    # Equal counts and unique keys guarantee a difference on both sides.
    actual = _grid(frame)
    if actual != expected:
        raise FoldError(
            f"{name}: wrong prediction grid, missing {min(expected - actual)!r}, "
            f"extra {min(actual - expected)!r}"
        )


def _base_grid(base: pd.DataFrame) -> set[tuple[str, str]]:
    duplicate_rows = int(base.duplicated(["model", "scenario_id", "variable"]).sum())
    if duplicate_rows:
        raise FoldError(
            f"base board has {duplicate_rows} duplicate model/scenario/variable rows"
        )
    groups = base.groupby("model", sort=False)
    counts = groups.size()
    if counts.nunique() != 1:
        raise FoldError(
            f"base board has unequal per-model row counts: {counts.to_dict()}"
        )
    models = iter(groups)
    _, first = next(models)
    expected = _grid(first)
    for name, frame in models:
        _check_grid(name, frame, expected)
    return expected


def _check_staging_paths(sources: list[Path], destinations: list[Path]) -> None:
    # Compare every destination against every input before touching any of them.
    # A sidecar can point to a different file in a reused staging directory.
    inputs = {source.resolve() for source in sources}
    existing = [source for source in inputs if source.exists()]
    for destination in destinations:
        if destination.resolve() in inputs or (
            destination.exists()
            and any(destination.samefile(source) for source in existing)
        ):
            raise FoldError(f"staging destination overlaps an input: {destination}")


def fold_board(
    base_predictions: Path,
    additions: list[Path],
    scoring_source: Path,
    out_dir: Path,
    export: bool = True,
    reference_digest: str | None = None,
) -> dict:
    """Fold new model predictions onto a board and stage its export.

    ``reference_digest`` pins the reference CSV when the scoring source's
    sidecar predates ``reference_csv_sha256`` (the frozen v1.1 references):
    pass the committed snapshot's digest for those.
    """
    base = _read_predictions(base_predictions)
    expected = _base_grid(base)
    expected_rows = len(expected)

    base_models = set(base["model"])
    seen_additions = set()
    accepted: list[tuple[str, pd.DataFrame]] = []
    excluded: dict[str, str] = {}
    for path in additions:
        frame = _read_predictions(path)
        models = frame["model"].unique()
        if len(models) != 1:
            raise FoldError(f"{path}: expected one model, found {list(models)}")
        name = models[0]
        dupes = int(frame.duplicated(["scenario_id", "variable"]).sum())
        if dupes:
            raise FoldError(f"{name}: {dupes} duplicate scenario/variable rows")
        if name in base_models:
            raise FoldError(f"{name}: model already on the base board")
        if name in seen_additions:
            raise FoldError(f"{name}: duplicate model addition")
        seen_additions.add(name)
        if len(frame) != expected_rows:
            excluded[name] = f"{len(frame)} rows (need {expected_rows})"
            continue
        _check_grid(name, frame, expected)
        accepted.append((name, frame))

    out_dir = Path(out_dir)
    by_model_dir = out_dir / "by_model"
    us_dir = out_dir / "us"
    reference_files = (
        "reference_outputs.csv",
        "reference_outputs.csv.meta.json",
        "reference_exclusions.json",
        "scenarios.csv",
        "scenarios.csv.meta.json",
    )
    scoring_source = Path(scoring_source)
    references = {scoring_source / name: us_dir / name for name in reference_files}
    model_paths = {name: by_model_dir / f"{name}.csv" for name, _ in accepted}
    combined_path = us_dir / "predictions.csv"
    _check_staging_paths(
        [Path(base_predictions), *map(Path, additions), *references],
        [combined_path, *references.values(), *model_paths.values()],
    )
    by_model_dir.mkdir(parents=True, exist_ok=True)

    frames = [base]
    folded: list[str] = []
    for name, frame in accepted:
        frame.to_csv(model_paths[name], index=False)
        # Keep additive schema improvements (for example newly captured usage
        # metadata) instead of silently truncating each addition to the older
        # base artifact's columns. pandas preserves the base column order and
        # appends new columns, leaving incumbent cells blank.
        frames.append(frame)
        folded.append(name)

    combined = pd.concat(frames, ignore_index=True)
    us_dir.mkdir(parents=True, exist_ok=True)
    combined.to_csv(combined_path, index=False)
    # The reference sidecar records which policyengine-us generated the
    # references; the exporter reads it for the payload's provenance. The
    # exclusion record travels with the reference too: without it the export
    # would silently score every output instead of the scored 1,973.
    for destination in references.values():
        destination.unlink(missing_ok=True)
    for source, destination in references.items():
        if source.exists():
            destination.write_bytes(source.read_bytes())

    summary = None
    if export:
        from policybench.full_run_export import (
            export_country,
            reference_policyengine_bundles,
        )

        reference_policyengine_bundles(
            us_dir / "reference_outputs.csv",
            "us",
            require_digest=True,
            manifest_reference_sha256=reference_digest,
        )

        export_country(us_dir, reference_digest=reference_digest)
        summary_path = us_dir / "analysis" / "summary_by_model.csv"
        if summary_path.exists():
            summary = pd.read_csv(summary_path)

    return {
        "folded": folded,
        "excluded": excluded,
        "models": int(combined["model"].nunique()),
        "rows": len(combined),
        "out_dir": str(out_dir),
        "summary": summary,
    }
