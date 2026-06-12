"""FastAPI 路由"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ..config import config
from ..core.models import Message, WorkflowMode

router = APIRouter()
logger = logging.getLogger(__name__)

# 活跃工作流注册表 — thread_id → controller
_active_workflows: dict[str, object] = {}


# ── Request / Response 模型 ──────────────

class DiscussRequest(BaseModel):
    topic: str
    mode: str = "debate"
    max_rounds: int = 3
    extended_agents: bool = False
    provider: str | None = None
    model: str | None = None


class MessageResponse(BaseModel):
    agent_role: str
    msg_type: str
    content: str
    claim: str = ""
    evidence: str = ""
    risk: str = ""
    next_step: str = ""
    # 模型来源证明
    provenance_provider: str = ""
    provenance_model: str = ""
    provenance_request_id: str = ""
    provenance_latency_ms: int = 0
    provenance_tokens: int = 0


class DecisionResponse(BaseModel):
    summary: str
    chosen_option: str
    reasoning: str
    status: str


class TaskResponse(BaseModel):
    objective: str
    definition_of_done: str
    assignee_roles: list[str]
    status: str


class DiscussResponse(BaseModel):
    success: bool
    thread_id: str = ""
    messages: list[MessageResponse] = Field(default_factory=list)
    decision: DecisionResponse | None = None
    tasks: list[TaskResponse] = Field(default_factory=list)
    error: str = ""


class ThreadListItem(BaseModel):
    id: str
    topic: str
    mode: str
    status: str


# ── 路由 ─────────────────────────────────

@router.post("/discuss", response_model=DiscussResponse, tags=["Discussion"])
async def discuss(req: DiscussRequest):
    """发起一次多 Agent 讨论

    支持 5 种协作模式: debate / pair / redblue / spec / tdd
    """
    from .server import get_pipeline

    mode_map = {
        "debate": WorkflowMode.DEBATE,
        "pair": WorkflowMode.PAIR_PROGRAMMING,
        "redblue": WorkflowMode.RED_BLUE_TEAM,
        "spec": WorkflowMode.SPEC_FIRST,
        "tdd": WorkflowMode.TDD_LOOP,
    }
    workflow_mode = mode_map.get(req.mode, WorkflowMode.DEBATE)

    pipeline = get_pipeline()

    # 如果指定了 provider/model，创建新的临时 pipeline
    if req.provider or req.model:
        from ..workflow.pipeline import Pipeline
        temp_pipeline = Pipeline(
            llm_provider=req.provider,
            llm_model=req.model,
        )
        await temp_pipeline.setup()
        try:
            result = await temp_pipeline.run_discussion(
                topic=req.topic,
                mode=workflow_mode,
                max_rounds=req.max_rounds,
                extended_agents=req.extended_agents,
            )
        finally:
            await temp_pipeline.teardown()
    else:
        result = await pipeline.run_discussion(
            topic=req.topic,
            mode=workflow_mode,
            max_rounds=req.max_rounds,
            extended_agents=req.extended_agents,
        )

    messages = []
    for msg in result.messages:
        eb = msg.evidence_block
        messages.append(MessageResponse(
            agent_role=msg.agent_role.value,
            msg_type=msg.msg_type.value,
            content=msg.content,
            claim=eb.claim if eb else "",
            evidence=eb.evidence if eb else "",
            risk=eb.risk if eb else "",
            next_step=eb.next_step if eb else "",
        ))

    decision = None
    if result.decision:
        d = result.decision
        decision = DecisionResponse(
            summary=d.summary,
            chosen_option=d.chosen_option,
            reasoning=d.reasoning,
            status=d.status.value,
        )

    tasks = []
    for t in result.tasks:
        tasks.append(TaskResponse(
            objective=t.objective,
            definition_of_done=t.definition_of_done,
            assignee_roles=[r.value for r in t.assignee_roles],
            status=t.status.value,
        ))

    return DiscussResponse(
        success=result.success,
        thread_id=result.thread.id if result.thread else "",
        messages=messages,
        decision=decision,
        tasks=tasks,
        error=result.error,
    )


# ── SSE 流式讨论端点 ─────────────────────────

def _format_sse(event: str, data: dict) -> str:
    """格式化 SSE 事件"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _message_to_sse(msg: Message) -> str:
    """将 Message 转换为 SSE message 事件"""
    eb = msg.evidence_block
    data = {
        "role": msg.agent_role.value,
        "content": msg.content,
        "msg_type": msg.msg_type.value,
    }
    if eb:
        data.update(claim=eb.claim, evidence=eb.evidence, risk=eb.risk, next_step=eb.next_step)
    # 附加 provenance（如果有）
    prov = getattr(msg, "_provenance", None)
    if prov:
        data.update(
            provenance_provider=prov.get("provider", ""),
            provenance_model=prov.get("response_model", ""),
            provenance_request_id=prov.get("request_id", ""),
            provenance_latency_ms=prov.get("latency_ms", 0),
            provenance_tokens=prov.get("total_tokens", 0),
        )
    return _format_sse("message", data)


