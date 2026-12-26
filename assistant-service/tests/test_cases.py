"""评测用例自动回归：一份 cases.json 同时驱动 pytest 与评测报告。

用法：
    python -m pytest -q                  # 断言回归（22 条基线 + 13 类自查清单）
    python tools/eval_report.py          # 生成 docs/eval-report.md

判定逻辑全部收敛在 `tests/case_runner.py`，保证 pytest 与验收报告「同一套跑法、同一套期望」，
不会出现「报告通过但 pytest 红」的分裂状态。
"""

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for path in (ROOT, TESTS_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)

import pytest  # noqa: E402

from case_runner import load_cases, run_case  # noqa: E402

CASES = load_cases()


@pytest.mark.parametrize("case", CASES, ids=[item["id"] for item in CASES])
def test_case(case):
    outcome = run_case(case)
    assert outcome.ok, "\n".join(
        ["用例 %s（%s）未通过：" % (case["id"], case.get("title", ""))] + outcome.failures
    )
