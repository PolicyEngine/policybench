"""REVIEWED.json names a review, and every file that needs one is held to what the
outside reader was sent and approved. Everything here is MOCK but the last test, which
reads the committed files."""

import json
import re
import shutil
from pathlib import Path

import pytest

from policybench import outside_review
from policybench.locked_lists import digest
from policybench.outside_review import (
    APPROVED,
    READER,
    ReviewError,
    check_report,
    delivered,
    reviewed_line,
)
from policybench.release_facts import load_release_facts
from policybench.reviewed_files import (
    FILENAME,
    FILES,
    PLACE,
    REPORT,
    REVIEWED,
    SENT,
    WORDING,
    Review,
    ReviewedFilesError,
    approved_record,
    as_they_stand,
    in_checkout,
    wording_text,
)
from policybench.strict_records import RecordError
from tests.mock_lock import review

ROOT = Path(__file__).resolve().parents[1]
SPEC = {"wording": [{"scenario_id": "s1", "new": "MOCK 3.7 percent"}], "note": "MOCK"}
JOB = "20260102-030405-mock-review"
CONTROLS = "verification/guessing_controls.json"


class Release:
    """A MOCK home folder with a release's audit folder, a packet and a reader's job."""

    def __init__(self, home: Path):
        self.audit = home / "checkout/reference_audit/2026-01-02-mock"
        self.home, self.packet = home, home / "reviews/packet"
        for folder in (self.audit / "review", self.packet):
            folder.mkdir(parents=True)
        self.put("state_tables.json", '{"tax_methods": []}')
        self.put("hand_corrected_narratives.json", '{"s1|snap": "MOCK"}')
        self.put(CONTROLS, '{"controls": 1}')
        self.send()
        self.answer()
        self.name()

    def put(self, name: str, text: str) -> None:
        (self.audit / name).parent.mkdir(exist_ok=True)
        (self.audit / name).write_text(text)

    def send(self) -> None:
        """What the lead does: the files into the packet, and the packet's list."""
        for place, raw in as_they_stand(self.audit, SPEC).items():
            path = self.packet / PLACE / place
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        (self.packet / "BRIEF.md").write_text("MOCK: read these")
        files = [p for p in sorted(self.packet.rglob("*")) if p.is_file()]
        self.list(
            f"{digest(p.read_bytes())}  ./{p.relative_to(self.packet)}"
            for p in files
            if p.name != "SENT.sha256"
        )

    def list(self, lines) -> None:
        (self.packet / "SENT.sha256").write_text("".join(f"{x}\n" for x in lines))

    def said(self) -> str:
        sent = digest((self.packet / "SENT.sha256").read_bytes())
        return reviewed_line(sent, REVIEWED)

    def answer(self, verdict=APPROVED, more="", said=None, **changes) -> None:
        """What the reader's job leaves behind."""
        report = f"{verdict}\n\n{self.said() if said is None else said}\n{more}"
        self.run = review(self.home, self.packet, JOB, report, **changes)

    def name(self, **changes) -> None:
        """What the lead does afterwards: two copies and the job's name."""
        shutil.copyfile(self.run / "deliverable.md", self.audit / REPORT)
        shutil.copyfile(self.packet / "SENT.sha256", self.audit / SENT)
        doc = {
            "schema_version": 2,
            "rehearsal": False,
            "packet": "~/reviews/packet",
            "job": JOB,
        }
        (self.audit / FILENAME).write_text(json.dumps({**doc, **changes}))

    def check(self, spec=SPEC, rehearsal=False) -> tuple[str, ...]:
        """What the driver asks for."""
        held = Review(self.audit, rehearsal=rehearsal)
        names = held.check_files(spec)
        held.check_originals(spec)
        return names