@router.post("/discuss/stream", tags=["Discussion"])
async def discuss_stream(req: DiscussRequest):
    """SSE 流式讨论 - 实时推送每条消息"""
    from ..workflow.pipeline import Pipeline
    from .server import get_pipeline

    mode_map = {
        "debate": WorkflowMode.DEBATE,
        "pair": WorkflowMode.PAIR_PROGRAMMING,
        "redblue": WorkflowMode.RED_BLUE_TEAM,
        "spec": WorkflowMode.SPEC_FIRST,
        "tdd": WorkflowMode.TDD_LOOP,
    }
    workflow_mode = mode_map.get(req.mode, WorkflowMode.DEBATE)

    use_temp = bool(req.provider or req.model)
    pipeline = get_pipeline()

    queue: asyncio.Queue[dict | None] = asyncio.Queue()

    async def _on_message(msg: Message) -> None:
        """消息总线订阅回调：将消息推入队列"""
        await queue.put({"type": "message", "msg": msg})

    async def _run_discussion() -> None:
        """后台执行讨论，结束后向队列发送哨兵值"""
        target_pipeline = pipeline
        try:
            if use_temp:
                target_pipeline = Pipeline(
                    llm_provider=req.provider,
                    llm_model=req.model,
                )
                await target_pipeline.setup()

            # 注册全局订阅者
            target_pipeline.bus.subscribe_all(_on_message)

            result = await target_pipeline.run_discussion(
                topic=req.topic,
                mode=workflow_mode,
                max_rounds=req.max_rounds,
                extended_agents=req.extended_agents,
                _workflow_callback=lambda wf: _register_workflow(wf, queue),
            )

            # 发送决策事件
            if result.decision:
                d = result.decision
                await queue.put({"type": "decision", "data": {
                    "summary": d.summary,
                    "chosen_option": d.chosen_option,
                    "reasoning": d.reasoning,
                    "status": d.status.value,
                }})

            # 发送任务事件
            if result.tasks:
                await queue.put({"type": "tasks", "data": {
                    "tasks": [
                        {
                            "objective": t.objective,
                            "definition_of_done": t.definition_of_done,
                            "assignee_roles": [r.value for r in t.assignee_roles],
                            "status": t.status.value,
                        }
                        for t in result.tasks
                    ],
                }})

            # 发送完成事件
            thread_id = result.thread.id if result.thread else ""
            await queue.put({"type": "done", "data": {
                "thread_id": thread_id,
                "success": result.success,
                "error": result.error,
            }})

        except Exception as e:
            logger.error("[SSE] Discussion failed: %s", e, exc_info=True)
            await queue.put({"type": "error", "data": {"error": str(e)}})
        finally:
            # 哨兵值：通知生成器结束
            await queue.put(None)
            # 清理订阅和工作流注册
            try:
                target_pipeline.bus._global_subs.remove(_on_message)
            except ValueError:
                pass
            if use_temp:
                await target_pipeline.teardown()

    async def _event_generator():
        """SSE 事件生成器"""
        task = asyncio.create_task(_run_discussion())
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                if item["type"] == "message":
                    yield _message_to_sse(item["msg"])
                elif item["type"] in ("decision", "tasks", "done", "error"):
                    yield _format_sse(item["type"], item["data"])
        except asyncio.CancelledError:
            task.cancel()
            raise
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _register_workflow(workflow, queue):
    """注册工作流控制器供暂停/停止 API 使用"""
    from ..workflow.base import BaseWorkflow
    if isinstance(workflow, BaseWorkflow) and hasattr(workflow, 'controller'):
        thread_id = getattr(workflow, '_active_thread_id', None)
        if thread_id:
            _active_workflows[thread_id] = workflow.controller


