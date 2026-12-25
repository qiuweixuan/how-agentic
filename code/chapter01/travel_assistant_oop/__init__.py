"""第 1 章旅行助手的强类型面向对象（OOP）对照实现。

按 1.5.1 的三层架构拆分：
- models.py : 数据契约（dataclass）与接口契约（Protocol）
- llm.py    : 模型调用层（ModelClient 实现）
- tools.py  : 执行环境访问与安全闸门（ToolExecutor 实现）
- agent.py  : 核心运行循环（AgentRunner）
- prompts.py: 提示词与任务文本（v1 / v2）
- main.py   : Agent Harness 装配、运行与轨迹落盘入口
"""

from .agent import AgentRunner
from .llm import OpenAIChatClient
from .models import (
    AppConfig,
    ModelClient,
    ModelReply,
    RunResult,
    ToolCall,
    ToolExecutor,
    ToolResult,
    ToolSpec,
)
from .tools import DocumentStore, TravelToolExecutor, WebSearchService

__all__ = [
    "AgentRunner",
    "AppConfig",
    "DocumentStore",
    "ModelClient",
    "ModelReply",
    "OpenAIChatClient",
    "RunResult",
    "ToolCall",
    "ToolExecutor",
    "ToolResult",
    "ToolSpec",
    "TravelToolExecutor",
    "WebSearchService",
]
