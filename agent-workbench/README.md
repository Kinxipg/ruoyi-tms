# TMS Agent 工作台

> 基于 **DeepSeek Harness（DSH）源码的 Agent 内核思路**，为若依 TMS 运输管理系统实现的智能调度工作台。
> 用自然语言下达调度指令，Agent 自己查数据、配载建单、派车提货、审核回单，过程与审计全程可见。

![空状态](docs/screenshots/empty.png)

![若依管理端内置入口](docs/screenshots/ruoyi-dialog.png)

## 1. 它解决什么问题

TMS 的日常调度是典型的多页面、多表单、强状态机操作：先查订单余量，再配载建单，再派车、提货，最后审回单。调度员一天要在订单、运单、回单三个模块之间来回切换，重复劳动多、状态容易看漏。

这个工作台把「人找菜单」变成「人下指令」：

- **只读分析**：一句话拿到全局待处理（待审回单、可配载订单、待派车运单）。
- **全自动执行**：一句话完成配载建单、批量调度、派车、提货确认、回单审核。
- **过程透明**：每次工具调用都以卡片展示参数、耗时、结果；每个写操作都落审计文件。
- **边界清晰**：只读模式下一律拦截写操作；写工具带业务校验（状态机、余量、归属、批量上限）。

## 2. 与 DeepSeek Harness 的关系

本工作台不是把 DSH 当作黑盒调用，而是**按 DSH 的 Agent 分层方式重写了一套轻量内核**，让「调度业务」和「Agent 运行时」解耦。对照关系如下：

| DSH 源码中的分层 | 本项目的实现 | 说明 |
| --- | --- | --- |
| `dsh-agent` / agent loop | `server/kernel/agent.js` | 多步循环、流式增量、工具调用、用量记账、运行取消 |
| `dsh-tools` | `server/kernel/tools.js` | ToolDefinition 注册、JSON Schema、权限闸门、超时、结果裁剪、审计回调 |
| 会话事件流（Web 端） | `server/kernel/bus.js` + SSE | 事件先缓冲后推送，支持 `?from=seq` 断线回放 |
| `dsh-session` | `server/kernel/session.js` | 一会话一 JSON，tmp+rename 原子写，重启可续聊 |
| system prompt / context | `server/kernel/prompt.js` | 身份、业务规则、工具规范、回答风格四段式 |
| 模型适配层 | `server/kernel/llm.js` | OpenAI 兼容 `/chat/completions` 流式解析，`reasoning_content` 透传 |
| 工具生态（MCP/插件） | `server/tms/tools.js` | 41 个 TMS 业务工具 + 1 个任务计划工具，读写分离、分类展示 |

这样做的两个理由：

1. **不污染 DSH 运行时**：DSH 是通用 Agent 宿主，TMS 的鉴权、Redis 验证码、承运商登录态都是业务特有的，放在独立进程更安全、也更容易部署到服务器。
2. **保留可迁移性**：内核四个模块（agent/tools/bus/session）没有 TMS 依赖，后续可以整体搬进 DSH 插件，作为 `Service` 注册，或把 `server/tms/tools.js` 改写成 MCP Server 供 DSH 直接调用。

## 3. 快速开始

### 3.1 前置条件

- 若依 TMS 后端已在 `http://127.0.0.1:8082` 运行（MySQL、Redis 正常）。
- Node.js ≥ 20（开发机实测 v24.21.0）。
- 根目录存在 `.llm-relay.json`（模型网关地址与 key）与 `.admin_token`（若依管理员 JWT；过期后工作台会用验证码自动续期）。

### 3.2 启动

```bash
cd agent-workbench
npm start          # http://127.0.0.1:8100
```

开发模式（改动自动重启）：

```bash
npm run dev
```

### 3.3 配置

配置优先级：`config.json` < 环境变量 `AW_*`。常用项：

| 配置 | 默认值 | 说明 |
| --- | --- | --- |
| `server.port` | `8100` | 工作台端口 |
| `llm.model` | `cn:hy4flash` | 模型名（需支持 tool calling） |
| `llm.temperature` | `0.2` | 调度场景建议低温 |
| `llm.maxSteps` | `24` | 单次任务最大步数 |
| `tms.baseUrl` | `http://127.0.0.1:8082` | 若依后端地址 |
| `tms.carriers[]` | 100/101 | 演示用承运商账号，用于运输侧动作（派车/提货/回单提交） |
| `policy.defaultMode` | `auto` | 默认模式；生产建议 `readonly` |
| `policy.maxBatch` | `50` | 批量操作上限 |
| `policy.maxToolResultChars` | `12000` | 工具结果裁剪阈值 |

