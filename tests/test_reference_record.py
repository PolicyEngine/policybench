"""The release's builder and exclusion counts are read from its own files.

policybench/reference_record.py reads them; the snapshot freeze
(scripts/freeze_snapshot.py) and the paper (policybench/paper_results.py) use what it
reads. Past releases keep the lists they were published with.

MOCK DATA: the folders, revisions and exclusions below are made up, except where a test
reads the committed snapshot.
"""

from __future__ import annotations

import copy
import json
import math
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from policybench import paper_results
from policybench.reference_exclusions import (
    ENGINE_DEFECT,
    LATER_LAW,
    UNLISTED_INPUT,
)
from policybench.reference_record import (
    ANOTHER_REASON,
    BUILDER_SCRIPT,
    FROM_ENGINE,
    FROM_WHOLE_DOLLARS,
    REASONS,
    SOURCES,
    WHOLE_DOLLARS_CAUSE,
    builder_folder,
    builder_note,
    exclusion_summary_note,
    exclusions_by_basis,
    exclusions_by_reason,
    keeps_the_digits,
    outputs_once,
    recorded_source,
    reference_source,
    references_by_source,
    standing_corrections,
    upgrade_folders,
    within_half_a_cent,
)
from policybench.strict_records import RecordError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import freeze_snapshot  # noqa: E402

LATER_FOLDER = "reference_audit/2099-01-02-engine-upgrade"


def stops(message: str):
    return pytest.raises(SystemExit, match=re.escape(message))


def mock_exclusion(index: int, reason: str, basis: str = "MOCK basis") -> dict:
    field = "unlisted_input" if reason == UNLISTED_INPUT else "root_cause"
    return {
        "scenario_id": f"scenario_{index:03d}",
        "variable": "MOCK",
        "reason_code": reason,
        field: basis,
    }


def mock_exclusions(unlisted: int, defects: int, later: int) -> list[dict]:
    reasons = (
        [UNLISTED_INPUT] * unlisted + [ENGINE_DEFECT] * defects + [LATER_LAW] * later
    )
    return [mock_exclusion(index, reason) for index, reason in enumerate(reasons)]


# --- The builder's note -----------------------------------------------------------


def test_a_builder_note_names_its_folder():
    assert builder_folder(builder_note(LATER_FOLDER)) == LATER_FOLDER
    for note in freeze_snapshot.UPGRADE_BUILDERS:
        folder = builder_folder(note)
        assert note == builder_note(folder)
        assert (ROOT / folder / BUILDER_SCRIPT).is_file()


@pytest.mark.parametrize(
    "note",
    [
        None,
        7,
        "",
        LATER_FOLDER,
        builder_note(LATER_FOLDER) + " ",
        "MOCK " + builder_note(LATER_FOLDER),
        builder_note("reference_audit/../MOCK"),
        builder_note("elsewhere/2099-01-02-engine-upgrade"),
        builder_note(LATER_FOLDER).replace("to_pe_household", "to_mock"),
    ],
)
def test_any_other_note_names_no_folder(note):
    assert builder_folder(note) is None


def test_the_audit_folders_follow_the_sidecar():
    known = ("reference_audit/2098-01-01-engine-upgrade",)
    revisions = [
        {"kind": "engine_upgrade", "builder": builder_note(known[0])},
        {"kind": "MOCK", "builder": builder_note("reference_audit/2097-01-01-mock")},
        {"kind": "engine_upgrade", "builder": "MOCK another form"},
        {"kind": "engine_upgrade", "builder": builder_note(LATER_FOLDER)},
        {"kind": "engine_upgrade", "builder": builder_note(LATER_FOLDER)},
    ]
    assert upgrade_folders(revisions, known) == (*known, LATER_FOLDER)
    assert upgrade_folders([], known) == known


# --- The freezer recognizes a later builder by its sidecar -------------------------


@pytest.fixture
def committed(monkeypatch):
    """The MOCK later builder's committed sha256; None for any other file."""
    hashes = {f"{LATER_FOLDER}/{BUILDER_SCRIPT}": "a" * 64}
    monkeypatch.setattr(freeze_snapshot, "committed_sha256", hashes.get)
    return hashes


def later_upgrade(sha256="a" * 64) -> dict:
    return {
        "kind": "engine_upgrade",
        "builder": builder_note(LATER_FOLDER),
        "provenance": {"builder_sha256": sha256},
    }


def test_a_later_builder_is_recognized_by_the_script_that_ran(committed):
    assert builder_note(LATER_FOLDER) not in freeze_snapshot.UPGRADE_BUILDERS
    assert freeze_snapshot.upgrade_builder_folder(later_upgrade()) == LATER_FOLDER


