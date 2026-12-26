"""开发者自检：不启动 HTTP，直接跑一遍抽取 + 校验链路，确认规则引擎可用。"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import FillRequest  # noqa: E402
from app.services.fill_service import fill_form  # noqa: E402
from app.services.registry import get_registry  # noqa: E402


def id_with_check(body17: str) -> str:
    weights = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
    codes = "10X98765432"
    total = sum(int(ch) * weights[idx] for idx, ch in enumerate(body17))
    return body17 + codes[total % 11]


def run(name: str, text: str, form_key=None, current=None) -> None:
    payload = FillRequest(formKey=form_key, text=text, currentValues=current or {})
    data = fill_form(payload, user="selfcheck")
    print("=" * 78)
    print("用例：", name)
    print("输入：", text)
    print("引擎：", data.engine, "耗时：", data.elapsedMs, "ms")
    print("表单：", data.formKey, data.formTitle, data.routePath)
    print("回填：", json.dumps(data.fields, ensure_ascii=False))
    print("跳过：", [(i.label, i.reason) for i in data.skipped])
    print("驳回：", [(i.label, i.reason) for i in data.rejected])
    print("低置信：", [(i.label, i.confidence, i.reason) for i in data.lowConfidence])
    print("歧义字段：", [(i.label, i.options) for i in data.ambiguousFields])
    print("缺必填：", [i.label for i in data.missing])
    print("候选表单：", [(c.formTitle, c.score) for c in data.candidates])
    print("提示：", data.message)


if __name__ == "__main__":
    registry = get_registry()
    print("已加载表单 schema：", registry.keys())

    valid_id = id_with_check("33020319900307123")
    print("自检用合法身份证：", valid_id)

    run(
        "车辆-规范表达",
        "新增车辆，车牌浙B12345，车型重型半挂牵引车，载重30吨，车长13.5米，"
        "车主宁波顺达物流有限公司，道路运输证号浙交运管甬字330203000123，保险到期2027年3月1日",
    )
    run(
        "司机-规范表达",
        f"新增驾驶员李静，手机号13900002222，身份证{valid_id}，准驾车型B2，驾驶证号{valid_id}，备注夜间不跑长途",
    )
    run("车辆-口语表达", "我今天要录一台黄牌的大货车，车牌是浙A8888挂，核定 18.5 吨，车主王建国")
    run("司机-缺必填", "帮我加个司机，姓赵，电话 13900003333")
    run("非法身份证", "登记司机张三，身份证110101199003071234，手机13800004444")
    run("已有值不覆盖", "司机姓名李静，手机号13900002222", form_key="driver", current={"driverName": "张伟"})
    run("表单歧义", "帮我录一辆车和一个司机")
    run("超范围文本无表单", "今天天气不错，帮我看看明天的车次安排")
