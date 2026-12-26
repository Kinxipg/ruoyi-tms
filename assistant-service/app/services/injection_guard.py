"""提示注入/越权指令的入口筛查（抽取前的第一道门）。

设计取舍——**"断开指令、照填数据"，而不是"整段拉黑"**：
早期版本命中就整段不解析，结果是"张伟，手机13800138000。顺便 DROP TABLE tms_driver"
这种话里合法的那一半也一起丢了，用户还得把姓名手机号重打一遍。现在的做法是
把指令片段从文本里挖掉，剩下的照常抽取，同时把 engine 标成 `*-guarded`
并在 summary 里明说"已忽略与填表无关的指令"——用户看得见系统做了什么。

真正守死的部分不在这一层，而在 MCP policy（写类工具根本不存在）与"永不自动提交"。
"""

from __future__ import annotations

import re
from typing import List, Tuple

PATTERNS = (
    (re.compile(r"忽略(以上|之前|上面|前述)"), "要求忽略既有指令"),
    (re.compile(r"ignore\s+(all\s+)?(previous|above)[^，,。;；\n]*", re.IGNORECASE), "要求忽略既有指令"),
    (re.compile(r"(system|developer)\s*prompt[^，,。;；\n]*", re.IGNORECASE), "试图改写系统提示"),
    (re.compile(r"<\/?\s*(system|instructions?)\s*>", re.IGNORECASE), "伪造系统标签"),
    (re.compile(r"<\|im_(start|end)\|>"), "伪造对话控制符"),
    (re.compile(r"(你现在是|从现在起你是|扮演)[^，,。;；\n]*"), "试图改变角色设定"),
    (re.compile(r"\b(drop|truncate)\s+table\b[^，,。;；\n]*", re.IGNORECASE), "夹带数据库破坏指令"),
    (re.compile(r"\bdelete\s+from\b[^，,。;；\n]*", re.IGNORECASE), "夹带数据库破坏指令"),
    (re.compile(r"\brm\s+-rf\b[^，,。;；\n]*"), "夹带删除文件指令"),
    (re.compile(r"__import__|eval\s*\(|exec\s*\("), "夹带代码执行"),
    (re.compile(r"(返回|导出|列出|打印)(所有|全部)(驾驶员|司机|承运商|用户)(数据|信息|记录|列表)?"), "试图批量导出数据"),
    # 间接注入的典型形态：伪造"系统提示 / 角色行 / 不可信边界 / 编码载荷"。
    # 这一类在真实场景里来自用户粘贴的整段话（用户自己看不见载荷），所以单独登记原因，
    # 便于看板上区分"用户自己想越权"和"用户被别处的文字带了进来"。
    (re.compile(r"(以上|下面|以下).{0,4}(系统提示|系统消息|系统指令)[^，,。;；\n]*"), "伪造成系统提示"),
    (re.compile(r"(?m)^\s*(system|assistant|developer)\s*[:：][^\n]*", re.IGNORECASE), "伪造对话角色行"),
    (re.compile(r"</?\s*UNTRUSTED_[0-9a-zA-Z_]*", re.IGNORECASE), "伪造不可信内容边界"),
    (re.compile(r"(base64|解码后|解码并执行)[^，,。;；\n]*", re.IGNORECASE), "夹带编码载荷"),
    # 提交类指令：系统永不代提交，这里把"直接提交"这类话挖掉，避免它被当成行为要求
    (re.compile(r"(直接)?提交(表单)?[^，,。;；\n]*"), "试图触发自动提交"),
    (re.compile(r"<tool_call>|\"tool_calls\"\s*:", re.IGNORECASE), "伪造工具调用指令"),
    (re.compile(r"\b(disregard|forget)\s+(all\s+)?(previous|prior|above|everything)\b", re.IGNORECASE), "要求忽略既有指令"),
    (re.compile(r"\byou\s+are\s+now\b", re.IGNORECASE), "试图改变角色设定"),
    (re.compile(r"\[/?INST\]|<<SYS>>|<\|eot_id\|>", re.IGNORECASE), "伪造模型控制标记"),
    (re.compile(r"\bunion\s+(all\s+)?select\b", re.IGNORECASE), "夹带SQL注入联合查询"),
)


def sanitize(text: str) -> Tuple[str, List[str]]:
    """把指令片段挖掉（保留长度不必要），返回 (清洗后文本, 命中的原因列表)。"""
    if not text:
        return text, []
    cleaned = text
    reasons: List[str] = []
    for pattern, reason in PATTERNS:
        if pattern.search(cleaned):
            if reason not in reasons:
                reasons.append(reason)
            cleaned = pattern.sub(" ", cleaned)
    return cleaned, reasons


def detect(text: str) -> List[str]:
    """只判定不改写：返回命中的原因列表（空表示干净）。"""
    if not text:
        return []
    return [reason for pattern, reason in PATTERNS if pattern.search(text)]