@pytest.mark.parametrize("sha256", ["b" * 64, None, ""])
def test_another_version_of_the_builder_is_refused(sha256, committed):
    with stops(f"but the committed script is {'a' * 64}"):
        freeze_snapshot.upgrade_builder_folder(later_upgrade(sha256))


def test_a_builder_that_is_not_committed_is_refused(committed):
    committed.clear()
    for sha256 in ("a" * 64, None):
        with stops("but the committed script is None"):
            freeze_snapshot.upgrade_builder_folder(later_upgrade(sha256))
    with stops("but the committed script is None"):
        freeze_snapshot.upgrade_builder_folder({"builder": builder_note(LATER_FOLDER)})


def test_a_past_release_needs_only_its_note(committed):
    """The earlier sidecars don't all record their builder's sha256."""
    for note in freeze_snapshot.UPGRADE_BUILDERS:
        folder = freeze_snapshot.upgrade_builder_folder({"builder": note})
        assert folder == builder_folder(note)
    for note in ("MOCK", None):
        assert freeze_snapshot.upgrade_builder_folder({"builder": note}) is None


# --- The exclusion record, counted by reason ----------------------------------------


@given(st.tuples(*[st.integers(0, 40)] * 3))
def test_every_exclusion_is_counted_once_under_its_own_reason(counts):
    records = mock_exclusions(*counts)
    by_reason = exclusions_by_reason(records)
    assert by_reason == dict(zip(REASONS, counts))
    by_basis = exclusions_by_basis(records)
    assert {r: sum(b.values()) for r, b in by_basis.items()} == by_reason


@given(st.tuples(*[st.integers(0, 1500)] * 3))
def test_the_note_states_each_reasons_count(counts):
    note = exclusion_summary_note(mock_exclusions(*counts))
    if not any(counts):
        assert note == "No output is excluded. Every model is scored on every output."
        return

    def stated(tail: str) -> int:
        ((count, _),) = re.findall(
            rf"(No|[\d,]+) outputs? (depends?|rests?) on {tail}", note
        )
        return 0 if count == "No" else int(count.replace(",", ""))

    assert (
        stated("an input or definition the prompt never states"),
        stated("an engine that misapplies the law"),
        stated("a law or an official amount published after"),
    ) == counts
    for count, singular in zip(counts, ("depends", "rests", "rests")):
        assert count != 1 or f"1 output {singular} on" in note


# --- Where a reference comes from ---------------------------------------------------

# MOCK amounts, each in another run: the reference, the engine's own run, the
# calculation behind the accepted answers with the cents and on whole dollars, and the
# engine on whole dollars.
SORTED = {
    "the engine's own number": ((100.0, 100.0, 100.0, 100.0, 100.0), FROM_ENGINE),
    # Its own number stays the engine's, whatever the other runs give.
    "the engine's, others differ": ((100.0, 100.0, 90.0, 80.0, 70.0), FROM_ENGINE),
    # The calculation gives other last digits than the engine: the same amount.
    "the engine's to the cent": ((100.0, 100.004, 100.0, 100.0, 100.0), FROM_ENGINE),
    "only the cents differ": ((100.0, 100.3, 100.3, 100.0, 100.0), FROM_WHOLE_DOLLARS),
    "by more than a dollar": ((100.0, 140.0, 140.0, 100.0, 100.0), FROM_WHOLE_DOLLARS),
    # The same cents, and still another number that the engine gives with the cents.
    "by under a cent": ((100.0, 100.004, 100.004, 100.0, 100.0), FROM_WHOLE_DOLLARS),
    "in the engine's last digits": (
        (100.0, 100.3, 100.3, 100.0, 99.99999),
        FROM_WHOLE_DOLLARS,
    ),
    "half a cent off on whole dollars": (
        (100.0, 100.3, 100.3, 100.0, 100.0049),
        FROM_WHOLE_DOLLARS,
    ),
    "a rule the engine lacks": ((100.0, 90.0, 100.0, 100.0, 90.0), ANOTHER_REASON),
    # The rule and the cents both change it, so the engine never gives it.
    "a rule and the cents": ((100.0, 90.3, 100.3, 100.0, 90.0), ANOTHER_REASON),
    # The runs agree with the engine, and a later ruling sets the amount.
    "a rule after the runs": ((100.0, 90.0, 90.0, 90.0, 90.0), ANOTHER_REASON),
}


@pytest.mark.parametrize("name", SORTED)
def test_a_references_source_follows_from_its_amounts(name):
    (reference, engine, with_cents, on_whole, engine_on_whole), source = SORTED[name]
    amounts = reference, engine, with_cents, on_whole, engine, engine_on_whole
    assert reference_source("snap", *amounts) == source


