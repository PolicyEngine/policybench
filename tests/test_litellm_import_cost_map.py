"""Exercise the collection guard against LiteLLM's real import."""

import subprocess
import sys
from pathlib import Path

import pytest

IMPORT_PROBE = """
import importlib
import os
import runpy
import sys
from unittest.mock import patch


def block_network(event, args):
    if event in {
        "socket.getaddrinfo",
        "socket.gethostbyname",
        "socket.connect",
        "socket.sendto",
        "socket.sendmsg",
    }:
        attempts.append(event)
        raise OSError("network disabled during LiteLLM import")


attempts = []
sys.addaudithook(block_network)
# LiteLLM catches fetch errors and falls back to its bundled map. Check the
# call itself, and keep the socket guard in case the HTTP client changes.
with patch("httpx.get", side_effect=OSError("unexpected fetch")) as fetch:
    assert "litellm" not in sys.modules
    if sys.argv[1].endswith(".py"):
        runpy.run_path(sys.argv[1])
    else:
        importlib.import_module(sys.argv[1])
    assert "litellm" in sys.modules
    fetch.assert_not_called()

assert not attempts, attempts
assert os.environ["POLICYBENCH_TEST_DOTENV_PRECEDENCE"] == sys.argv[2]
assert ("POLICYBENCH_DOTENV_ONLY" in os.environ) == (sys.argv[2] == "from-dotenv")
assert os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"
"""


@pytest.mark.parametrize(
    "module",
    [
        "conftest",
        "policybench.cache",
        "policybench.eval_no_tools",
        "policybench.onboard",
        "policybench.case_reference_explanations",
    ],
)
def test_litellm_import_keeps_cost_map_local(tmp_path, module):
    """Only the test collection guard permits LiteLLM to load the test .env."""
    (tmp_path / ".env").write_text(
        "LITELLM_LOCAL_MODEL_COST_MAP=False\n"
        "POLICYBENCH_DOTENV_ONLY=from-dotenv\n"
        "POLICYBENCH_TEST_DOTENV_PRECEDENCE=from-dotenv\n"
    )
    conftest = Path(__file__).resolve().with_name("conftest.py")
    collection = module == "conftest"
    target = str(conftest) if collection else module
    expected = "from-dotenv" if collection else "from-process"
    result = subprocess.run(
        [sys.executable, "-s", "-P", "-B", "-c", IMPORT_PROBE, target, expected],
        cwd=tmp_path,
        env={
            "HOME": str(tmp_path),
            "PYTHONPATH": str(conftest.parents[1]),
            "OPENBLAS_NUM_THREADS": "1",
            "LITELLM_DEV_ENV_HOT_RELOAD": "True",
            "LITELLM_LOCAL_MODEL_COST_MAP": "False" if collection else "True",
            "POLICYBENCH_TEST_DOTENV_PRECEDENCE": "from-process",
        },
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 0, result.stderr
