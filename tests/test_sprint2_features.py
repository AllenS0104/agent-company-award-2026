"""工具层安全测试 + Artifact CRUD + LLM 错误测试 + FTS 搜索测试"""

from __future__ import annotations

import pytest

from agent_company.core.models import Artifact, ArtifactType, Thread, WorkflowMode
from agent_company.core.storage import Storage
from agent_company.llm.base import (
    LLMAuthError,
    LLMError,
    LLMRateLimitError,
    LLMResponse,
    LLMTimeoutError,
    LLMUsage,
)
from agent_company.memory.project_memory import MemoryType, ProjectMemory
from agent_company.tools.executor import CommandExecutor


# ── 工具层安全测试 ──────────────────────────────


class TestExecutorSecurity:
    """命令执行器安全测试"""

    @pytest.fixture
    def executor(self):
        return CommandExecutor(workspace_root="/tmp/workspace")

    @pytest.mark.asyncio
    async def test_allowed_command(self, executor):
        result = await executor.execute("git --version")
        # 不检查成功与否(取决于环境)，只检查不被阻止
        assert "not in the allowed list" not in (result.error or "")

    @pytest.mark.asyncio
    async def test_blocked_command(self, executor):
        result = await executor.execute("curl http://evil.com")
        assert not result.success
        assert "not in the allowed list" in result.error

    @pytest.mark.asyncio
    async def test_blocked_rm(self, executor):
        result = await executor.execute("rm -rf /")
        assert not result.success

    @pytest.mark.asyncio
    async def test_dangerous_python_c(self, executor):
        result = await executor.execute('python -c "import os; os.system(\'rm -rf /\')"')
        assert not result.success
        assert "Dangerous argument" in result.error

    @pytest.mark.asyncio
    async def test_dangerous_node_e(self, executor):
        result = await executor.execute("node -e \"process.exit(1)\"")
        assert not result.success
        assert "Dangerous argument" in result.error

    @pytest.mark.asyncio
    async def test_dangerous_npm_exec(self, executor):
        result = await executor.execute("npm exec -- evil-package")
        assert not result.success
        assert "Dangerous argument" in result.error

    @pytest.mark.asyncio
    async def test_shell_metachar_blocked(self, executor):
        result = await executor.execute("git log; rm -rf /")
        assert not result.success
        assert "meta-characters" in result.error

    @pytest.mark.asyncio
    async def test_pipe_blocked(self, executor):
        result = await executor.execute("git log | cat")
        assert not result.success
        assert "meta-characters" in result.error

    @pytest.mark.asyncio
    async def test_empty_command(self, executor):
        result = await executor.execute("")
        assert not result.success

    @pytest.mark.asyncio
    async def test_audit_log(self, executor):
        await executor.execute("git --version")
        await executor.execute("curl http://evil.com")
        assert len(executor.audit_log) == 2
        assert executor.audit_log[0]["blocked"] is False
        assert executor.audit_log[1]["blocked"] is True

    @pytest.mark.asyncio
    async def test_workspace_escape(self):
        executor = CommandExecutor(
            cwd="/tmp/workspace/project",
            workspace_root="/tmp/workspace",
        )
        result = await executor.execute("git status", cwd="/etc")
        assert not result.success
        assert "outside workspace" in result.error


# ── Artifact CRUD 测试 ──────────────────────────


