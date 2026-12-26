"""状态图装配。图结构集中在这里，节点实现见 nodes.py。"""

import functools
from typing import Any, Callable

from langgraph.graph import END, START, StateGraph

from . import nodes
from .crypto import open_state, seal_state
from .state import ChatState


def sealed_node(fn: Callable[..., Any]) -> Callable[..., Any]:
    """把节点包成「入口解密 / 出口加密」。

    放在这里是唯一正确的边界：节点之间传的是明文（代码要用它算），
    而**落进 checkpointer 的必须只有密文**。每个节点各自记得加密迟早会漏一处，
    漏的那一处就是明文身份证躺在磁盘上。
    """

    @functools.wraps(fn)
    async def wrapper(state: ChatState, *args: Any, **kwargs: Any) -> Any:
        plain = open_state(dict(state))
        patch = await fn(plain, *args, **kwargs)
        return seal_state(patch, plain)

    return wrapper

# 节点名常量：测试与前端约定的 stage 名称都以此为准
N_UNDERSTAND = "understand"
N_LOAD_SCHEMA = "load_schema"
N_EXTRACT = "extract"
N_VALIDATE = "validate"
N_ASK = "ask_missing"
N_CONFIRM = "confirm"
N_RESPOND = "respond"
N_REVISE = "revise"


def build_graph(saver: Any):
    """编译带 checkpointer 的图。

    saver 由 SessionStore 决定（postgres / sqlite / memory），图本身不关心后端。
    """
    builder = StateGraph(ChatState)

    builder.add_node(N_UNDERSTAND, sealed_node(nodes.understand))
    builder.add_node(N_LOAD_SCHEMA, sealed_node(nodes.load_schema))
    builder.add_node(N_EXTRACT, sealed_node(nodes.extract))
    builder.add_node(N_VALIDATE, sealed_node(nodes.validate))
    builder.add_node(N_ASK, sealed_node(nodes.ask_missing))
    builder.add_node(N_CONFIRM, sealed_node(nodes.confirm))
    builder.add_node(N_RESPOND, sealed_node(nodes.respond))
    builder.add_node(N_REVISE, sealed_node(nodes.revise))

    # 入口分流：带修正文本（回填后的「手机号改成 X」）→ revise，否则正常理解流程
    builder.add_conditional_edges(
        START,
        nodes.route_entry,
        {N_REVISE: N_REVISE, N_UNDERSTAND: N_UNDERSTAND},
    )
    builder.add_conditional_edges(
        N_UNDERSTAND,
        nodes.route_after_understand,
        {N_LOAD_SCHEMA: N_LOAD_SCHEMA, N_RESPOND: N_RESPOND},
    )
    builder.add_edge(N_LOAD_SCHEMA, N_EXTRACT)
    builder.add_edge(N_EXTRACT, N_VALIDATE)
    builder.add_conditional_edges(
        N_VALIDATE,
        nodes.route_after_validate,
        {N_CONFIRM: N_CONFIRM, N_ASK: N_ASK, N_RESPOND: N_RESPOND},
    )
    # 追问/确认之后回到 extract：用户补的话要重新抽取 + 重新校验，而不是直接信任
    builder.add_edge(N_ASK, N_EXTRACT)
    builder.add_edge(N_CONFIRM, N_EXTRACT)
    builder.add_edge(N_RESPOND, END)
    builder.add_edge(N_REVISE, END)

    return builder.compile(checkpointer=saver)


def graph_mermaid(saver: Any) -> str:  # pragma: no cover - 仅用于文档/答辩截图
    """导出 mermaid 图（答辩材料里放一张，比嘴说清楚）。"""
    return build_graph(saver).get_graph().draw_mermaid()