# ── 讨论控制（暂停/恢复/停止）─────────────────

@router.post("/discuss/pause/{thread_id}", tags=["Discussion"])
async def pause_discussion(thread_id: str):
    """暂停进行中的讨论（当前 Agent 回复完后生效）"""
    ctrl = _active_workflows.get(thread_id)
    if not ctrl:
        raise HTTPException(404, "No active discussion found for this thread")
    ctrl.pause()
    return {"success": True, "status": "paused", "thread_id": thread_id}


@router.post("/discuss/resume/{thread_id}", tags=["Discussion"])
async def resume_discussion(thread_id: str):
    """恢复已暂停的讨论"""
    ctrl = _active_workflows.get(thread_id)
    if not ctrl:
        raise HTTPException(404, "No active discussion found for this thread")
    ctrl.resume()
    return {"success": True, "status": "resumed", "thread_id": thread_id}


@router.post("/discuss/stop/{thread_id}", tags=["Discussion"])
async def stop_discussion(thread_id: str):
    """停止进行中的讨论（当前步骤完成后终止）"""
    ctrl = _active_workflows.get(thread_id)
    if not ctrl:
        raise HTTPException(404, "No active discussion found for this thread")
    ctrl.stop()
    _active_workflows.pop(thread_id, None)
    return {"success": True, "status": "stopped", "thread_id": thread_id}


@router.get("/discuss/status/{thread_id}", tags=["Discussion"])
async def discussion_status(thread_id: str):
    """查看讨论的控制状态"""
    ctrl = _active_workflows.get(thread_id)
    if not ctrl:
        return {"thread_id": thread_id, "active": False, "status": "not_found"}
    return {"thread_id": thread_id, "active": True, "status": ctrl.signal.value}


@router.get("/threads", response_model=list[ThreadListItem], tags=["Threads"])
async def list_threads():
    """列出所有讨论线程"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    threads = await pipeline.storage.list_threads()
    return [
        ThreadListItem(
            id=t.id, topic=t.topic,
            mode=t.mode.value, status=t.status.value,
        )
        for t in threads
    ]


@router.get("/threads/{thread_id}/messages", tags=["Threads"])
async def get_thread_messages(thread_id: str):
    """获取线程内所有消息"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    messages = await pipeline.storage.get_thread_messages(thread_id)
    if not messages:
        raise HTTPException(404, "Thread not found")

    return [
        MessageResponse(
            agent_role=m.agent_role.value,
            msg_type=m.msg_type.value,
            content=m.content,
            claim=m.evidence_block.claim if m.evidence_block else "",
            evidence=m.evidence_block.evidence if m.evidence_block else "",
            risk=m.evidence_block.risk if m.evidence_block else "",
            next_step=m.evidence_block.next_step if m.evidence_block else "",
        )
        for m in messages
    ]


@router.get("/threads/{thread_id}/decision", tags=["Threads"])
async def get_thread_decision(thread_id: str):
    """获取线程的决策结果"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    decision = await pipeline.storage.get_thread_decision(thread_id)
    if not decision:
        return {"decision": None}
    return {
        "decision": {
            "summary": decision.summary,
            "chosen_option": decision.chosen_option,
            "reasoning": decision.reasoning,
            "status": decision.status.value,
        }
    }


@router.get("/threads/{thread_id}/tasks", tags=["Threads"])
async def get_thread_tasks(thread_id: str):
    """获取线程的任务列表"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    tasks = await pipeline.storage.get_thread_tasks(thread_id)
    return {
        "tasks": [
            {
                "objective": t.objective,
                "definition_of_done": t.definition_of_done,
                "assignee_roles": [r.value for r in t.assignee_roles],
                "status": t.status.value,
            }
            for t in tasks
        ]
    }


