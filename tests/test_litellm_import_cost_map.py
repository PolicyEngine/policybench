"""Exercise the collection guard against LiteLLM's real import."""

import subprocess
import sys
from pathlib import Path

IMPORT_PROBE = """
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
    runpy.run_path(sys.argv[1])
    assert "litellm" in sys.modules
    fetch.assert_not_called()

assert not attempts, attempts
assert os.environ["POLICYBENCH_TEST_DOTENV_PRECEDENCE"] == "from-dotenv"
assert os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"
"""


def test_litellm_import_keeps_cost_map_local(tmp_path):
    """Hot reload must read the temporary .env without fetching the cost map."""
    (tmp_path / ".env").write_text(
        "LITELLM_LOCAL_MODEL_COST_MAP=False\n"
        "POLICYBENCH_TEST_DOTENV_PRECEDENCE=from-dotenv\n"
    )
    conftest = Path(__file__).resolve().with_name("conftest.py")
    result = subprocess.run(
        [sys.executable, "-s", "-P", "-B", "-c", IMPORT_PROBE, str(conftest)],
        cwd=tmp_path,
        env={
            "HOME": str(tmp_path),
            "PYTHONPATH": str(conftest.parents[1]),
            "OPENBLAS_NUM_THREADS": "1",
            "LITELLM_DEV_ENV_HOT_RELOAD": "True",
            "LITELLM_LOCAL_MODEL_COST_MAP": "False",
            "POLICYBENCH_TEST_DOTENV_PRECEDENCE": "from-process",
        },
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
