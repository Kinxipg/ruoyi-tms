"""OCR 抽取评测门禁。

用 evals/ocr_cases.py 生成的脱敏合成图，跑 app/services/ocr_service 的完整链路
（识别 → 切分 → 精炼 → 校验），逐字段比对期望值，产出可复现的准确率报告。

用法（在 assistant-service 目录下）：
    python evals/ocr_eval.py            # 只出报告
    python evals/ocr_eval.py --strict   # 未达阈值则退出码 1（CI/验收用）
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:  # 直接以脚本方式运行时补齐包路径
    sys.path.insert(0, str(ROOT))
CASES = ROOT / "evals" / "ocr_cases.json"
REPORT_MD = ROOT.parent / "docs" / "ocr-report.md"
REPORT_JSON = ROOT / "evals" / "ocr-last-run.json"

# 门禁阈值：字段准确率（逐项）与整图全对率
THRESHOLDS = {
    "field_accuracy": 0.90,
    "exact_match": 0.75,
    "rejected_rate": 0.05,  # 被校验器拒绝的字段占比上限（说明误抽太多）
}


def _norm(text: str) -> str:
    return "".join(str(text).split()).strip()


def _run_local_impl() -> Dict:
    from app.settings import get_settings
    _st = get_settings()
    _old_provider = _st.ocr_provider
    _st.ocr_provider = 'paddle'
    try:
        return _run_local_body()
    finally:
        _st.ocr_provider = _old_provider


def _run_local_body() -> Dict:
    from app.services import ocr_service
    from app.services.registry import get_registry

    cases: List[Dict] = json.loads(CASES.read_text(encoding="utf-8"))
    registry = get_registry()
    per_field: Dict[str, Dict[str, int]] = {}
    rows: List[Dict] = []
    total = correct = exact = 0
    rejected = extracted = 0
    scores: List[float] = []
    failures: List[str] = []

    for case in cases:
        schema = registry.get(case["formKey"])
        data = Path(case["image"])
        started = time.perf_counter()
        result = ocr_service.process(data.read_bytes(), case["formKey"])
        elapsed = round((time.perf_counter() - started) * 1000)
        scores.append(result.avg_score)

        got = {prop: value for prop, value in result.data.fields.items()}
        rejected += len(result.data.rejected)
        extracted += len(got)
        case_ok = True
        detail = {}
        for prop, want in case["expect"].items():
            want_norm = _norm(want)
            got_norm = _norm(got.get(prop, ""))
            hit = got_norm == want_norm
            bucket = per_field.setdefault(prop, {"total": 0, "correct": 0})
            bucket["total"] += 1
            bucket["correct"] += 1 if hit else 0
            total += 1
            correct += 1 if hit else 0
            case_ok = case_ok and hit
            detail[prop] = {"want": want_norm, "got": got_norm, "ok": hit}
        exact += 1 if case_ok else 0
        rows.append(
            {
                "image": case["image"],
                "kind": case["kind"],
                "ok": case_ok,
                "elapsedMs": elapsed,
                "avgScore": result.avg_score,
                "fields": detail,
                "rejected": [{"field": item.field, "reason": item.reason} for item in result.data.rejected],
            }
        )
        if not case_ok:
            wrong = [prop for prop, item in detail.items() if not item["ok"]]
            failures.append(f"{case['image']} 错误字段: {', '.join(wrong)}")

    field_accuracy = round(correct / total, 4) if total else 0.0
    exact_rate = round(exact / len(cases), 4) if cases else 0.0
    rejected_rate = round(rejected / max(extracted + rejected, 1), 4)
    verdict = "通过" if (
        field_accuracy >= THRESHOLDS["field_accuracy"]
        and exact_rate >= THRESHOLDS["exact_match"]
        and rejected_rate <= THRESHOLDS["rejected_rate"]
    ) else "不通过"

    return {
        "imageCount": len(cases),
        "fieldTotal": total,
        "fieldCorrect": correct,
        "fieldAccuracy": field_accuracy,
        "exactMatch": exact_rate,
        "rejectedRate": rejected_rate,
        "avgScore": round(sum(scores) / len(scores), 4) if scores else 0.0,
        "perField": {k: {**v, "accuracy": round(v["correct"] / max(v["total"], 1), 4)} for k, v in sorted(per_field.items())},
        "failures": failures,
        "rows": rows,
        "thresholds": THRESHOLDS,
        "verdict": verdict,
        "generatedAt": time.strftime("%Y-%m-%d %H:%M:%S"),
    }


def write_report(report: Dict) -> None:
    REPORT_JSON.parent.mkdir(parents=True, exist_ok=True)
    REPORT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = [
        "# OCR 抽取评测报告（脱敏合成图）",
        "",
        f"生成时间：{report['generatedAt']}",
        "",
        "数据来源：`assistant-service/evals/ocr_cases.py` 生成的合成证件图（身份证校验位按 GB 11643 真实计算，",
        "手机号用 170/171 虚拟号段，车牌为真实省份简称 + 随机序号，**不含任何真实证件信息**）。",
        "",
        "## 总览",
        "",
        "| 指标 | 数值 | 阈值 | 结论 |",
        "| --- | --- | --- | --- |",
        f"| 图片数 | {report['imageCount']} | - | - |",
        f"| 字段准确率（逐项） | {report['fieldAccuracy']:.2%} | ≥ {report['thresholds']['field_accuracy']:.0%} | {'通过' if report['fieldAccuracy'] >= report['thresholds']['field_accuracy'] else '不通过'} |",
        f"| 整图全对率 | {report['exactMatch']:.2%} | ≥ {report['thresholds']['exact_match']:.0%} | {'通过' if report['exactMatch'] >= report['thresholds']['exact_match'] else '不通过'} |",
        f"| 校验拒绝率 | {report['rejectedRate']:.2%} | ≤ {report['thresholds']['rejected_rate']:.0%} | {'通过' if report['rejectedRate'] <= report['thresholds']['rejected_rate'] else '不通过'} |",
        f"| 识别平均置信度 | {report['avgScore']:.3f} | - | - |",
        "",
        f"**综合结论：{report['verdict']}**",
        "",
        "## 逐字段准确率",
        "",
        "| 字段 | 样本 | 正确 | 准确率 |",
        "| --- | --- | --- | --- |",
    ]
    for prop, item in report["perField"].items():
        lines.append(f"| `{prop}` | {item['total']} | {item['correct']} | {item['accuracy']:.2%} |")
    if report["failures"]:
        lines += ["", "## 未通过样例", ""]
        lines += [f"- {item}" for item in report["failures"]]
    else:
        lines += ["", "全部样例的期望字段均抽取正确。"]
    REPORT_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="OCR 抽取评测")
    parser.add_argument("--strict", action="store_true", help="未达阈值时退出码 1")
    args = parser.parse_args()

    if not CASES.exists():
        print(f"缺少标注文件 {CASES}，请先运行 python evals/ocr_cases.py")
        return 2

    report = run()
    write_report(report)
    print(json.dumps({k: v for k, v in report.items() if k not in ("rows", "perField")}, ensure_ascii=False, indent=2))
    print(f"逐字段: {json.dumps({k: v['accuracy'] for k, v in report['perField'].items()}, ensure_ascii=False)}")
    print(f"报告: {REPORT_MD}")
    if args.strict and report["verdict"] != "通过":
        print("OCR 评测未达阈值")
        return 1
    return 0


def run() -> Dict:
    return _run_local_impl()


if __name__ == "__main__":
    sys.exit(main())
