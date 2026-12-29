"""What counts as the outside reader's approval of a release's files.

The reader is a model of another family (``READER``). It gets a folder of its own, the
packet, and runs as a job in it. The job's folder keeps what was started, how it ended
and the report it delivered, by attempt. An approval is worked out from those records
and from nothing that a person wrote:

- the job's last attempt counts, and no earlier one. It ran in the packet, with the
  reader's model, and ended with 0;
- the report is what that attempt delivered, byte for byte;
- its first line is ``APPROVED``, and nothing in it is a refusal: REQUEST_CHANGES at the
  start of a line or after a colon or a bar, in small letters or large, whatever marks
  or line ends stand between, as in "LISTS: __request_changes__". In the middle of a
  sentence it is only a word;
- it has a line of its own that says what was read, by its sha256 and by name
  (``reviewed_line``). A sha256 anywhere else in the text counts for nothing.

An hour or two after a job has ended, Subfleet moves its folder from ``JOBS`` into
``ARCHIVE``, where a manifest gives each file's place, its sha256 and the file that
holds it. A review counts the same from there, with every file held to that sha256. A
job that is put away twice has a second archive, JOB.2. Where a job is in several of
these places, its last attempt is the greatest that any names. That attempt's evidence
has to be whole in one of them, and the same wherever several have it. If Subfleet takes
the job's folder away while it is read, both places are read once more.

This guards against a mistake, an old file and evidence that nobody checked. Whoever can
rewrite the job's records or this module can also fake an approval; the kept packets,
reports and job records are there for that.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

READER = "gpt-6.3-astra"
APPROVED = "VERDICT: APPROVE"
JOBS = Path("~/.subfleet/jobs")
ARCHIVE = Path("~/.subfleet/archive")
JOB = re.compile(r"[0-9A-Za-z][0-9A-Za-z-]*")
_ATTEMPT = re.compile(r"a([1-9][0-9]*)")
#: What an attempt has to have left behind.
EVIDENCE = ("launch.json", "exit.json", "deliverable.md")
# A refusal at the start of a line or after a colon or a table's bar, with any label or
# none. The search takes the whole text, so the two may stand on different lines.
_REFUSED = re.compile(
    r"(?:^|[:|])[\W_]*REQUEST[\W_]+CHANGES(?:[\W_]|$)", re.MULTILINE | re.IGNORECASE
)


class ReviewError(ValueError):
    """Nothing shows that the outside reader approved this."""


class _Moved(Exception):
    """Something in the job's own folder went away before it was read."""


def reviewed_line(sha256: str, what: str) -> str:
    """The line that a report needs, as its brief asks for it."""
    return f"REVIEWED: {sha256} {what}"


def check_report(report: bytes, line: str, where: str) -> None:
    """The report approves, and says that it read what ``line`` names."""
    lines = report.decode().splitlines()
    text = "\n".join(lines)
    refused = _REFUSED.search(text)
    if lines[:1] != [APPROVED] or refused:
        found = "".join(lines[:1])
        if refused:  # With what its line says before it.
            found = text[text.rfind("\n", 0, refused.start()) + 1 : refused.end()]
        raise ReviewError(
            f"the outside reader hasn't approved: {where} has "
            f"{' '.join(found.split())[:90]!r}, and its first line has to be "
            f"{APPROVED!r}, with no other verdict"
        )
    said = [text for text in lines if text.startswith("REVIEWED:")]
    if said != [line]:
        raise ReviewError(
            f"{where} has to say once what it approves, as {line!r}, and has {said}"
        )


def _model(argv: object) -> list[str]:
    """The models that a job's command names."""
    words = argv if isinstance(argv, list) else []
    named = [
        b for a, b in zip(words, words[1:], strict=False) if a in ("-m", "--model")
    ]
    return named + [w[8:] for w in words if str(w).startswith("--model=")]