模型密钥不落项目文件：`llm.secretFile` 指向仓库根目录的 `.llm-relay.json`（已在 `.gitignore` 中排除）。

## 4. 功能与工具清单

### 4.1 查询（read）

| 工具 | 作用 |
| --- | --- |
| `tms_overview` | 全局概览：订单/运单/回单状态分布、待审回单、承运商、司机车辆数 |
| `order_list` / `order_get` | 订单列表（按状态/关键字）/ 订单详情与明细余量 |
| `dispatchable_orders` | 可配载订单（含每条明细的 `remainQty`） |
| `shipment_list` / `shipment_get` | 运单列表 / 运单详情 + 时间轴 |
| `shipment_timeline` | 单独查询运单时间轴（只返回节点列表） |
| `pod_list` / `pod_get` | 回单列表（按审核状态）/ 回单详情 |
| `carrier_list` / `driver_list` / `vehicle_list` | 承运商、司机、车辆档案 |
| `ops_daily_report` | 今日运营日报：订单/运单状态分布、待审回单、需关注事项 |

### 4.2 写操作（write，仅全自动模式）

| 工具 | 关键校验 |
| --- | --- |
| `order_create` | 客户、发货/收货地址、明细；单号自动生成 |
| `order_update` | 修改订单（仅待调度/被驳回可改；已调度不可改） |
| `shipment_create` | 承运商 + 订单明细 + 数量；**不得超过 `remainQty`** |
| `batch_dispatch` | ≤ 50 单，逐单建运单，返回逐单成功/失败 |
| `shipment_assign` | 运单必须 `20 待提货`；司机、车辆必须属于该承运商 |
| `shipment_pickup` | 仅 `20` 可提货，执行后 `30 运输中` |
| `pod_audit` | 仅待审回单；**驳回必须写审核意见**；通过后运单 `40 已签收` |
| `pod_batch_audit` | 批量审核回单：全部通过，或逐条指定意见；返回逐条结果 |

任务计划由 `plan_update`（`server/kernel/plan-tools.js`）维护：模型可在多步任务中更新计划，计划随会话 `plan` 字段持久化并在前端右侧「任务计划」面板展示。

### 4.3 界面

- 左：任务记录（按今天/昨天/本周/更早分组）、新建任务、后端连接状态。
- 中：对话时间线。思考过程可折叠；工具卡显示「查询/写操作」徽章、参数、结果、耗时；Markdown 表格渲染。
- 右：工作台概览（订单/运单/回单/待审回单/会话/运行）、运行监控（步骤、工具调用、tokens）、42 个工具清单、写操作审计流水。
- 增强：任务搜索、置顶、会话 Markdown 导出、任务计划面板、使用帮助（`?` / Ctrl/⌘+K）、运营日报快捷指令。
- 顶栏：模型标识、全自动/只读切换、停止按钮。

![一次真实配载](docs/screenshots/write-flow.png)

## 5. HTTP 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查（模型、工具数、后端延迟） |
| GET | `/api/bootstrap` | 初始化：UI 配置、工具清单、会话列表、模型 |
| GET | `/api/backend` | TMS 后端探活 |
| GET | `/api/stats` | 工作台概览（会话统计 + TMS 订单/运单/回单数） |
| GET | `/api/audit?limit=20` | 审计流水（只含写操作与失败调用） |
| GET/POST | `/api/sessions` | 会话列表 / 新建 |
| GET/PATCH/DELETE | `/api/sessions/:id` | 会话详情（含 `running`）/ 改模式 / 删除 |
| GET | `/api/sessions/:id/export` | 导出会话为 Markdown |
| POST | `/api/sessions/:id/messages` | 发送消息，立即返回 `run`，正文走 SSE |
| POST | `/api/runs/:id/cancel` | 停止运行 |
| GET | `/api/runs/:id/events?from=seq` | SSE 事件流（支持断线重放） |

SSE 事件：`run.start`、`step.start`、`reasoning.delta`、`assistant.delta`、`assistant.message`、`tool.start`、`tool.result`、`usage`、`run.error`、`run.end`。

## 6. 目录结构

