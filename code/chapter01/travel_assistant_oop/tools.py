"""执行环境访问层与安全闸门（实现 ToolExecutor 协议）。

职责拆分为两小层：
1. 环境适配对象：DocumentStore（本地只读沙盒）、WebSearchService（网页检索）
2. 安全闸门对象：TravelToolExecutor（白名单、参数校验、调用配额、异常脱敏）
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol

import requests

from .models import ToolCall, ToolResult, ToolSpec


class SearchBackend(Protocol):
    """网页搜索底层客户端协议（兼容官方 TavilyClient 与代理版 AIHubTavilyClient）。"""

    def search(
        self,
        query: str,
        search_depth: str = "basic",
        max_results: int = 3,
        include_answer: bool = False,
        include_raw_content: bool = False,
        timeout: int = 30,
    ) -> dict[str, Any]:
        """执行一次底层网页检索并返回包含 `results` 列表的原始响应字典。"""
        ...


class AIHubTavilyClient:
    """兼容 AIHub 代理网关的 Tavily 搜索客户端。"""

    def __init__(self, api_key: str, search_url: str) -> None:
        """初始化代理版搜索客户端。

        Args:
            api_key: AIHub 网关鉴权密钥。
            search_url: 代理网关对应的 Tavily 搜索完整 URL。
        """
        self._api_key = api_key
        self._search_url = search_url

    def search(
        self,
        query: str,
        search_depth: str = "basic",
        max_results: int = 3,
        include_answer: bool = False,
        include_raw_content: bool = False,
        timeout: int = 30,
    ) -> dict[str, Any]:
        """向代理网关发起 Tavily 搜索请求并禁止重定向。

        Args:
            query: 搜索关键词。
            search_depth: 检索深度（如 `"basic"`）。
            max_results: 最多返回的网页条目数。
            include_answer: 是否要求服务端代写综合回答（默认 False，保留原始资料给模型判断）。
            include_raw_content: 是否返回网页完整正文。
            timeout: 请求超时时间（秒）。

        Returns:
            网关返回的 JSON 字典（包含 `results` 字段）。

        Raises:
            requests.RequestException: 网络异常或 HTTP 状态码非 2xx 时抛出。
        """
        headers = {
            "Authorization": f"Bearer {self._api_key}?provider=tavily",
            "Content-Type": "application/json",
        }
        body = {
            "query": query,
            "search_depth": search_depth,
            "max_results": max_results,
            "include_answer": include_answer,
            "include_raw_content": include_raw_content,
            "include_usage": True,
        }
        response = requests.post(
            self._search_url,
            headers=headers,
            json=body,
            timeout=timeout,
            allow_redirects=False,
        )
        response.raise_for_status()
        return response.json()


class DocumentStore:
    """本地资料目录的只读访问边界，阻止任何越界读取。"""

    def __init__(self, base_dir: Path) -> None:
        """初始化只读资料沙盒。

        Args:
            base_dir: 允许访问的本地资料根目录路径（会自动解析为规范绝对路径）。
        """
        self._base_dir = base_dir.resolve()

    def read(self, name: str) -> dict[str, Any]:
        """安全读取资料目录内的 UTF-8 文本文件。

        Args:
            name: 相对于资料根目录的文件路径（如 `"A.md"`）。

        Returns:
            包含 `ok`、`name`、`text` 的结果字典。

        Raises:
            ValueError: 路径为空、为绝对路径、试图通过 `..` 越界或目标文件不存在时抛出。
            OSError: 文件读取或编码解码失败时抛出。
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name 必须是非空的相对文件路径")
        relative = Path(name)
        target = (self._base_dir / relative).resolve()
        if relative.is_absolute() or relative.drive or not target.is_relative_to(self._base_dir):
            raise ValueError("只允许读取资料目录内的文件")
        if not target.is_file():
            raise ValueError("文件不存在")
        return {
            "ok": True,
            "name": name,
            "text": target.read_text(encoding="utf-8"),
        }


class WebSearchService:
    """对外网检索服务的封装：校验查询长度、控制返回条目并截断摘要。"""

    def __init__(
        self,
        backend: SearchBackend,
        max_results: int = 3,
        max_content_chars: int = 1500,
        timeout: int = 30,
    ) -> None:
        """初始化网页搜索服务。

        Args:
            backend: 底层搜索客户端（满足 `SearchBackend` 协议）。
            max_results: 每次搜索最多保留的结果条数。
            max_content_chars: 每条摘要的最大字符数上限，用于抑制上下文膨胀。
            timeout: 底层搜索超时时间（秒）。
        """
        self._backend = backend
        self._max_results = max_results
        self._max_content_chars = max_content_chars
        self._timeout = timeout

    def search(self, query: str) -> dict[str, Any]:
        """校验查询词并执行网页搜索，返回精简后的标题、链接与摘要列表。

        Args:
            query: 长度为 1–200 字符的搜索查询文本。

        Returns:
            包含 `ok`、`query` 和裁剪后 `results` 列表的结果字典。

        Raises:
            ValueError: `query` 类型无效或去空白后长度不在 1–200 之间时抛出。
        """
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 200:
            raise ValueError("query 必须为 1 到 200 个字符的查询文本")
        response = self._backend.search(
            query=query,
            search_depth="basic",
            max_results=self._max_results,
            include_answer=False,
            include_raw_content=False,
            timeout=self._timeout,
        )
        return {
            "ok": True,
            "query": query,
            "results": [
                {
                    "title": item["title"],
                    "url": item["url"],
                    "content": item["content"][: self._max_content_chars],
                }
                for item in response["results"]
            ],
        }


