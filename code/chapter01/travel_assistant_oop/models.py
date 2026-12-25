"""数据契约（dataclass）与接口契约（Protocol）。

核心目的：把底层 OpenAI 协议里的裸字典解析拦截在边界层，
让 AgentRunner 核心循环全程只面向强类型对象编程。
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from dotenv import load_dotenv

# 与 OpenAI Chat Completions 兼容的原始消息结构，用于模型调用与轨迹落盘。
ChatMessage = dict[str, Any]


@dataclass(frozen=True)
class AppConfig:
    """应用运行所需的外部服务配置。

    Attributes:
        base_url: OpenAI 兼容模型服务的根地址（如 https://api.xxx.com/v1）。
        api_key: 模型服务的鉴权密钥。
        model: 调用的模型名称标识。
        tavily_api_key: Tavily 搜索服务的 API Key。
        tavily_search_url: 可选的搜索代理地址；为空时直连官方 TavilyClient。
    """

    base_url: str
    api_key: str
    model: str
    tavily_api_key: str
    tavily_search_url: str = ""

    @classmethod
    def from_env(cls, env_path: Path) -> AppConfig:
        """从指定 .env 文件加载并校验运行配置。

        Args:
            env_path: `.env` 配置文件的绝对或相对路径。

        Returns:
            校验通过后的不可变 `AppConfig` 实例。

        Raises:
            ValueError: 任一必填环境变量缺失或为空白字符串时抛出。
        """
        load_dotenv(env_path)
        required = ("BOOK_BASE_URL", "BOOK_API_KEY", "BOOK_MODEL", "TAVILY_API_KEY")
        values = {name: os.getenv(name, "").strip() for name in required}
        missing = [name for name in required if not values[name]]
        if missing:
            raise ValueError("请在 .env 中填写：" + ", ".join(missing))
        return cls(
            base_url=values["BOOK_BASE_URL"],
            api_key=values["BOOK_API_KEY"],
            model=values["BOOK_MODEL"],
            tavily_api_key=values["TAVILY_API_KEY"],
            tavily_search_url=os.getenv("TAVILY_SEARCH_URL", "").strip(),
        )


@dataclass(frozen=True)
class ToolSpec:
    """单个工具的对外说明书（用于生成 Function Calling 的 tools Schema）。

    Attributes:
        name: 工具唯一名称，供模型在 `tool_calls` 中引用。
        description: 给模型看的工具用途说明。
        parameters: 符合 JSON Schema 规范的参数结构定义。
    """

    name: str
    description: str
    parameters: dict[str, Any]

    def to_openai_tool(self) -> dict[str, Any]:
        """转换为 OpenAI Chat Completions 接口要求的 `tools` 元素字典。

        Returns:
            包含 `type="function"` 与 `function` 元数据的协议字典。
        """
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass(frozen=True)
class ToolCall:
    """模型提出的一次工具调用意图（尚未执行）。

    Attributes:
        id: 本次工具调用的唯一编号，用于与回传的 `role="tool"` 消息配对。
        name: 模型请求调用的工具名称。
        raw_arguments: 模型输出的原始 JSON 参数字符串。
    """

    id: str
    name: str
    raw_arguments: str

    @classmethod
    def from_openai_dict(cls, raw: dict[str, Any]) -> ToolCall:
        """从 OpenAI 响应消息中的单条 `tool_calls` 字典解析出强类型对象。

        Args:
            raw: 模型返回的原始 tool_call 字典。

        Returns:
            校验过基本字段完整性的 `ToolCall` 实例。

        Raises:
            ValueError: 缺少 `id`、`function.name` 或 `function.arguments` 非字符串时抛出。
        """
        function = raw.get("function")
        if not isinstance(function, dict):
            raise ValueError("tool_call 缺少 function 字段")
        call_id = raw.get("id")
        name = function.get("name")
        raw_arguments = function.get("arguments")
        if not isinstance(call_id, str) or not call_id:
            raise ValueError("tool_call 缺少有效的 id")
        if not isinstance(name, str) or not name:
            raise ValueError("tool_call 缺少有效的函数名称")
        if not isinstance(raw_arguments, str):
            raise ValueError("tool_call 的 arguments 必须是 JSON 字符串")
        return cls(id=call_id, name=name, raw_arguments=raw_arguments)

    def parse_arguments(self) -> dict[str, Any]:
        """解析模型传入的 JSON 参数文本并校验其为字典对象。

        Returns:
            反序列化后的参数字典。

        Raises:
            json.JSONDecodeError: `raw_arguments` 不是合法 JSON 时抛出。
            ValueError: JSON 顶层结构不是对象（dict）时抛出。
        """
        parsed = json.loads(self.raw_arguments)
        if not isinstance(parsed, dict):
            raise ValueError("工具参数必须是 JSON 对象")
        return parsed


@dataclass(frozen=True)
class ToolResult:
    """工具经安全闸门校验并执行后的标准化返回结果。

    Attributes:
        call_id: 对应的 `ToolCall.id`。
        tool_name: 本次被调用的工具名称。
        ok: 本次工具执行是否成功。
        payload: 返回给模型的结构化结果或错误说明字典。
    """

    call_id: str
    tool_name: str
    ok: bool
    payload: dict[str, Any]

    def to_json(self) -> str:
        """将结构化结果 `payload` 序列化为保留中文的 JSON 文本。

        Returns:
            UTF-8 友好的 JSON 字符串。
        """
        return json.dumps(self.payload, ensure_ascii=False)

    def to_tool_message(self) -> ChatMessage:
        """转换为写回上下文的 `role="tool"` 消息，通过 `tool_call_id` 与请求配对。

        Returns:
            可直接追加到 `messages` 列表的工具结果消息字典。
        """
        return {
            "role": "tool",
            "tool_call_id": self.call_id,
            "content": self.to_json(),
        }


@dataclass(frozen=True)
class ModelReply:
    """单次模型调用的强类型响应。

    Attributes:
        content: 模型输出的文本正文（提出工具请求时可能为空字符串）。
        tool_calls: 本轮模型请求调用的工具列表（无请求时为空元组）。
        raw_message: 模型返回的原始 assistant 消息，原样追加到 `messages` 保持协议一致。
    """

    content: str
    tool_calls: tuple[ToolCall, ...]
    raw_message: ChatMessage

    @property
    def has_tool_calls(self) -> bool:
        """判断本轮模型输出是否包含工具调用请求。

        Returns:
            若至少包含一条工具请求则返回 True，否则返回 False（表示模型提议结束本轮）。
        """
        return bool(self.tool_calls)

    @classmethod
    def from_openai_message(cls, raw_message: ChatMessage) -> ModelReply:
        """将 OpenAI 返回的 `choices[0]["message"]` 字典封装为强类型 `ModelReply`。

        Args:
            raw_message: 模型接口返回的原始 assistant 消息字典。

        Returns:
            解析出所有 `ToolCall` 后的 `ModelReply` 实例。

        Raises:
            ValueError: 某条 `tool_calls` 条目格式不合法时抛出。
        """
        raw_calls = raw_message.get("tool_calls") or []
        parsed_calls = tuple(ToolCall.from_openai_dict(item) for item in raw_calls)
        content = raw_message.get("content") or ""
        return cls(
            content=content,
            tool_calls=parsed_calls,
            raw_message=raw_message,
        )


@dataclass(frozen=True)
class RunResult:
    """一次完整 Agent Loop 运行的汇总产物。

    Attributes:
        answer: 模型最终输出的回答正文。
        messages: 本轮运行产生的完整消息轨迹（含 system/user/assistant/tool）。
        model_calls: 实际发起的模型调用次数。
        tool_calls: 实际执行的工具调用总次数。
    """

    answer: str
    messages: list[ChatMessage]
    model_calls: int
    tool_calls: int


class ModelClient(Protocol):
    """Agent Loop 依赖的「大脑接口」槽位（对照 1.5.1 的 model() 回调）。"""

    def generate(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec],
    ) -> ModelReply:
        """结合当前上下文与可用工具清单发起一次模型推理。

        Args:
            messages: 截至当前步骤的完整对话与工具反馈消息列表。
            tools: 本轮允许模型看到的工具说明书清单。

        Returns:
            强类型封装的模型响应 `ModelReply`。
        """
        ...


class ToolExecutor(Protocol):
    """Agent Loop 依赖的「手脚与安全闸门」槽位（对照 1.5.1 的 run_tool() 回调）。"""

    @property
    def specs(self) -> list[ToolSpec]:
        """返回当前允许暴露给模型的工具说明书清单。"""
        ...

    def execute(self, call: ToolCall) -> ToolResult:
        """对单次工具调用意图执行权限校验、参数核验与实际操作。

        Args:
            call: 模型提出的单条工具调用请求。

        Returns:
            标准化封装的执行结果 `ToolResult`。
        """
        ...
