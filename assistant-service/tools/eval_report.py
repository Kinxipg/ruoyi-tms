"""评测报告生成器：一条命令把「用例集 → 验收报告」跑出来。

    python tools/eval_report.py                # 跑全部用例，写 docs/eval-report.md 并打印摘要
    python tools/eval_report.py --out other.md # 指定输出文件
    python tools/eval_report.py --stdout       # 只打印，不写文件

判定逻辑与 pytest 完全共用 `tests/case_runner.py`（同一套跑法、同一套期望），
因此报告里的「通过」与 `python -m pytest -q` 的绿灯是同一件事，不会各自漂移。
LLM 一律走本地替身，报告生成过程不联网。

报告内容：
  1. 总览：用例数 / 通过数 / 通过率 / 字段级准确率 / 总耗时
  2. 13 类自查清单覆盖矩阵（类别 → 用例 id → 结论）
  3. 字段级准确率明细（按 formKey + prop）
  4. 失败用例明细（期望 vs 实际）
  5. 运行环境与用例全量清单
"""

import os
import sys
import time
from datetime import datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TESTS_DIR = os.path.join(ROOT, "tests")
for path in (ROOT, TESTS_DIR):
    if path not in sys.path:
        sys.path.insert(0, path)

from case_runner import load_cases, load_coverage, run_case  # noqa: E402

DEFAULT_OUT = os.path.join(ROOT, "docs", "eval-report.md")


# --------------------------------------------------------------------------- #
# 统计
# --------------------------------------------------------------------------- #
def _field_stats(outcomes):
    """按 (formKey, prop) 汇总：正例期望命中 + 反例期望未回填。"""
    stats = {}

    def bucket(form_key, prop):
        return stats.setdefault((form_key, prop), {"pos": 0, "pos_hit": 0, "neg": 0, "neg_hit": 0})

    for outcome in outcomes:
        case, data = outcome.case, outcome.data
        expect = case.get("expect") or {}
        form_key = case.get("formKey") or (data.formKey if data else None) or "-"

        for prop, want in (expect.get("fields") or {}).items():
            item = bucket(form_key, prop)
            item["pos"] += 1
            if data and data.fields.get(prop) == want:
                item["pos_hit"] += 1

        for prop in expect.get("fieldsNotContains") or []:
            item = bucket(form_key, prop)
            item["neg"] += 1
            if data and prop not in data.fields:
                item["neg_hit"] += 1

    return stats


def _class_matrix(cases, outcomes):
    coverage = load_coverage()
    by_id = {outcome.case_id: outcome for outcome in outcomes}
    rows = []
    for item in coverage:
        ids = [case["id"] for case in cases if item["id"] in (case.get("cov") or [])]
        failed = [case_id for case_id in ids if not by_id[case_id].ok]
        rows.append(
            {
                "id": item["id"],
                "title": item["title"],
                "ids": ids,
                "failed": failed,
                "owner": item.get("owner", "-"),
                "ok": bool(ids) and not failed,
            }
        )
    return rows


def _accuracy(stats):
    pos = sum(item["pos"] for item in stats.values())
    pos_hit = sum(item["pos_hit"] for item in stats.values())
    neg = sum(item["neg"] for item in stats.values())
    neg_hit = sum(item["neg_hit"] for item in stats.values())
    total = pos + neg
    hit = pos_hit + neg_hit
    return {
        "pos": pos,
        "pos_hit": pos_hit,
        "neg": neg,
        "neg_hit": neg_hit,
        "total": total,
        "hit": hit,
        "rate": (hit / total * 100) if total else 0.0,
    }


def _pct(hit, total):
    return "%.1f%%" % (hit / total * 100) if total else "-"


def _dump(value):
    if value is None:
        return "（无）"
    return "`%s`" % value if not isinstance(value, str) else "`%s`" % value


def _actual(outcome):
    data = outcome.data
    if data is None:
        return "执行异常：%s" % (outcome.error or "未知")
    parts = [
        "formKey=%s" % data.formKey,
        "fields=%s" % (data.fields or "{}"),
        "rejected=%s" % ([item.label for item in data.rejected] or "[]"),
        "missing=%s" % ([item.label for item in data.missing] or "[]"),
        "skipped=%s" % ([item.label for item in data.skipped] or "[]"),
        "lowConfidence=%s" % ([item.label for item in data.lowConfidence] or "[]"),
        "ambiguousFields=%s" % ([item.label for item in data.ambiguousFields] or "[]"),
        "engine=%s" % data.engine,
        "degraded=%s" % data.degraded,
        "message=%s" % (data.message or "-"),
    ]
    return "；".join(parts)


