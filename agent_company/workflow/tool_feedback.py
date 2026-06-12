"""工具反馈 — 在工作流中注入真实的测试/Lint 结果"""

from __future__ import annotations

import logging
from typing import Any

from ..core.models import Message, MessageType, Role, new_id, now
from ..tools.base import ToolResult
from ..tools.executor import CommandExecutor
from ..tools.linter import Linter
from ..tools.test_runner import TestRunner

logger = logging.getLogger(__name__)


class ToolFeedback:
    """工具反馈 — 在讨论中运行工具并将结果注入消息流

    支持:
    - pytest 测试执行
    - ruff lint 检查
    - 自定义命令执行
    """

    def __init__(self, workspace: str | None = None, timeout: int = 60):
        self.workspace = workspace
        self.timeout = timeout
        self._executor = CommandExecutor(
            cwd=workspace, timeout=timeout,
            workspace_root=workspace,
        ) if workspace else None
        self._test_runner = TestRunner(cwd=workspace, timeout=timeout) if workspace else None
        self._linter = Linter(cwd=workspace, timeout=30) if workspace else None

    @property
    def enabled(self) -> bool:
        return self.workspace is not None

    async def run_tests(
        self, thread_id: str, test_path: str = "", **kwargs: Any
    ) -> Message | None:
        """运行 pytest 并返回结果消息"""
        if not self._test_runner:
            return None

        result = await self._test_runner.execute(test_path=test_path, **kwargs)
        return self._result_to_message(
            thread_id=thread_id,
            tool_name="pytest",
            result=result,
        )

    async def run_lint(
        self, thread_id: str, path: str = ".", **kwargs: Any
    ) -> Message | None:
        """运行 ruff 并返回结果消息"""
        if not self._linter:
            return None

        result = await self._linter.execute(path=path, **kwargs)
        return self._result_to_message(
            thread_id=thread_id,
            tool_name="ruff",
            result=result,
        )

    async def run_command(
        self, thread_id: str, command: str, **kwargs: Any
    ) -> Message | None:
        """运行任意允许的命令并返回结果消息"""
        if not self._executor:
            return None

        result = await self._executor.execute(command=command, **kwargs)
        return self._result_to_message(
            thread_id=thread_id,
            tool_name=command.split()[0] if command else "command",
            result=result,
        )

    def _result_to_message(
        self,
        thread_id: str,
        tool_name: str,
        result: ToolResult,
    ) -> Message:
        """将工具执行结果转为系统消息"""
        status = "✅ PASS" if result.success else "❌ FAIL"
        content_parts = [f"**[工具反馈: {tool_name}]** {status}"]

        if result.output:
            # 截断过长输出
            output = result.output[:2000]
            if len(result.output) > 2000:
                output += "\n... (truncated)"
            content_parts.append(f"```\n{output}\n```")

        if result.error and not result.success:
            error = result.error[:1000]
            content_parts.append(f"**Error:**\n```\n{error}\n```")

        return Message(
            id=new_id(),
            thread_id=thread_id,
            agent_id="tool_feedback",
            agent_role=Role.MODERATOR,
            content="\n\n".join(content_parts),
            msg_type=MessageType.SYSTEM,
            timestamp=now(),
        )
