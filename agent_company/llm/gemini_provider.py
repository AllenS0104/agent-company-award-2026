"""Gemini LLM Provider"""

from __future__ import annotations

import os
from typing import Any

from .base import LLMProvider, LLMResponse, LLMUsage


class GeminiProvider(LLMProvider):
    """Google Gemini API 适配器"""

    def __init__(self, model: str | None = None, api_key: str | None = None, **kwargs: Any):
        super().__init__(model=model or os.getenv("GEMINI_MODEL", "gemini-3.1-flash"), **kwargs)
        self._api_key = api_key or os.getenv("GEMINI_API_KEY", "")
        self._client = None

    def _get_client(self):
        if self._client is None:
            import google.generativeai as genai
            genai.configure(api_key=self._api_key)
            self._client = genai.GenerativeModel(self.model)
        return self._client

    async def _do_chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2000,
        **kwargs: Any,
    ) -> LLMResponse:
        client = self._get_client()
        # 将 OpenAI 格式转为 Gemini 格式
        contents = []
        for msg in messages:
            role = "model" if msg["role"] == "assistant" else "user"
            if msg["role"] == "system":
                # Gemini 不支持 system role，合并到第一条 user 消息
                contents.append({"role": "user", "parts": [msg["content"]]})
                contents.append({"role": "model", "parts": ["understood."]})
            else:
                contents.append({"role": role, "parts": [msg["content"]]})

        response = await client.generate_content_async(
            contents,
            generation_config={"temperature": temperature, "max_output_tokens": max_tokens},
        )

        usage = LLMUsage()
        if hasattr(response, "usage_metadata") and response.usage_metadata:
            um = response.usage_metadata
            prompt_tokens = getattr(um, "prompt_token_count", 0) or 0
            completion_tokens = getattr(um, "candidates_token_count", 0) or 0
            usage = LLMUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            )

        # Gemini 不返回 request_id，用 response 对象的 candidates 元数据
        response_model = ""
        if hasattr(response, "candidates") and response.candidates:
            c = response.candidates[0]
            response_model = getattr(c, "model", "") or self.model or ""

        return LLMResponse(
            text=response.text or "",
            usage=usage,
            response_model=response_model or self.model or "",
        )

    async def check_health(self) -> bool:
        try:
            self._get_client()
            return True
        except Exception:
            return False

    @property
    def provider_name(self) -> str:
        return "gemini"
