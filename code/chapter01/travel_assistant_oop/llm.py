"""模型客户端层：实现 ModelClient 协议，封装 OpenAI 兼容接口细节。"""

from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .models import ChatMessage, ModelReply, ToolSpec


class _NoRedirect(HTTPRedirectHandler):
    """禁止自动跟随 HTTP 重定向，避免把携带密钥的 Authorization 头转发到第三方地址。"""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """拦截所有 HTTP 重定向请求并返回 None（拒绝跳转）。"""
        return None


class OpenAIChatClient:
    """基于 OpenAI Chat Completions 协议的 ModelClient 实现。"""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: int = 120,
    ) -> None:
        """初始化模型客户端连接参数。

        Args:
            base_url: 兼容 OpenAI 协议的接口基地址（末尾斜杠会自动去除）。
            api_key: Bearer 鉴权密钥。
            model: 请求使用的模型名称。
            timeout: 单次 HTTP 请求超时时间（秒），默认 120 秒。
        """
        self._endpoint = base_url.rstrip("/") + "/chat/completions"
        self._api_key = api_key
        self._model = model
        self._timeout = timeout

    def generate(
        self,
        messages: list[ChatMessage],
        tools: list[ToolSpec],
    ) -> ModelReply:
        """向模型接口发送上下文与工具清单，校验结束状态并返回强类型回复。

        Args:
            messages: 当前上下文消息列表。
            tools: 本轮开放给模型的工具说明书清单。

        Returns:
            解析完成后的 `ModelReply` 实例。

        Raises:
            RuntimeError: 接口返回 HTTP 错误、网络连接失败或 `finish_reason` 异常时抛出。
        """
        payload = {
            "model": self._model,
            "messages": messages,
            "tools": [spec.to_openai_tool() for spec in tools],
            "tool_choice": "auto",
            "stream": False,
        }
        request = Request(
            self._endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
        )
        print("正在调用模型……")
        try:
            with build_opener(_NoRedirect).open(request, timeout=self._timeout) as response:
                choice = json.load(response)["choices"][0]
        except HTTPError as exc:
            raise RuntimeError(
                f"模型接口返回 HTTP {exc.code}，请检查服务配置与额度。"
            ) from None
        except URLError:
            raise RuntimeError("模型连接失败，请检查接口地址与网络。") from None

        # 被长度截断或被服务拒绝的输出不能当作正常完成。
        if choice.get("finish_reason") not in ("stop", "tool_calls"):
            raise RuntimeError("模型输出未正常结束，请检查服务返回。")

        return ModelReply.from_openai_message(choice["message"])