```
agent-workbench/
├─ server/
│  ├─ index.js            # HTTP 服务、路由、SSE、静态文件
│  ├─ config.js           # 配置加载（config.json + AW_* 环境变量）
│  ├─ kernel/             # 与业务无关的 Agent 内核
│  │  ├─ agent.js         # 多步主循环
│  │  ├─ tools.js         # 工具注册表 + 权限/超时/裁剪/审计
│  │  ├─ bus.js           # 运行事件总线（回放）
│  │  ├─ session.js       # 会话持久化
│  │  ├─ prompt.js        # 系统提示词
│  │  ├─ plan-tools.js   # 任务计划工具 plan_update
│  │  └─ llm.js           # 模型流式客户端
│  └─ tms/
│     ├─ auth.js          # 管理员 JWT、验证码登录、承运商登录态
│     ├─ client.js        # 若依接口客户端（401 续期、重试）
│     ├─ dict.js          # 字典与 DTO 精简映射
│     └─ tools.js         # 41 个 TMS 工具
├─ web/                   # 原生 ES2022 前端（无构建）
├─ test/kernel.test.js    # 内核测试（16 项）
├─ docs/                  # 设计与集成说明、截图
├─ data/                  # 运行时会话与审计（已 gitignore）
└─ config.json
```

## 7. 测试与验证

```bash
npm test
# tests 16 / pass 16 / fail 0
```

覆盖：工具注册与非法定义、只读拦截写操作、写操作审计、未知工具/非法参数/超时、结果裁剪、会话 CRUD 与非法 ID、事件总线回放、提示词模式差异、token 估算、会话置顶与计划持久化、plan_update、新增 TMS 工具注册数量。

真实链路验证（2026-12-14）：

1. **只读问答**：`看一下全局待处理` → 4 步、4 次工具调用（overview / order_list×2 / dispatchable_orders），返回 1 条待审回单 + 3 单可配载明细，tokens 14,891/1,414。
2. **全自动写操作**：`把订单 101 的全部剩余货物配载给宁波顺达物流，创建运单` → 3 步、2 次工具调用（order_get → shipment_create），生成运单 `YS261214163854001`，状态 `20 待提货`，审计写入 `shipment_create` 成功记录。

### 7.1 体验优化（2026-12-14 晚）

- 修复「TMS 后端不可用」误报：`AuthManager.adminLogin()` 原先用 POST 调 `captchaImage`（后端是 `@GetMapping`），报「验证码已失效」→ 左侧状态永久变红。改为 GET 后正常，状态显示 `TMS 已连接 · 18ms`。
- 后端探测并发去重；前端 30 秒静默轮询 + 点击状态行立即重检 + 恢复时 toast「TMS 后端已恢复连接」。
- 回答下方「复制」按钮（Clipboard API 超时自动回退 execCommand）＋「已复制到剪贴板」toast；聊天区「回到底部」悬浮按钮；请求失败后自动恢复输入框内容；若依 iframe 加 `allow="clipboard-write"`。

## 8. 安全边界

- 模型只能调用注册过的 42 个工具，不存在任意 HTTP/SQL 通道；每个请求还会按当前登录用户的 `permissions` 过滤 ToolDefinition（`requiredPermissions` 由 `server/tms/permissions.js` 映射），无权限工具既不进入模型上下文，`ToolRegistry.execute` 也会拒绝。
- `8100` 的 `/api/*`（`/api/health` 除外）要求若依 `Admin-Token`（同源 Cookie 或 Bearer），每请求经 `8082 /getInfo` 校验身份与权限；缺少 `tms:agent:use` 返回 403。会话按 `ownerId` 隔离，审计带 `userId/userName` 且普通用户仅见自己的记录；`TmsClient` 通过 AsyncLocalStorage 使用当前用户 token，不再默认借用管理员 token。
- 写工具统一经过 `ToolRegistry` 权限闸门：`mode !== 'auto'` 直接拒绝。
- 业务校验在工具层而不是提示词层：即使模型幻觉出超量配载，也会被 `remainQty` 校验拦下。
- 管理员 token 有缓存与自动续期；承运商 token 按承运商隔离，不跨租户。
- 审计文件 `data/audit.jsonl` 记录写操作与失败调用的入参、耗时、会话、运行 ID。
- 前端无外链依赖、无 CDN、无构建链，静态资源同源加载。

## 9. 已知限制与后续演进

1. **承运商侧动作**：派车/提货/回单提交在真实系统里应由承运商账号操作，演示环境用配置里的承运商账号代执行；生产应改为「生成待办，由承运商确认」。
2. **单进程内存事件**：RunBus 事件只存在当前进程，重启后进行中的运行会标记为 `interrupted`；多实例部署需换成 Redis Pub/Sub 或消息队列。
3. **多用户隔离已接入（2026-12-21）**：工作台改为复用若依登录态与 `tms:agent:use` 权限，工具按角色权限过滤、会话按 `ownerId` 隔离；不再依赖「能访问 8100 就能操作」。部署时仍需保证 8090 与 8100 对浏览器同站可达（Cookie 同站）。
4. **提示词与工具版本耦合**：新增工具要同步更新提示词里的业务规则；建议后续把规则抽成 `rules.md` 由工具层校验兜底。
5. **DSH 插件化**：内核已与 TMS 解耦，可按 `dsh-doc` 的 Cordis Service 方式注册为 DSH 插件；也可把 `server/tms/tools.js` 包装成 MCP Server。