@router.get("/threads/{thread_id}/export", tags=["Threads"])
async def export_thread(thread_id: str):
    """导出讨论为 Markdown"""
    from ..tools.exporter import MarkdownExporter
    from .server import get_pipeline

    pipeline = get_pipeline()
    thread = await pipeline.storage.get_thread(thread_id)
    if not thread:
        raise HTTPException(404, "Thread not found")

    messages = await pipeline.storage.get_thread_messages(thread_id)
    decision = await pipeline.storage.get_thread_decision(thread_id)
    tasks = await pipeline.storage.get_thread_tasks(thread_id)

    md = await MarkdownExporter.export_thread(thread, messages, decision, tasks)

    return Response(
        content=md,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f'attachment; filename="discussion-{thread_id}.md"',
        },
    )


@router.get("/config", tags=["Config"])
async def get_config():
    """返回当前配置（不含完整 API Key，只显示是否已配置）"""
    return {
        "default_provider": config.DEFAULT_LLM_PROVIDER,
        "providers": {
            "github": {
                "configured": bool(config.GITHUB_TOKEN),
                "model": config.GITHUB_MODELS_MODEL,
            },
            "openai": {"configured": bool(config.OPENAI_API_KEY), "model": config.OPENAI_MODEL},
            "gemini": {"configured": bool(config.GEMINI_API_KEY), "model": config.GEMINI_MODEL},
            "claude": {"configured": bool(config.CLAUDE_API_KEY), "model": config.CLAUDE_MODEL},
        }
    }


@router.post("/config", tags=["Config"])
async def update_config(body: dict):
    """运行时更新 API Key 和模型配置（不持久化到 .env，仅当前会话有效）"""
    if "github_token" in body:
        config.GITHUB_TOKEN = body["github_token"]
    if "openai_api_key" in body:
        config.OPENAI_API_KEY = body["openai_api_key"]
    if "openai_base_url" in body:
        config.OPENAI_BASE_URL = body["openai_base_url"]
    if "gemini_api_key" in body:
        config.GEMINI_API_KEY = body["gemini_api_key"]
    if "claude_api_key" in body:
        config.CLAUDE_API_KEY = body["claude_api_key"]
    return {"success": True, "message": "配置已更新（仅当前会话有效）"}


@router.post("/test-model", tags=["Config"])
async def test_model(body: dict):
    """测试指定 provider + model 是否能正常工作

    body: {"provider": "github", "model": "openai/gpt-4.1"}
    返回: {"success": true/false, "message": "...", "response_time_ms": 123, "model_echo": "..."}
    """
    import time

    from ..llm.factory import create_provider

    provider_name = body.get("provider", "github")
    model_name = body.get("model", "")

    try:
        # 根据 provider 传入当前 config 中的 token/key
        kwargs: dict = {"model": model_name}
        if provider_name == "github":
            if config.GITHUB_TOKEN:
                kwargs["token"] = config.GITHUB_TOKEN
        elif provider_name == "openai":
            if config.OPENAI_API_KEY:
                kwargs["api_key"] = config.OPENAI_API_KEY
        elif provider_name == "gemini":
            if config.GEMINI_API_KEY:
                kwargs["api_key"] = config.GEMINI_API_KEY
        elif provider_name == "claude":
            if config.CLAUDE_API_KEY:
                kwargs["api_key"] = config.CLAUDE_API_KEY

        start = time.time()
        provider = create_provider(provider_name, **kwargs)

        response = await provider.chat(
            messages=[{"role": "user", "content": "Say 'OK' in one word."}],
            temperature=0,
            max_tokens=10,
        )
        elapsed_ms = int((time.time() - start) * 1000)

        return {
            "success": True,
            "message": f"✅ {model_name} 连接成功",
            "response_time_ms": elapsed_ms,
            "model_echo": response[:100] if response else "",
            "provider": provider_name,
            "model": model_name,
        }
    except Exception as e:
        error_msg = str(e)
        if "unknown_model" in error_msg.lower() or "404" in error_msg:
            msg = f"模型不存在: {model_name}"
        elif (
            "401" in error_msg
            or "unauthorized" in error_msg.lower()
            or "authentication" in error_msg.lower()
        ):
            msg = "认证失败，请检查 API Key"
        elif "429" in error_msg or "rate" in error_msg.lower():
            msg = "请求频率限制，请稍后再试"
        elif "timeout" in error_msg.lower():
            msg = "连接超时，请检查网络"
        else:
            msg = f"连接失败: {error_msg[:100]}"

        return {
            "success": False,
            "message": f"❌ {msg}",
            "provider": provider_name,
            "model": model_name,
        }


