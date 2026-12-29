"""The frozen report distinguishes raw usage costs from published totals."""

import gzip
import json
from pathlib import Path

import pandas as pd
import pytest

from policybench.snapshot_payload import read_run_payload
from tests import release_20261220


def _costs(payload: dict) -> dict[str, float]:
    return {
        row["model"]: row["costUsd"]
        for row in payload["modelStats"]
        if row["condition"] == "no_tools"
    }


def test_frozen_report_discloses_recorded_subtotal_and_published_total():
    run = (
        Path(__file__).resolve().parents[1]
        / "paper/snapshot/20260501/runs"
        / "us_full_run_20260612_policyengine_4_16_1_populace"
    )
    usage = pd.read_csv(run / "analysis/usage_summary.csv")
    costs = _costs(read_run_payload(run))
    recorded = usage.loc[usage["total_cost_usd"].notna()]
    subtotal = recorded["total_cost_usd"].sum()
    fallbacks = sorted(set(costs) - set(recorded["model"]))
    # Three models' costs aren't in their usage. Their saved answers don't change, so
    # each costs what release 20261220's board, as git has it, says. Every other cost is
    # the run's own, and the payload publishes the same one.
    assert fallbacks == ["claude-fable-5", "gemini-3.6-flash", "grok-build-0.1"]
    last = _costs(
        json.loads(
            gzip.decompress(
                release_20261220.blob(f"{release_20261220.RUN}/data.json.gz")
            )
        )
    )
    pinned = {m: last[m] for m in fallbacks}
    assert {m: costs[m] for m in fallbacks} == pytest.approx(pinned)
    own = dict(zip(recorded["model"], recorded["total_cost_usd"], strict=True))
    assert {m: c for m, c in costs.items() if m not in fallbacks} == pytest.approx(own)
    total = subtotal + sum(pinned.values())
    assert sum(costs.values()) == pytest.approx(total)
    report = (run / "analysis/report.md").read_text()
    assert (
        f"Recorded-usage cost subtotal ({len(recorded)} of {len(costs)} models): "
        f"${subtotal:.3f}."
    ) in report
    assert (
        f"Published model costs total ${total:.3f} "
        f"(includes release-metadata costs for: {', '.join(fallbacks)})."
    ) in report
