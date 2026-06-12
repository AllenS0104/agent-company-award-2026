"""LLM Provider 工厂 — 根据配置创建对应的 Provider 实例"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass, field
from typing import Any

from .base import LLMProvider

logger = logging.getLogger(__name__)

_REGISTRY: dict[str, type[LLMProvider]] = {}


@dataclass
class ProviderInfo:
    """Provider 可用性信息"""
    name: str
    available: bool
    auth_method: str = ""      # 认证方式描述
    default_model: str = ""
    models: list[str] = field(default_factory=list)
    error: str = ""


def register_provider(name: str, cls: type[LLMProvider]) -> None:
    _REGISTRY[name] = cls


def create_provider(name: str, **kwargs: Any) -> LLMProvider:
    """根据名称创建 LLM Provider 实例"""
    if name not in _REGISTRY:
        _lazy_register(name)

    if name not in _REGISTRY:
        available = ", ".join(_REGISTRY.keys()) if _REGISTRY else "none"
        raise ValueError(f"Unknown LLM provider: '{name}'. Available: {available}")

    return _REGISTRY[name](**kwargs)


def _lazy_register(name: str) -> None:
    """惰性加载并注册内置 Provider，避免未安装依赖时报错"""
    try:
        if name == "github":
            from .github_provider import GitHubModelsProvider
            register_provider("github", GitHubModelsProvider)
        elif name == "openai":
            from .openai_provider import OpenAIProvider
            register_provider("openai", OpenAIProvider)
        elif name == "gemini":
            from .gemini_provider import GeminiProvider
            register_provider("gemini", GeminiProvider)
        elif name == "claude":
            from .claude_provider import ClaudeProvider
            register_provider("claude", ClaudeProvider)
    except ImportError:
        pass


def list_providers() -> list[str]:
    """列出所有可用的 Provider"""
    for name in ("github", "openai", "gemini", "claude"):
        if name not in _REGISTRY:
            _lazy_register(name)
    return list(_REGISTRY.keys())


def _get_registry():
    from .model_registry import get_model_registry
    return get_model_registry()


# ── 自动探测 ─────────────────────────────────


def _check_gh_cli_auth() -> str | None:
    """检查 gh CLI 是否已登录，返回 token 或 None"""
    try:
        result = subprocess.run(
            ["gh", "auth", "token"],
            capture_output=True, text=True, timeout=5,
        )
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None


def detect_available_providers() -> list[ProviderInfo]:
    """自动探测环境中所有可用的 LLM Provider

    探测逻辑:
    1. GitHub Models — gh CLI 登录 / GITHUB_TOKEN 环境变量
    2. OpenAI — OPENAI_API_KEY 环境变量
    3. Gemini — GEMINI_API_KEY 环境变量
    4. Claude — CLAUDE_API_KEY 环境变量

    Returns:
        按推荐顺序排列的 ProviderInfo 列表
    """
    results: list[ProviderInfo] = []

    # 1. GitHub Models
    gh_token = os.getenv("GITHUB_TOKEN", "")
    gh_cli_token = _check_gh_cli_auth() if not gh_token else None
    if gh_token or gh_cli_token:
        auth_method = "GITHUB_TOKEN env" if gh_token else "gh CLI auth"
        registry = _get_registry()
        results.append(ProviderInfo(
            name="github",
            available=True,
            auth_method=auth_method,
            default_model=os.getenv("GITHUB_MODELS_MODEL", "openai/gpt-4.1"),
            models=registry.get_model_ids("github"),
        ))
    else:
        results.append(ProviderInfo(
            name="github", available=False,
            error="需要 gh auth login 或设置 GITHUB_TOKEN",
        ))

    # 2. OpenAI
    openai_key = os.getenv("OPENAI_API_KEY", "")
    if openai_key:
        registry = _get_registry()
        results.append(ProviderInfo(
            name="openai",
            available=True,
            auth_method="OPENAI_API_KEY env",
            default_model=os.getenv("OPENAI_MODEL", "gpt-4.1"),
            models=registry.get_model_ids("openai"),
        ))
    else:
        results.append(ProviderInfo(
            name="openai", available=False,
            error="需要设置 OPENAI_API_KEY",
        ))

    # 3. Gemini
    gemini_key = os.getenv("GEMINI_API_KEY", "")
    if gemini_key:
        registry = _get_registry()
        results.append(ProviderInfo(
            name="gemini",
            available=True,
            auth_method="GEMINI_API_KEY env",
            default_model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash"),
            models=registry.get_model_ids("gemini"),
        ))
    else:
        results.append(ProviderInfo(
            name="gemini", available=False,
            error="需要设置 GEMINI_API_KEY",
        ))

    # 4. Claude
    claude_key = os.getenv("CLAUDE_API_KEY", "")
    if claude_key:
        registry = _get_registry()
        results.append(ProviderInfo(
            name="claude",
            available=True,
            auth_method="CLAUDE_API_KEY env",
            default_model=os.getenv("CLAUDE_MODEL", "claude-sonnet-4.6"),
            models=registry.get_model_ids("claude"),
        ))
    else:
        results.append(ProviderInfo(
            name="claude", available=False,
            error="需要设置 CLAUDE_API_KEY",
        ))

    return results


def auto_select_provider() -> tuple[str, str]:
    """自动选择最佳可用 Provider

    优先级: 用户配置 > GitHub Models > OpenAI > Gemini > Claude

    Returns:
        (provider_name, default_model)
    """
    # 先看用户是否显式配置了 DEFAULT_LLM_PROVIDER
    user_pref = os.getenv("DEFAULT_LLM_PROVIDER", "")
    if user_pref:
        providers = detect_available_providers()
        for p in providers:
            if p.name == user_pref and p.available:
                return p.name, p.default_model

    # 自动探测
    for p in detect_available_providers():
        if p.available:
            logger.info(
                "[Factory] Auto-selected provider: %s (auth: %s, model: %s)",
                p.name, p.auth_method, p.default_model,
            )
            return p.name, p.default_model

    raise RuntimeError(
        "没有可用的 LLM Provider。请至少配置以下之一：\n"
        "  1. 运行 `gh auth login` (推荐，免费使用 GitHub Models)\n"
        "  2. 设置 OPENAI_API_KEY 环境变量\n"
        "  3. 设置 GEMINI_API_KEY 环境变量\n"
        "  4. 设置 CLAUDE_API_KEY 环境变量"
    )
