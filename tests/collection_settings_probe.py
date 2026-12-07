"""Collection-time settings probe for tests/test_confirmatory_run.py (r9 tests7-i).

Its filename does not match pytest's default test_*.py pattern, so whole-suite
runs never collect it; only an explicit node id runs it. It imports
policybench.eval_no_tools at module level so import-time environment reads
happen at collection, before any fixture runs.
"""

from __future__ import annotations

import os

import policybench.eval_no_tools as eval_no_tools

TIMEOUT_AT_IMPORT = eval_no_tools.THINKING_CLAUDE_REQUEST_TIMEOUT_SECONDS
REFUSED_PREFIX_NAMES = sorted(
    name
    for name in os.environ
    if name.startswith(("POLICYBENCH_", "LITELLM_"))
    and name
    not in (
        "LITELLM_LOCAL_MODEL_COST_MAP",
        "POLICYBENCH_FREE_MEAL_REPORT",
        "POLICYBENCH_FREE_MEAL_SETS",
    )
)
REFUSED_EXACT_NAMES = sorted(
    name
    for name in (
        "OPENAI_BASE_URL",
        "OPENAI_API_BASE",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_API_BASE",
        "GEMINI_API_BASE",
    )
    if name in os.environ
)
KEPT_VALUES = (
    os.environ.get("POLICYBENCH_FREE_MEAL_REPORT"),
    os.environ.get("POLICYBENCH_FREE_MEAL_SETS"),
)


def test_the_extractor_s_import_time_timeout_is_its_default():
    assert (
        TIMEOUT_AT_IMPORT == 300
        and REFUSED_PREFIX_NAMES == []
        and REFUSED_EXACT_NAMES == []
        and KEPT_VALUES == ("/nonexistent-r5f-report", "/nonexistent-r5f-sets")
    ), (
        f"collection probe: import-time settings: timeout {TIMEOUT_AT_IMPORT!r}, "
        f"prefix names {REFUSED_PREFIX_NAMES!r}, exact names {REFUSED_EXACT_NAMES!r}, "
        f"kept values {KEPT_VALUES!r}"
    )
