"""命令执行器 — 安全地运行外部命令"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import shlex
from datetime import datetime
from pathlib import Path
from typing import Any

from .base import BaseTool, ToolResult

logger = logging.getLogger(__name__)

ALLOWED_COMMANDS: frozenset[str] = frozenset({
    "python", "python3", "node", "npm", "npx",
    "pytest", "ruff", "mypy", "black", "isort", "flake8",
    "git", "make", "cargo", "go", "javac", "java",
    "pip", "pip3", "poetry", "uv", "dotnet",
})

# 危险参数模式 — 阻止通过允许命令执行任意代码
_DANGEROUS_ARG_PATTERNS: list[re.Pattern] = [
    re.compile(r"^-c$"),                 # python -c, node -c
    re.compile(r"^--command$"),
    re.compile(r"^-e$"),                 # node -e, perl -e
    re.compile(r"^--eval$"),
    re.compile(r"^exec$"),              # npm exec
    re.compile(r"^--exec$"),
    re.compile(r"^run-script$"),
]

# 仅在这些命令上检查危险参数
_COMMANDS_WITH_ARG_CHECK: frozenset[str] = frozenset({
    "python", "python3", "node", "npm", "npx", "pip", "pip3",
})

# 禁止出现在任何参数中的 shell 元字符
_SHELL_META_CHARS = re.compile(r"[;&|`$]")


class CommandExecutor(BaseTool):
    """在子进程中执行外部命令

    安全措施:
    1. 命令白名单校验
    2. 危险参数拦截 (-c, -e, exec 等)
    3. 工作目录限制 (不可逃逸 workspace)
    4. Shell 元字符拦截
    5. 输出长度截断
    6. 命令审计日志
    """

    MAX_OUTPUT_BYTES = 100_000  # 100KB output cap

    def __init__(
        self,
        cwd: str | None = None,
        timeout: int = 60,
        workspace_root: str | None = None,
    ):
        self.cwd = cwd
        self.timeout = timeout
        self.workspace_root = workspace_root
        self._audit_log: list[dict] = []

    @property
    def name(self) -> str:
        return "executor"

    @property
    def description(self) -> str:
        return "执行外部命令（构建、测试、基准等）"

    @property
    def audit_log(self) -> list[dict]:
        return list(self._audit_log)

    def _validate_command(self, args: list[str]) -> str | None:
        """校验命令安全性，返回 None 表示通过，否则返回错误信息"""
        if not args:
            return "Empty command after parsing"

        # 1. 白名单校验
        base_cmd = os.path.splitext(os.path.basename(args[0]))[0]
        if base_cmd not in ALLOWED_COMMANDS:
            return f"Command '{base_cmd}' is not in the allowed list"

        # 2. 危险参数检查
        if base_cmd in _COMMANDS_WITH_ARG_CHECK:
            for arg in args[1:]:
                for pattern in _DANGEROUS_ARG_PATTERNS:
                    if pattern.match(arg):
                        return f"Dangerous argument '{arg}' blocked for '{base_cmd}'"

        # 3. Shell 元字符检查
        for arg in args:
            if _SHELL_META_CHARS.search(arg):
                return f"Shell meta-characters not allowed in argument: '{arg}'"

        return None

    def _validate_cwd(self, cwd: str | None) -> str | None:
        """校验工作目录不逃逸 workspace，返回 None 表示通过"""
        if not cwd or not self.workspace_root:
            return None

        try:
            resolved = Path(cwd).resolve()
            root = Path(self.workspace_root).resolve()
            if not str(resolved).startswith(str(root)):
                return f"Working directory '{cwd}' is outside workspace"
        except Exception as e:
            return f"Invalid working directory: {e}"

        return None

    async def execute(self, command: str = "", **kwargs: Any) -> ToolResult:
        if not command:
            return ToolResult(success=False, error="No command provided")

        try:
            args = shlex.split(command)
        except ValueError as e:
            return ToolResult(success=False, error=f"Invalid command syntax: {e}")

        # 安全校验
        error = self._validate_command(args)
        if error:
            self._log_audit(command, blocked=True, reason=error)
            return ToolResult(success=False, error=error)

        cwd = kwargs.get("cwd", self.cwd)
        cwd_error = self._validate_cwd(cwd)
        if cwd_error:
            self._log_audit(command, blocked=True, reason=cwd_error)
            return ToolResult(success=False, error=cwd_error)

        self._log_audit(command, blocked=False)

        try:
            proc = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=cwd,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=self.timeout
            )

            # 截断过大的输出
            stdout_text = stdout[:self.MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")
            stderr_text = stderr[:self.MAX_OUTPUT_BYTES].decode("utf-8", errors="replace")

            if len(stdout) > self.MAX_OUTPUT_BYTES:
                stdout_text += f"\n... (output truncated at {self.MAX_OUTPUT_BYTES} bytes)"
            if len(stderr) > self.MAX_OUTPUT_BYTES:
                stderr_text += f"\n... (stderr truncated at {self.MAX_OUTPUT_BYTES} bytes)"

            success = proc.returncode == 0
            return ToolResult(
                success=success,
                output=stdout_text,
                error=stderr_text,
            )
        except asyncio.TimeoutError:
            return ToolResult(success=False, error=f"Command timed out after {self.timeout}s")
        except Exception as e:
            return ToolResult(success=False, error=str(e))

    def _log_audit(
        self, command: str, blocked: bool, reason: str = ""
    ) -> None:
        entry = {
            "timestamp": datetime.now().isoformat(),
            "command": command,
            "blocked": blocked,
            "reason": reason,
        }
        self._audit_log.append(entry)
        if blocked:
            logger.warning("[Executor] BLOCKED: %s — %s", command, reason)
        else:
            logger.info("[Executor] RUN: %s", command)