class TestArtifactCrud:
    @pytest.fixture
    async def storage(self, tmp_path):
        db_path = str(tmp_path / "test.db")
        s = Storage(db_path)
        await s.connect()
        yield s
        await s.close()

    @pytest.mark.asyncio
    async def test_save_and_get(self, storage):
        thread = Thread(topic="test")
        await storage.save_thread(thread)
        artifact = Artifact(
            thread_id=thread.id,
            artifact_type=ArtifactType.CODE,
            title="main.py",
            content="print('hello')",
        )
        await storage.save_artifact(artifact)

        loaded = await storage.get_artifact(artifact.id)
        assert loaded is not None
        assert loaded.title == "main.py"
        assert loaded.content == "print('hello')"

    @pytest.mark.asyncio
    async def test_list_by_thread(self, storage):
        thread = Thread(topic="test")
        await storage.save_thread(thread)
        a1 = Artifact(thread_id=thread.id, artifact_type=ArtifactType.CODE, title="a.py")
        a2 = Artifact(thread_id=thread.id, artifact_type=ArtifactType.TEST_REPORT, title="report")
        await storage.save_artifact(a1)
        await storage.save_artifact(a2)

        artifacts = await storage.list_artifacts(thread_id=thread.id)
        assert len(artifacts) == 2

    @pytest.mark.asyncio
    async def test_delete(self, storage):
        thread = Thread(topic="test")
        await storage.save_thread(thread)
        artifact = Artifact(
            thread_id=thread.id, artifact_type=ArtifactType.CODE, title="del.py"
        )
        await storage.save_artifact(artifact)

        ok = await storage.delete_artifact(artifact.id)
        assert ok is True

        loaded = await storage.get_artifact(artifact.id)
        assert loaded is None

    @pytest.mark.asyncio
    async def test_delete_nonexistent(self, storage):
        ok = await storage.delete_artifact("nonexistent-id")
        assert ok is False

    @pytest.mark.asyncio
    async def test_get_nonexistent(self, storage):
        loaded = await storage.get_artifact("nonexistent-id")
        assert loaded is None


# ── LLM 错误体系测试 ─────────────────────────


class TestLLMErrorHierarchy:
    def test_base_error(self):
        err = LLMError("test error", provider="openai", retryable=True)
        assert str(err) == "test error"
        assert err.provider == "openai"
        assert err.retryable is True

    def test_auth_error_not_retryable(self):
        err = LLMAuthError("unauthorized", provider="github")
        assert isinstance(err, LLMError)
        assert err.retryable is False

    def test_rate_limit_retryable(self):
        err = LLMRateLimitError("429 too many", provider="openai")
        assert isinstance(err, LLMError)
        assert err.retryable is True

    def test_timeout_retryable(self):
        err = LLMTimeoutError("timed out", provider="gemini")
        assert isinstance(err, LLMError)
        assert err.retryable is True

    def test_llm_response_structure(self):
        resp = LLMResponse(
            text="hello",
            usage=LLMUsage(prompt_tokens=10, completion_tokens=5, total_tokens=15),
            latency_ms=123,
            provider="openai",
            model="gpt-4.1",
        )
        assert resp.text == "hello"
        assert resp.usage.total_tokens == 15
        assert resp.latency_ms == 123


# ── FTS 搜索测试 ─────────────────────────────


class TestFTSSearch:
    @pytest.fixture
    async def memory(self, tmp_path):
        db_path = str(tmp_path / "test_fts.db")
        m = ProjectMemory(db_path)
        await m.connect()
        yield m
        await m.close()

    @pytest.mark.asyncio
    async def test_fts_find_related(self, memory):
        await memory.store(MemoryType.KNOWLEDGE, "FastAPI web framework", title="FastAPI")
        await memory.store(MemoryType.KNOWLEDGE, "React frontend library", title="React")
        await memory.store(MemoryType.KNOWLEDGE, "SQLite database engine", title="SQLite")

        results = await memory.find_related("FastAPI")
        assert len(results) >= 1
        assert any("FastAPI" in r["title"] for r in results)

    @pytest.mark.asyncio
    async def test_fts_multi_keyword(self, memory):
        await memory.store(MemoryType.KNOWLEDGE, "async Python web framework", title="FastAPI")
        await memory.store(MemoryType.KNOWLEDGE, "frontend React component", title="React UI")

        results = await memory.find_related("Python framework")
        assert len(results) >= 1

    @pytest.mark.asyncio
    async def test_fts_empty_query(self, memory):
        results = await memory.find_related("")
        assert results == []
