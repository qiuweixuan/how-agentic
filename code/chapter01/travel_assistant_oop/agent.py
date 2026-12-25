"""核心运行循环（Agent Loop）。

注意观察：AgentRunner 不直接依赖任何 HTTP 库、文件系统或第三方搜索 SDK，
只通过 ModelClient 和 ToolExecutor 两个 Protocol 驱动「感知 → 决策 → 行动 → 反馈」闭环。
"""

from __future__ import annotations

from .models import ChatMessage, ModelClient, RunResult, ToolExecutor


class AgentRunner:
    """强类型、依赖倒置的 Agent Loop 执行器。"""

    def __init__(
        self,
        model: ModelClient,
        executor: ToolExecutor,
        *,
        max_calls: int = 6,
    ) -> None:
        """初始化运行循环执行器。

        Args:
            model: 模型客户端实现（满足 `ModelClient` 协议）。
            executor: 工具安全闸门实现（满足 `ToolExecutor` 协议）。
            max_calls: 单轮任务允许的最大模型调用次数硬上限，默认 6 次。
        """
        self._model = model
        self._executor = executor
        self._max_calls = max_calls

    def run(
        self,
        system_prompt: str,
        user_task: str,
        *,
        history: list[ChatMessage] | None = None,
    ) -> RunResult:
        """驱动完整 Agent Loop：调模型 → 执行工具 → 写回反馈 → 直到无工具请求。

        Args:
            system_prompt: 系统规则与安全边界提示词。
            user_task: 本次用户的具体任务描述。
            history: 可选的外部消息列表引用；传入后会逐步原地追加消息，
                确保即使中途触发上限或异常，外层 `finally` 块也能落盘已发生的轨迹。

        Returns:
            包含最终回答、完整消息轨迹与调用统计的 `RunResult`。

        Raises:
            RuntimeError: 超过 `max_calls` 模型调用上限仍未结束时抛出。
        """
        messages: list[ChatMessage] = history if history is not None else []
        messages.extend(
            [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_task},
            ]
        )

        total_tool_calls = 0
        for step in range(1, self._max_calls + 1):
            reply = self._model.generate(messages, self._executor.specs)
            messages.append(reply.raw_message)

            if not reply.has_tool_calls:
                return RunResult(
                    answer=reply.content,
                    messages=messages,
                    model_calls=step,
                    tool_calls=total_tool_calls,
                )

            for call in reply.tool_calls:
                total_tool_calls += 1
                result = self._executor.execute(call)
                messages.append(result.to_tool_message())

        raise RuntimeError("已达到模型调用上限")
