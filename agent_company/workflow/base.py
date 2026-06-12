"""工作流基类"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from enum import Enum
from typing import Any

from ..core.models import Decision, Message, TaskCard, Thread

_EMPTY_RESPONSE_FALLBACK = "（本轮暂无额外补充）"


class WorkflowSignal(str, Enum):
    """工作流控制信号"""
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"


class WorkflowController:
    """工作流控制器 — 支持暂停/恢复/停止"""

    def __init__(self):
        self._signal = WorkflowSignal.RUNNING
        self._pause_event = asyncio.Event()
        self._pause_event.set()  # 初始为非暂停

    @property
    def signal(self) -> WorkflowSignal:
        return self._signal

    @property
    def is_running(self) -> bool:
        return self._signal == WorkflowSignal.RUNNING

    @property
    def is_paused(self) -> bool:
        return self._signal == WorkflowSignal.PAUSED

    @property
    def is_stopped(self) -> bool:
        return self._signal == WorkflowSignal.STOPPED

    def pause(self) -> None:
        """暂停工作流（当前步骤执行完后生效）"""
        if self._signal == WorkflowSignal.RUNNING:
            self._signal = WorkflowSignal.PAUSED
            self._pause_event.clear()

    def resume(self) -> None:
        """恢复已暂停的工作流"""
        if self._signal == WorkflowSignal.PAUSED:
            self._signal = WorkflowSignal.RUNNING
            self._pause_event.set()

    def stop(self) -> None:
        """停止工作流（当前步骤执行完后终止）"""
        self._signal = WorkflowSignal.STOPPED
        self._pause_event.set()  # 如果暂停中也要唤醒以便退出

    async def checkpoint(self) -> None:
        """在工作流步骤之间调用，检查是否需要暂停或停止

        Raises:
            WorkflowStoppedError: 如果收到停止信号
        """
        if self._signal == WorkflowSignal.STOPPED:
            raise WorkflowStoppedError("Workflow stopped by user")
        if self._signal == WorkflowSignal.PAUSED:
            await self._pause_event.wait()
            if self._signal == WorkflowSignal.STOPPED:
                raise WorkflowStoppedError("Workflow stopped by user")


class WorkflowStoppedError(Exception):
    """用户主动停止工作流"""
    pass


class BaseWorkflow(ABC):
    """工作流抽象基类 — 定义协作模式的标准接口"""

    def __init__(self):
        self._controller = WorkflowController()

    @property
    def controller(self) -> WorkflowController:
        return self._controller

    @property
    @abstractmethod
    def name(self) -> str:
        """工作流名称"""
        ...

    @abstractmethod
    async def run(
        self, thread: Thread | None = None, topic: str = "", **kwargs: Any,
    ) -> WorkflowResult:
        """执行工作流"""
        ...

    @staticmethod
    def _ensure_content(msg: Message) -> Message:
        """确保消息内容不为空，空内容时用默认提示替代"""
        if not msg.content or not msg.content.strip():
            msg.content = f"[{msg.agent_role.value}] {_EMPTY_RESPONSE_FALLBACK}"
        return msg


class WorkflowResult:
    """工作流执行结果"""

    def __init__(
        self,
        thread: Thread,
        messages: list[Message] | None = None,
        decision: Decision | None = None,
        tasks: list[TaskCard] | None = None,
        artifacts: list[str] | None = None,
        success: bool = True,
        error: str = "",
        stopped: bool = False,
    ):
        self.thread = thread
        self.messages = messages or []
        self.decision = decision
        self.tasks = tasks or []
        self.artifacts = artifacts or []
        self.success = success
        self.error = error
        self.stopped = stopped
