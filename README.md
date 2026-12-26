# TMS 运输管理系统

**基于 RuoYi-Vue 3.9 的运输管理二次开发** · 管理端 / 承运商 H5 / 智能调度 Agent 工作台

![TMS 管理端 · 运输管理总览](assets/screenshots/dashboard.png)

本项目在若依多模块架构上新增独立业务模块 `ruoyi-tms`，实现「订单 → 配载建运单 → 派车 → 提货 → 签收回单 → 磅单审核」的完整业务闭环，并提供承运商移动端 H5 与基于大模型工具调用的智能调度 Agent 工作台。

## 界面预览

| 管理端 · 订单管理 | 管理端 · 运单管理 |
| --- | --- |
| ![订单管理](assets/screenshots/order-list.png) | ![运单管理](assets/screenshots/shipment-list.png) |

| 管理端 · 智能调度工作台 | 智能调度 Agent 工作台 |
| --- | --- |
| ![管理端智能调度入口](assets/screenshots/agent-workbench-admin-entry.png) | ![Agent 工作台](assets/screenshots/agent-workbench.png) |

<p align="center">
  <img src="assets/screenshots/h5-home.png" alt="承运商 H5 首页" width="300" />
  <img src="assets/screenshots/h5-shipments.png" alt="承运商 H5 我的运单" width="300" />
</p>

<p align="center"><sub>承运商 H5：首页 / 我的运单</sub></p>

## 主要功能

| 模块 | 能力 |
| --- | --- |
| 管理端 · 基础档案 | 承运商、司机、车辆管理：字段校验、启用/停用、引用保护、Excel 导出 |
| 管理端 · 订单 | 订单主表 + 多明细、地址智能解析、80 城运距估算、调度状态自动回算 |
| 管理端 · 配载/运单 | 按剩余可配载量建运单、原子扣减防超配、状态机条件更新、运单流转时间轴 |
| 管理端 · 回单 | 签收回单双照片、审核通过/驳回、驳回后重提、回写签收数量与时间 |
| 承运商 H5 | 登录、我的运单、运单详情、派车、提货确认、签收回单上传、司机/车辆管理、我的 |
| 智能调度 Agent 工作台 | 自然语言查数据、配载建单、派车、提货、审回单；42 个工具、SSE 流式、会话续聊、写操作审批与审计 |
| AI 填报助手（可选） | FastAPI 侧车：识别 → 代码校验 → 回填建议，多轮会话、批量、OCR、附件回填 |
| 部署支持 | Docker Compose（`deploy/`）与 Kubernetes / k3s 清单（`k8s/`） |

### 业务闭环

```
订单（待调度 / 部分调度 / 完全调度）
      ↓ 配载
运单（20 待提货）→ 派车 → 提货确认（30 运输中）→ 签收回单（待审核）→ 磅单审核通过（40 已签收）
```

- **防超配**：配载时直接用 `UPDATE ... WHERE plan_qty - dispatched_qty >= #{qty}` 原子扣减；并发或数量不足时整单回滚。
- **状态机**：运单流转使用 `UPDATE ... WHERE status = #{fromStatus}` 条件更新，避免并发重复流转；可删除的运单仅限「待提货且未派车」。
- **全程留痕**：`tms_shipment_log` 记录 create / accept / assign / pickup / pod / pod_audit 动作，管理端与 H5 共用同源时间轴。
- **安全**：Spring Security + JWT、BCrypt、角色/菜单权限、上传白名单与落盘校验、登录失败锁定；敏感配置支持环境变量注入。

## 技术栈

| 端 | 技术 |
| --- | --- |
| 后端 | Spring Boot 2.5.15、Spring Security + JWT、MyBatis、Druid、Redis、Maven 多模块 |
| 管理端 | Vue 2.6、Element UI 2.15、Vuex、Vue Router 3.4、axios、SCSS |
| 承运商 H5 | uni-app（Vue 2）、SCSS、rpx 适配 |
| Agent 工作台 | Node.js 原生 HTTP + SSE，OpenAI 兼容 Chat Completions 流式接口，零构建、零 npm 依赖 |
| 数据层 | MySQL 8（库名 `ry-vue`）、Redis 6379 |

## 快速开始

> 默认连接：MySQL `127.0.0.1:3307`（`root / 123456`，库 `ry-vue`）、Redis `127.0.0.1:6379`。
> 下文中 Windows PowerShell 的命令也可以按等价方式换到 macOS / Linux。

