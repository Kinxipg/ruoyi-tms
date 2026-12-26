"""临时探针：验证 D1 姓名抽取与边界（跑完即删）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import FillRequest  # noqa: E402
from app.services import registry  # noqa: E402
from app.services.extract_rules import extract  # noqa: E402
from app.services.fill_service import fill_form  # noqa: E402

CASES = [
    ("driver", "张伟，手机13800138000，身份证330203198805124514，A2"),
    ("driver", "司机张伟，手机13900001111，A2驾照"),
    ("driver", "张伟是司机，手机13900001111"),
    ("vehicle", "车主李强驾驶浙B12345，载重30吨"),
    ("vehicle", "新增车辆，车牌浙B12345，黄牌，车型重型半挂牵引车，载重30吨，车长13.5米，车主宁波顺达物流有限公司，道路运输证号浙交运管宁字330203000123，保险到期2027年3月5日"),
    ("driver", "司机张伟，副司机李强，手机13900001111"),
    ("driver", "老王说今天不跑车"),
    ("driver", "新增驾驶员，手机13900002222"),
    ("driver", "登记驾驶员李静，手机13900002222，身份证330203199003071232，准驾车型B2，驾驶证号330203199003071232，驾驶证有效期2027年3月1日，备注夜间不跑长途"),
]

schema_map = {"driver": registry.get_registry().get("driver"), "vehicle": registry.get_registry().get("vehicle")}
os.environ["ASSISTANT_MOCK"] = "1"

for form_key, text in CASES:
    raw = extract(text, schema_map[form_key])
    data = fill_form(FillRequest(formKey=form_key, text=text), user="probe")
    picked = {k: (v.value, v.confidence) for k, v in raw.items() if k in ("driverName", "ownerName")}
    print("=" * 70)
    print(form_key, "|", text[:60])
    print("  name raw :", picked)
    print("  fields   :", data.fields)
    print("  low      :", [(i.label, i.value) for i in data.lowConfidence])
    print("  missing  :", [i.label for i in data.missing])
