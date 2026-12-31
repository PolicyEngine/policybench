import json
import sys
from dataclasses import replace
from unittest.mock import Mock

import pytest

from policybench import answers_v2, calculator_tool_v2, calculator_v2
from policybench.run_v2 import to_entry
from scripts import check_homes_v2 as check
from tests.test_calculator_v2 import two_returns
from tests.test_question_v2 import mother_and_baby, parent_and_child

NAMES = {"b": "Leila", "a": "Rosa"}
LOG = "secret/check/homes.jsonl"


def draw(root, real=False):
    replies, sizes = [], {}
    for label, make in zip(check.draw.SETS, (two_returns, mother_and_baby)):
        folder = root / label
        folder.mkdir()
        h = make()
        entry = to_entry(h, NAMES)
        homes = [] if real and label == "public" else [entry]
        rows = []
        if real and homes:
            key = answers_v2.key(h, NAMES, strict=False)
        else:
            key, reply = {}, {}
            for q, (answer, person, _) in answers_v2.asked(h, NAMES).items():
                key[q] = 0 if answer.kind == "bool" else 123.4500
                if person:
                    people = reply.setdefault(answer.name, {"people": {}})["people"]
                    people[NAMES[person]] = key[q]
                else:
                    reply[answer.name] = {"value": key[q]}
            replies.append({"answers": reply})
        if homes:
            rows.append(dict(id=h.id, answers=key))
        sizes[label] = len(homes)
        (folder / "homes.json").write_text(json.dumps(homes))
        (folder / "key.json").write_text(json.dumps(dict(homes=rows)))
    (root / check.draw.WORK).mkdir()
    (root / check.draw.WORK / check.draw.DONE).write_text(json.dumps(sizes))
    return replies


def results(root):
    return list(map(json.loads, (root / LOG).read_text().splitlines()))


def test_engine(tmp_path):
    draw(tmp_path, real=True)
    assert check.main([str(tmp_path)]) == 0
    (row,) = results(tmp_path)
    assert row["compared"] == len(answers_v2.asked(mother_and_baby(), NAMES))
    assert row["differences"] == []
    folder = (tmp_path / LOG).parent
    for path in [folder, *folder.iterdir()]:
        assert not path.stat().st_mode & 0o077


@pytest.mark.parametrize("make", [two_returns, mother_and_baby, parent_and_child])
def test_form(make):
    h = make()
    if make == two_returns:
        own = "tax_unit", ("b",), "state_withheld_income_tax"
        h = replace(h, facts=h.facts | {own: replace(h.facts[own], value=700)})
    form = calculator_v2.arguments(h, NAMES)
    first, second = form["people"]
    assert [first["name"], second["name"]] == ["Rosa", "Leila"]
    if make == two_returns:
        returns = form["home"]["returns"]
        assert [r["members"] for r in returns] == [["Rosa"], ["Leila"]]
        assert [r["state_withheld_income_tax"] for r in returns] == [0, 700]
    elif make == mother_and_baby:
        assert second["age"] == 0
    else:
        assert second["plan_holder"] == "Rosa"
    calculator_v2.read(form)


def test_differences(tmp_path, monkeypatch, capsys):
    replies = draw(tmp_path)
    answers = replies[1]["answers"]
    answers["snap"]["value"] = 123.4600
    answers["ssi"]["value"] = 123.4549
    answers["payroll_tax"]["value"] = 123.4550
    answers["medicaid"]["people"]["Rosa"] = 1
    del answers["medicare"]["people"]["Leila"]
    answers["extra"] = {"value": 987.6500}
    monkeypatch.setattr(calculator_v2, "calculate", Mock(side_effect=replies))
    assert check.main([str(tmp_path)]) == 1
    public, secret = results(tmp_path)
    assert public["differences"] == []
    assert {
        d["question"]: (d["key"], d["calculator"]) for d in secret["differences"]
    } == {
        "snap": (123.4500, 123.4600),
        "payroll_tax": (123.4500, 123.4550),
        "rosa_medicaid": (0, 1),
        "leila_medicare": (0, None),
        "extra": (None, 987.6500),
    }
    out, err = capsys.readouterr()
    assert not err
    assert json.loads(out)["secret"] == dict(
        homes=1,
        answers=len(answers_v2.asked(mother_and_baby(), NAMES)) - 1,
        differing_homes=1,
        differing_answers=5,
        errors=0,
    )