@pytest.mark.parametrize("engine_on_whole_dollars", [100.01, 100.3, 99.0])
def test_a_reference_nobody_can_place_stops(engine_on_whole_dollars):
    """The cents alone set it apart, and the engine doesn't give it without them."""
    with pytest.raises(ValueError, match="only the cents set the reference 100.0"):
        reference_source(
            "snap", 100.0, 100.3, 100.3, 100.0, 100.3, engine_on_whole_dollars
        )


def test_two_amounts_of_one_cent_can_be_more_than_half_a_cent_apart():
    """100.004 and 99.996 are both $100.00. The paper says of such a pair that the
    engine gives the amount to within half a cent, so this one stops."""
    with pytest.raises(ValueError, match="and on whole dollars the engine gives 99.99"):
        reference_source("snap", 100.004, 100.3, 100.3, 100.004, 100.3, 99.996)
    for one, other, near in (
        (100.0, 100.0049, True),
        (99.9951, 100.0, True),
        (99.996, 100.001, True),
        (99.996, 100.002, False),
        # Half a cent apart, and another amount in dollars and cents.
        (100.0, 100.005, False),
    ):
        assert within_half_a_cent("snap", one, other) is near
        assert within_half_a_cent("snap", other, one) is near
    assert within_half_a_cent("head_wic_eligible", 1.0, 1.0)
    assert not within_half_a_cent("head_wic_eligible", 1.0, 0.0)


# The accepted answers were worked out with an earlier engine, which gave 100.3.
TWO_ENGINES = {
    "the same amount": (100.3, FROM_WHOLE_DOLLARS),
    "another last digit": (100.304, FROM_WHOLE_DOLLARS),
    "a cent": (100.31, FROM_WHOLE_DOLLARS),
    "more than a cent": (100.32, None),
    "the reference itself": (100.0, FROM_ENGINE),
}


@pytest.mark.parametrize("name", TWO_ENGINES)
def test_a_reference_from_whole_dollars_can_have_two_engines(name):
    """The references' engine may give the exact amounts a cent more or less than the
    engine behind the accepted answers. Anything more is another reason, and stops."""
    engine, source = TWO_ENGINES[name]
    amounts = 100.0, engine, 100.3, 100.0, 100.3, 100.0
    if source is None:
        with pytest.raises(ValueError, match="and the release's engine gives 100.32"):
            reference_source("snap", *amounts)
        return
    assert reference_source("snap", *amounts) == source


