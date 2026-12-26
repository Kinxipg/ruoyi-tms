# form_fill_mcp —— TMS 表单填报的 MCP 工具层

把侧车（`assistant-service`）已经把的能力，用 Model Context Protocol 暴露给外部宿主
（Claude Desktop / Cursor / 其它 Agent）。**只有读类和"给建议"的工具，没有任何写库工具**——
落库永远只发生在人在页面上点保存的那一刻。

## 1. 装依赖

```powershell
cd <项目根目录>
pip install -r assistant-service\requirements.txt   # 其中含 mcp>=1.30
```

> `mcp` 是 `server.py` 的硬依赖（`from mcp.server.fastmcp import FastMCP`）。早前版本漏在
> `requirements.txt` 之外，只在开发机 pip 里恰好装过，照文档建环境会起不来——已补。

## 2. 四个工具

| 工具 | 作用 | 返回 | 谁能调 |
|---|---|---|---|
| `get_form_schema` | 读表单结构（字段、必填、枚举、敏感标记） | `FormSchemaOut` | assistant / viewer / writer |
| `extract_fields` | 自然语言 / 粘贴文本 → 字段候选（带 confidence） | `ExtractionOut` | assistant / writer |
| `validate_fields` | 校验一组字段值，返回 issues | `ValidationOut` | assistant / writer |
| `suggest_fill` | 综合建议（抽取 + 校验 + 冲突提示），**不写库** | `SuggestionOut` | assistant / writer |

策略在 `policy.py`：未知工具、角色未授权、表单不存在、输入疑似注入或超长（默认 2000 字）一律 `ToolDenied`；
对外只说"不可用"，不透露工具是否存在的细节。角色由环境变量 `ASSISTANT_MCP_ROLE` 决定，默认 `assistant`；
`viewer` 只拿到 `get_form_schema`（只读最小权限的演示位）。

## 3. 跑起来

```powershell
# stdio（Claude Desktop 等本地宿主）
python form_fill_mcp\server.py

# streamable-http（需要 HTTP 的宿主）
python form_fill_mcp\server.py --http --port 8765

# 端到端自检（启动子进程、握手、列工具、调一次只读工具）
python assistant-service\scripts\verify_mcp_stdio.py
```

Claude Desktop 配置（`claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "tms-form-fill": {
      "command": "python",
      "args": ["<项目根目录>/form_fill_mcp/server.py"],
      "env": { "ASSISTANT_MCP_ROLE": "assistant" }
    }
  }
}
```

## 4. 协议版本口径（重要，别踩坑）

本实现基于官方 `mcp` Python SDK 的 **2025-11-25 语义**：有 `initialize` 握手、协议级 session、
`tools/list` 走标准 RPC。对 Claude Desktop 等主流宿主兼容性最好。

[MCP 2026-07-28 规范](https://modelcontextprotocol.io/specification/2026-07-28/changelog?full=1) 是**不兼容变更**：

- 移除 `initialize` 握手与 `Mcp-Session-Id`，改为无状态，每请求在 `_meta` 带协议版本与客户端能力；
- 新增必实现 RPC `server/discover`；`resources/subscribe` 改为 `subscriptions/listen`；
- 新增 MRTR（`resultType:"input_required"` + `inputRequests`/`inputResponses` 多轮往返）；
- 所有结果必须带 `resultType`；`tools/list` 要求确定性顺序（提升 prompt cache 命中）。

**本版不升级**：升级会牵动 `server.py`、`policy.py` 的入参与全部 `tests/test_mcp_policy.py` 断言，
且在交付窗口里只会引入风险。正确做法是等宿主生态跟上后单独排期，届时同步改
`server/discover`、结果 `resultType` 与 `verify_mcp_stdio.py` 的握手步骤。

## 5. 和"安全"的关系

MCP 层是纵深防御的**第 1 道**：工具白名单 + 角色 + 注入拒绝，且**没有写类工具**，
所以即便模型被提示注入说服，也没有能落库的工具可调。第 2 道（不可信内容 nonce 边界）在
`assistant-service/app/services/untrusted.py`，第 3 道（确定性正则过滤）在 `injection_guard.py`，
第 4 道（人工审批）在"系统永不代提交"这条产品约束里。四道的分工见
`docs/agent-feature-research.md` §2.3。