# --------------------------------------------------------------------------- #
# Markdown 渲染
# --------------------------------------------------------------------------- #
def render(cases, outcomes, matrix, stats, elapsed_s):
    acc = _accuracy(stats)
    passed = sum(1 for outcome in outcomes if outcome.ok)
    total = len(outcomes)
    engines = sorted({outcome.data.engine for outcome in outcomes if outcome.data})
    violations = [row for row in matrix if not row["ok"]]
    main_rows = [row for row in matrix if row["id"] != "C00"]

    lines = []
    add = lines.append

    add("# AI 填报助手 · 评测与回归报告")
    add("")
    add("> 本文件由 `python tools/eval_report.py` 自动生成，请勿手工编辑。")
    add("> 判定逻辑与 `python -m pytest -q` 共用 `tests/case_runner.py`，两份结论同源。")
    add("")

    add("## 1. 总览")
    add("")
    add("| 指标 | 数值 |")
    add("| --- | --- |")
    add("| 用例总数 | %d |" % total)
    add("| 通过 / 失败 | %d / %d |" % (passed, total - passed))
    add("| 通过率 | %s |" % _pct(passed, total))
    add(
        "| 字段级准确率 | %.1f%%（%d/%d 次字段判定） |"
        % (acc["rate"], acc["hit"], acc["total"])
    )
    add(
        "| ├ 正例（应回填且值正确） | %s（%d/%d） |"
        % (_pct(acc["pos_hit"], acc["pos"]), acc["pos_hit"], acc["pos"])
    )
    add(
        "| └ 反例（不应被回填） | %s（%d/%d） |"
        % (_pct(acc["neg_hit"], acc["neg"]), acc["neg_hit"], acc["neg"])
    )
    add("| 13 类自查清单覆盖 | %d/13 类有着落%s（另有 C00 附加回归 %d 条） |" % (
        sum(1 for row in main_rows if row["ids"]),
        "" if not violations else "，其中 %d 类存在失败用例" % len(violations),
        sum(len(row["ids"]) for row in matrix if row["id"] == "C00"),
    ))
    add("| 用例总耗时 | %.1f ms（报告生成 %.2f s） |" % (
        sum(outcome.duration_ms for outcome in outcomes),
        elapsed_s,
    ))
    add("| 识别引擎 | %s |" % ("、".join(engines) or "-"))
    add("")

    add("## 2. 13 类自查清单覆盖矩阵")
    add("")
    add("对照《开发规划》4.5 节自查清单，每类都必须有用例兜住，不只跑 happy path。")
    add("")
    add("| 类别 | 自查项 | 对应用例 | 结论 | 实现位置 |")
    add("| --- | --- | --- | --- | --- |")
    for row in matrix:
        ids = "、".join(row["ids"]) if row["ids"] else "**（无用例）**"
        if not row["ids"]:
            verdict = "❌ 未覆盖"
        elif row["failed"]:
            verdict = "❌ 失败：%s" % "、".join(row["failed"])
        else:
            verdict = "✅ 通过（%d 条）" % len(row["ids"])
        add("| %s | %s | %s | %s | `%s` |" % (row["id"], row["title"], ids, verdict, row["owner"]))
    add("")

    add("## 3. 字段级准确率明细（按 formKey + prop）")
    add("")
    add("| 表单 | 字段 | 正例期望 | 正例命中 | 反例期望 | 反例守住 | 字段准确率 |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for (form_key, prop), item in sorted(stats.items()):
        hit = item["pos_hit"] + item["neg_hit"]
        count = item["pos"] + item["neg"]
        add(
            "| %s | `%s` | %d | %d | %d | %d | %s |"
            % (form_key, prop, item["pos"], item["pos_hit"], item["neg"], item["neg_hit"], _pct(hit, count))
        )
    add("")

    add("## 4. 失败用例明细")
    add("")
    failures = [outcome for outcome in outcomes if not outcome.ok]
    if not failures:
        add("无失败用例。")
        add("")
    else:
        for outcome in failures:
            case = outcome.case
            add("### %s · %s" % (case["id"], case.get("title", "")))
            add("")
            add("- 覆盖类别：%s" % ("、".join(case.get("cov") or []) or "-"))
            add("- 输入文本：`%s`" % case["text"])
            add("- 期望：`%s`" % _dump(case.get("expect")))
            add("- 实际：%s" % _actual(outcome))
            add("- 差异：")
            for reason in outcome.failures:
                add("  - %s" % reason)
            add("")

    add("## 5. 用例全量清单")
    add("")
    add("| 用例 | 类别 | 场景 | 覆盖 | 引擎 | 耗时 | 回填字段 | 结论 |")
    add("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for outcome in outcomes:
        case = outcome.case
        data = outcome.data
        add(
            "| %s | %s | %s | %s | %s | %.1f ms | %s | %s |"
            % (
                case["id"],
                case.get("category", "-"),
                case.get("title", "-"),
                "、".join(case.get("cov") or []) or "-",
                data.engine if data else "-",
                outcome.duration_ms,
                "、".join(data.fields.keys()) if data and data.fields else "-",
                "✅ 通过" if outcome.ok else "❌ 失败",
            )
        )
    add("")

    add("## 6. 运行环境")
    add("")
    add("| 项 | 值 |")
    add("| --- | --- |")
    add("| 生成时间 | %s |" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    add("| Python | %s |" % sys.version.split()[0])
    add("| 平台 | %s |" % sys.platform)
    add("| 工作目录 | `%s` |" % ROOT)
    add("| 用例文件 | `tests/cases.json`（%d 条）、`tests/cases_extra.json`（可选） |" % len(cases))
    add("| 分类元数据 | `tests/coverage.json` |")
    add("| LLM 调用 | 全部本地替身（monkeypatch `LlmExtractor.extract`），**不联网** |")
    add("| 复现命令 | `python -m pytest -q` / `python tools/eval_report.py` |")
    add("")
    add("### 复现步骤")
    add("")
    add("```bash")
    add("cd assistant-service")
    add("python -m pytest -q            # 断言回归（用例数应与本报告一致）")
    add("python tools/eval_report.py    # 重新生成本报告")
    add("```")
    add("")

    return "\n".join(lines), passed, total, acc


# --------------------------------------------------------------------------- #
# 入口
# --------------------------------------------------------------------------- #
def main() -> int:
    args = sys.argv[1:]
    out_path = DEFAULT_OUT
    to_stdout = "--stdout" in args
    if "--out" in args:
        out_path = args[args.index("--out") + 1]

    cases = load_cases()
    started = time.perf_counter()
    outcomes = [run_case(case) for case in cases]
    elapsed_s = time.perf_counter() - started

    matrix = _class_matrix(cases, outcomes)
    stats = _field_stats(outcomes)
    markdown, passed, total, acc = render(cases, outcomes, matrix, stats, elapsed_s)

    if not to_stdout:
        os.makedirs(os.path.dirname(out_path), exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as handle:
            handle.write(markdown)
        print("报告已写入 %s" % out_path)

    # 控制台摘要：答辩现场可直接念
    print("用例总数 %d，通过 %d，通过率 %s" % (total, passed, _pct(passed, total)))
    print(
        "字段级准确率 %.1f%%（%d/%d：正例 %d/%d，反例 %d/%d）"
        % (acc["rate"], acc["hit"], acc["total"], acc["pos_hit"], acc["pos"], acc["neg_hit"], acc["neg"])
    )
    print("13 类覆盖：")
    for row in matrix:
        mark = "OK " if row["ok"] else "FAIL"
        print(
            "  [%s] %s %-28s 用例 %d 条：%s"
            % (mark, row["id"], row["title"], len(row["ids"]), "、".join(row["ids"]) or "（无）")
        )
    failures = [outcome for outcome in outcomes if not outcome.ok]
    if failures:
        print("失败用例：")
        for outcome in failures:
            print("  - %s %s" % (outcome.case_id, "；".join(outcome.failures)))
    print("总耗时 %.2f s" % elapsed_s)
    return 0 if passed == total else 1


if __name__ == "__main__":
    sys.exit(main())
