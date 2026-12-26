# 若依 TMS 接口冒烟 / 回归脚本

`tools\tms_smoke.py` 是一套**可重复执行**的接口冒烟脚本，覆盖管理端认证、承运商端认证、基础档案 CRUD、订单与配载、运单状态机、回单审核、安全回归共 **29 条用例**。

- 只依赖 **Python 3 标准库**（`urllib`、`json`、`socket`、`subprocess`、`hashlib`、`random`、`argparse`），不需要 `pip install` 任何东西。
- 不修改任何后端 / 前端源码，不重启服务，不执行 DDL。
- 自建数据全部带 `SMOKE-<随机后缀>` 标记，运行前后自动清理，**可以反复跑**。

---

## 1. 前置条件

| 项 | 值 | 说明 |
| --- | --- | --- |
| 后端 | `http://127.0.0.1:8082` | 需已启动；脚本启动时会自动探测 |
| MySQL | `mysql --host=127.0.0.1 --port=3307 --user=root --password=123456 -D ry-vue` | 用于清理自建数据；连不上不影响断言，只是清理降级 |
| Redis | `127.0.0.1:6379`（无密码） | 用来自动解图形验证码、清理登录失败计数 |

环境变量（Windows 控制台中文乱码时建议加）：

```powershell
$env:PYTHONIOENCODING='utf-8'; $env:PYTHONUTF8='1'
```

## 2. 怎么跑

```powershell
cd <项目根目录>

# 全量跑（推荐）
python tools\tms_smoke.py

# 只看用例清单，不发请求
python tools\tms_smoke.py --list

# 只跑匹配关键字的用例（匹配 id 或标题，忽略大小写）
python tools\tms_smoke.py --only 登录
python tools\tms_smoke.py --only C2

# 指向别的后端 + 打印每个请求的详情
python tools\tms_smoke.py --base http://127.0.0.1:8082 --verbose

# 跳过数据库清理（排查残留数据时用；也可以不传 --mysql 自动跳过）
python tools\tms_smoke.py --no-db-clean
```

### 参数

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `--base` | `http://127.0.0.1:8082` | 后端根地址 |
| `--only` | 空 | 关键字过滤（可多次传入，任一命中即跑） |
| `--verbose` | 关 | 打印每个请求的 method/URL/耗时/状态码/响应体前 800 字符 |
| `--list` | 关 | 列出全部用例后退出 |
| `--no-db-clean` | 关 | 不调用 `mysql.exe` 清理自建数据 |
| `--mysql` | `mysql` | MySQL 客户端路径 |
| `--timeout` | `20` | 单请求超时秒数 |
| `--tag` | 随机 6 位 | 覆盖数据标记后缀（默认每次运行随机生成，互不干扰） |

### 退出码

- `0`：所有用例 PASS（允许 SKIP，例如"演示数据已存在"）
- `1`：存在 FAIL

### 输出格式

```
==============================================================================
若依 TMS 接口冒烟脚本  后端=http://127.0.0.1:8082
数据标记=SMOKE-S3C661F  用例数=29  时间=2026-11-30 21:17:31
==============================================================================
[准备] 预清理历史残留：成功
[准备] 预清理限流计数：已清理 2 个计数键
[PASS] C01 管理端登录成功 (1/29, 129ms)
...
[FAIL] C07 xxx -> 期望 400 实际 200 body={"msg":"...","code":200}
[SKIP] C10 新增承运商 -> 依赖的前置数据不存在（admin_token），相关前置用例可能失败或跳过
------------------------------------------------------------------------------
[清理] 清理自建数据：成功
[清理] 清理限流计数：已清理 4 个计数键
==============================================================================
汇总：总数=29  通过=29  失败=0  跳过=0  耗时=2.14s
结论：全部通过
==============================================================================
```

失败时额外打印**响应体前 500 字符**，并在结尾汇总"失败清单"（id + 标题），方便直接定位。
`[SKIP]` 的语义是"前置数据没拿到"，通常意味着前面的用例已 FAIL；它不会把失败掩盖成通过 —— 结尾仍以 FAIL 数量决定退出码。

## 3. 用例清单

### 认证（C01–C06）

| id | 标题 | 断言要点 |
| --- | --- | --- |
| C01 | 管理端登录成功 | `POST /login` → `code=200` 且返回非空 `token`（JWT） |
| C02 | 管理端密码错误 | `code=500` 且 `msg` 含"密码"，不返回 token |
| C03 | 承运商登录成功（`username`） | `POST /tms/app/login` → `data.token` 非空、`data.carrierId` 存在 |
| C04 | 承运商登录兼容 `loginName` 别名 | 同账号改用 `loginName` 字段仍能登录 |
| C05 | 承运商密码错误 | `code=500` 且 `msg` 含"密码"或"错误"；用例结束立刻 `DEL tms_login_fail:carrier01`，避免演示账号被锁 10 分钟 |
| C06 | 无 token 访问承运商端 | `GET /tms/app/shipment/list` 无 token → `code=401`（HTTP 可能被 Spring 转成 401/403） |