class TravelToolExecutor:
    """旅行助手的工具安全闸门（实现 ToolExecutor 协议）。

    将“对外暴露的 ToolSpec”与“实际执行前的白名单/配额/脱敏检查”收口在同一对象中，
    避免说明书与执行逻辑脱节。
    """

    def __init__(
        self,
        documents: DocumentStore,
        search_service: WebSearchService,
        *,
        max_tool_calls: int = 8,
        max_searches: int = 4,
        include_remaining_searches: bool = False,
    ) -> None:
        """初始化工具执行安全闸门与配额计数器。

        Args:
            documents: 本地只读文档沙盒对象。
            search_service: 网页检索服务对象。
            max_tool_calls: 单轮运行允许的工具总调用硬上限（超限直接中止循环）。
            max_searches: 单轮运行允许的网页搜索软上限（超限返回错误反馈给模型）。
            include_remaining_searches: 是否在搜索结果中附带 `remaining_searches` 残余额度提示（v2 特性）。
        """
        self._documents = documents
        self._search_service = search_service
        self._max_tool_calls = max_tool_calls
        self._max_searches = max_searches
        self._include_remaining_searches = include_remaining_searches
        self.tool_call_count: int = 0
        self.search_count: int = 0

        self._specs: list[ToolSpec] = [
            ToolSpec(
                name="read_document",
                description="读取资料目录内的 UTF-8 文本文件，返回文件名和正文。",
                parameters={
                    "type": "object",
                    "properties": {"name": {"type": "string", "minLength": 1}},
                    "required": ["name"],
                    "additionalProperties": False,
                },
            ),
            ToolSpec(
                name="search_web",
                description="搜索网页，返回标题、链接和摘要。",
                parameters={
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "minLength": 1, "maxLength": 200}
                    },
                    "required": ["query"],
                    "additionalProperties": False,
                },
            ),
        ]

    @property
    def specs(self) -> list[ToolSpec]:
        """返回允许模型可见的工具说明书列表副本（防止外部意外篡改）。"""
        return list(self._specs)

    def execute(self, call: ToolCall) -> ToolResult:
        """校验调用配额、参数合法性与工具白名单，执行工具并脱敏异常。

        Args:
            call: 模型提出的单次工具调用意图。

        Returns:
            标准化封装的 `ToolResult`（参数错误或上游异常会转为 `ok=False` 回流给模型）。

        Raises:
            RuntimeError: 工具总调用次数达到 `max_tool_calls` 硬上限时抛出。
        """
        if self.tool_call_count >= self._max_tool_calls:
            raise RuntimeError("已达到工具调用上限")
        self.tool_call_count += 1
        print("执行工具：", call.name)

        try:
            args = call.parse_arguments()
            payload = self._dispatch(call.name, args)
        except (ValueError, KeyError, TypeError, OSError):
            payload = {
                "ok": False,
                "error": "工具参数无效或文件无法读取，请检查工具说明与文件路径。",
            }
        except Exception:
            # 不将可能包含密钥或内部地址的服务异常原文暴露给模型。
            payload = {
                "ok": False,
                "error": "搜索服务请求失败，请检查配置、网络或额度。",
            }

        return ToolResult(
            call_id=call.id,
            tool_name=call.name,
            ok=bool(payload.get("ok")),
            payload=payload,
        )

    def _dispatch(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        """按白名单分发到具体工具，并严格校验参数字段集合无多余键。

        Args:
            name: 工具名称。
            args: 解析后的参数字典。

        Returns:
            具体工具执行产出的结果字典。

        Raises:
            ValueError: 工具不在白名单内或参数键集合不匹配时抛出。
        """
        if name == "read_document" and set(args) == {"name"}:
            return self._documents.read(args["name"])

        if name == "search_web" and set(args) == {"query"}:
            return self._handle_search(args["query"])

        raise ValueError("工具名称或参数字段无效")

    def _handle_search(self, query: Any) -> dict[str, Any]:
        """执行带配额检查的网页搜索，并按需附加剩余次数提示。

        Args:
            query: 模型传入的查询文本。

        Returns:
            搜索成功结果字典，或在配额耗尽时返回 `ok=False` 的软止损提示字典。
        """
        if self.search_count >= self._max_searches:
            payload: dict[str, Any] = {
                "ok": False,
                "error": "搜索次数已用尽，请根据已有资料回答并说明缺项。",
            }
            if self._include_remaining_searches:
                payload["remaining_searches"] = 0
            return payload

        self.search_count += 1
        payload = self._search_service.search(query)
        if self._include_remaining_searches:
            remaining = self._max_searches - self.search_count
            payload["remaining_searches"] = remaining
            if remaining == 0:
                payload["notice"] = (
                    "搜索额度已用尽，请直接基于已有资料整理回答，无需再次调用 search_web。"
                )
        return payload