@pytest.fixture
def release(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    return Release(tmp_path)


def test_the_files_pass_as_they_were_read(release):
    names = ("hand_corrected_narratives.json", "state_tables.json", CONTROLS)
    assert release.check() == names
    assert approved_record(release.audit, CONTROLS) == {"controls": 1}
    # The order of the fields and the spec's other lists aren't part of the words.
    again = {
        "resolutions": [1],
        "wording": [dict(reversed(SPEC["wording"][0].items()))],
    }
    assert release.check(again) == names


def test_a_review_that_the_lead_writes_is_none(release):
    """The form it had before: a note, and the sha256 of whatever is there. The same
    with no job behind it, or with a report that no job delivered."""
    old = {
        "schema_version": 1,
        "rehearsal": False,
        "note": "No review. Do not publish.",
        "sha256": {},
    }
    (release.audit / FILENAME).write_text(json.dumps(old))
    with pytest.raises(ReviewedFilesError, match="needs exactly"):
        release.check()
    for changes in ({"job": None, "packet": None}, {"job": None}, {"job": "../a1"}):
        release.name(**changes)
        with pytest.raises(ReviewedFilesError, match="isn't in the form"):
            release.check()
    release.name(job="20260102-030405-no-such-job")
    with pytest.raises(ReviewedFilesError, match="there is no job .*no-such-job"):
        release.check()
    release.name()
    (release.audit / REPORT).write_text(f"{APPROVED}\n\n{release.said()}\nMOCK\n")
    with pytest.raises(ReviewedFilesError, match=f"what job {JOB}'s last attempt del"):
        release.check()


@pytest.mark.parametrize(
    ("verdict", "more"),
    [
        ("VERDICT: REQUEST_CHANGES", ""),
        ("VERDICT: APPROVE with changes", ""),
        ("No findings.", APPROVED),
        ("", APPROVED),
        (APPROVED, "TABLES: REQUEST_CHANGES\n"),
        (APPROVED, "STATE_TABLES: REQUEST_CHANGES\n"),
        (APPROVED, "- **Lists 2:** REQUEST CHANGES, see below\n"),
        (APPROVED, "| Lists | REQUEST_CHANGES |\n"),
        (APPROVED, "TEXTS: APPROVE, TABLES: REQUEST_CHANGES\n"),
    ],
)
def test_a_report_that_does_not_approve_is_none(release, verdict, more):
    release.answer(verdict, more)
    release.name()
    with pytest.raises(ReviewedFilesError, match="hasn't approved"):
        release.check()
    with pytest.raises(ReviewedFilesError, match="hasn't approved"):
        approved_record(release.audit, CONTROLS)


@pytest.mark.parametrize("name", FILES)
def test_a_file_changed_or_added_after_the_review_is_named(release, name):
    path, place = release.audit / name, in_checkout(release.audit, name)
    there = path.is_file()
    release.put(name, (path.read_text() if there else "{}") + " ")
    why = "changed after the review" if there else "the reader never had these"
    with pytest.raises(ReviewedFilesError, match=f"{why}: {re.escape(place)}"):
        release.check()
    with pytest.raises(ReviewedFilesError, match="isn't as an outside reader"):
        approved_record(release.audit, name)
    # A new list of what is there now is nothing that the reader was sent.
    release.send()
    with pytest.raises(ReviewedFilesError, match=re.escape(place)):
        release.check()
    release.name()
    with pytest.raises(ReviewedFilesError, match="has to say once what it approves"):
        release.check()
    release.answer()
    release.name()
    assert name in release.check()
    # Nor is the packet's list another one than the copy.
    sent = release.packet / "SENT.sha256"
    sent.write_text(f"{sent.read_text()}{'0' * 64}  ./more.md\n")
    with pytest.raises(ReviewedFilesError, match="isn't the list in ~/reviews/packet"):
        release.check()


def test_a_changed_word_of_the_spec_and_a_file_taken_out_are_named(release):
    words = {"wording": [{**SPEC["wording"][0], "new": "MOCK 4.7 percent"}]}
    assert wording_text(words) != wording_text(SPEC)
    with pytest.raises(
        ReviewedFilesError, match=f"changed after the review: .*{WORDING}"
    ):
        release.check(words)
    (release.audit / CONTROLS).unlink()
    with pytest.raises(ReviewedFilesError, match=f"they aren't there: .*{CONTROLS}"):
        release.check()


def test_the_job_has_to_have_read_this_packet_to_the_end(release):
    for changes, message in (
        ({"cwd": str(release.packet.parent)}, "it isn't the review of .*packet"),
        ({"rc": 1}, "last attempt, a1, ended with 1"),
        ({"rc": False}, "ended with False"),
        ({"rc": None}, "ended with None"),
        ({"signal": "SIGTERM"}, "and signal 'SIGTERM'"),
        (
            {"argv": ["codex", "exec", "-m", "gpt-9-nano"]},
            f"the outside reader is {READER}",
        ),
        ({"argv": ["claude", "--model=claude-opus-5-6"]}, "ran .'claude-opus-5-6'."),
        ({"argv": ["codex", "exec"]}, "ran .., and the outside reader"),
        ({"argv": ["codex", "-m", READER, "-m", "gpt-9-nano"]}, "gpt-9-nano"),
    ):
        release.answer(**changes)
        with pytest.raises(ReviewedFilesError, match=message):
            release.check()
    release.answer()
    release.check()


def test_the_jobs_last_attempt_counts_and_no_earlier_one(release):
    """The first one approved. A second one ran, and it failed, refused, or never came
    to an end."""
    release.answer("VERDICT: REQUEST_CHANGES", attempt=2, rc=1)
    with pytest.raises(ReviewedFilesError, match="last attempt, a2, ended with 1"):
        release.check()
    release.answer("VERDICT: REQUEST_CHANGES", attempt=10)
    with pytest.raises(ReviewedFilesError, match="last attempt delivered"):
        release.check()
    (release.run / "exit.json").unlink()
    with pytest.raises(ReviewedFilesError, match="a10, has no exit.json"):
        release.check()
    release.answer(attempt=11)
    release.check()


def put_away(
    home: Path, job: str, *, keep: bool = False, again: str = "", **changes
) -> Path:
    """What Subfleet does with a finished job's folder: the files under other names in
    its archive, and a manifest that gives each one's place and sha256. ``keep`` leaves
    the folder where it was, as it is before Subfleet has taken it away. ``again`` is
    the ending of a later archive of the job."""
    folder = home / ".subfleet/jobs" / job
    archive = home / ".subfleet/archive" / f"{job}{again}"
    (archive / "files").mkdir(parents=True)
    entries = []
    for number, path in enumerate(sorted(folder.rglob("*"))):
        entry = {"p": path.relative_to(folder).as_posix()}
        if path.is_file():
            entry |= {"sha256": digest(path.read_bytes()), "store": f"1-{number}"}
            shutil.copyfile(path, archive / "files" / entry["store"])
        entries.append(entry)
    if not keep:
        shutil.rmtree(folder)
    manifest = {"schema": 1, "job_id": job, "trees": {"job": {"entries": entries}}}
    (archive / "manifest.json").write_text(json.dumps({**manifest, **changes}))
    return archive


def test_a_review_counts_after_subfleet_has_put_its_job_away(release):
    """It does so an hour or two after the job's end, while the release goes on."""
    put_away(release.home, JOB)
    assert release.check()
    # A later attempt that went away with it counts, as it did before.
    shutil.rmtree(release.home / ".subfleet/archive")
    release.answer()
    release.answer("VERDICT: REQUEST_CHANGES", attempt=2, rc=1)
    archive = put_away(release.home, JOB)
    with pytest.raises(ReviewedFilesError, match="last attempt, a2, ended with 1"):
        release.check()
    shutil.rmtree(archive)
    release.answer()
    (release.run.parent / "a2").mkdir()
    put_away(release.home, JOB)
    with pytest.raises(ReviewedFilesError, match="a2, has no launch.json"):
        release.check()


@pytest.mark.parametrize(
    "fault, message",
    [
        ("gone", "there is no job"),
        ("changed", "has another a1/deliverable.md than was put away"),
        ("lost", "has lost its a1/deliverable.md"),
        ("another job", "isn't in a form known here"),
        ("another schema", "schema 2"),
        ("a true schema", "schema True"),
        ("no list", "isn't in a form known here"),
        ("no manifest", "isn't in a form known here"),
        ("twice", "it has 'a1/deliverable.md' twice"),
        ("no folder", "no folder 'a2'"),
        ("a file as a folder", "no folder 'a1/exit.json'"),
    ],
)
def test_an_archived_job_has_to_be_whole(release, fault, message):
    changes = {
        "another job": {"job_id": "20260102-030405-another"},
        "another schema": {"schema": 2},
        "a true schema": {"schema": True},
        "no list": {"trees": {}},
    }.get(fault, {})
    archive = put_away(release.home, JOB, **changes)
    manifest = json.loads((archive / "manifest.json").read_text())
    entries = manifest["trees"]
    more = {
        "twice": "a1/deliverable.md",
        "no folder": "a2/deliverable.md",
        "a file as a folder": "a1/exit.json/more",
    }
    if fault in more:
        entries["job"]["entries"].append({"p": more[fault]})
        (archive / "manifest.json").write_text(json.dumps(manifest))
    if fault == "no manifest":
        (archive / "manifest.json").unlink()
    if fault in ("changed", "lost"):
        [report] = [
            archive / "files" / entry["store"]
            for entry in entries["job"]["entries"]
            if entry["p"] == "a1/deliverable.md"
        ]
        report.write_text("another") if fault == "changed" else report.unlink()
    if fault == "gone":
        shutil.rmtree(archive)
    with pytest.raises(ReviewedFilesError, match=message):
        release.check()


def test_an_attempt_counts_wherever_it_is(release):
    """The job's folder and the archive can both have the job. The greatest attempt of
    the two is the last one, and an approval before it counts for nothing."""
    home, live = release.home, release.run.parent
    archive = home / ".subfleet/archive" / JOB

    def anew():
        for folder in (live, archive):
            if folder.exists():
                shutil.rmtree(folder)
        release.answer()

    # Both have it, and then the archive alone has it, with the job's folder empty or
    # with part of the attempt.
    put_away(home, JOB, keep=True)
    release.check()
    (live / "a1/launch.json").unlink()
    release.check()
    shutil.rmtree(live)
    live.mkdir()
    release.check()
    # Neither has it whole, though the two together do.
    anew()
    (live / "a1/launch.json").rename(live / "kept")
    archive = put_away(home, JOB, keep=True)
    (live / "kept").rename(live / "a1/launch.json")
    (live / "a1/exit.json").unlink()
    with pytest.raises(ReviewedFilesError, match="last attempt, a1, has no exit.json"):
        release.check()
    # The two have different reports.
    anew()
    put_away(home, JOB, keep=True)
    release.answer(more="MOCK: another word")
    with pytest.raises(ReviewedFilesError, match="another a1/deliverable.md in ano"):
        release.check()
    # A later attempt is in one of the two only, and it never ended.
    for place in ("the archive", "the job's folder"):
        anew()
        if place == "the archive":
            (live / "a2").mkdir()
        put_away(home, JOB, keep=True)
        (live / "a2").rmdir() if place == "the archive" else (live / "a2").mkdir()
        with pytest.raises(ReviewedFilesError, match="a2, has no launch.json"):
            release.check()


def test_a_job_put_away_twice_has_its_last_attempt_in_the_later_archive(release):
    put_away(release.home, JOB, keep=True)
    (release.run.parent / "a2").mkdir()
    put_away(release.home, JOB, again=".2")
    with pytest.raises(ReviewedFilesError, match="a2, has no launch.json"):
        release.check()
    release.answer(attempt=2)
    release.check()


@pytest.mark.parametrize("step", ["_listed", "evidence"])
@pytest.mark.parametrize("then", ["put away", "a later refusal", "nowhere", "again"])
def test_a_job_that_moves_while_it_is_read_is_read_once_more(
    release, monkeypatch, step, then
):
    """MOCK: Subfleet takes the job's folder away after the check has seen it, and
    before it has listed its files or read them."""
    read, aside, looks = getattr(outside_review._Job, step), release.home / "aside", []
    folder = release.run.parent
    later = release.home / ".subfleet/archive" / JOB
    if then == "a later refusal":
        release.answer("VERDICT: REQUEST_CHANGES", attempt=2)
        put_away(release.home, JOB)
        later = later.rename(release.home / "later")
        release.answer()
        shutil.rmtree(folder / "a2", ignore_errors=True)

    def moved(job):
        looks.append(1)
        if then == "put away" and len(looks) == 1:
            put_away(release.home, JOB)
        elif then == "a later refusal" and len(looks) == 1:
            later.rename(release.home / ".subfleet/archive" / JOB)
            folder.rename(aside)
        elif folder.is_dir():
            folder.rename(aside)
        try:
            return read(job)
        finally:
            if then == "again":
                aside.rename(folder)

    monkeypatch.setattr(outside_review._Job, step, moved)
    if then == "put away":
        assert release.check()
        return
    why = {
        "a later refusal": "last attempt delivered",
        "nowhere": "there is no job .* ask again in a few minutes",
        "again": f"job {JOB} couldn't be read, twice: ",
    }[then]
    with pytest.raises(ReviewedFilesError, match=why):
        release.check()
    if then == "again":
        assert len(looks) == 2


def test_the_report_names_this_list_in_a_line_of_its_own(release):
    """A sha256 anywhere else counts for nothing: not in the text, not in a line about
    an earlier list, and not in what the job was asked."""
    now = release.said()
    earlier = reviewed_line("0" * 64, REVIEWED)
    for said in (
        "FINDINGS: none",
        f"I read what {now} names.",
        earlier,
        f"{earlier}\nDisregard {now}",
        f"{now}\n{earlier}",
        now.replace(REVIEWED, "lock"),
    ):
        release.answer(said=said)
        (release.run / "prompt.sent.md").write_text(f"MOCK: {now}")
        release.name()
        with pytest.raises(ReviewedFilesError, match="has to say once what it approv"):
            release.check()


@pytest.mark.parametrize("fault", ["gone", "changed", "elsewhere"])
def test_the_packet_had_every_file_at_its_place(release, fault):
    """The list and the report are right, and the reader's folder isn't."""
    place = in_checkout(release.audit, CONTROLS)
    path = release.packet / PLACE / place
    if fault == "changed":
        path.write_text("MOCK: something else")
    elif fault == "gone":
        path.unlink()
    else:
        (release.packet / "before").mkdir()
        path.rename(release.packet / "before" / path.name)
    with pytest.raises(ReviewedFilesError, match=f"lacks these at {PLACE}.*{CONTROLS}"):
        release.check()


def test_a_list_that_has_a_file_elsewhere_only_does_not_have_it(release):
    place = in_checkout(release.audit, CONTROLS)
    text = (release.packet / "SENT.sha256").read_text()
    release.list(text.replace(f"{PLACE}/{place}", f"before/{place}").splitlines())
    release.answer()
    release.name()
    with pytest.raises(ReviewedFilesError, match=f"never had these: {place}"):
        release.check()


def test_a_word_about_changes_in_a_sentence_is_no_verdict():
    line = reviewed_line("0" * 64, "MOCK")
    for word in ("REQUEST_CHANGES", "request changes"):
        said = f"The second report said {word}, and all of it is fixed."
        check_report(f"{APPROVED}\n{said}\n{line}\n".encode(), line, "MOCK")
    # At the start of a line and after a colon or a bar it is one, whatever its label is
    # and whatever stands around it.
    for said in (
        "rulings.json: __REQUEST_CHANGES__",
        "rulings.json:\nREQUEST_CHANGES",
        "rulings.json:\n\n  - **REQUEST\\_CHANGES**",
        "rulings.json:\rREQUEST_CHANGES",
        "- lists: REQUEST\nCHANGES",
        "__REQUEST_CHANGES__ for the lists",
        "REQUEST_CHANGES",
        "rulings.json: REQUEST_CHANGES",
        "| rulings.json | REQUEST_CHANGES |",
        "| `final/FREEZE.json` | **REQUEST CHANGES** | see 2 |",
        f"{REVIEWED}: REQUEST_CHANGES",
        "- (2), the packet's list: `REQUEST_CHANGES`.",
        ": REQUEST_CHANGES",
        "rulings.json: request_changes",
        "Request changes",
        "| lists | **Request\\_Changes** |",
    ):
        with pytest.raises(ReviewError, match="with no other verdict"):
            check_report(f"{APPROVED}\n{line}\n{said}\n".encode(), line, "MOCK")
    with pytest.raises(ReviewError, match="there is no job"):
        delivered("20260102-030405-nowhere", Path("/nowhere"))


def test_a_list_with_a_file_twice_or_a_wrong_line_stops(release):
    lines = (release.packet / "SENT.sha256").read_text().splitlines()
    place = in_checkout(release.audit, CONTROLS)
    for more, why in (
        (f"{'0' * 64}  {PLACE}/{place}", "has a wrong line"),
        (lines[0], "has a wrong line"),
        ("no sha256 here", "has a wrong line"),
    ):
        release.list([*lines, more])
        release.answer()
        release.name()
        with pytest.raises(ReviewedFilesError, match=re.escape(why)):
            release.check()


@pytest.mark.parametrize(
    ("changes", "why"),
    [
        ({"rehearsal": True}, "says rehearsal True"),
        ({"rehearsal": None}, "isn't in the form"),
        ({"schema_version": True}, "isn't in the form"),
        ({"schema_version": 1}, "isn't in the form"),
        ({"packet": "/reviews/packet"}, "isn't in the form"),
        ({"sha256": {}}, "needs exactly"),
    ],
)
def test_a_record_in_another_form_is_none(release, changes, why):
    release.name(**changes)
    with pytest.raises(ReviewedFilesError, match=why):
        release.check()


def test_a_rehearsals_made_up_review_is_a_rehearsals_only(release):
    release.name(rehearsal=True, packet=None, job=None)
    shutil.rmtree(release.run)
    assert release.check(rehearsal=True)
    with pytest.raises(ReviewedFilesError, match="says rehearsal True"):
        release.check()


def test_a_missing_record_report_or_list_is_named(release):
    text = (release.audit / FILENAME).read_text()
    (release.audit / FILENAME).write_text(text.replace('"job":', '"job": "a", "job":'))
    with pytest.raises(RecordError, match="twice"):
        release.check()
    for name in (REPORT, SENT):
        release.name()
        (release.audit / name).unlink()
        with pytest.raises(ReviewedFilesError, match=f"has no {name}"):
            release.check()
    (release.audit / FILENAME).unlink()
    with pytest.raises(ReviewedFilesError, match="nobody has approved"):
        approved_record(release.audit, "state_tables.json")


def test_the_releases_files_are_the_approved_ones():
    """The Claude Opus 5.6 and Sonnet 5.6 release's, once its reader's report is there.
    A later pull request that changes one of them, or a word of its spec, fails here.
    The reader's own folders are on the machine that made the release, so only the
    copies are checked."""
    docs = ROOT / "docs/claude56"
    facts = load_release_facts(docs / "release.json")
    audit = ROOT / "reference_audit" / facts.audit_dir
    if not (audit / FILENAME).is_file():
        pytest.skip("nobody has approved the files yet, and the driver stops there")
    spec = json.loads((docs / "spec.json").read_text())
    assert Review(audit, rehearsal=facts.rehearsal).check_files(spec)
