"""动态模型注册表 — 从 Provider API 拉取最新模型列表并缓存"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# 缓存有效期（秒）
CACHE_TTL = 3600  # 1 小时

# 缓存文件路径
_CACHE_DIR = Path(os.getenv("AGENT_COMPANY_CACHE_DIR", ""))
if not _CACHE_DIR or not _CACHE_DIR.is_absolute():
    _CACHE_DIR = Path.home() / ".agent-company" / "cache"


@dataclass
class ModelInfo:
    """模型信息"""
    id: str
    provider: str
    name: str = ""
    description: str = ""
    context_window: int = 0
    is_chat: bool = True


@dataclass
class _CacheEntry:
    models: list[ModelInfo]
    fetched_at: float = 0.0


# ── 内置默认模型（当 API 不可用时的 fallback）────

_BUILTIN_MODELS: dict[str, list[dict[str, Any]]] = {
    "github": [
        {"id": "openai/gpt-4.1", "name": "GPT-4.1"},
        {"id": "openai/gpt-4.1-mini", "name": "GPT-4.1 Mini"},
        {"id": "openai/gpt-4.1-nano", "name": "GPT-4.1 Nano"},
        {"id": "openai/o4-mini", "name": "o4-mini (Reasoning)"},
        {"id": "openai/o3-mini", "name": "o3-mini (Reasoning)"},
        {"id": "deepseek/DeepSeek-R1", "name": "DeepSeek-R1"},
        {"id": "deepseek/DeepSeek-V3-0324", "name": "DeepSeek-V3"},
        {"id": "meta/Llama-4-Scout-17B-16E-Instruct", "name": "Llama 4 Scout"},
        {"id": "meta/Llama-4-Maverick-17B-128E-Instruct-FP8", "name": "Llama 4 Maverick"},
        {"id": "xai/grok-3", "name": "Grok 3"},
        {"id": "xai/grok-3-mini", "name": "Grok 3 Mini"},
        {"id": "cohere/cohere-command-a", "name": "Cohere Command A"},
        {"id": "microsoft/Phi-4", "name": "Phi-4"},
        {"id": "mistral-small-2503", "name": "Mistral Small"},
    ],
    "openai": [
        {"id": "gpt-4.1", "name": "GPT-4.1"},
        {"id": "gpt-4.1-mini", "name": "GPT-4.1 Mini"},
        {"id": "gpt-4.1-nano", "name": "GPT-4.1 Nano"},
        {"id": "o4-mini", "name": "o4-mini"},
        {"id": "o3-mini", "name": "o3-mini"},
    ],
    "gemini": [
        {"id": "gemini-3.1-pro", "name": "Gemini 3.1 Pro"},
        {"id": "gemini-3.1-flash", "name": "Gemini 3.1 Flash"},
        {"id": "gemini-2.5-pro", "name": "Gemini 2.5 Pro"},
        {"id": "gemini-2.5-flash", "name": "Gemini 2.5 Flash"},
        {"id": "gemini-2.0-flash", "name": "Gemini 2.0 Flash"},
    ],
    "claude": [
        {"id": "claude-sonnet-4.6", "name": "Claude Sonnet 4.6"},
        {"id": "claude-opus-4.6", "name": "Claude Opus 4.6"},
        {"id": "claude-sonnet-4.5", "name": "Claude Sonnet 4.5"},
        {"id": "claude-opus-4.5", "name": "Claude Opus 4.5"},
        {"id": "claude-haiku-4.5", "name": "Claude Haiku 4.5"},
    ],
}


class ModelRegistry:
    """动态模型注册表

    功能:
    1. 从 Provider API 拉取最新模型列表
    2. 本地文件缓存（1 小时 TTL）
    3. 内置 fallback 模型列表
    4. 支持用户手动添加自定义模型
    """

    def __init__(self):
        self._cache: dict[str, _CacheEntry] = {}
        self._custom_models: dict[str, list[ModelInfo]] = {}
        self._load_disk_cache()

    def get_models(self, provider: str, force_refresh: bool = False) -> list[ModelInfo]:
        """获取某个 provider 的模型列表

        优先级: API 实时 > 磁盘缓存 > 内置默认
        """
        # 检查内存缓存是否有效
        if not force_refresh and provider in self._cache:
            entry = self._cache[provider]
            if time.time() - entry.fetched_at < CACHE_TTL:
                return entry.models + self._custom_models.get(provider, [])

        # 尝试从 API 拉取
        models = self._fetch_from_api(provider)
        if models:
            self._cache[provider] = _CacheEntry(models=models, fetched_at=time.time())
            self._save_disk_cache(provider, models)
        elif provider in self._cache:
            models = self._cache[provider].models
        else:
            models = self._builtin_models(provider)

        return models + self._custom_models.get(provider, [])

    def get_model_ids(self, provider: str) -> list[str]:
        """只返回模型 ID 列表"""
        return [m.id for m in self.get_models(provider)]

    def add_custom_model(self, provider: str, model_id: str, name: str = "") -> None:
        """手动添加一个自定义模型"""
        if provider not in self._custom_models:
            self._custom_models[provider] = []
        if not any(m.id == model_id for m in self._custom_models[provider]):
            self._custom_models[provider].append(ModelInfo(
                id=model_id, provider=provider, name=name or model_id,
            ))
            self._save_custom_models()

    def remove_custom_model(self, provider: str, model_id: str) -> bool:
        """移除一个自定义模型"""
        if provider not in self._custom_models:
            return False
        before = len(self._custom_models[provider])
        self._custom_models[provider] = [
            m for m in self._custom_models[provider] if m.id != model_id
        ]
        if len(self._custom_models[provider]) < before:
            self._save_custom_models()
            return True
        return False

    def refresh(self, provider: str | None = None) -> dict[str, int]:
        """刷新模型列表，返回每个 provider 的模型数"""
        providers = [provider] if provider else list(_BUILTIN_MODELS.keys())
        result = {}
        for p in providers:
            models = self.get_models(p, force_refresh=True)
            result[p] = len(models)
        return result

    # ── 内部方法 ─────────────────────────────

    def _fetch_from_api(self, provider: str) -> list[ModelInfo]:
        """尝试从 Provider API 拉取模型列表（同步）"""
        try:
            if provider in ("github", "openai"):
                return self._fetch_openai_models(provider)
            if provider == "gemini":
                return self._fetch_gemini_models()
            # Claude 没有 list models API
        except Exception as e:
            logger.debug("[ModelRegistry] Failed to fetch %s models: %s", provider, e)
        return []

    def _fetch_openai_models(self, provider: str) -> list[ModelInfo]:
        """从 OpenAI 兼容 API 拉取模型列表"""
        from openai import OpenAI

        if provider == "github":
            token = os.getenv("GITHUB_TOKEN", "")
            if not token:
                import subprocess
                try:
                    r = subprocess.run(
                        ["gh", "auth", "token"],
                        capture_output=True, text=True, timeout=5,
                    )
                    token = r.stdout.strip() if r.returncode == 0 else ""
                except Exception:
                    return []
            if not token:
                return []
            client = OpenAI(
                base_url="https://models.github.ai/inference",
                api_key=token,
            )
        else:
            api_key = os.getenv("OPENAI_API_KEY", "")
            if not api_key:
                return []
            base_url = os.getenv("OPENAI_BASE_URL", "") or None
            client = OpenAI(api_key=api_key, base_url=base_url)

        resp = client.models.list()
        models = []
        for m in resp.data:
            models.append(ModelInfo(
                id=m.id, provider=provider, name=m.id,
            ))
        # 按 ID 排序
        models.sort(key=lambda x: x.id)
        logger.info("[ModelRegistry] Fetched %d models from %s API", len(models), provider)
        return models

    def _fetch_gemini_models(self) -> list[ModelInfo]:
        """从 Gemini API 拉取模型列表"""
        import google.generativeai as genai
        api_key = os.getenv("GEMINI_API_KEY", "")
        if not api_key:
            return []
        genai.configure(api_key=api_key)
        models = []
        for m in genai.list_models():
            if "generateContent" in (m.supported_generation_methods or []):
                models.append(ModelInfo(
                    id=m.name.replace("models/", ""),
                    provider="gemini",
                    name=m.display_name or m.name,
                    description=m.description or "",
                ))
        logger.info("[ModelRegistry] Fetched %d models from Gemini API", len(models))
        return models

    @staticmethod
    def _builtin_models(provider: str) -> list[ModelInfo]:
        """返回内置默认模型列表"""
        entries = _BUILTIN_MODELS.get(provider, [])
        return [
            ModelInfo(id=e["id"], provider=provider, name=e.get("name", e["id"]))
            for e in entries
        ]

    # ── 磁盘缓存 ─────────────────────────────

    def _cache_file(self, provider: str) -> Path:
        return _CACHE_DIR / f"models_{provider}.json"

    def _custom_file(self) -> Path:
        return _CACHE_DIR / "custom_models.json"

    def _load_disk_cache(self) -> None:
        """从磁盘加载缓存"""
        for provider in _BUILTIN_MODELS:
            path = self._cache_file(provider)
            if path.exists():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    models = [ModelInfo(**m) for m in data.get("models", [])]
                    fetched_at = data.get("fetched_at", 0)
                    self._cache[provider] = _CacheEntry(models=models, fetched_at=fetched_at)
                except Exception:
                    pass

        # 加载自定义模型
        custom_path = self._custom_file()
        if custom_path.exists():
            try:
                data = json.loads(custom_path.read_text(encoding="utf-8"))
                for provider, entries in data.items():
                    self._custom_models[provider] = [ModelInfo(**e) for e in entries]
            except Exception:
                pass

    def _save_disk_cache(self, provider: str, models: list[ModelInfo]) -> None:
        try:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            path = self._cache_file(provider)
            data = {
                "fetched_at": time.time(),
                "models": [
                    {"id": m.id, "provider": m.provider, "name": m.name,
                     "description": m.description}
                    for m in models
                ],
            }
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            logger.debug("[ModelRegistry] Failed to save cache: %s", e)

    def _save_custom_models(self) -> None:
        try:
            _CACHE_DIR.mkdir(parents=True, exist_ok=True)
            data = {
                provider: [
                    {"id": m.id, "provider": m.provider, "name": m.name}
                    for m in models
                ]
                for provider, models in self._custom_models.items()
            }
            self._custom_file().write_text(
                json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            logger.debug("[ModelRegistry] Failed to save custom models: %s", e)


# 全局单例
_registry: ModelRegistry | None = None


def get_model_registry() -> ModelRegistry:
    global _registry
    if _registry is None:
        _registry = ModelRegistry()
    return _registry