### 基础档案 CRUD（C10–C15，全部自建）

| id | 标题 | 断言要点 |
| --- | --- | --- |
| C10 | 新增承运商 | `POST /tms/carrier`；若返回"已存在"则识别为已知项并 SKIP |
| C11 | 承运商列表能查到 | `GET /tms/carrier/list` 按 `carrierCode` 命中，且密码字段已被脱敏为空 |
| C12 | 新增司机 | 绑定 C10 承运商；身份证号按 GB11643 校验位算法生成 |
| C13 | 新增车辆 | 车牌 `浙ASM###`（符合普通车牌正则） |
| C14 | 重复车牌被拒 | 再次提交同车牌 → `code=500` 且 `msg` 含"车牌号已存在" |
| C15 | 新建承运商账号可登录 | 用新账号取 token 存入 `smoke_carrier_token`，供 C30–C37 使用 |

### 订单与配载（C20–C24）

| id | 标题 | 断言要点 |
| --- | --- | --- |
| C20 | 新增订单 | `POST /tms/order`（1 条明细、计划 10 吨）→ 返回 `orderId`；`dispatchStatus=0`、`totalDispatchedQty=0` |
| C21 | 可配载列表能查到 | `GET /tms/order/dispatchable` 命中订单号且 `remainQty>0` |
| C22 | 按明细配载建单 | `POST /tms/shipment/createByOrders` 配 3 吨 → 运单 `status=20`，订单 `totalDispatchedQty=3` |
| C23 | 超量配载整单回滚 | 对同一明细再配 8 吨 → 失败（"剩余可配载数量不足"），订单 `totalDispatchedQty` 与运单数量均不变 |
| C24 | 删运单后回退 | 独立订单配 2 吨 → `DELETE /tms/shipment/{id}` → 订单 `totalDispatchedQty=0`、`dispatchStatus=0` |

### 运单状态机（C30–C37，用 C22 的运单）

| id | 标题 | 断言要点 |
| --- | --- | --- |
| C30 | 承运商派车 | `POST /tms/app/shipment/{id}/assign`（driverId/vehicleId 属本承运商）→ `code=200` |
| C31 | 重复派车幂等 | 相同司机+车辆再派一次 → 仍 `code=200` |
| C32 | 提货确认 | `POST /tms/app/shipment/{id}/pickup`（shipTime）→ 运单 `status=30` |
| C33 | 状态已变更后再派车 | 提货后派车 → 失败，`msg` 含"待提货"或"状态已变更" |
| C34 | 提交回单 | `multipart POST /tms/app/shipment/{id}/pod`，两张 1×1 PNG 作为 `signPhotoFile`/`reweightPhotoFile` → 返回 `podId`、`auditStatus=0`、图片 URL 以 `/profile/upload/` 开头 |
| C35 | 审核通过 | `POST /tms/pod/audit`（auditStatus='1'）→ 运单 `status=40` |
| C36 | 重复审核失败 | 同一回单再审核 → 失败（"已审核"） |
| C37 | 时间轴 | `GET /tms/shipment/{id}/timeline` ≥3 条，`create→assign→pickup→pod→pod_audit` 顺序单调不倒退 |

### 安全回归（C50–C53）

| id | 标题 | 断言要点 |
| --- | --- | --- |
| C50 | 匿名访问管理端接口 | `/tms/carrier/list` 无 token → `code=401`（HTTP 可能仍是 200，故双断言） |
| C51 | 承运商 token 越权 | 用承运商 token 访问 `/tms/carrier/list` → 401/403 |
| C52 | Druid 控制台不对外 | `/druid/index.html` 匿名：非 200，或 302 到登录；若 200 则要求是登录页（body 不含 `druid stat` 监控数据） |
| C53 | 管理端 token 不能用改承运商端 | 管理端 JWT 访问 `/tms/app/shipment/list` → 401/403 |

## 4. 如何新增用例

脚本采用**装饰器注册**：在 `tools\tms_smoke.py` 里加一个带 `@case(id, title)` 的函数即可，无需改动主流程。

```python
@case("C60", "运单列表按状态过滤")
def case_shipment_list_filter(ctx):
    """GET /tms/shipment/list?status=20 只返回待提货运单"""
    token = ctx.require("admin_token")[0]        # 拿前置数据；缺失即 SKIP
    resp = ctx.http.get("/tms/shipment/list", params={"status": "20"},
                        headers=ctx.admin_headers(token))
    expect_code(resp, 200)                        # 断言 code 字段
    rows = resp.json().get("rows") or []
    expect(all(str(r.get("status")) == "20" for r in rows),
           "返回了非 20 状态的运单：%s" % [r.get("status") for r in rows])
    ctx.set_state("pending_shipment_count", len(rows))   # 供后续用例使用
```

