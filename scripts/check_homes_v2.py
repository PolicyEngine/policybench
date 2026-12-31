"""Check both sets of a finished draw against the calculator, outside git.

What it saves names the secret homes, so it goes to secret/check."""

import argparse
import json
import os
import traceback
from decimal import Decimal
from pathlib import Path

from policybench import answers_v2, calculator_tool_v2, calculator_v2, study_v2

if __package__:
    from . import draw_homes_v2 as draw
else:
    import draw_homes_v2 as draw


def compare(h, names, key):
    asked = answers_v2.asked(h, names)
    reply = calculator_v2.calculate(calculator_v2.arguments(h, names))
    if "error" in reply:
        return dict(error=reply["error"])
    actual = {}
    for name, entry in reply["answers"].items():
        if "value" in entry:
            actual[name] = entry["value"]
        for person, value in entry.get("people", {}).items():
            actual[f"{person.lower()}_{name}"] = value

    compared = asked.keys() & key.keys() & actual.keys()
    differences = []
    for q in sorted(asked.keys() | key.keys() | actual.keys()):
        if q in compared:
            if asked[q][0].kind == "money":
                delta = Decimal(str(key[q])) - Decimal(str(actual[q]))
                if abs(delta) < Decimal(".005"):
                    continue
            elif key[q] == actual[q]:
                continue
        differences.append(dict(question=q, key=key.get(q), calculator=actual.get(q)))
    return dict(compared=len(compared), differences=differences)


def resume(root, path):
    settings = {
        "inputs": [
            draw.digest(root / label / file)
            for label in draw.SETS
            for file in ("homes.json", "key.json")
        ],
        "program": [draw.digest(Path(__file__)), draw.code_digest()],
        "calculator": calculator_tool_v2.identity(),
    }
    stamp = path.with_name("settings.json")
    if not stamp.exists() and not path.exists():
        draw.write(stamp, json.dumps(settings))
        return {}
    if not stamp.exists() or json.loads(stamp.read_text()) != settings:
        raise SystemExit("The homes, key, program or engine changed.")
    if not path.exists():
        return {}
    saved = path.read_bytes()
    whole = saved.rfind(b"\n") + 1
    if whole < len(saved):
        os.truncate(path, whole)
    rows = map(json.loads, saved[:whole].splitlines())
    return {(row["set"], row["id"]): row for row in rows}


def check(root):
    folder = root / "secret" / "check"
    folder.mkdir(exist_ok=True)
    if folder.is_symlink() or folder.stat().st_mode & 0o077:
        raise SystemExit("Expected a private check directory.")
    path = folder / "homes.jsonl"
    done = resume(root, path)
    sizes = json.loads((root / draw.WORK / draw.DONE).read_text())
    # The study's header has the same words for its calculator.
    counts = {"calculator": calculator_tool_v2.identity()}
    with path.open("a") as log:
        for label in draw.SETS:
            homes = study_v2.questions(root / label / "homes.json")
            rows = json.loads((root / label / "key.json").read_text())["homes"]
            keys = {row["id"]: row["answers"] for row in rows}
            if (
                keys.keys() != homes.keys()
                or not len(keys) == len(rows) == sizes[label]
            ):
                raise SystemExit("The key and draw list different homes.")
            compared = differences = failed = errors = 0
            for i, question in homes.items():
                row = done.get((label, i))
                if row is None or "error" in row:
                    row = dict(set=label, id=i)
                    try:
                        row.update(compare(*question, keys[i]))
                    except Exception:
                        row["error"] = traceback.format_exc()
                    log.write(json.dumps(row) + "\n")
                    log.flush()
                if "error" in row:
                    errors += 1
                else:
                    compared += row["compared"]
                    differences += len(row["differences"])
                    failed += bool(row["differences"])
            counts[label] = dict(
                homes=len(homes) - errors,
                answers=compared,
                differing_homes=failed,
                differing_answers=differences,
                errors=errors,
            )
    return counts


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    root = draw.outside_git(parser.parse_args(argv).output, parser)
    try:
        with draw.private():
            counts = check(root)
    except (Exception, KeyboardInterrupt):
        raise SystemExit("Could not check the draw.") from None
    print(json.dumps(counts))
    return int(
        any(counts[s]["errors"] or counts[s]["differing_homes"] for s in draw.SETS)
    )


if __name__ == "__main__":
    raise SystemExit(main())
