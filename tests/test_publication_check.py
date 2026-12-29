"""A publication check counts only in the form that sweep_timing.py writes, where it ran
on the release's own build, with its table at the place that sweep_timing.py writes it.
MOCK files throughout, but for the records of past releases."""

import csv
import hashlib
import importlib.util
import io
import json
from pathlib import Path

import pytest

from policybench.publication_check import (
    BUILD_FOLDER,
    COMPARED,
    LEFT_OVER,
    STILL_NEWEST,
    PublicationCheckError,
    checked_build,
    checked_form,
    checked_sweep,
    checked_table,
    figures,
    still_newest,
)

AUDIT = Path("audit")
TABLE = AUDIT / "verification/publication_check_1_10_0.csv"


@pytest.fixture
def root(tmp_path):
    for folder in (AUDIT / BUILD_FOLDER, TABLE.parent, Path("elsewhere")):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / TABLE).write_text("MOCK")
    return tmp_path


def test_the_build_is_the_releases_own_whatever_the_record_names(root):
    own = root / AUDIT / BUILD_FOLDER
    for named in (AUDIT / BUILD_FOLDER, own, AUDIT / "verification/../reference-build"):
        assert checked_build(root, AUDIT, {"build": str(named)}) == own
    (root / "link").symlink_to(root / "elsewhere")
    for named in ("elsewhere", "link", str(AUDIT), "", None, 1, True, ["audit"]):
        with pytest.raises(PublicationCheckError, match="run the check again on that"):
            checked_build(root, AUDIT, {"build": named})
    with pytest.raises(PublicationCheckError):
        checked_build(root, AUDIT, {})


COLUMNS = "scenario_id,variable,reference_value,value,delta,same,scored\n"
SAME = "s1,snap,100.5,100.5,0.0,True,True\n"
# An answer that the release leaves out moves by $1.
MOVED = "s2,ssi,200.0,201.0,1.0,False,False\n"


def record_of(root: Path, table: str, **changes) -> dict:
    """A table at its place, and the record that sweep_timing.py writes of it."""
    (root / TABLE).write_text(table)
    raw = table.encode()
    return {
        "engine": "1.10.0",
        "output": str(TABLE),
        "output_sha256": hashlib.sha256(raw).hexdigest(),
        **figures(raw),
        **changes,
    }


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("outputs", 3),
        ("same", 2),
        ("same", True),
        ("differ", []),
        ("scored_outputs", 2),
        ("scored_same", 0),
        ("scored_same", None),
        ("scored_differ", ["s2|ssi"]),
        ("excluded_differ", []),
        ("max_abs_delta", 0.0),
        ("max_abs_delta", None),
    ],
)
def test_every_figure_of_the_record_follows_from_its_table(root, name, said):
    """An excluded answer moved by $1. A record that says none did would have the paper
    say it too."""
    check = record_of(root, COLUMNS + SAME + MOVED)
    assert (check["excluded_differ"], check["max_abs_delta"]) == (["s2|ssi"], 1.0)
    assert checked_table(root, AUDIT, check) == root / TABLE
    with pytest.raises(PublicationCheckError, match=f"fit its table, in ..{name}.."):
        checked_table(root, AUDIT, {**check, name: said})


@pytest.mark.parametrize(
    "line",
    [
        "s2,ssi,200.0,201.0,0.0,False,False\n",
        "s2,ssi,200.0,201.0,1.0,True,False\n",
        "s2,ssi,200.0,200.0,0.0,False,False\n",
        "s2,ssi,200.0,201.0,1.0,False,no\n",
        "s2,ssi,200.0,nan,nan,False,False\n",
    ],
)
def test_a_line_of_the_table_that_contradicts_itself_stops(root, line):
    with pytest.raises(PublicationCheckError, match="s2.ssi's line .* is wrong"):
        record_of(root, COLUMNS + SAME + line)


def test_the_figures_are_the_ones_that_the_script_writes():
    """sweep_timing.py's own summary of the same two sweeps."""
    root = Path(__file__).resolve().parents[1]
    path = root / "reference_audit/2026-12-22-engine-upgrade/scripts/sweep_timing.py"
    spec = importlib.util.spec_from_file_location("sweep_timing_figures", path)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    before = {("s1", "snap"): ("CA", 100.5), ("s2", "ssi"): ("NY", 200.0)}
    after = {("s1", "snap"): ("CA", 100.5), ("s2", "ssi"): ("NY", 201.0)}
    out = frozenset({("s2", "ssi")})
    rows, found = script.compare(before, after, "1.2.3", "1.10.0", out)
    text = io.StringIO(newline="")
    table = csv.DictWriter(text, list(rows[0]))
    table.writeheader()
    table.writerows(rows)
    assert figures(text.getvalue().encode()) == found