约定与可用工具：

| 名称 | 用途 |
| --- | --- |
| `expect(cond, msg)` | 布尔断言，失败抛 `AssertionFailure`（记 FAIL） |
| `expect_code(resp, 200)` / `expect_http(resp, 401)` | 断言业务 `code` / HTTP 状态码 |
| `expect_fail(resp, *keywords)` | 断言"应该失败"：`code != 200` 且 `msg` 命中关键字之一 |
| `expect_contains(resp, "文字")` | 断言响应体包含文字 |
| `SkipCase(...)` | 主动跳过（例如"演示数据已存在"），输出 `[SKIP]` 且不算失败 |
| `ctx.http.request(method, path, body=, params=, headers=, raw=, content_type=, follow_redirect=)` | 统一 HTTP 出口；`body` 自动 JSON 序列化；`params` 自动 `urlencode`（**中文参数必须走 `params`**，否则 urllib 报 `UnicodeEncodeError`） |
| `ctx.require(*keys)` | 取前置数据，缺失抛 `SkipCase` 并说明缺哪个 |
| `ctx.set_state(k, v)` / `ctx.state(k)` | 用例间共享数据 |
| `ctx.values` / `ctx.admin_token` 等属性 | 前置数据实际存放处（`require` 两处都查） |
| `ctx.redis.cmd("DEL", key)` | 直接操作 Redis（清理限流计数、登录失败计数） |
| `ctx.mark` | 本次运行的数据标记（`SMOKE-XXXXXX`），写进 `remark`/`carrierCode` 便于清理 |

辅助构造器：`create_order(ctx, ...)`、`create_shipment(ctx, ...)`、`get_order_detail(...)`、`multipart_body(...)`、`make_id_card(...)`、`shipment_status(resp)`。

**注意**：`@case` 的执行顺序 = 函数在文件中的定义顺序；有前置依赖的用例请放在被依赖用例之后（例如状态机用例必须在 C22 之后）。

## 5. 数据自建自清与幂等策略

1. **唯一后缀**：每次运行生成 `--tag`（默认随机 6 位），所有自建数据的 `remark` 写成 `SMOKE-<tag>`，承运商编码/账号写成 `SMOKE-<tag>`，订单客户名写成 `SMOKE...`，通过 `LIKE 'SMOKE%'` 精确定位。
2. **三段清理**：`[准备]` 运行前清理上一次的残留（防上次被 Ctrl+C 中断）→ 业务用例自建数据 → `[清理]` 运行后按标记删除：
   - 先删 `tms_shipment_log` / `tms_pod_record` / `tms_shipment_load` / `tms_shipment`（子表先删，规避运单被"有派车信息不允许删除"的校验）
   - 再删 `tms_order_detail` / `tms_order`
   - 最后删 `tms_driver` / `tms_vehicle` / `tms_carrier`
   - 全部走 `mysql.exe -e "DELETE ..."`（`--force` 容错，连不上仅打印告警）
3. **Redis 清理**：`tms_login_fail:carrier01` 及新账号（防锁号）。
4. **不动演示数据**：不写 carrier01/100、driver 100–104、vehicle 100–103、order 100–105、shipment 100–105 的任何字段；状态机全流程使用 C10 新建的承运商与其名下司机/车辆，天然隔离。
5. **可容忍失败**：`--only` 过滤、`SKIP` 语义、附件标记唯一化，使得"重复跑、单条跑、服务刚重启"都不会因为残留数据而连锁失败。

已验证：连续运行两次，均为 **29/29 PASS、0 失败、0 跳过**（约 2 秒/次）。

## 6. 已知限制与排查

| 现象 | 说明 |
| --- | --- |
| 管理端登录要求图形验证码 | 脚本先看 `GET /captchaImage` 的 `captchaEnabled`：为 `true` 时自动用标准库 socket 读 Redis `captcha_codes:<uuid>` 取答案（数学题取 `@` 之后的值），为 `false` 时直接登录。两种配置都能跑，无需人工介入。 |
| C52 在本机访问出现 200 | Druid 允许 `127.0.0.1` 匿名访问，本机会拿到**登录页**而不是监控数据页；脚本判据是"非 200 / 302"或"200 但是登录页且无 `druid stat`"。从其他机器访问应为 403/302。 |
| upload 目录会累积 2 张 1×1 PNG | C34 需要真实图片上传，每次运行在 `profile/upload/` 留下两个极小 PNG（无业务引用）。如介意可定期清理该目录下对应日期的文件。 |
| SKIP 大量出现 | 一般意味着前置用例 FAIL（如同步 token 取不到）。先看第一条 FAIL 的响应体。 |
| 排查残留数据 | `--no-db-clean` 保留数据后，用 `SELECT ... WHERE remark LIKE 'SMOKE-%'` 手工核对；`--verbose` 可看到每条请求详情。 |
