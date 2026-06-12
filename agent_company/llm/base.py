"""LLM Provider 抽象基类"""

from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


# ── 结构化响应 ────────────────────────────────


@dataclass
class LLMUsage:
    """Token 用量统计"""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


@dataclass
class LLMResponse:
    """LLM 调用的结构化返回值"""
    text: str
    usage: LLMUsage = field(default_factory=LLMUsage)
    latency_ms: int = 0
    provider: str = ""
    model: str = ""             # 请求时指定的模型
    response_model: str = ""    # API 返回的实际模型标识
    request_id: str = ""        # Provider 返回的请求 ID（可追溯）


# ── 异常体系 ──────────────────────────────────


class LLMError(Exception):
    """LLM 调用异常基类"""

    def __init__(self, message: str, provider: str = "", retryable: bool = False):
        super().__init__(message)
        self.provider = provider
        self.retryable = retryable


class LLMAuthError(LLMError):
    """认证失败 (401/403)，不可重试"""

    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, retryable=False)


class LLMRateLimitError(LLMError):
    """速率限制 (429)，可重试"""

    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, retryable=True)


class LLMTimeoutError(LLMError):
    """请求超时，可重试"""

    def __init__(self, message: str, provider: str = ""):
        super().__init__(message, provider=provider, retryable=True)


# ── 重试装饰器 ────────────────────────────────


async def retry_llm_call(
    coro_func,
    *args,
    max_retries: int = 3,
    timeout: float = 300.0,
    base_delay: float = 1.0,
    **kwargs,
) -> Any:
    """带指数退避的 LLM 调用重试

    Args:
        coro_func: 要重试的异步函数
        max_retries: 最大重试次数（不含首次）
        timeout: 单次调用超时秒数（默认 300s，适应慢模型）
        base_delay: 退避基础延迟秒数
    """
    last_error: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            return await asyncio.wait_for(
                coro_func(*args, **kwargs),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            last_error = LLMTimeoutError(f"Timeout after {timeout}s (attempt {attempt + 1})")
            logger.warning("[LLM] %s", last_error)
        except LLMError as e:
            last_error = e
            if not e.retryable:
                raise
            logger.warning("[LLM] Retryable error (attempt %d): %s", attempt + 1, e)
        except Exception as e:
            error_str = str(e).lower()
            if "429" in error_str or "rate" in error_str:
                last_error = LLMRateLimitError(str(e))
                logger.warning("[LLM] Rate limit (attempt %d): %s", attempt + 1, e)
            elif "401" in error_str or "403" in error_str or "auth" in error_str:
                raise LLMAuthError(str(e))
            else:
                last_error = LLMError(str(e), retryable=True)
                logger.warning("[LLM] Error (attempt %d): %s", attempt + 1, e)

        if attempt < max_retries:
            delay = base_delay * (2 ** attempt)
            logger.info("[LLM] Retrying in %.1fs...", delay)
            await asyncio.sleep(delay)

    raise last_error or LLMError("Max retries exceeded")


# ── Provider 基类 ─────────────────────────────


class LLMProvider(ABC):
    """LLM 服务提供者抽象基类 — 所有 Provider 必须实现此接口"""

    def __init__(self, model: str | None = None, **kwargs: Any):
        self.model = model
        self.config = kwargs
        self._total_usage = LLMUsage()

    @abstractmethod
    async def _do_chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        **kwargs: Any,
    ) -> LLMResponse:
        """内部实现：发送请求并返回结构化响应（子类实现）"""
        ...

    async def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        **kwargs: Any,
    ) -> str:
        """发送聊天消息，返回模型回复文本（保持向后兼容）"""
        response = await self.chat_with_usage(
            messages=messages, temperature=temperature,
            max_tokens=max_tokens, **kwargs,
        )
        return response.text

    async def chat_with_usage(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        **kwargs: Any,
    ) -> LLMResponse:
        """发送聊天消息，返回结构化响应（含 usage / latency）"""
        start = time.time()
        response = await retry_llm_call(
            self._do_chat,
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
            **kwargs,
        )
        response.latency_ms = int((time.time() - start) * 1000)
        response.provider = self.provider_name
        response.model = self.model or ""

        # 累计 usage
        self._total_usage.prompt_tokens += response.usage.prompt_tokens
        self._total_usage.completion_tokens += response.usage.completion_tokens
        self._total_usage.total_tokens += response.usage.total_tokens

        return response

    @property
    def total_usage(self) -> LLMUsage:
        """获取该 Provider 实例的累计 token 用量"""
        return self._total_usage

    @abstractmethod
    async def check_health(self) -> bool:
        """检查 Provider 是否可用"""
        ...

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Provider 名称标识"""
        ...

    def __repr__(self) -> str:
        return f"<{self.provider_name}(model={self.model})>"