### 1. 初始化数据库

推荐直接使用仓库脚本（建库 → 若依基础表 → TMS 表 → 菜单字典 → 演示数据 → 校验）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\init-db.ps1 -DbName ry-vue
# 重置已有演示库：加 -Force（会 DROP 重建，请勿对生产库执行）
```

脚本参数：`-DbHost 127.0.0.1 -DbPort 3307 -DbUser root -DbPass 123456`。

也可以手工按顺序导入：

```bash
mysql -h127.0.0.1 -P3307 -uroot -p123456 -e "create database if not exists \`ry-vue\` default character set utf8mb4"
mysql -h127.0.0.1 -P3307 -uroot -p123456 --default-character-set=utf8mb4 ry-vue < ruoyi-vue/sql/ry_20250522.sql
mysql -h127.0.0.1 -P3307 -uroot -p123456 --default-character-set=utf8mb4 ry-vue < ruoyi-vue/sql/quartz.sql
for f in tms_schema tms_shipment_log tms_indexes tms_form_schema tms_form_schema_seed tms_menu_dict tms_demo_data; do
  mysql -h127.0.0.1 -P3307 -uroot -p123456 --default-character-set=utf8mb4 ry-vue < sql/$f.sql
done
```

> 阶段二增量（动态表单、助手审计表、菜单与字典补全等）可执行 `python tools/apply_full_migration.py` 幂等应用（需要 `pip install pymysql`）。`sql/stage2_full_migration.sql` 是可读的完整迁移 SQL；其余 `sql/*fix*.sql` 为历史修复脚本。

### 2. 启动后端（8082）

```bash
cd ruoyi-vue
mvn -q -DskipTests -Dmaven.test.skip=true package
java -Dfile.encoding=UTF-8 -jar ruoyi-admin/target/ruoyi-admin.jar --server.port=8082
```

### 3. 启动管理端（8090）

```bash
cd ruoyi-vue/ruoyi-ui
npm install --legacy-peer-deps
# Node 17+ 需要：NODE_OPTIONS=--openssl-legacy-provider
# 后端不是 8080 时，用 VUE_APP_BACKEND_URL 指定（本项目默认调 8082）
VUE_APP_BACKEND_URL=http://localhost:8082 npm run dev -- --port 8090
```

打开 <http://localhost:8090>。

### 4. 启动承运商 H5（8091）

```bash
cd ruoyi-app
npm install --legacy-peer-deps
NODE_OPTIONS=--openssl-legacy-provider \
PORT=8091 \
UNI_CLI_CONTEXT=<绝对路径>/ruoyi-app \
UNI_INPUT_DIR=<绝对路径>/ruoyi-app/src \
npm run dev:h5
```

打开 <http://localhost:8091>。Windows PowerShell 写法：

```powershell
$env:NODE_OPTIONS='--openssl-legacy-provider'; $env:PORT='8091'
$env:UNI_CLI_CONTEXT=(Get-Location).Path; $env:UNI_INPUT_DIR=Join-Path (Get-Location) 'src'
npm run dev:h5
```

### 5. 启动智能调度 Agent 工作台（8100，可选）

工作台是独立的 Node 进程。运行前需要：

1. 后端 8082 已启动；
2. 项目根目录有 `.llm-relay.json`（模型网关配置，如 `{"baseUrl":"https://<OpenAI 兼容网关>/v1","apiKey":"<your-key>"}`）；
3. 有管理员 token：`python tools/admin_login.py` 会读取 Redis 验证码并写入 `.admin_token`。

```bash
cd agent-workbench
npm start        # http://127.0.0.1:8100
npm test
```

若依管理端右上角有「AI 调度」悬浮入口，点击弹窗即可使用。也可直接访问 8100。工作台默认 `readonly` 只读模式，全自动模式下的写操作需要输入授权密钥并写入审计。模型与工具配置见 `agent-workbench/config.json` 和 [`agent-workbench/README.md`](agent-workbench/README.md)。

### 6. 启动 AI 填报助手（8000，可选）

```bash
cd assistant-service
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

`.env` 中未填 LLM Key 时自动降级为本地规则引擎。完整接口与评测见 [`assistant-service/README.md`](assistant-service/README.md)。

### 7. Windows 一键启动脚本（可选）

`scripts/start-dev.ps1` 可按顺序拉起 8082 / 8090 / 8091 / 8000。脚本从环境变量读取 `JAVA_HOME`、`MYSQL_HOME`、`PYTHON_EXE`（也可修改脚本顶部默认值），支持 `-Build`、`-Swagger`、`-Health`、`-Stop`：

```powershell
$env:JAVA_HOME='C:\Program Files\Java\jdk8'; $env:MYSQL_HOME='C:\mysql'; $env:PYTHON_EXE='C:\Python311\python.exe'
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\start-dev.ps1 -Build
```

## 演示账号

| 端 | 账号 | 密码 | 说明 |
| --- | --- | --- | --- |
| 管理端 | `admin` | `admin123` | 超级管理员，全部 TMS 菜单权限 |
| 承运商端 | `carrier01` | `111111` | 宁波顺达物流有限公司（TMS-C001） |
| 承运商端 | `carrier02` | `111111` | 上海捷运运输有限公司（TMS-C002） |

演示数据：承运商 2、司机 4、车辆 4、订单 5、运单 3（已签收 40 / 运输中 30 / 待提货 20）、回单 2。

## 目录结构

```
.
├─ ruoyi-vue/                  # 若依后端 + 管理端
│  ├─ ruoyi-tms/               # ★ TMS 业务模块（domain / mapper / service / controller）
│  ├─ ruoyi-admin/             # 启动模块与 application.yml
│  └─ ruoyi-ui/                # 管理端前端（Vue 2 + Element UI）
├─ ruoyi-app/                  # 承运商 H5（uni-app）
├─ agent-workbench/            # 智能调度 Agent 工作台（Node.js）
├─ assistant-service/          # AI 填报助手侧车（FastAPI）
├─ form_fill_mcp/              # 表单填报 MCP 工具层
├─ deploy/                     # Docker Compose 部署文件
├─ k8s/                        # Kubernetes / k3s 部署清单
├─ sql/                        # TMS 建表、索引、菜单字典、演示数据
├─ scripts/                    # init-db / start-dev / 接口冒烟 / 全链路演示
├─ tools/                      # 冒烟、并发、Schema 等验证工具
└─ assets/screenshots/         # README 截图
```

## 接口与数据

- 管理端接口前缀：`/tms/carrier`、`/tms/driver`、`/tms/vehicle`、`/tms/order`、`/tms/shipment`、`/tms/pod`
- 承运商 H5 接口前缀：`/tms/app/**`（登录 `/tms/app/login`）
- 智能调度工作台：`/api/health`、`/api/bootstrap`、`/api/sessions` 等
- AI 填报助手：`/api/v1/assistant/fill`、`/api/v1/assistant/chat`、`/api/v1/assistant/ocr` 等
- 核心表：`tms_carrier`、`tms_driver`、`tms_vehicle`、`tms_order`、`tms_order_detail`、`tms_shipment`、`tms_shipment_load`、`tms_pod_record`、`tms_shipment_log`

统一返回体：`AjaxResult { code, msg, data }`；分页：`TableDataInfo { code, msg, rows, total }`。

## 验证脚本

```powershell
# 接口冒烟（PowerShell 版，42 项断言）
powershell -File scripts\api-smoke-test.ps1 -BaseUrl http://localhost:8082
# 全链路演示（登录 → 派车 → 提货 → 回单 → 驳回 → 重提 → 审核通过）
powershell -File scripts\api-demo-flow.ps1 -BaseUrl http://localhost:8082 -AdminToken <管理端 token>
# Python 接口冒烟（29 个用例，自建自清数据）
python tools\tms_smoke.py
# 并发一致性（配载不超配 / 提货与删除互斥 / 审核与重提不互踩）
python tools\tms_concurrency.py --rounds 8
```

`.github/workflows/agent-eval.yml` 提供了 Agent 评测的 CI 门禁；`assistant-service` 的评测与用例见其 README。

## 文档索引

- [agent-workbench/README.md](agent-workbench/README.md) —— 智能调度 Agent 工作台
- [assistant-service/README.md](assistant-service/README.md) —— AI 填报助手
- [form_fill_mcp/README.md](form_fill_mcp/README.md) —— 表单填报 MCP 工具层
- [k8s/README.md](k8s/README.md) —— Kubernetes 部署清单
- [deploy/docker-compose.agent.yml](deploy/docker-compose.agent.yml) —— Agent 相关服务 Docker Compose

## License

基于 [RuoYi-Vue](https://github.com/yangzongzhuan/RuoYi-Vue)（MIT，Copyright (c) 2018 RuoYi）二次开发，原许可声明见 [LICENSE](LICENSE)。