## 10. 若依管理端内置入口（小按钮弹窗）

已内置在 `ruoyi-ui`：登录后右上角会出现「AI 调度」悬浮球，点开即弹出工作台 iframe（无需单独打开 8100）。

- `src/components/TmsAgentWorkbench/index.vue`：悬浮球 + `el-dialog` + iframe（`?embed=1` 紧凑布局，支持全屏/新窗口）
- `src/App.vue`：`workbenchEnabled` 要求 `tms:agent:use`（或 `*:*:*`）
- 工作台地址默认 `http://<当前主机>:8100`，可用 `VUE_APP_WORKBENCH_URL` 覆盖

详细步骤、权限收窄、Nginx 反代与安全清单见 [`docs/若依集成说明.md`](docs/若依集成说明.md)。旧的「菜单 Iframe」方式作为备选保留在该文档第 4 节。

---

**技术栈**：Node.js 原生 HTTP + 原生 ES2022 前端（零运行时依赖）；模型走 OpenAI 兼容网关；业务接口走若依 TMS REST API。

## 11. 2026-12-21 功能升级

- **新增 TMS 工具**：`order_update`（订单修改，待调度/被驳回可改）、`shipment_timeline`（运单时间轴）、`pod_batch_audit`（批量回单审核，最多 50 条）、`ops_daily_report`（今日运营日报），工具总数 17 → 21。
- **任务计划**：新增 `plan_update` 工具，模型可把多步任务拆成待办计划；计划保存在会话 `plan` 字段，刷新后仍可见，前端右侧「任务计划」面板实时显示完成进度。
- **工作台概览**：新增 `GET /api/stats`，前端顶部显示订单/运单/回单/待审回单/会话/运行六项指标，并随运行结束自动刷新；侧栏保留原有运行监控。
- **会话管理**：会话搜索（标题/摘要）、置顶（`PATCH /api/sessions/:id {pinned:true}`）、Markdown 导出（`GET /api/sessions/:id/export`）；置顶会话优先排列。
- **易用性**：新增使用帮助弹窗（右上角 `?` 或 Ctrl/⌘+K）、标题栏导出/帮助按钮，以及「生成今日运营日报」快捷指令。
- **测试**：`npm test` 从 13 项增至 16 项，覆盖置顶/计划持久化、`plan_update`、21 个 TMS 工具 + 1 个计划工具注册。

## 12. 2026-12-21 第二轮升级：全流程业务工具补齐

- **TMS 工具 21 → 41 个（+ `plan_update` 共 42 个）**，补齐原来「只能建单、不能改删档案」的边界：
  - 订单：`order_update_details`（整体替换明细，已配载行不可删）、`order_delete`、`order_parse_address`、`order_calculate_distance`
  - 运单：`shipment_update`（待提货可改）、`shipment_delete`（待提货且未派车）、`shipment_accept`（承运商接单）
  - 回单：`pod_submit`（承运商提交回单，仅运输中 30）
  - 基础资料：`carrier_get/create/update/delete`、`driver_get/create/update/delete`、`vehicle_get/create/update/delete`
- **运输类型修正**：后端 `transport_type` 实际存中文 `整车 / 零担 / 拼车`，旧 `shipment_create` / `batch_dispatch` 传 `1/2/3` 会存成错值。本轮统一 `normalizeTransportType`（兼容旧数字入参），`shipment_update` 同样使用。
- **提示词**：扩为全流程职责；补充订单明细调整/删单、运单改删/接单、回单提交、基础档案维护的边界与状态约束（司机/车辆不能跨承运商、停用用 `status=1`）。
- **前端**：工具分类新增「基础资料」，快捷指令增至 8 条（新增承运商+司机、修改待提货运单备注、查司机车辆档案）。
- **验证**：`npm test` 16/16； `_tmp/test-new-tools.mjs` 逐项实跑新增 20 个工具并清理全部临时数据（基线恢复 2/4/4/5/5/3）； `_tmp/test-agent-live.mjs` 端到端对话成功调用 `order_calculate_distance` / `driver_get` / `vehicle_get` / `ops_daily_report` 并输出完整报告。

## 13. 2026-12-21 权限修复：不同用户不同权限

