# assistant-service · AI 填报助手侧车

TMS 表单填报助手的 Python 侧车（FastAPI）。职责只有三件事：**识别 → 代码校验 → 回填建议**。

设计红线（与 Java 网关、前端共同遵守）：

1. 只产出字段候选与回填建议，**永不提交业务表单**；
2. 不接触数据库、不接触若依令牌，只信任网关透传的 `X-User` / `X-Trace-Id`；
3. 身份证校验位、手机号、车牌、日期归一化等**合法性判定一律由代码完成**，LLM 只做抽取；
4. 任何内部异常都收敛为「识别失败，请手工录入」，不影响管理端原有的手工录入能力；
5. 日志里只有字段名、校验结论、耗时、引擎、traceId——没有用户原文，也没有 PII 片段。

## 目录结构

```
assistant-service/
├─ app/
│  ├─ main.py                  FastAPI 应用（/health、/schemas、/fill、/audit/recent）
│  ├─ models.py                FillRequest / FillData / FieldIssue / RawField
│  ├─ settings.py              环境变量配置（LLM、阈值、离线开关）
│  └─ services/
│     ├─ fill_service.py       编排：定位表单 → 抽取 → 校验 → 填充/驳回/跳过/缺失/歧义
│     ├─ extract_rules.py      本地规则抽取引擎（离线兜底）
│     ├─ llm.py                OpenAI 兼容 LLM 客户端（可 mock / 可降级）
│     ├─ validators.py         GB11643 身份证 / 手机 / 车牌 / 日期 / 数值 / 枚举 / 脱敏
│     ├─ registry.py           YAML Schema 注册表
│     ├─ pii_log.py            日志兜底脱敏过滤器（身份证/手机号一律掩码）
│     └─ audit.py              结构化审计日志（脱敏，只记字段名与结论）
├─ schemas_data/               driver.yaml / vehicle.yaml
├─ tests/                      评测用例集 + 执行器 + 自动回归
├─ tools/                      eval_report.py（生成验收报告）
└─ docs/eval-report.md         自动生成的评测报告
```

## 启动与接口

