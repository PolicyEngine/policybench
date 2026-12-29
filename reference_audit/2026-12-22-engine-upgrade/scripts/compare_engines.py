"""Writes the comparison of two engines on every reading behind the accepted answers.

    compare_engines.py --record RECORD --engine VERSION --results ASKED GAVE
                       [--results ASKED GAVE ...] [--out FILE]

The accepted answers were worked out with one policyengine-us. Where the references come
from a later one, every reading behind the answers runs again on that. This script puts
the two engines' results beside each other and writes what the release's checks want to
see: ``verification/accepted_answers_check.json`` (policybench/accepted_engines.py).

RECORD is the record of accepted answers, and VERSION the later engine, such as 1.3.0.
ASKED and GAVE are what that engine was asked for and what it gave, as two files or as
two folders in which they have one name. ``--results`` can be there several times. The
older engine's results aren't named here: they are the lock's own files, and the runs
that ``locked_lists.json`` names beside them. That file also says which readings there
have to be, and with which corrections. All files that hold one reading have to agree on
it. One that adds no amount to the files before it isn't listed.

It starts no engine. Where a reading is missing it stops, and where an amount moved it
says which, and then it writes nothing.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

AUDIT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AUDIT.parents[1]))
from policybench.accepted_engines import (  # noqa: E402
    FILENAME,
    PREFIX,
    AcceptedEnginesError,
    compared,
    comparison_text,
    form_problems,
)
from policybench.engine_readings import (  # noqa: E402
    ReadingsError,
    Results,
    expected_readings,
    locked_runs,
)
from policybench.locked_lists import (  # noqa: E402
    LockError,
    Manifest,
    digest,
    read_lock,
    require_approved,
)
from policybench.release_facts import load_release_facts  # noqa: E402

FACTS = load_release_facts(AUDIT.parents[1] / "docs/claude56/release.json")


def pairs(asked: Path, gave: Path) -> list[tuple[Path, Path]]:
    """The result files that ``--results`` names."""
    if gave.is_file():
        return [(asked, gave)]
    found = []
    for result in sorted(gave.rglob("*.json.gz")):
        name = result.relative_to(gave)
        questions = [asked / name, asked / name.with_suffix("")]
        questions = [q for q in questions if q.is_file() and q != result]
        if len(questions) != 1:
            raise ReadingsError(f"{result} has {len(questions)} files that it answers")
        found.append((questions[0], result))
    if not found:
        raise ReadingsError(f"{gave} has no result")
    return found


def from_home(path: Path) -> str:
    return f"~/{path.resolve().relative_to(Path.home().resolve())}"


def needed(files: list[tuple[Path, Path]], results: Results) -> list[dict]:
    """The files that give an amount which none before them gives. ``results`` takes
    them all, and stops at two that disagree, before any is left out."""
    entries = []
    for asked, gave in files:
        raw = asked.read_bytes(), gave.read_bytes()
        if results.add((from_home(gave), *raw)):
            entries.append(
                {
                    "asked": from_home(asked),
                    "asked_sha256": digest(raw[0]),
                    "gave": from_home(gave),
                    "gave_sha256": digest(raw[1]),
                }
            )
    return entries


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--record", type=Path, required=True)
    parser.add_argument("--engine", required=True, metavar="VERSION")
    parser.add_argument(
        "--results",
        nargs=2,
        action="append",
        type=Path,
        required=True,
        metavar=("ASKED", "GAVE"),
    )
    parser.add_argument("--audit", type=Path, default=AUDIT)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        lock, raw = read_lock(args.audit), args.record.read_bytes()
        require_approved(lock, rehearsal=FACTS.rehearsal)
        manifest = Manifest(lock)
        runs = locked_runs(manifest)
        wanted = expected_readings(manifest, digest(raw), runs)
        found = [pair for asked, gave in args.results for pair in pairs(asked, gave)]
        files = needed(found, Results(args.engine, wanted, runs))
        check, moves, _ = compared(
            lock, raw, f"{PREFIX}{args.engine}", files, rehearsal=FACTS.rehearsal
        )
    except (LockError, ReadingsError) as error:
        raise SystemExit(f"nothing written: {error}") from None
    for (household, reading), output, before, after in moves[:20]:
        print(f"{household} {reading} {output}: {before!r} is now {after!r}")
    problems = form_problems(check, rehearsal=FACTS.rehearsal)
    if problems:
        raise SystemExit(
            f"nothing written: {'; '.join(problems)} ({len(moves)} amounts)"
        )
    out = args.out or args.audit / FILENAME
    out.parent.mkdir(parents=True, exist_ok=True)
    text = comparison_text(check)
    out.write_text(text)
    print(
        f"{out}: {len(wanted)} readings, {check['amounts']} amounts, the same on "
        f"{check['worked_out_with']} and {check['run_again_on']}; sha256 "
        f"{digest(text.encode())}"
    )


if __name__ == "__main__":
    try:
        main()
    except AcceptedEnginesError as error:
        raise SystemExit(str(error)) from None