@pytest.mark.parametrize("partial", [False, True])
def test_resume(tmp_path, monkeypatch, partial):
    first, second = draw(tmp_path)
    calculate = Mock(side_effect=[first, KeyboardInterrupt, second])
    monkeypatch.setattr(calculator_v2, "calculate", calculate)
    args = [str(tmp_path)]
    with pytest.raises(SystemExit, match="Could not check"):
        check.main(args)
    assert len(results(tmp_path)) == 1
    if partial:
        with (tmp_path / LOG).open("ab") as log:
            log.write(b'{"set":"sec')
    assert check.main(args) == check.main(args) == 0
    assert calculate.call_count == 3
    assert [r["set"] for r in results(tmp_path)] == ["public", "secret"]


def test_unfinished(tmp_path, monkeypatch):
    monkeypatch.setattr(calculator_v2, "calculate", Mock(side_effect=draw(tmp_path)))
    sizes = tmp_path / check.draw.WORK / check.draw.DONE
    sizes.write_text(json.dumps(dict(public=1, secret=2)))
    with pytest.raises(SystemExit, match="different homes"):
        check.main([str(tmp_path)])
    sizes.unlink()
    with pytest.raises(SystemExit, match="Could not check"):
        check.main([str(tmp_path)])


@pytest.mark.parametrize("change", ["homes.json", "key.json", "engine", "program"])
def test_changed(tmp_path, monkeypatch, change):
    calculate = Mock(side_effect=draw(tmp_path))
    monkeypatch.setattr(calculator_v2, "calculate", calculate)
    args = [str(tmp_path)]
    assert check.main(args) == 0
    if change == "engine":
        monkeypatch.setattr(calculator_tool_v2, "identity", lambda: "new")
    elif change == "program":
        monkeypatch.setattr(check.draw, "code_digest", lambda: "new")
    else:
        with (tmp_path / "secret" / change).open("a") as stream:
            stream.write(" ")
    with pytest.raises(SystemExit, match="changed"):
        check.main(args)
    assert calculate.call_count == 2


def test_error(tmp_path, monkeypatch, capsys):
    replies = draw(tmp_path)

    def calculate(data):
        print(data)
        print("Rosa 19000 123.45", file=sys.stderr)
        if data["state"] == "TX":
            raise ValueError("Leila")
        return replies[1]

    monkeypatch.setattr(calculator_v2, "calculate", calculate)
    assert check.main([str(tmp_path)]) == 1
    public, secret = results(tmp_path)
    assert "ValueError: Leila" in public["error"]
    assert secret["differences"] == []
    out, err = capsys.readouterr()
    assert not err
    printed = json.loads(out)
    assert printed["public"]["errors"] == 1
    assert printed["calculator"] == calculator_tool_v2.identity()
    for word in ("Rosa", "Leila", "19000", "123.45", "whole"):
        assert word not in out
    # A home that brought an error is tried again.
    monkeypatch.setattr(calculator_v2, "calculate", Mock(side_effect=replies[:1]))
    assert check.main([str(tmp_path)]) == 0


def test_inside_git(tmp_path):
    (tmp_path / ".git").mkdir()
    folder = tmp_path / "draw"
    folder.mkdir()
    draw(folder)
    with pytest.raises(SystemExit) as stopped:
        check.main([str(folder)])
    assert stopped.value.code == 2
    assert not (folder / LOG).parent.exists()
