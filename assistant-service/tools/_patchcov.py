"""临时脚本：补充 coverage.json 中 C01/C10 的验证说明（跑完即删）。"""
import io
import json

PATH = "tests/coverage.json"
with io.open(PATH, encoding="utf-8") as fh:
    items = json.load(fh)

patch = {
    "C01": {
        "requirement": (
            "一句话口语描述能同时命中全部字段：driver / vehicle 的可填字段必须全部命中，且不产生驳回/缺失；"
            "没有「姓名」前缀的口语说法（「司机张伟」「张伟，手机138…」）也必须能抽出姓名（QA 报告 D1）。"
        ),
        "howVerified": (
            "端到端（rules-local）跑完整句，用 fieldsOnly 断言字段集合与期望完全一致；"
            "C1-04…C1-06 覆盖「称谓+姓名」「句首裸姓名」「姓名不吞后文车牌」三种口语形态。"
        ),
    },
    "C10": {
        "howVerified": (
            "分别用 LLM 替身返回 0.50/0.62 与规则引擎原生的低置信候选，断言进 lowConfidence 且不写入 fields；"
            "C1-07 覆盖「一句话出现两个不同的人」→ 给候选、降置信、交给用户确认。"
        ),
    },
}

for item in items:
    change = patch.get(item.get("id"))
    if change:
        item.update(change)

with io.open(PATH, "w", encoding="utf-8", newline="\n") as fh:
    json.dump(items, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
print("patched:", sorted(patch))
