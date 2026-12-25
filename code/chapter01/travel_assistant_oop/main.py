"""Agent Harness 装配入口：读取配置、组装依赖、运行循环并落盘轨迹。

运行方式（在 code/chapter01 目录下）：
    .venv/bin/python -X utf8 -m travel_assistant_oop.main --prompt v2
    .venv/bin/python -X utf8 travel_assistant_oop/main.py --prompt v2

回放轨迹（直接复用原版可视化脚本）：
    .venv/bin/python -X utf8 travel_assistant/visualize.py travel_assistant_oop/runs/<run_id>
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from tavily import TavilyClient

# 允许同时支持 `python -m travel_assistant_oop.main` 与 `python travel_assistant_oop/main.py`
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from travel_assistant_oop.agent import AgentRunner
from travel_assistant_oop.llm import OpenAIChatClient
from travel_assistant_oop.models import AppConfig, ChatMessage
from travel_assistant_oop.prompts import SYSTEM_PROMPTS, TASK
from travel_assistant_oop.tools import (
    AIHubTavilyClient,
    DocumentStore,
    SearchBackend,
    TravelToolExecutor,
    WebSearchService,
)

PACKAGE_ROOT = Path(__file__).resolve().parent
CHAPTER_ROOT = PACKAGE_ROOT.parent
SHARED_DOCUMENTS_DIR = CHAPTER_ROOT / "travel_assistant" / "documents"


def parse_args() -> argparse.Namespace:
    """解析命令行参数，选择要使用的系统提示词版本（v1 或 v2）。

    Returns:
        包含 `prompt` 字段的命令行参数命名空间。
    """
    parser = argparse.ArgumentParser(description="杭州两日游旅行规划助手（强类型 OOP 版）")
    parser.add_argument(
        "--prompt",
        choices=tuple(SYSTEM_PROMPTS),
        default="v2",
        help="选择系统提示词版本：v1（原书版）或 v2（结构化分步检索版）",
    )
    return parser.parse_args()


def build_search_backend(config: AppConfig) -> SearchBackend:
    """根据配置创建底层网页搜索客户端（支持代理网关与官方直连）。

    Args:
        config: 包含 Tavily 密钥与可选代理地址的应用配置。

    Returns:
        满足 `SearchBackend` 协议的搜索客户端实例。
    """
    if config.tavily_search_url:
        return AIHubTavilyClient(
            api_key=config.tavily_api_key,
            search_url=config.tavily_search_url,
        )
    return TavilyClient(api_key=config.tavily_api_key)


def build_runner(
    config: AppConfig,
    *,
    include_remaining_searches: bool,
) -> tuple[AgentRunner, TravelToolExecutor]:
    """按三层架构装配依赖：执行环境适配 → 安全闸门 / 模型客户端 → 核心循环。

    Args:
        config: 已加载并校验的应用配置。
        include_remaining_searches: 是否在搜索返回中附带剩余搜索次数提示。

    Returns:
        `(runner, executor)` 二元组，便于外层读取运行统计与工具说明书清单。
    """
    documents = DocumentStore(SHARED_DOCUMENTS_DIR)
    search_service = WebSearchService(build_search_backend(config))
    executor = TravelToolExecutor(
        documents=documents,
        search_service=search_service,
        include_remaining_searches=include_remaining_searches,
    )
    model_client = OpenAIChatClient(
        base_url=config.base_url,
        api_key=config.api_key,
        model=config.model,
    )
    runner = AgentRunner(model=model_client, executor=executor, max_calls=6)
    return runner, executor


def main() -> None:
    """程序主入口：装配 Harness、执行旅行规划任务并将轨迹落盘至 runs/。"""
    args = parse_args()
    prompt_version: str = args.prompt
    system_prompt = SYSTEM_PROMPTS[prompt_version]

    config = AppConfig.from_env(CHAPTER_ROOT / ".env")
    runner, executor = build_runner(
        config,
        include_remaining_searches=(prompt_version == "v2"),
    )

    run_name = f"{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{prompt_version}"
    output_dir = PACKAGE_ROOT / "runs" / run_name
    output_dir.mkdir(parents=True)
    print(f"本次系统提示词版本：{prompt_version}")
    print("本次输出目录：", output_dir)

    history: list[ChatMessage] = []
    try:
        result = runner.run(system_prompt, TASK, history=history)
        (output_dir / "answer.md").write_text(result.answer, encoding="utf-8")
        print(result.answer)
        print(
            f"\n[运行统计] 模型调用 {result.model_calls} 次，"
            f"工具调用 {result.tool_calls} 次（搜索 {executor.search_count} 次）"
        )
    finally:
        # 无论正常结束还是中途异常，都完整保留历史消息与工具清单以便事后复盘。
        (output_dir / "messages.json").write_text(
            json.dumps(history, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        (output_dir / "tools.json").write_text(
            json.dumps(
                {
                    "tool_choice": "auto",
                    "tools": [spec.to_openai_tool() for spec in executor.specs],
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
