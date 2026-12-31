"""The calculator as a tool: what it rests on, and one real call through the runner."""

import ast
import json
import subprocess
import sys
from unittest.mock import Mock

import httpx
import pytest

from policybench import arms_v2, calculator_v2
from policybench import calculator_tool_v2 as tool
from policybench import run_v2 as runner
from tests.test_arms_v2 import MODELS, answer, call, reply
from tests.test_run_v2 import ALL, QUESTION


def test_fingerprint(monkeypatch, tmp_path):
    """Every module of ours that the calculator loads counts."""
    names = {path.name for path in tool.FILES}
    todo, seen = ["calculator_v2"], set()
    while todo:
        module = todo.pop()
        if module in seen:
            continue
        seen.add(module)
        for node in ast.walk(ast.parse((tool.HERE / f"{module}.py").read_text())):
            if isinstance(node, ast.ImportFrom) and node.level == 1:
                todo += [node.module] if node.module else [a.name for a in node.names]
    seen.remove("known_faults_v2")  # It leaves homes out and changes no answer.
    assert {f"{module}.py" for module in seen} | {"calculator_tool_v2.py"} <= names
    before = tool.identity()
    assert before == tool.CALCULATOR.version
    assert before.startswith("policyengine-us ") and ", policyengine-core " in before
    changed = tmp_path / "answers_v2.py"
    changed.write_text("# another rule")
    files = [changed if p.name == changed.name else p for p in tool.FILES]
    monkeypatch.setattr(tool, "FILES", files)
    assert tool.identity() != before


def test_a_calculator_that_does_not_answer(monkeypatch, tmp_path):
    """The run ends before the first request."""
    homes = tmp_path / "homes.json"
    homes.write_text(json.dumps([runner.to_entry(*QUESTION)]))
    monkeypatch.setattr(tool, "calculate", lambda home: {"error": ["No."]})
    monkeypatch.setattr(httpx, "post", pytest.fail)
    tool.calculator.cache_clear()
    args = ["--homes", str(homes), "--models", MODELS[0], "--arm", "web+calculator"]
    args += ["--calculator", "policybench.calculator_tool_v2:CALCULATOR"]
    with pytest.raises(RuntimeError, match="No."):
        runner.main([*args, "--folder", str(tmp_path / "run"), "--limit", "1"])
    assert not (tmp_path / "run").exists()


def test_the_time_limit_reaches_the_runner(monkeypatch):
    monkeypatch.setattr(calculator_v2, "read", Mock(side_effect=TimeoutError))
    slow = Mock(timeout=5, calculate=calculator_v2.calculate)
    slow.name = "calculate"
    found = arms_v2.calculate(slow, "calculate", tool.FIRST, True)
    assert found == {"error": ["The calculation timed out."]}


def test_light_import():
    code = "import sys, policybench.calculator_tool_v2\n"
    code += "assert 'policyengine_us' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.parametrize("model", MODELS)
def test_real_answers_reach_the_model(model):
    bad = {**tool.FIRST, "state": "Texas"}
    send = Mock(
        side_effect=[
            reply(model, [call(model, 0, tool.FIRST), call(model, 1, bad)]),
            answer(model),
        ]
    )
    row = runner.ask(QUESTION, model, send, "web+calculator", tool.CALCULATOR)
    assert row["answers"] == ALL
    good, wrong = (c["result"] for c in row["calculations"])
    assert good["answers"]["payroll_tax"]["value"] == 0 and good["read"]
    assert good["calculations_left"] == wrong["calculations_left"] == 7
    assert "two-letter" in wrong["error"][0]
    assert good["read"][0] in json.dumps(send.call_args.kwargs)
