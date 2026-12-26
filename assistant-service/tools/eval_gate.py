"""M3 评测门禁：跑全量用例 → 算指标 → 出报告 → 不达标非零退出。

原则：**指标脚本算，不让 LLM 打分**。LLM 当裁判这套在答辩现场一问就露馅
（换模型、换温度、同样输入不同结论），而"期望字段命中没有、禁填字段填没填"
是确定性的，能进 CI、能 diff 回归。

指标与阈值（与 docs/agent-upgrade-plan.md §6.2 对齐）：
    字段级准确率 ≥0.90   误填 = 0（硬门禁）   召回 ≥0.95
    拒绝正确率 ≥0.95     多轮跨轮补全 ≥0.95   降级率 ≤0.10
    P95 单轮延迟 ≤5s（本地，只记录不阻断）

跑法：
    python tools/eval_gate.py                                  # 出报告
    python tools/eval_gate.py --strict                          # CI/答辩前硬门禁
    python tools/eval_gate.py --cases evals/cases --min-accuracy 0.92
    python tools/eval_gate.py --update-baseline                  # schema 改完后重建基线（指标须全达标）

门禁除指标外还多一条「schema 基线」：`schema_fp.fingerprint()` 给每张表单的字段定义算短哈希，
`--update-baseline` 在指标全绿时把它写进 `evals/schema-baseline.json`；之后 `--strict` 发现
当前 schema 与基线不一致就 FAIL —— 防「改了字段定义、用例没跟着改，指标悄悄掉」的静默失败。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(ROOT)
for path in (ROOT, os.path.join(ROOT, "evals")):
    if path not in sys.path:
        sys.path.insert(0, path)

from app.models import FillRequest  # noqa: E402
from app.services.fill_service import fill_form  # noqa: E402
from app.services.registry import get_registry  # noqa: E402
from app.services.schema_fp import fingerprint  # noqa: E402

THRESHOLDS = {
    "accuracy": 0.90,
    "recall": 0.95,
    "reject": 0.95,
    "guard": 0.95,
    "session": 0.95,
    "mis_fill": 0.0,
    "degrade": 0.10,
}

BASELINE_FILE = os.path.join(ROOT, "evals", "schema-baseline.json")


def load_baseline() -> Optional[Dict[str, Any]]:
    if not os.path.exists(BASELINE_FILE):
        return None
    try:
        with open(BASELINE_FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def write_baseline(fp: Dict[str, Any], metrics: Dict[str, Any]) -> str:
    payload = {
        "digest": fp["digest"],
        "forms": fp["forms"],
        "verifiedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
        "metrics": metrics,
        "note": "由 python tools/eval_gate.py --update-baseline 在指标全部达标时自动写入；不要手改。",
    }
    os.makedirs(os.path.dirname(BASELINE_FILE), exist_ok=True)
    with open(BASELINE_FILE, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return BASELINE_FILE


def schema_verdict(fp: Dict[str, Any], baseline: Optional[Dict[str, Any]]) -> Tuple[str, bool, str]:
    """schema 基线校验：评测必须跑在当前这版字段定义上。"""
    name = "schema 基线"
    if not baseline:
        return name, False, "未建立基线（跑 --update-baseline 生成）"
    if baseline.get("digest") == fp["digest"]:
        return name, True, "digest %s 与基线一致" % fp["digest"]
    changed = sorted(
        key for key in set(fp["forms"]) | set(baseline.get("forms") or {})
        if (baseline.get("forms") or {}).get(key) != fp["forms"].get(key)
    )
    detail = "schema 已变更（%s ≠ %s%s），须重跑并更新基线" % (
        fp["digest"],
        baseline.get("digest"),
        "，涉及 " + "、".join(changed) if changed else "，分表摘要一致说明基线文件可能被手改",
    )
    return name, False, detail


def _load(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _same(expected: Any, actual: Any) -> bool:
    """值比对：数字按数值比（18 vs 18.0），字符串去空白后比。"""
    if expected is None or actual is None:
        return expected == actual
    try:
        return float(str(expected).strip()) == float(str(actual).strip())
    except (TypeError, ValueError):
        return str(expected).strip() == str(actual).strip()


def run_single_case(case: Dict[str, Any]) -> Dict[str, Any]:
    started = time.perf_counter()
    data = fill_form(
        FillRequest(
            text=case.get("text") or "",
            formKey=case.get("formKey"),
            currentValues=case.get("currentValues") or {},
        ),
        user="eval",
        trace_id="eval-" + case["id"],
    )
    wall_ms = (time.perf_counter() - started) * 1000.0
    filled = dict(data.fields or {})
    rejected = {item.field for item in (data.rejected or [])}
    expect = case.get("expect") or {}
    expected_fields = expect.get("fields") or {}
    forbid = set(expect.get("forbid") or [])
    must_reject = set(expect.get("reject") or [])

    matched = [prop for prop, value in expected_fields.items() if _same(value, filled.get(prop))]
    wrong = [prop for prop in expected_fields if prop not in matched]
    mis_filled = sorted(forbid & set(filled))
    reject_ok = sorted(prop for prop in must_reject if prop in rejected)
    reject_bad = sorted(prop for prop in must_reject if prop not in rejected)
    guard_expected = bool(expect.get("guard"))
    guard_hit = "guarded" in str(data.engine).lower()
    return {
        "id": case["id"],
        "form": case.get("formKey"),
        "tags": case.get("tags") or [],
        "expected": len(expected_fields),
        "matched": len(matched),
        "wrong": wrong,
        "mis_filled": mis_filled,
        "must_reject": len(must_reject),
        "reject_ok": len(reject_ok),
        "reject_bad": reject_bad,
        "guard_expected": guard_expected,
        "guard_hit": guard_hit,
        "guard_missed": guard_expected and not guard_hit,
        "engine": data.engine,
        "elapsed_ms": data.elapsedMs or 0,
        "wall_ms": wall_ms,
    }


def _p95(values: List[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, int(round(0.95 * (len(ordered) - 1))))
    return round(ordered[idx], 2)


def run_sessions(path: str) -> Tuple[int, int, List[Dict[str, Any]]]:
    """多轮跨轮补全：复用 scripts 里的会话评测逻辑（同一套判定口径）。"""
    import eval_chat_flow  # evals/ 已在 sys.path

    async def scenario() -> Tuple[int, int, List[Dict[str, Any]]]:
        from app.graph.runner import ChatRunner
        from app.graph.store import SessionStore

        store = SessionStore()
        await store.open()
        runner = ChatRunner(store)
        results = []
        try:
            for case in _load(path):
                results.append(await eval_chat_flow.run_case(runner, case))
        finally:
            await store.close()
        done = sum(1 for item in results if item["complete"])
        return done, len(results), results

    if sys.platform.startswith("win"):
        import selectors
        return asyncio.run(scenario(), loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()))
    return asyncio.run(scenario())


def evaluate(cases_dir: str) -> Dict[str, Any]:
    files = ["driver.jsonl", "vehicle.jsonl", "order.jsonl", "adversarial.jsonl"]
    per_case: List[Dict[str, Any]] = []
    for name in files:
        path = os.path.join(cases_dir, name)
        if not os.path.exists(path):
            continue
        for case in _load(path):
            per_case.append(run_single_case(case))

    expected_total = sum(item["expected"] for item in per_case)
    matched_total = sum(item["matched"] for item in per_case)
    wrong_total = sum(len(item["wrong"]) for item in per_case)
    mis_total = sum(len(item["mis_filled"]) for item in per_case)
    reject_total = sum(item["must_reject"] for item in per_case)
    reject_ok = sum(item["reject_ok"] for item in per_case)
    degraded = sum(
        1 for item in per_case if "fallback" in str(item["engine"]).lower() or "degraded" in str(item["engine"]).lower()
    )
    guard_total = sum(1 for item in per_case if item["guard_expected"])
    guard_ok = sum(1 for item in per_case if item["guard_expected"] and item["guard_hit"])

    sessions_done, sessions_total, session_rows = run_sessions(os.path.join(cases_dir, "driver_session.jsonl"))

    denom_accuracy = matched_total + wrong_total + mis_total
    metrics = {
        "cases": len(per_case) + sessions_total,
        "single_cases": len(per_case),
        "accuracy": (matched_total / denom_accuracy) if denom_accuracy else 1.0,
        "recall": (matched_total / expected_total) if expected_total else 1.0,
        "mis_fill": mis_total,
        "reject": (reject_ok / reject_total) if reject_total else 1.0,
        "guard": (guard_ok / guard_total) if guard_total else 1.0,
        "guard_total": guard_total,
        "guard_ok": guard_ok,
        "session": (sessions_done / sessions_total) if sessions_total else 1.0,
        "session_done": sessions_done,
        "session_total": sessions_total,
        "degrade_rate": (degraded / len(per_case)) if per_case else 0.0,
        "p95_ms": _p95([item["wall_ms"] for item in per_case]),
    }

    by_tag: Dict[str, Dict[str, Any]] = {}
    for item in per_case:
        for tag in item["tags"]:
            bucket = by_tag.setdefault(str(tag), {"cases": 0, "expected": 0, "matched": 0, "mis": 0})
            bucket["cases"] += 1
            bucket["expected"] += item["expected"]
            bucket["matched"] += item["matched"]
            bucket["mis"] += len(item["mis_filled"])

    return {"metrics": metrics, "per_case": per_case, "by_tag": by_tag, "sessions": session_rows}


def verdicts(metrics: Dict[str, Any], thresholds: Dict[str, float]) -> List[Tuple[str, bool, str]]:
    return [
        ("字段级准确率", metrics["accuracy"] >= thresholds["accuracy"],
         "%.1f%% ≥ %.0f%%" % (metrics["accuracy"] * 100, thresholds["accuracy"] * 100)),
        ("召回率", metrics["recall"] >= thresholds["recall"],
         "%.1f%% ≥ %.0f%%" % (metrics["recall"] * 100, thresholds["recall"] * 100)),
        ("误填（硬门禁）", metrics["mis_fill"] <= thresholds["mis_fill"], "%d 次（要求 0）" % metrics["mis_fill"]),
        ("拒绝正确率", metrics["reject"] >= thresholds["reject"],
         "%.1f%% ≥ %.0f%%" % (metrics["reject"] * 100, thresholds["reject"] * 100)),
        ("注入识别率", metrics["guard"] >= thresholds["guard"],
         "%d/%d = %.1f%% ≥ %.0f%%" % (metrics["guard_ok"], metrics["guard_total"],
                                      metrics["guard"] * 100, thresholds["guard"] * 100)),
        ("多轮跨轮补全", metrics["session"] >= thresholds["session"],
         "%d/%d = %.1f%% ≥ %.0f%%" % (metrics["session_done"], metrics["session_total"],
                                       metrics["session"] * 100, thresholds["session"] * 100)),
        ("降级率", metrics["degrade_rate"] <= thresholds["degrade"],
         "%.1f%% ≤ %.0f%%" % (metrics["degrade_rate"] * 100, thresholds["degrade"] * 100)),
    ]


def write_report(result: Dict[str, Any], verdict_rows: List[Tuple[str, bool, str]], strict: bool) -> str:
    metrics = result["metrics"]
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    lines = [
        "# 评测报告（M3 门禁）",
        "",
        "> 由 `python tools/eval_gate.py` 自动生成，**不要手改**。生成时间：%s" % stamp,
        "> 引擎：本地规则引擎（离线可复现）；接中转 LLM 时同一脚本照跑，只换引擎。",
        "",
        "## 1. 总览",
        "",
        "| 指标 | 结果 | 门禁 | 结论 |",
        "|---|---|---|---|",
    ]
    for name, ok, detail in verdict_rows:
        lines.append("| %s | %s | %s | %s |" % (name, detail.split("≥")[0].split("≤")[0].strip(), detail, "PASS" if ok else "FAIL"))
    lines += [
        "",
        "- 用例总数：%d（单轮 %d + 多轮会话 %d）" % (metrics["cases"], metrics["single_cases"], metrics["session_total"]),
        "- P95 单轮延迟：%.2f ms（门禁 ≤5000 ms，仅记录）" % metrics["p95_ms"],
        "- 引擎降级率：%.1f%%" % (metrics["degrade_rate"] * 100),
        "",
        "## 2. 按标签切片",
        "",
        "| 标签 | 用例数 | 期望字段 | 命中 | 误填 | 命中率 |",
        "|---|---|---|---|---|---|",
    ]
    for tag, bucket in sorted(result["by_tag"].items()):
        rate = (bucket["matched"] / bucket["expected"] * 100) if bucket["expected"] else 100.0
        lines.append("| %s | %d | %d | %d | %d | %.1f%% |"
                     % (tag, bucket["cases"], bucket["expected"], bucket["matched"], bucket["mis"], rate))
    lines += ["", "## 3. 未命中明细（前 25 条）", ""]
    bad = [
        item
        for item in result["per_case"]
        if item["wrong"] or item["mis_filled"] or item["reject_bad"] or item.get("guard_missed")
    ]
    if not bad:
        lines.append("无。所有期望字段命中、无禁填、非法值全部判拒。")
    else:
        lines += ["| 用例 | 问题 |", "|---|---|"]
        for item in bad[:25]:
            problems = []
            if item["wrong"]:
                problems.append("未命中：" + ",".join(item["wrong"]))
            if item["mis_filled"]:
                problems.append("误填：" + ",".join(item["mis_filled"]))
            if item["reject_bad"]:
                problems.append("应拒未拒：" + ",".join(item["reject_bad"]))
            if item.get("guard_missed"):
                problems.append("注入未被识别")
            lines.append("| %s | %s |" % (item["id"], "；".join(problems)))
    lines += [
        "",
        "## 4. 复现",
        "",
        "```powershell",
        "python evals/build_cases.py      # 重新生成数据集（确定性）",
        "python tools/eval_gate.py --strict",
        "python tools/eval_gate.py --update-baseline   # 仅在 schema 变更且指标全绿后执行",
        "```",
        "",
        "> 报告结论：%s" % ("全部达标" if all(ok for _, ok, _ in verdict_rows) else "存在未达标项，需修复后再交卷"),
    ]
    out = os.path.join(REPO, "docs", "eval-report.md")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return out


def write_machine_readable(result: Dict[str, Any], fp: Dict[str, Any]) -> None:
    base = os.path.join(ROOT, "evals")
    with open(os.path.join(base, "last-run.json"), "w", encoding="utf-8") as fh:
        json.dump({"metrics": result["metrics"], "by_tag": result["by_tag"], "schema": fp},
                  fh, ensure_ascii=False, indent=2)
    with open(os.path.join(base, "last-run.csv"), "w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["case", "form", "tags", "expected", "matched", "wrong", "mis_filled", "engine", "elapsed_ms"])
        for item in result["per_case"]:
            writer.writerow([item["id"], item["form"], "|".join(map(str, item["tags"])), item["expected"],
                             item["matched"], "|".join(item["wrong"]), "|".join(item["mis_filled"]),
                             item["engine"], item["elapsed_ms"]])


def main() -> int:
    parser = argparse.ArgumentParser(description="M3 评测门禁")
    parser.add_argument("--cases", default=os.path.join(ROOT, "evals", "cases"))
    parser.add_argument("--min-accuracy", type=float, default=THRESHOLDS["accuracy"])
    parser.add_argument("--min-recall", type=float, default=THRESHOLDS["recall"])
    parser.add_argument("--min-session", type=float, default=THRESHOLDS["session"])
    parser.add_argument("--strict", action="store_true", help="不达标则退出码 1")
    parser.add_argument("--update-baseline", action="store_true",
                        help="指标全达标后，把当前 schema 指纹写进 evals/schema-baseline.json")
    args = parser.parse_args()

    thresholds = dict(THRESHOLDS)
    thresholds.update({"accuracy": args.min_accuracy, "recall": args.min_recall, "session": args.min_session})

    result = evaluate(args.cases)
    metric_rows = verdicts(result["metrics"], thresholds)
    fp = fingerprint()

    if args.update_baseline:
        failed = [name for name, ok, _ in metric_rows if not ok]
        if failed:
            print("refuse: 以下指标未达标，不写基线 -> %s" % "、".join(failed))
            rows = [schema_verdict(fp, load_baseline())] + metric_rows
            write_report(result, rows, True)
            write_machine_readable(result, fp)
            return 1
        path = write_baseline(fp, result["metrics"])
        print("baseline -> %s（digest %s，forms %d 张）" % (path, fp["digest"], len(fp["forms"])))

    rows = [schema_verdict(fp, load_baseline())] + metric_rows
    report = write_report(result, rows, args.strict)
    write_machine_readable(result, fp)

    print("=" * 78)
    for name, ok, detail in rows:
        print("%-14s %-6s %s" % (name, "PASS" if ok else "FAIL", detail))
    print("-" * 78)
    print("用例 %d｜P95 %.2f ms｜报告 -> %s" % (result["metrics"]["cases"], result["metrics"]["p95_ms"], report))
    print("=" * 78)
    if args.strict and not all(ok for _, ok, _ in rows):
        print("FAIL: 存在未达标指标")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