@router.get("/providers", tags=["Config"])
async def list_providers():
    """列出可用的 LLM Provider（含自动探测状态）"""
    from ..llm.factory import detect_available_providers
    from ..llm.factory import list_providers as _list

    detected = detect_available_providers()
    return {
        "providers": _list(),
        "detected": [
            {
                "name": p.name,
                "available": p.available,
                "auth_method": p.auth_method,
                "default_model": p.default_model,
                "models": p.models,
                "error": p.error,
            }
            for p in detected
        ],
    }


@router.get("/roles", tags=["Config"])
async def list_roles():
    """列出所有 Agent 角色"""
    from ..core.models import Role
    return {"roles": [r.value for r in Role]}


@router.get("/models/{provider}", tags=["Config"])
async def get_provider_models(provider: str, refresh: bool = False):
    """获取指定 Provider 的模型列表

    - 首次调用自动从 API 拉取最新列表并缓存
    - ?refresh=true 强制刷新
    """
    from ..llm.model_registry import get_model_registry
    registry = get_model_registry()
    models = registry.get_models(provider, force_refresh=refresh)
    return {
        "provider": provider,
        "models": [
            {"id": m.id, "name": m.name, "description": m.description}
            for m in models
        ],
        "count": len(models),
    }


@router.post("/models/{provider}/refresh", tags=["Config"])
async def refresh_provider_models(provider: str):
    """强制刷新指定 Provider 的模型列表"""
    from ..llm.model_registry import get_model_registry
    registry = get_model_registry()
    result = registry.refresh(provider)
    return {"refreshed": result}


@router.post("/models/{provider}/custom", tags=["Config"])
async def add_custom_model(provider: str, body: dict):
    """手动添加自定义模型"""
    from ..llm.model_registry import get_model_registry
    model_id = body.get("model_id", "")
    name = body.get("name", "")
    if not model_id:
        raise HTTPException(400, "model_id is required")
    registry = get_model_registry()
    registry.add_custom_model(provider, model_id, name)
    return {"success": True, "model_id": model_id}


@router.get("/modes", tags=["Config"])
async def list_modes():
    """列出所有协作模式"""
    return {
        "modes": [
            {"id": "debate", "name": "Debate → Synthesize", "desc": "辩论后综合"},
            {"id": "pair", "name": "Pair Programming", "desc": "结对编码"},
            {"id": "redblue", "name": "Red/Blue Team", "desc": "攻防模式"},
            {"id": "spec", "name": "Spec-first", "desc": "契约优先"},
            {"id": "tdd", "name": "TDD Loop", "desc": "测试驱动闭环"},
        ]
    }


# ── Artifact CRUD ─────────────────────────────