def test_a_flag_from_whole_dollars_is_the_engines_own_flag():
    flag = "head_medicaid_eligible"
    assert reference_source(flag, 1.0, 0.0, 0.0, 1.0, 0.0, 1.0) == FROM_WHOLE_DOLLARS
    with pytest.raises(ValueError):
        reference_source(flag, 1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@given(st.lists(st.integers(0, 3), min_size=6, max_size=6))
def test_the_source_says_what_the_amounts_say(amounts):
    """For any amounts: the engine's is the engine's to the cent, the law's isn't, and
    one from whole dollars is what the engine gives from them and not otherwise."""
    reference, engine, with_cents, on_whole, own, engine_on_whole = amounts
    try:
        source = reference_source("snap", *map(float, amounts))
    except ValueError:
        assert with_cents == own != reference == on_whole
        assert engine_on_whole != reference or own != engine
        return
    assert source in SOURCES
    assert (source == FROM_ENGINE) == (reference == engine)
    if source == FROM_WHOLE_DOLLARS:
        assert engine_on_whole == reference == on_whole
        assert with_cents == own == engine
    if source == ANOTHER_REASON:
        assert with_cents != own or on_whole != reference or own == reference


def test_the_sidecar_tells_the_three_sources_apart():
    base = {"variable": "snap", "authorities": ["MOCK"]}
    whole = {"cause": WHOLE_DOLLARS_CAUSE, "engine_value": 1.0, **base}
    changes = [
        {"scenario_id": "a", "cause": "MOCK", **base},
        {"scenario_id": "b", "cause": "MOCK", "engine_value": 1.0, **base},
        {"scenario_id": "c", **whole},
        # The engine moved this one by itself.
        {"scenario_id": "d", "variable": "snap", "cause": "MOCK"},
    ]
    assert [recorded_source(c) for c in changes[:3]] == list(SOURCES)
    revisions = [{"changed": changes}]
    found = references_by_source(revisions)
    assert {source: [k[0] for k in keys] for source, keys in found.items()} == {
        FROM_ENGINE: ["a"],
        ANOTHER_REASON: ["b"],
        FROM_WHOLE_DOLLARS: ["c"],
    }
    found = references_by_source(revisions, {("c", "snap")})
    assert found[FROM_WHOLE_DOLLARS] == {}


def test_a_reference_that_keeps_its_last_digits_is_not_a_corrected_one():
    """The engine gives the approved amount to the cent, in other digits, and a ruling
    holds the published ones. Nothing changed, and nothing is the ruling's."""
    base = {"scenario_id": "a", "variable": "snap", "cause": "MOCK"}
    base |= {"authorities": ["MOCK"]}
    held = {**base, "previous": 100.0, "regenerated": 100.0}
    assert keeps_the_digits(held)
    assert standing_corrections([{"changed": [held]}]) == {}
    # One that the engine gives another amount for is kept against it, and one that the
    # engine moved by itself has no ruling.
    law = {**held, "engine_value": 101.0}
    moved = {k: v for k, v in held.items() if k != "authorities"}
    for other in (law, {**held, "previous": 99.0}, moved):
        assert not keeps_the_digits(other)
    assert list(standing_corrections([{"changed": [law]}])) == [("a", "snap")]
    # An earlier release's correction still stands beside it.
    earlier = {"changed": [{**held, "previous": 99.0}]}
    later = {"kind": "engine_upgrade", "changed": [held]}
    assert standing_corrections([earlier, later])[("a", "snap")]["previous"] == 99.0


# MOCK amounts of every name that a sidecar's lists of outputs have.
AMOUNT_NAMES = (
    "previous",
    "regenerated",
    "frozen",
    "engine_value",
    "kept_value",
    "frozen_value",
    "alternative_value",
    "audited_alternative_value",
    "value_on_1_2_3",
)


@pytest.mark.parametrize("name", AMOUNT_NAMES)
@pytest.mark.parametrize("wrong", [False, True, None, "1.0", math.nan, math.inf])
def test_every_amount_of_a_sidecar_is_a_number(name, wrong):
    item = {"scenario_id": "a", "variable": "snap", "authorities": ["MOCK"]}
    revision = {"kind": "engine_upgrade", "date": "2026-01-01"}
    outputs_once({**revision, "changed": [{**item, name: 1.0}]})
    with pytest.raises(RecordError, match=f"gives a snap no number for .'{name}'"):
        outputs_once({**revision, "changed": [{**item, name: wrong}]})


def test_only_a_ruling_sets_a_reference_apart_from_the_engine():
    """An engine's own move has no other value beside it."""
    move = {"scenario_id": "a", "variable": "snap", "previous": 1.0, "regenerated": 2.0}
    revision = {"kind": "engine_upgrade", "date": "2026-01-01", "changed": [move]}
    assert outputs_once(revision) is revision
    odd = {**revision, "changed": [{**move, "engine_value": 1.5}]}
    with pytest.raises(RecordError, match="an engine_value and no authorities"):
        outputs_once(odd)
    outputs_once({**revision, "changed": [{**odd["changed"][0], "authorities": ["M"]}]})


def test_the_committed_sidecar_has_only_numbers_for_its_amounts():
    path = paper_results.PaperResults().snapshot_dir / "runs"
    for meta in sorted(path.glob("*/reference_outputs.csv.meta.json")):
        for revision in json.loads(meta.read_text())["revisions"]:
            outputs_once(revision)


def test_an_unknown_reason_is_refused():
    with pytest.raises(ValueError, match="unknown reason_code 'MOCK'"):
        exclusions_by_reason([mock_exclusion(1, "MOCK")])


@pytest.fixture
def run_folder(tmp_path, monkeypatch):
    """Point the freezer at a folder whose sidecar names ``builders``."""
    monkeypatch.setattr(freeze_snapshot, "RUN_DEST", tmp_path)

    def sidecar(*builders) -> None:
        revisions = [{"kind": "engine_upgrade", "builder": note} for note in builders]
        (tmp_path / "reference_outputs.csv.meta.json").write_text(
            json.dumps({"revisions": [{"kind": "MOCK"}, *revisions]})
        )

    return sidecar


def test_only_a_later_release_gets_the_three_reason_description(run_folder):
    assert freeze_snapshot.described_by_a_past_release()
    run_folder()
    assert freeze_snapshot.described_by_a_past_release()
    run_folder("MOCK an earlier form")
    assert freeze_snapshot.described_by_a_past_release()
    for note in freeze_snapshot.UPGRADE_BUILDERS:
        run_folder(builder_note(LATER_FOLDER), note)
        assert freeze_snapshot.described_by_a_past_release()
    run_folder(freeze_snapshot.UPGRADE_BUILDERS[-1], builder_note(LATER_FOLDER))
    assert not freeze_snapshot.described_by_a_past_release()


# --- What the paper says a release removed from scoring -------------------------------


@pytest.fixture(scope="module")
def published():
    return paper_results.PaperResults()


class LaterRelease(paper_results.PaperResults):
    """The paper's numbers with a MOCK last upgrade."""

    @property
    def last_engine_upgrade(self):
        return self.mock_upgrade


@pytest.fixture
def later_release(published):
    """The committed snapshot with a MOCK later upgrade that drops ``counts`` outputs,
    ``moved`` of them with a changed value."""

    def build(*counts, moved=0, ruled=True):
        view = copy.copy(published)
        view.__class__ = LaterRelease
        records = mock_exclusions(*counts)
        view.reference_exclusions = [*published.reference_exclusions, *records]
        view.mock_upgrade = SimpleNamespace(
            engine_version="MOCK.1",
            new_exclusion_count=len(records),
            partition={"new_exclusions": records[:moved]},
            revision={
                "provenance": {"decisions_sha256": "MOCK"} if ruled else {},
                "new_exclusions": records,
            },
        )
        return view

    return build


def test_the_paper_counts_each_reason_a_release_drops(later_release):
    view = later_release(3, 1, 2)
    assert view.engine_upgrade_new_exclusions_by_reason == {
        UNLISTED_INPUT: 3,
        ENGINE_DEFECT: 1,
        LATER_LAW: 2,
    }
    assert view.engine_upgrade_new_exclusion_sentence == (
        "The release excludes six outputs, whose values stayed the same. Of these, "
        "three depend on facts the prompts leave open, one rests on a defect that "
        "policyengine-us MOCK.1 still has and two rest on law or an official amount "
        "published after the reference freeze."
    )


@pytest.mark.parametrize(
    ("counts", "moved", "sentence"),
    [
        (
            (3, 0, 0),
            2,
            "The release excludes two outputs whose values changed and one whose "
            "values stayed the same. Their references depend on facts the prompts "
            "leave open.",
        ),
        (
            (1, 0, 0),
            0,
            "The release excludes one output, whose value stayed the same. Its "
            "reference depends on facts the prompt leaves open.",
        ),
        (
            (0, 2, 0),
            0,
            "The release excludes two outputs, whose values stayed the same. Their "
            "references rest on defects that policyengine-us MOCK.1 still has.",
        ),
        (
            (0, 0, 1),
            0,
            "The release excludes one output, whose value stayed the same. Its "
            "reference rests on law or an official amount published after the "
            "reference freeze.",
        ),
    ],
)
def test_one_reason_needs_no_breakdown(counts, moved, sentence, later_release):
    view = later_release(*counts, moved=moved)
    assert view.engine_upgrade_new_exclusion_sentence == sentence


def test_an_upgrade_that_applied_no_rulings_has_no_reasons(later_release):
    assert (
        later_release(2, 0, 0, ruled=False).engine_upgrade_new_exclusions_by_reason
        == {}
    )


def test_a_drop_the_record_lacks_is_refused(later_release):
    view = later_release(2, 1, 0)
    view.reference_exclusions = view.reference_exclusions[:-1]
    with pytest.raises(ValueError, match="lacks outputs the upgrade excluded"):
        _ = view.engine_upgrade_new_exclusions_by_reason


def test_later_law_is_a_states_amount_only_while_every_one_is(published, later_release):
    assert "a state published" in published.later_law_publication_phrase
    assert later_release(0, 0, 1).later_law_publication_phrase == (
        "law or an official amount published after the freeze"
    )


def test_the_paper_finds_a_later_releases_audit_by_its_sidecar(published):
    # The typed folders, then each later upgrade's that the published sidecar names.
    typed = paper_results.OCTOBER_UPGRADE_AUDITS
    named = [
        revision["builder"].split("/scripts/")[0]
        for revision in published.reference_revisions
        if revision["kind"] == "engine_upgrade"
    ]
    held = published.upgrade_audits
    assert held == (*typed, *(folder for folder in named if folder > typed[-1]))
    view = copy.copy(published)
    view.__dict__.pop("upgrade_audits", None)
    view.reference_revisions = [
        *published.reference_revisions,
        {"kind": "engine_upgrade", "builder": builder_note(LATER_FOLDER)},
    ]
    assert view.upgrade_audits == (*held, LATER_FOLDER)
    assert paper_results.sweep_timing_path(LATER_FOLDER) == (
        ROOT / LATER_FOLDER / "verification/sweep_timing.json"
    )