- **问题**：普通账号 `tms01` 通过 Agent 工作台（8100）成功删除了 5 名司机（audit 5 条 driver_delete）。根因是 8100 `/api/*` 无认证、统一使用 `.admin_token` 调 8082，绕过若依 `@PreAuthorize`；同时 `App.vue` 的 `assistantEnabled` 只判断「有任意权限」，所有已登录用户都能看到工作台入口。
- **身份**：新增 `server/user-auth.js`，从 Cookie `Admin-Token` / Bearer 取当前用户 token，请求 8082 `/getInfo` 取得 `permissions`；`/api/*`（仅 `/api/health` 公开）统一走 `UserAuth`。新增 `tms:agent:use` 入口权限（`sql/tms_menu_dict.sql` 的 menu 2091，已授予 `TMS调度员` 角色演示）。
- **工具权限**：新增 `server/tms/permissions.js`，41 个 TMS 工具逐一声明 `requiredPermissions` 并映射到 `tms:order:list/query/add/edit/remove`、`tms:shipment:*`、`tms:pod:*`、`tms:carrier:*`、`tms:driver:*`、`tms:vehicle:*`；ToolRegistry 的 `list/openaiTools/execute` 均按当前用户权限过滤/拒绝。tms01 只拿到 `order_list/order_get/dispatchable_orders/shipment_list/shipment_get/shipment_timeline/plan_update` 7 个工具，`driver_delete` 不再出现在工具列表，也无法执行。
- **数据隔离**：会话新增 `ownerId/ownerName`，非管理员只能看到/修改/删除自己的会话；`/api/stats` 按权限返回（无权限项为 `null`，前端显示「部分统计受权限限制」）；`/api/audit` 普通用户只看到自己的记录；审计记录增加 `userId/userName`。
- **前端**：`App.vue` 用 `workbenchEnabled`（`tms:agent:use`）控制入口；8100 的 `fetch` 均加 `credentials:'include'`，不带登录态返回「未登录/登录失效」。tms01 登录后仅见此前的业务菜单 + 自己权限内的工作台 7 个工具，`driver_delete` 不可见不可用。
- **验证**：未登录调 `/api/bootstrap` 401；tms01 带 token 调 bootstrap 200 且 tools=7；撤掉 `sys_role_menu(100,2091)` 后 403「无权限使用智能调度工作台」；恢复后 200；tms01 访问旧会話 404；新建会話 ownerId=100；admin 仍 42 tools。`npm test` 19/19。

## 14. 2026-12-21 多用户权限与人工审批

- **多用户权限修复**：`ry` 普通角色不再持有系统管理菜单（`sql/multiuser_fix_2026-12-21.sql`：清空 role 2 的 `sys_role_menu`、`sys_role.data_scope(100)=5`）；`index.vue` 的统计卡/快捷入口按 `checkPermi` 过滤，`Promise.allSettled` 只请求有权限的接口；订单/运单列表加 `@DataScope(deptAlias="u", userAlias="u")`，`tms01` 新登录后 list total=0（admin=5），详情/时间轴不可见订单返回 `code=500`「无权查看该订单/该运单」。`sql/tms_menu_dict.sql` 的 role100 种子同步为 `data_scope=5`。
- **所有写操作人工审批 + 授权密钥**：新增 `server/kernel/approval.js` 的 `ApprovalManager`，`AgentRunner` 对 `permission==='write'` 的自动模式工具调用发 `approval.request` 并等待；`POST /api/approvals/:id` 需同账号确认，`timingSafeEqual` 校验 `config.approval.secret`（默认 `TMS-APPROVAL-2026`，可用 `AW_APPROVAL_SECRET` 覆盖）；可修改 args 后确认；拒绝/超时 300s 不放行。前端 `#approvalDialog` 可编辑 JSON 参数与密钥；`/api/bootstrap`、`/api/health` 增 `pendingApprovals`。实测 approval E2E 成功（错密钥 400/正确 200/改参数生效）并清理测试订单；`npm test` 21/21。
- **万级数据性能**：`tms_overview`、`ops_daily_report` 不再用 pageSize=200 的全量列表内存分组；改为按字典状态 `pageSize=1` 的 `total` 汇总，待审回单 pageSize=10 前 10 条，`newToday` 用 `params[beginTime/endTime]` 的日期过滤；`tms_overview` 329ms、`ops_daily_report` 55ms，结果与旧版一致。
- **文档**：总报告 `docs/multiuser-fix-report-2026-12-21.md`；`docs/acceptance-checklist.md` SEC-06 与演示建议已更正。