@router.get("/artifacts", tags=["Artifacts"])
async def list_artifacts(thread_id: str | None = None, task_id: str | None = None):
    """列出 artifacts"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    artifacts = await pipeline.storage.list_artifacts(thread_id=thread_id, task_id=task_id)
    return {
        "artifacts": [
            {
                "id": a.id,
                "task_id": a.task_id,
                "thread_id": a.thread_id,
                "artifact_type": a.artifact_type.value,
                "title": a.title,
                "content": a.content[:500] if a.content else "",
                "file_path": a.file_path,
            }
            for a in artifacts
        ]
    }


@router.get("/artifacts/{artifact_id}", tags=["Artifacts"])
async def get_artifact(artifact_id: str):
    """获取单个 artifact 全文"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    artifact = await pipeline.storage.get_artifact(artifact_id)
    if not artifact:
        raise HTTPException(404, "Artifact not found")
    return {
        "id": artifact.id,
        "task_id": artifact.task_id,
        "thread_id": artifact.thread_id,
        "artifact_type": artifact.artifact_type.value,
        "title": artifact.title,
        "content": artifact.content,
        "file_path": artifact.file_path,
    }


@router.delete("/artifacts/{artifact_id}", tags=["Artifacts"])
async def delete_artifact(artifact_id: str):
    """删除一个 artifact"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    ok = await pipeline.storage.delete_artifact(artifact_id)
    if not ok:
        raise HTTPException(404, "Artifact not found")
    return {"success": True}


# ── 自定义 Agent CRUD ────────────────────────

@router.get("/custom-agents", tags=["Agents"])
async def list_custom_agents():
    """列出所有自定义 Agent"""
    from ..agents.custom import CustomAgentStore
    store = CustomAgentStore()
    await store.connect()
    try:
        agents = await store.list_agents()
    finally:
        await store.close()
    return {"agents": agents}


@router.post("/custom-agents", tags=["Agents"])
async def create_custom_agent(body: dict):
    """创建自定义 Agent"""
    from ..agents.custom import CustomAgentStore
    if "name" not in body or "system_prompt" not in body:
        raise HTTPException(400, "name and system_prompt are required")
    store = CustomAgentStore()
    await store.connect()
    try:
        agent = await store.create_agent(body)
    finally:
        await store.close()
    return agent


@router.put("/custom-agents/{agent_id}", tags=["Agents"])
async def update_custom_agent(agent_id: str, body: dict):
    """更新自定义 Agent"""
    from ..agents.custom import CustomAgentStore
    store = CustomAgentStore()
    await store.connect()
    try:
        agent = await store.update_agent(agent_id, body)
    finally:
        await store.close()
    if not agent:
        raise HTTPException(404, "Agent not found")
    return agent


@router.delete("/custom-agents/{agent_id}", tags=["Agents"])
async def delete_custom_agent(agent_id: str):
    """删除自定义 Agent"""
    from ..agents.custom import CustomAgentStore
    store = CustomAgentStore()
    await store.connect()
    try:
        ok = await store.delete_agent(agent_id)
    finally:
        await store.close()
    if not ok:
        raise HTTPException(404, "Agent not found")
    return {"success": True}


@router.get("/memory", tags=["Memory"])
async def get_memories(
    keyword: str = "",
    tags: str = "",
    limit: int = 10,
):
    """检索项目记忆，支持 keyword 和 tags（逗号分隔）过滤"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    if not pipeline.memory:
        return {"memories": []}
    tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
    memories = await pipeline.memory.recall(keyword=keyword, tags=tag_list, limit=limit)
    return {"memories": memories}


@router.get("/memory/summary", tags=["Memory"])
async def get_memory_summary():
    """返回记忆统计摘要"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    if not pipeline.memory:
        return {"total": 0, "active": 0, "archived": 0,
                "by_type": {}, "by_importance": {}, "all_tags": [], "latest_at": None}
    return await pipeline.memory.get_summary()


@router.get("/memory/related", tags=["Memory"])
async def get_related_memories(topic: str, limit: int = 5):
    """搜索与 topic 相关的记忆"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    if not pipeline.memory:
        return {"memories": []}
    memories = await pipeline.memory.find_related(topic=topic, limit=limit)
    return {"memories": memories}


@router.get("/usage", tags=["Config"])
async def get_usage(thread_id: str | None = None):
    """获取 LLM Token 用量统计"""
    from .server import get_pipeline
    pipeline = get_pipeline()
    return await pipeline.storage.get_usage_summary(thread_id=thread_id)