def test_the_newer_sweep_is_the_file_that_the_record_names(root):
    sweep, raw = root / "elsewhere/computed.csv", b"scenario_id,variable,recomputed\n"
    raw += b"s1,snap,100.5\ns2,ssi,201.0\n"
    check = record_of(root, COLUMNS + SAME + MOVED)
    check["check_computed"] = "elsewhere/computed.csv"
    check["check_computed_sha256"] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(PublicationCheckError, match="sweep isn't at .elsewhere"):
        checked_sweep(root, check, root / TABLE)
    sweep.write_bytes(raw)
    checked_sweep(root, check, root / TABLE)
    sweep.write_bytes(raw.replace(b"201.0", b"200.0"))
    with pytest.raises(PublicationCheckError, match="isn't the sweep that the check"):
        checked_sweep(root, check, root / TABLE)
    check["check_computed_sha256"] = hashlib.sha256(sweep.read_bytes()).hexdigest()
    with pytest.raises(PublicationCheckError, match="has other values than elsewhere"):
        checked_sweep(root, check, root / TABLE)


def test_the_table_is_the_one_at_its_place_with_the_records_bytes(root):
    check = record_of(root, COLUMNS + SAME)
    assert checked_table(root, AUDIT, check) == root / TABLE
    other = root / "elsewhere/table.csv"
    other.write_text("MOCK")
    for changes in ({"output": str(other)}, {"output": None}, {"engine": "1.10.1"}):
        with pytest.raises(PublicationCheckError, match="as its table, and it writes"):
            checked_table(root, AUDIT, {**check, **changes})
    (root / TABLE).write_text("MOCK, and changed since")
    with pytest.raises(PublicationCheckError, match="isn't the check's table"):
        checked_table(root, AUDIT, check)


NEWEST = {
    "engine": "1.2.3",
    "result": still_newest("1.2.3"),
    "build": "audit/reference-build",
    "build_sha256": {},
    "scored_outputs": 3,
}
NEWER = {
    **dict.fromkeys(COMPARED, "MOCK"),
    "engine": "1.10.0",
    "scored_outputs": 3,
    "scored_same": 3,
    "scored_differ": [],
}


def test_the_two_forms_that_let_a_release_out(tmp_path):
    assert NEWEST.keys() == STILL_NEWEST
    assert checked_form(tmp_path, NEWEST, "1.2.3") is False
    assert checked_form(tmp_path, NEWER, "1.2.3") is True


@pytest.mark.parametrize(
    "more",
    [
        {"scored_differ": []},
        {"scored_same": 0},
        {"output": "audit/verification/publication_check_1_2_3.csv"},
        {"output_sha256": "0" * 64},
        {"moves": {}},
        {"moves_refused": "MOCK"},
        {"ruling": "MOCK"},
    ],
)
def test_a_check_of_the_references_own_engine_compares_nothing(tmp_path, more):
    """The same engine can't move an answer, so a table, a count or a ruling beside its
    name is another engine's."""
    with pytest.raises(
        PublicationCheckError, match=f"has .{sorted(more)[0]!r}. too many"
    ):
        checked_form(tmp_path, {**NEWEST, **more}, "1.2.3")


@pytest.mark.parametrize("record", [NEWEST, NEWER])
def test_a_scored_output_that_differs_stops_before_anything_is_said(tmp_path, record):
    differ = {**record, "scored_differ": ["s1|snap"]}
    with pytest.raises(PublicationCheckError, match="moves scored outputs .'s1.snap'"):
        checked_form(tmp_path, differ, "1.2.3")


@pytest.mark.parametrize(
    ("record", "message"),
    [
        ({**NEWEST, "result": "the newest"}, "and it writes"),
        ({k: v for k, v in NEWEST.items() if k != "result"}, r"lacks \['result'\]"),
        ({**NEWER, "result": still_newest("1.10.0")}, "too many"),
        ({k: v for k, v in NEWER.items() if k != "output"}, r"lacks \['output'\]"),
        ({**NEWER, "scored_same": 2}, "gives 2 of 3 scored outputs the same value"),
        ({**NEWER, "scored_differ": None}, "gives 3 of 3"),
        ({**NEWER, "moves": {}}, "too many"),
    ],
)
def test_a_record_in_another_form_stops(tmp_path, record, message):
    with pytest.raises(PublicationCheckError, match=message):
        checked_form(tmp_path, record, "1.2.3")


@pytest.mark.parametrize("name", LEFT_OVER)
def test_a_file_of_the_exception_stops_any_release(tmp_path, name):
    (tmp_path / name).write_text("{}")
    for record in (NEWEST, NEWER):
        with pytest.raises(PublicationCheckError, match=f"{name}.*take it out"):
            checked_form(tmp_path, record, "1.2.3")


def test_the_records_of_past_releases_have_these_forms():
    """Since the audit of 2026-10-09, which wrote the first record with a build."""
    root = Path(__file__).resolve().parents[1] / "reference_audit"
    forms = set()
    for path in sorted(root.glob("*/verification/sweep_timing.json")):
        timing = json.loads(path.read_text())
        check = timing.get("publication_check")
        if check and "build" in check:
            engine = timing["reference_sweep"]["engine"]
            forms.add(checked_form(path.parents[1], check, engine))
    assert forms == {True, False}
