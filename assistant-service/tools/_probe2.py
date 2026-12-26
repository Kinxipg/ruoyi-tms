"""临时探针 v2（用完即删）。"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import FillRequest  # noqa: E402
from app.services.fill_service import fill_form  # noqa: E402
from app.services.validators import check_id_card  # noqa: E402

WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
CODES = "10X98765432"


def make_id(body17):
    total = sum(int(c) * WEIGHTS[i] for i, c in enumerate(body17))
    return body17 + CODES[total % 11]


x_ids = []
for seq in range(10, 99):
    body = "33020319900307" + str(seq).zfill(3)
    full = make_id(body)
    if full.endswith("X"):
        x_ids.append(full)
print("X 结尾可用身份证：", x_ids[:3], [check_id_card(v) for v in x_ids[:2]])

print("19 位身份证文本规则引擎结果：")


def show(name, form_key, text, current=None):
    data = fill_form(FillRequest(formKey=form_key, text=text, currentValues=current or {}), user="probe")
    print("\n--", name, "| engine=", data.engine, "| amb=", data.ambiguous)
    print("   fields:", json.dumps(data.fields, ensure_ascii=False))
    print("   rejected:", [(i.label, i.value, i.reason) for i in data.rejected])
    print("   low:", [(i.label, i.value) for i in data.lowConfidence])
    print("   missing:", [i.label for i in data.missing])
    print("   skipped:", [(i.label, i.value) for i in data.skipped])
    print("   ambF:", [(i.label, i.options) for i in data.ambiguousFields])
    print("   cand:", [(c.formKey, c.score) for c in data.candidates])
    print("   msg:", data.message)


show("id-19", "driver", "登记司机张三，身份证3302031990030712321234，手机13800004444，准驾车型C1")
show("plate-9", "vehicle", "新增车辆，车牌浙B1234567，车型重型厢式货车，载重 20 吨")
show("plate-lower", "vehicle", "新增车辆，车牌浙b12345，车型重型厢式货车，载重 20 吨")
show("two-phones", "driver", "司机吴磊，手机13700006666，备用手机13700007777，身份证330203199003071232，驾驶号330203199003071232，准驾B2")
show("two-phones2", "driver", "司机吴磊，手机13700006666，备用手机13700007777，身份证330203199003071232，驾驶证号330203199003071232，准驾B2")
CUR = {
    "driverName": "已存在",
    "phone": "13900001111",
    "idCard": "110101199003071233",
    "licenseNo": "X0001",
    "licenseType": "C1",
    "licenseExpire": "2030-01-01",
    "remark": "已存在备注",
}
show("all-existing", "driver", "司机李静，手机13900002222，身份证330203199003071232，准驾车型B2，驾驶证号330203199003071232，驾驶证有效期2027年3月1日，备注夜间不跑长途", CUR)
show("unrelated", None, "今天天气不错，帮我看看明天的车次安排")
show("vehicle-type-only", "vehicle", "新增一辆重型厢式货车")
show("idcard-x", "driver", "司机张三，身份证%s，手机13800004444，准驾车型C1，驾驶证号%s" % (x_ids[0], x_ids[0]))
show("multi-entity", None, "帮我录一辆车和一个司机")
