"""离线单元测试：使用 Fake ModelClient / SearchBackend 验证核心循环与安全边界（零 API 消耗）。

运行方式（在 code/chapter01 目录下）：
    .venv/bin/python -X utf8 -m unittest discover -s travel_assistant_oop -v
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any

from travel_assistant_oop.agent import AgentRunner
from travel_assistant_oop.models import ChatMessage, ModelReply, ToolSpec
from travel_assistant_oop.tools import (
    DocumentStore,
    TravelToolExecutor,
    WebSearchService,
)


class FakeSearchBackend:
    """离线搜索替身：记录查询词并返回可控的模拟结果。"""

    def __init__(self, *, should_fail: bool = False) -> None:
        self.queries: list[str] = []
        self.should_fail = should_fail

    def search(
        self,
        query: str,
        search_depth: str = "basic",
        max_results: int = 3,
        include_answer: bool = False,
        include_raw_content: bool = False,
        timeout: int = 30,
    ) -> dict[str, Any]:
        self.queries.append(query)
        if self.should_fail:
            raise RuntimeError("secret-token=12345 upstream boom")
        return {
            "results": [
                {
                    "title": f"官方信息：{query}",
                    "url": "https://example.gov.cn/hangzhou",
                    "content": "西湖免费开放，浙江省博物馆之江馆需预约。" + ("x" * 2000),
                }
            ]
        }


class FakeModelClient:
    """离线模型替身：按预设剧本依次返回 ModelReply，并记录每轮收到的上下文快照。"""

    def __init__(self, raw_messages: list[ChatMessage]) -> None:
        self._replies = [ModelReply.from_openai_message(m) for m in raw_messages]
        self.seen_message_counts: list[int] = []
        self.seen_tool_names: list[list[str]] = []

    def generate(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec],
    ) -> ModelReply:
        self.seen_message_counts.append(len(messages))
        self.seen_tool_names.append([spec.name for spec in tools])
        if not self._replies:
            raise AssertionError("FakeModelClient 预设回复已耗尽")
        return self._replies.pop(0)


def _assistant_tool_calls(*calls: tuple[str, str, dict[str, Any]]) -> ChatMessage:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {
                    "name": name,
                    "arguments": json.dumps(args, ensure_ascii=False),
                },
            }
            for call_id, name, args in calls
        ],
    }


class TravelAssistantOOPTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.docs_dir = Path(self._tmp.name) / "documents"
        self.docs_dir.mkdir()
        (self.docs_dir / "A.md").write_text("偏好：博物馆与自然风景", encoding="utf-8")
        (self.docs_dir / "B.md").write_text("约束：杭州两日游，预算 1500 元", encoding="utf-8")
        # 在资料目录外放一个敏感文件，验证沙盒拦截。
        (Path(self._tmp.name) / "secret.txt").write_text("TOP_SECRET", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _make_executor(
        self,
        *,
        search_backend: FakeSearchBackend | None = None,
        max_tool_calls: int = 8,
        max_searches: int = 4,
        include_remaining_searches: bool = True,
    ) -> TravelToolExecutor:
        return TravelToolExecutor(
            documents=DocumentStore(self.docs_dir),
            search_service=WebSearchService(search_backend or FakeSearchBackend()),
            max_tool_calls=max_tool_calls,
            max_searches=max_searches,
            include_remaining_searches=include_remaining_searches,
        )

    def test_full_agent_loop_reads_docs_searches_and_answers(self) -> None:
        backend = FakeSearchBackend()
        executor = self._make_executor(search_backend=backend)
        model = FakeModelClient(
            [
                _assistant_tool_calls(
                    ("call_1", "read_document", {"name": "A.md"}),
                    ("call_2", "read_document", {"name": "B.md"}),
                ),
                _assistant_tool_calls(
                    ("call_3", "search_web", {"query": "浙江省博物馆 之江馆 预约"}),
                ),
                {"role": "assistant", "content": "这是为您规划的杭州两日游行程。"},
            ]
        )
        runner = AgentRunner(model=model, executor=executor, max_calls=6)

        result = runner.run("SYSTEM", "TASK")

        self.assertEqual(result.answer, "这是为您规划的杭州两日游行程。")
        self.assertEqual(result.model_calls, 3)
        self.assertEqual(result.tool_calls, 3)
        # 每轮上下文随着请求与工具反馈稳步增长：2 -> 5 -> 7
        self.assertEqual(model.seen_message_counts, [2, 5, 7])
        self.assertEqual(model.seen_tool_names[0], ["read_document", "search_web"])
        self.assertEqual(backend.queries, ["浙江省博物馆 之江馆 预约"])

        # 验证搜索摘要已被截断到 1500 字符以内，且附带剩余搜索次数提示。
        search_msg = json.loads(result.messages[-2]["content"])
        self.assertTrue(search_msg["ok"])
        self.assertEqual(search_msg["remaining_searches"], 3)
        self.assertLessEqual(len(search_msg["results"][0]["content"]), 1500)

    def test_document_sandbox_blocks_path_traversal(self) -> None:
        executor = self._make_executor()
        model = FakeModelClient(
            [
                _assistant_tool_calls(
                    ("call_1", "read_document", {"name": "../secret.txt"}),
                    ("call_2", "read_document", {"name": "/etc/passwd"}),
                ),
                {"role": "assistant", "content": "无法读取越界文件。"},
            ]
        )
        runner = AgentRunner(model=model, executor=executor)
        result = runner.run("SYSTEM", "TASK")

        tool_msg_1 = json.loads(result.messages[3]["content"])
        tool_msg_2 = json.loads(result.messages[4]["content"])
        self.assertFalse(tool_msg_1["ok"])
        self.assertFalse(tool_msg_2["ok"])
        self.assertNotIn("TOP_SECRET", result.messages[3]["content"])

    def test_search_quota_soft_stops_and_feeds_back_to_model(self) -> None:
        executor = self._make_executor(max_searches=1, include_remaining_searches=True)
        model = FakeModelClient(
            [
                _assistant_tool_calls(
                    ("call_1", "search_web", {"query": "第一次搜索"}),
                    ("call_2", "search_web", {"query": "超额搜索"}),
                ),
                {"role": "assistant", "content": "根据第一次搜索结果整理如下。"},
            ]
        )
        runner = AgentRunner(model=model, executor=executor)
        result = runner.run("SYSTEM", "TASK")

        first = json.loads(result.messages[3]["content"])
        second = json.loads(result.messages[4]["content"])
        self.assertTrue(first["ok"])
        self.assertEqual(first["remaining_searches"], 0)
        self.assertIn("notice", first)
        self.assertFalse(second["ok"])
        self.assertEqual(second["remaining_searches"], 0)

    def test_upstream_exception_is_sanitized(self) -> None:
        executor = self._make_executor(search_backend=FakeSearchBackend(should_fail=True))
        model = FakeModelClient(
            [
                _assistant_tool_calls(("call_1", "search_web", {"query": "西湖"})),
                {"role": "assistant", "content": "搜索失败，改用已知信息。"},
            ]
        )
        result = AgentRunner(model=model, executor=executor).run("SYSTEM", "TASK")

        payload_text = result.messages[3]["content"]
        self.assertNotIn("secret-token=12345", payload_text)
        self.assertFalse(json.loads(payload_text)["ok"])

    def test_hard_limits_raise_while_preserving_partial_history(self) -> None:
        executor = self._make_executor(max_tool_calls=1)
        model = FakeModelClient(
            [
                _assistant_tool_calls(
                    ("call_1", "read_document", {"name": "A.md"}),
                    ("call_2", "read_document", {"name": "B.md"}),
                ),
            ]
        )
        history: list[ChatMessage] = []
        runner = AgentRunner(model=model, executor=executor, max_calls=6)

        with self.assertRaisesRegex(RuntimeError, "已达到工具调用上限"):
            runner.run("SYSTEM", "TASK", history=history)

        # 即便中途触发硬停，已发生的消息仍完整保留在 history 中供 finally 落盘。
        self.assertEqual(len(history), 4)  # system, user, assistant, tool(call_1)

    def test_unknown_tool_and_invalid_json_return_error_feedback(self) -> None:
        executor = self._make_executor()
        bad_calls_msg: ChatMessage = {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "delete_file", "arguments": '{"name": "A.md"}'},
                },
                {
                    "id": "call_2",
                    "type": "function",
                    "function": {"name": "read_document", "arguments": "not-json"},
                },
            ],
        }
        model = FakeModelClient(
            [bad_calls_msg, {"role": "assistant", "content": "已按提示修正。"}]
        )
        result = AgentRunner(model=model, executor=executor).run("SYSTEM", "TASK")

        self.assertFalse(json.loads(result.messages[3]["content"])["ok"])
        self.assertFalse(json.loads(result.messages[4]["content"])["ok"])


if __name__ == "__main__":
    unittest.main()