class _Job:
    """The files that a job left, in its folder and in the archive. It only reads."""

    def __init__(self, job: str):
        self.job, self.folder = job, JOBS.expanduser() / job
        # In each place that has the job, every path below the job's folder, with the
        # file that holds it and, in an archive, its sha256. A folder has None.
        self.held: list[dict[str, tuple[Path, str | None] | None]] = []
        if self.folder.is_dir():
            self.held.append(self._listed())
        archive = ARCHIVE.expanduser()
        for kept in (archive / job, *sorted(archive.glob(f"{job}.[0-9]*"))):
            if kept.is_dir():
                self.held.append(self._archived(kept))
        if not self.held:
            raise ReviewError(
                f"there is no job {job}, and none in Subfleet's archive. If Subfleet "
                "is putting it away just now, ask again in a few minutes"
            )
        tops = {path.partition("/")[0] for places in self.held for path in places}
        runs = [name for name in tops if _ATTEMPT.fullmatch(name)]
        if not runs:
            raise ReviewError(f"job {job} has no attempt")
        self.run = max(runs, key=lambda name: int(name[1:]))

    def _listed(self) -> dict[str, tuple[Path, str | None] | None]:
        """The places in the job's own folder, if that is still there afterwards."""
        try:
            places = {
                path.relative_to(self.folder).as_posix(): (
                    None if path.is_dir() else (path, None)
                )
                for path in self.folder.rglob("*")
            }
        except FileNotFoundError as error:
            raise _Moved(self.folder) from error
        if not self.folder.is_dir():
            raise _Moved(self.folder)
        return places

    def _archived(self, kept: Path) -> dict[str, tuple[Path, str | None] | None]:
        """The places that the archive's manifest names, once its form is known."""
        places: dict[str, tuple[Path, str | None] | None] = {}
        try:
            manifest = json.loads((kept / "manifest.json").read_bytes())
            schema = manifest["schema"]
            if type(schema) is not int or schema != 1:
                raise ValueError(f"schema {schema!r}")
            if manifest["job_id"] != self.job:
                raise ValueError(f"it is of job {manifest['job_id']!r}")
            for entry in manifest["trees"]["job"]["entries"]:
                place, held = entry["p"], None
                if place in places:
                    raise ValueError(f"it has {place!r} twice")
                if "store" in entry:
                    file = kept / "files" / Path(entry["store"]).name
                    held = file, str(entry["sha256"])
                places[place] = held
            for place in places:
                above = place.rpartition("/")[0]
                if above and places.get(above, "") is not None:
                    raise ValueError(f"it has {place!r} and no folder {above!r}")
        except (AttributeError, KeyError, OSError, TypeError, ValueError) as error:
            raise ReviewError(
                f"the archive of job {self.job} isn't in a form known here: {error!r}"
            ) from None
        return places

    def evidence(self) -> dict[str, bytes]:
        """What the last attempt left (``EVIDENCE``): whole in one place, and the same
        in every place that has it."""
        held = [
            {
                name: self._read(places, f"{self.run}/{name}")
                for name in EVIDENCE
                if places.get(f"{self.run}/{name}") is not None
            }
            for places in self.held
        ]
        lacks = [[name for name in EVIDENCE if name not in one] for one in held]
        if all(lacks):
            raise ReviewError(
                f"job {self.job}'s last attempt, {self.run}, has no {lacks[0][0]}"
            )
        for name in EVIDENCE:
            if len({one[name] for one in held if name in one}) > 1:
                raise ReviewError(
                    f"job {self.job} has another {self.run}/{name} in another place"
                )
        return held[lacks.index([])]

    def _read(self, places: dict, place: str) -> bytes:
        path, sha256 = places[place]
        try:
            raw = path.read_bytes()
        except OSError as error:
            if sha256 is None:
                raise _Moved(path) from error
            raise ReviewError(
                f"the archive of job {self.job} has lost its {place}"
            ) from error
        if sha256 is not None and hashlib.sha256(raw).hexdigest() != sha256:
            raise ReviewError(
                f"the archive of job {self.job} has another {place} than was put away"
            )
        return raw


def _last_attempt(job: str) -> tuple[str, dict[str, bytes]]:
    """The job's last attempt and what it left. Subfleet moves a finished job into its
    archive, so if its folder goes away meanwhile, this looks everywhere once more."""

    def look() -> tuple[str, dict[str, bytes]]:
        held = _Job(job)
        return held.run, held.evidence()

    try:
        return look()
    except _Moved:
        pass
    try:
        return look()
    except _Moved as gone:
        raise ReviewError(f"job {job} couldn't be read, twice: {gone}") from gone


def delivered(job: str, packet: Path) -> bytes:
    """The report that the job's last attempt delivered, once that ran in ``packet`` as
    the outside reader and ended well. It only reads."""
    run, left = _last_attempt(job)
    launch, ended = json.loads(left["launch.json"]), json.loads(left["exit.json"])
    code, signal = ended.get("rc"), ended.get("signal")
    if type(code) is not int or code != 0 or signal is not None:
        raise ReviewError(
            f"job {job}'s last attempt, {run}, ended with {code!r}"
            + (f" and signal {signal!r}" if signal is not None else "")
        )
    if Path(launch["cwd"]).resolve() != packet.resolve():
        raise ReviewError(
            f"job {job} ran in {launch['cwd']}: it isn't the review of {packet}"
        )
    models = _model(launch.get("argv"))
    if models != [READER]:
        raise ReviewError(f"job {job} ran {models}, and the outside reader is {READER}")
    return left["deliverable.md"]
