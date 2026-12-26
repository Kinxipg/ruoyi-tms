"""FR13：数据源多候选必须同时给出展示 label 与可回填 value。"""

from app.models import RawField
from app.services.fill_service import judge_fields
from app.services.lookup import LookupOption
from app.services.registry import Schema, SchemaField


class FakeLookup:
    def search(self, provider, keyword="", limit=10, parent_value=None, scope=None):
        return [
            LookupOption(value=100, label="宁波顺达物流有限公司"),
            LookupOption(value=101, label="上海捷运运输有限公司"),
        ]


def test_ambiguous_datasource_carries_option_values():
    schema = Schema(
        form_key="shipment",
        title="运单信息",
        fields=[
            SchemaField(
                prop="carrierId",
                label="承运商",
                type="datasource",
                required=True,
                provider="carrier",
            )
        ],
    )
    judgement = judge_fields(
        schema,
        {"carrierId": RawField(value="物流", confidence=0.9)},
        {},
        {},
        lookup=FakeLookup(),
    )
    assert judgement.ambiguous_fields
    candidate = judgement.ambiguous_fields[0]
    assert candidate.options == ["宁波顺达物流有限公司", "上海捷运运输有限公司"]
    # 前端显示 options，写回 optionValues（主键）
    assert candidate.optionValues == [100, 101]