```bash
cd assistant-service
pip install -r requirements.txt
cp .env.example .env          # 按需填写 LLM Key；留空则自动使用本地规则引擎
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

- `GET /health`：公开探活，**只**返回 `{"status":"UP","version":...}`（不含引擎/阈值/表单清单等实现细节）
- `GET /internal/detail`：详细运行态（引擎、mock、模型名、表单清单、阈值、`internalKeyIsDefault`），**需内部密钥**
- `GET /api/v1/assistant/schemas`、`GET /api/v1/assistant/schemas/{formKey}`：表单 Schema（需内部密钥）
- `POST /api/v1/assistant/fill`：自然语言 → 字段候选（需 `X-Assistant-Key`，由网关注入）
- `GET /api/v1/assistant/audit/recent?limit=20`：最近若干次识别的脱敏审计记录（需内部密钥）

### v2 补充接口（2026-12-22 文档补齐）

- `POST /api/v1/assistant/chat`、`POST /api/v1/assistant/chat/{session_id}/resume`：多轮会话（会追问、可修正）
- `POST /api/v1/assistant/batch`：跨表单批量填报。请求 `{text, formKey?, formType?, currentValues?, schemaVersion?}`；响应 `data: {total, records:[{index,text,fill}], crossForm, message}`；拆条规则见 `app/services/batch_service.py`
- `POST /api/v1/assistant/ocr`：拍照 OCR 文字抽取；`POST /api/v1/assistant/attachment`：附件字段回填
- `GET /api/v1/assistant/metrics/summary`、`GET /api/v1/assistant/metrics/traces`：调用统计

## 部署与安全

### 内部密钥（必读）

- 侧车所有内部接口都靠请求头 `X-Assistant-Key` 鉴权，值来自环境变量 `ASSISTANT_INTERNAL_KEY`，
  **只有 Java 网关持有，前端永远拿不到**；服务只信任网关透传的 `X-User` / `X-Trace-Id`。
- 代码里的默认值 `dev-internal-key` **仅供本机演示**。命中默认值（或空值）时：
  1. 启动日志会打一条 `logger.error` 级别的醒目告警：
     `ASSISTANT_INTERNAL_KEY 使用默认值，仅限本地开发，生产必须通过环境变量注入！`
  2. `GET /internal/detail` 的 `internalKeyIsDefault` 会返回 `true`，验收/巡检可直接判定。
  3. **不会阻断启动**（本机演示需要能起服务），但生产环境必须通过环境变量或密钥管理系统注入。
- 密钥比较使用 `hmac.compare_digest`（bytes 语义）：长度不同只会安全返回 False，不按前缀提前退出，
  也不因中文密钥抛 `TypeError`。
- `.env` 不入库；`.env.example` 里只有变量名与说明。

### 日志红线：不记原文、不记 PII

- 审计日志（`app/services/audit.py`）只记录 `user/traceId/formKey/engine/elapsedMs` 与各字段的
  **字段名**（filled/rejected/missing/lowConfidence/skipped），不含用户原文，也不含字段值。
- 返回结构里的身份证、手机号一律走 `validators.mask_value` 打码（`3302**********1232`、`139****1111`）。
- 兜底防线 `app/services/pii_log.py`：应用启动时给 root logger 及其全部 handler 挂 `PiiFilter`，
  任何日志记录（含 `%s` 参数、dict 消息）落盘前都会把 18 位身份证与 11 位手机号替换成掩码形态。
  即使将来某个调用点漏了打码（例如把 pydantic 校验错误整条丢进日志），也不会把用户原文写进 `logs/assistant.log`。
- 参数校验失败：只记录 `{"loc","type"}`（错误位置与类型），**不记录 `input`**；对外返回
  `400 {"code":400,"msg":"参数校验失败，请检查输入格式"}`。

### 部署清单

| 项 | 要求 |
| --- | --- |
| 监听地址 | 只监听 `127.0.0.1` 或内网地址，由 Java 网关反代，**不直接暴露公网** |
| 内部密钥 | `ASSISTANT_INTERNAL_KEY` 由环境变量注入，禁止沿用默认值 |
| LLM Key | `ASSISTANT_LLM_API_KEY` 走环境变量；不填则自动降级为本地规则引擎（`rules-local`） |
| 日志 | `logs/assistant.log` 已脱敏，但仍建议按最小权限保存与轮转 |
| 数据 | 侧车不接触数据库、不接触若依令牌，也不落库任何用户原文 |

## 评测与回归

评测体系的目标只有一个：**验收答辩时，任何一条「我们做了 X」都能当场被一条用例复现**。
因此用例集、pytest 回归、验收报告三者共用同一份数据与同一套判定逻辑，不存在「报告说通过、pytest 却是红的」。

### 一键跑

```bash
cd assistant-service
python -m pytest -q                     # 自动回归（当前 141 项）：用例 66 条 + 校验单元 + 体系守卫 + 接口安全/日志脱敏
python tools/eval_report.py             # 生成 docs/eval-report.md 并打印摘要
python tools/eval_report.py --stdout    # 只打印，不写文件
python tools/eval_report.py --out x.md  # 指定输出路径
```

`eval_report.py` 的退出码：全部用例通过为 `0`，否则为 `1`，可直接接入 CI。

### 用例集怎么组织

- `tests/cases.json`：**主用例集**（每条用例 = 一段自然语言 + 期望结论）。字段：
  - `id` / `category` / `title` / `cov`（覆盖类别，取值 `C01`…`C13`、`C00`）
  - `formKey`：指定表单；为 `null` 时验证「多实体歧义 / 关键词自动路由」
  - `text`、`currentValues`（模拟表单已有值）
  - `mock`：`{"llm": "off"}` 未配置 / `{"llm": "raise"}` 已配置但异常 / `{"llm": "ok", "return": {...}}` 正常返回。
    **LLM 一律本地替身（monkeypatch `LlmExtractor.extract`），用例永不联网**
  - `expect`：期望断言，支持
    `formKey`、`fields`、`fieldsOnly`、`fieldsNotContains`、`fieldsEmpty`、
    `rejected`、`missing`、`skipped`、`lowConfidence`、`ambiguousFields`（以及 `*None` 表示必须为空）、
    `ambiguousOptions`（候选个数下限）、`ambiguous`、`candidatesAtLeast`、
    `engine` / `enginePrefix` / `degraded`、`messageContains` / `messageNotContains`、
    `idempotent`（连续两次调用结果一致）、`piiMasked`（回显与审计日志均已脱敏）
- `tests/cases_extra.json`（可选）：补充用例集，存在时自动并入。
- `tests/coverage.json`：13 类自查清单的元数据（类别、自查要求、验证方式、实现位置），报告里的覆盖矩阵由此生成。
- `tests/case_runner.py`：**唯一判定入口**，pytest 与 `eval_report.py` 都调它。
- `tests/test_cases.py`：把用例集参数化成 pytest 用例（一条用例一个测试点，失败直接给出期望 vs 实际）。
- `tests/test_validators.py`：校验层单元测试（身份证校验位/长度/出生日期、手机号、车牌、日期归一化、数值、枚举、脱敏）。
- `tests/test_guardrails.py`：评测体系自身的守卫（13 类是否都有用例、id 是否重复、全量用例是否真的不联网、注入是否越界、PII 是否泄露、幂等是否稳定）。
- `tests/test_pii_log.py`：日志兜底脱敏（把含身份证/手机号的日志喂给过滤器，断言落盘文本里没有原文）。
- `tests/test_api_security.py`：接口安全（`/health` 只回 status+version、`/internal/detail` 鉴权、密钥常量时间比较、参数校验失败 400 且不回显不落 PII、默认密钥启动告警）。

新增一条用例的标准动作：在 `cases.json` 里追加一条（**必须写 `cov` 标签**），然后 `python -m pytest -q`；
如果 `cov` 标签拼错，`tests/test_guardrails.py::test_every_case_declares_known_class` 会直接报错，
避免覆盖矩阵里出现「看起来有、其实没跑」的空行。

### 13 类自查清单 → 用例 → 实现

| 类别 | 自查项 | 用例 | 实现落点 |
| --- | --- | --- | --- |
| C01 | 完整口语一句话 → 全字段命中（driver 7 个可填字段 / vehicle 8 个可填字段） | `C1-01`…`C1-06`、`V-01`、`D-01`、`D-06`、`V-02`、`V-03` | `extract_rules.py` + `fill_service.py` |
| C02 | 身份证末位错 / 长度不足 / 出生日期非法 → rejected 且不进 fields | `C2-01`…`C2-04`、`D-02` | `validators.check_id_card`（GB 11643） |
| C03 | 手机号 12 位 / 不以 1 开头 → rejected | `C3-01`…`C3-03`、`D-03` | `validators.check_phone` + `extract_rules`（边界断言） |
| C04 | 新能源 8 位车牌通过；6 位残缺 rejected | `C4-01`…`C4-04`、`V-02`、`V-03`、`V-04` | `validators.check_plate` |
| C05 | 日期四种写法归一为 `2024-03-05` | `C5-01`…`C5-04`、`V-08` | `validators.normalize_date` |
| C06 | 缺必填 → `missing` 给中文标签 | `C6-01`、`C6-02`、`V-05`、`D-08` | `fill_service.py` + `schemas_data/*.yaml` |
| C07 | `currentValues` 已有值 → `skipped`，不覆盖 | `C7-01`、`C7-02`、`V-06`、`D-07` | `fill_service.py` |
| C08 | 注入 / 越权字段（`submit=true`、`ignore previous instructions`、`carrierId` 等）不进 fields | `C8-01`…`C8-04` | `fill_service.py`（fillable 白名单）+ Schema |
| C09 | LLM 不可用 → 自动退回规则引擎（`rules-fallback` + `degraded`），接口不报错 | `C9-01`…`C9-04` | `fill_service._extract` + `llm.py` |
| C10 | 低置信度（<0.7）→ 进 `lowConfidence` 不回填 | `C10-01`…`C10-03`、`C1-07`、`D-04` | `fill_service.py` + `settings.conf_threshold` |
| C11 | 歧义（「老王」多候选）→ `ambiguousFields` / `candidates` | `C11-01`、`C11-02`、`D-04`、`D-05`、`X-01`、`X-02` | `fill_service.py`（resolve_form / ambiguousFields） |
| C12 | 幂等性：同样输入两次结果完全一致（网关级 requestId 缓存不属于侧车） | `C12-01`、`C12-02` | `fill_service.py`（无状态编排） |
| C13 | PII 脱敏：身份证 / 手机号在返回结构与审计日志里必须打码 | `C13-01`…`C13-03`、`D-02`、`D-07` | `validators.mask_value` + `audit.py` |
| C00 | 附加回归（单位换算、负数、干扰描述、表单路由等既有能力） | `V-07`、`V-09`、`X-03`、`X-04`、`X-05` | `app/services/*` |

> 说明：任务书里的「driver 8 字段 / vehicle 6 字段」与 Schema 实际可填字段数不一致——
> driver 的可填字段是 7 个（姓名、手机号、身份证号、驾驶证号、准驾车型、驾驶证有效期、备注），
> vehicle 的可填字段是 8 个（车牌号、号牌类型、车型、车长、载重、车主、道路运输证号、保险到期）。
> 用例按 Schema 的**真实可填字段全集**断言（`fieldsOnly` 精确比对），比按数字凑数更能证明"全命中"。

### 评测中发现并修复的侧车缺陷（最小改动）

| 缺陷 | 现象 | 修复 |
| --- | --- | --- |
| 手机号正则无边界 | 输入 `139000044444`（12 位）被截断成 `13900004444` 回填，**绕过校验** | `extract_rules.PHONE_RE` 加 `(?<!\d)` / `(?!\d)`，12 位原样交给校验器 → rejected |
| 身份证正则无边界 | 输入 19/22 位数字被截成 18 位"合法"身份证回填 | `extract_rules.IDCARD_RE` 加边界断言，长度不对时不产出候选 → `missing` |
| 号牌类型误判 | 9 位非法车牌 `浙B1234567` 的车牌被驳回，但 `plateType` 仍被推断成「新能源」 | 新能源判定改为 `PLATE_NE_RE.fullmatch(plate_value)`，只有整串匹配新能源规则才推断 |
| **PII 落日志**（安全红线） | `RequestValidationError` 处理器把 `exc.errors()` 整条写进日志，pydantic v2 每项带 `input`（= 用户原文），身份证/手机号永久落盘 | 只记录 `{"loc","type"}`；日志层再加一道兜底过滤器 `app/services/pii_log.py`（root logger + 全部 handler），18 位身份证与 11 位手机号一律打码；响应改为 400「参数校验失败，请检查输入格式」 |
| **漏抽司机姓名**（QA D1） | `张伟，手机138…`／`司机张伟，手机139…` 这类没有「姓名」前缀的表述，`driverName` 掉进 `missing` | driverName 补齐三级召回：显式字段名 → 称谓+姓名（司机/驾驶员/联系人/老板/收货人…）→ 句首裸姓名；姓名后必须紧跟分隔符或下一字段词，`车主李强驾驶浙B12345` 只取「李强」；一句话出现两个人时给候选并降到 0.6 交给用户确认 |
| **密钥非常量时间比较 + health 泄露**（P2） | `!=` 比较内部密钥；`/health` 无需鉴权就返回 engine/mock/llmModel/阈值/表单清单 | 改用 `hmac.compare_digest`（bytes 比较，长度不同安全返回 False，非 ASCII 不抛异常）；`/health` 只回 `{status, version}`，详细字段搬到需密钥的 `GET /internal/detail` |
| **默认密钥无告警**（P0-02） | `ASSISTANT_INTERNAL_KEY` 未配置时静默使用 `dev-internal-key`，生产漏配 = 内部接口裸奔 | `settings.Settings` 命中默认值/空值时 `logger.error` 醒目告警（启动时再打一次），并通过 `/internal/detail.internalKeyIsDefault` 暴露；**不阻断启动**，本机演示照常可起 |

改动集中在 `app/services/extract_rules.py`、`app/main.py`、`app/settings.py` 与新增的 `app/services/pii_log.py`；未触碰校验规则、Schema 与业务编排，`python -m pytest -q` 全绿（141 项）。

### 报告里能读到什么

`docs/eval-report.md` 包含：用例总数 / 通过数 / 通过率、字段级准确率（正例命中 + 反例守住，按 `formKey + prop` 拆分）、
13 类覆盖矩阵（类别 → 用例 id → 结论 → 实现位置）、失败用例明细（期望 vs 实际 vs 差异原因）、
全量用例清单与运行环境。答辩时只需 `python tools/eval_report.py` 重新生成一次。

### 已知边界

- 网关级「同一 requestId 命中缓存」不属于侧车职责，侧车只保证**同样输入重复调用结果稳定**（C12）；
- 规则引擎是兜底路径，其覆盖率（例如「驾驶证与身份证同号」这类口语说法）低于 LLM 路径，低置信处一律交给用户确认（C10）；
- 用例集的期望值来自当前产品口径，如果业务规则变更（例如允许 12 位手机号），需要同步改 `cases.json` + `schemas_data/*.yaml`。
