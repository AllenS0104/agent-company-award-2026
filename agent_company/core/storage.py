"""SQLite 持久化层"""

from __future__ import annotations

import json
import logging

import aiosqlite

from .models import (
    Artifact,
    ArtifactType,
    Decision,
    Message,
    MessageType,
    Role,
    TaskCard,
    TaskStatus,
    Thread,
    ThreadStatus,
    WorkflowMode,
)

logger = logging.getLogger(__name__)

# 当前 Schema 版本 — 每次变更 +1
CURRENT_SCHEMA_VERSION = 2

_CREATE_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS threads (
    id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    mode TEXT DEFAULT 'debate',
    status TEXT DEFAULT 'open',
    max_rounds INTEGER DEFAULT 3,
    current_round INTEGER DEFAULT 0,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    agent_role TEXT NOT NULL,
    content TEXT NOT NULL,
    msg_type TEXT DEFAULT 'response',
    claim TEXT DEFAULT '',
    evidence TEXT DEFAULT '',
    risk TEXT DEFAULT '',
    next_step TEXT DEFAULT '',
    timestamp TEXT,
    FOREIGN KEY (thread_id) REFERENCES threads(id)
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    decision_id TEXT,
    objective TEXT NOT NULL,
    definition_of_done TEXT DEFAULT '',
    inputs TEXT DEFAULT '[]',
    outputs TEXT DEFAULT '[]',
    assignee_roles TEXT DEFAULT '[]',
    tools_allowed TEXT DEFAULT '[]',
    timebox_rounds INTEGER DEFAULT 3,
    status TEXT DEFAULT 'pending',
    result TEXT DEFAULT '',
    created_at TEXT,
    FOREIGN KEY (thread_id) REFERENCES threads(id)
);

CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    options TEXT DEFAULT '[]',
    chosen_option TEXT DEFAULT '',
    reasoning TEXT DEFAULT '',
    evidence TEXT DEFAULT '[]',
    dissent TEXT DEFAULT '[]',
    status TEXT DEFAULT 'draft',
    created_at TEXT,
    FOREIGN KEY (thread_id) REFERENCES threads(id)
);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    task_id TEXT,
    thread_id TEXT,
    artifact_type TEXT NOT NULL,
    title TEXT DEFAULT '',
    content TEXT DEFAULT '',
    file_path TEXT,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS llm_usage_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    thread_id TEXT,
    agent_role TEXT,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    response_model TEXT DEFAULT '',
    request_id TEXT DEFAULT '',
    prompt_tokens INTEGER DEFAULT 0,
    completion_tokens INTEGER DEFAULT 0,
    total_tokens INTEGER DEFAULT 0,
    latency_ms INTEGER DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_messages_thread_id ON messages(thread_id);
CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(timestamp);
CREATE INDEX IF NOT EXISTS idx_tasks_thread_id ON tasks(thread_id);
CREATE INDEX IF NOT EXISTS idx_decisions_thread_id ON decisions(thread_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_thread_id ON artifacts(thread_id);
CREATE INDEX IF NOT EXISTS idx_threads_created_at ON threads(created_at);
CREATE INDEX IF NOT EXISTS idx_threads_status ON threads(status);
CREATE INDEX IF NOT EXISTS idx_llm_usage_created_at ON llm_usage_log(created_at);
CREATE INDEX IF NOT EXISTS idx_llm_usage_thread_id ON llm_usage_log(thread_id);
"""


# ── 迁移注册表 ──────────────────────────────────
# key = 目标版本号, value = 迁移 SQL 列表
_MIGRATIONS: dict[int, list[str]] = {
    # v0 → v1: 添加索引 + llm_usage_log 表
    1: [
        """CREATE TABLE IF NOT EXISTS llm_usage_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            thread_id TEXT,
            agent_role TEXT,
            provider TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_tokens INTEGER DEFAULT 0,
            completion_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            latency_ms INTEGER DEFAULT 0,
            created_at TEXT NOT NULL
        )""",
        "CREATE INDEX IF NOT EXISTS idx_messages_thread_id ON messages(thread_id)",
        "CREATE INDEX IF NOT EXISTS idx_messages_timestamp ON messages(timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_tasks_thread_id ON tasks(thread_id)",
        "CREATE INDEX IF NOT EXISTS idx_decisions_thread_id ON decisions(thread_id)",
        "CREATE INDEX IF NOT EXISTS idx_artifacts_thread_id ON artifacts(thread_id)",
        "CREATE INDEX IF NOT EXISTS idx_threads_created_at ON threads(created_at)",
        "CREATE INDEX IF NOT EXISTS idx_threads_status ON threads(status)",
        "CREATE INDEX IF NOT EXISTS idx_llm_usage_created_at ON llm_usage_log(created_at)",
        "CREATE INDEX IF NOT EXISTS idx_llm_usage_thread_id ON llm_usage_log(thread_id)",
    ],
    # v1 → v2: 添加 provenance 字段到 llm_usage_log
    2: [
        "ALTER TABLE llm_usage_log ADD COLUMN response_model TEXT DEFAULT ''",
        "ALTER TABLE llm_usage_log ADD COLUMN request_id TEXT DEFAULT ''",
    ],
}


class Storage:
    """异步 SQLite 存储层（带 Schema 版本化迁移）"""

    def __init__(self, db_path: str = "agent_company.db"):
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._db = await aiosqlite.connect(self.db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA foreign_keys = ON")
        await self._init_schema()

    async def _init_schema(self) -> None:
        """初始化或迁移数据库 Schema"""
        db = self.db

        # 检查 schema_version 表是否存在
        async with db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_version'"
        ) as cur:
            exists = await cur.fetchone()

        if not exists:
            # 全新数据库 — 直接创建最新 Schema
            await db.executescript(_CREATE_TABLES_SQL)
            await db.execute(
                "INSERT INTO schema_version (version) VALUES (?)",
                (CURRENT_SCHEMA_VERSION,),
            )
            await db.commit()
            logger.info("[Storage] Created new database at schema v%d", CURRENT_SCHEMA_VERSION)
            return

        # 读取当前版本
        async with db.execute("SELECT version FROM schema_version LIMIT 1") as cur:
            row = await cur.fetchone()
            current_version = row["version"] if row else 0

        if current_version >= CURRENT_SCHEMA_VERSION:
            logger.debug("[Storage] Schema is up to date (v%d)", current_version)
            return

        # 执行增量迁移
        for target_version in range(current_version + 1, CURRENT_SCHEMA_VERSION + 1):
            migration_sqls = _MIGRATIONS.get(target_version)
            if not migration_sqls:
                logger.warning("[Storage] No migration found for v%d", target_version)
                continue

            logger.info("[Storage] Migrating schema v%d → v%d", target_version - 1, target_version)
            for sql in migration_sqls:
                await db.execute(sql)

        await db.execute(
            "UPDATE schema_version SET version = ?", (CURRENT_SCHEMA_VERSION,)
        )
        await db.commit()
        logger.info(
            "[Storage] Migration complete: v%d → v%d", current_version, CURRENT_SCHEMA_VERSION
        )

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Database not connected. Call connect() first.")
        return self._db

    # ── Thread ──────────────────────────────────

    async def save_thread(self, thread: Thread) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO threads "
            "(id, topic, mode, status, max_rounds, current_round, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (thread.id, thread.topic, thread.mode.value, thread.status.value,
             thread.max_rounds, thread.current_round, thread.created_at.isoformat()),
        )
        await self.db.commit()

    async def get_thread(self, thread_id: str) -> Thread | None:
        async with self.db.execute("SELECT * FROM threads WHERE id = ?", (thread_id,)) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return Thread(
                id=row["id"], topic=row["topic"],
                mode=WorkflowMode(row["mode"]), status=ThreadStatus(row["status"]),
                max_rounds=row["max_rounds"], current_round=row["current_round"],
            )

    async def list_threads(self, status: ThreadStatus | None = None) -> list[Thread]:
        sql = "SELECT * FROM threads"
        params: tuple = ()
        if status:
            sql += " WHERE status = ?"
            params = (status.value,)
        sql += " ORDER BY created_at DESC"
        threads = []
        async with self.db.execute(sql, params) as cur:
            async for row in cur:
                threads.append(Thread(
                    id=row["id"], topic=row["topic"],
                    mode=WorkflowMode(row["mode"]), status=ThreadStatus(row["status"]),
                    max_rounds=row["max_rounds"], current_round=row["current_round"],
                ))
        return threads

    # ── Message ─────────────────────────────────

    async def save_message(self, msg: Message) -> None:
        eb = msg.evidence_block
        await self.db.execute(
            "INSERT INTO messages (id, thread_id, agent_id, agent_role, content, msg_type, "
            "claim, evidence, risk, next_step, timestamp) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (msg.id, msg.thread_id, msg.agent_id, msg.agent_role.value, msg.content,
             msg.msg_type.value,
             eb.claim if eb else "", eb.evidence if eb else "",
             eb.risk if eb else "", eb.next_step if eb else "",
             msg.timestamp.isoformat()),
        )
        await self.db.commit()

    async def get_thread_messages(self, thread_id: str) -> list[Message]:
        messages = []
        async with self.db.execute(
            "SELECT * FROM messages WHERE thread_id = ? ORDER BY timestamp", (thread_id,)
        ) as cur:
            async for row in cur:
                from .models import EvidenceBlock
                eb = None
                if row["claim"] or row["evidence"] or row["risk"] or row["next_step"]:
                    eb = EvidenceBlock(
                        claim=row["claim"], evidence=row["evidence"],
                        risk=row["risk"], next_step=row["next_step"],
                    )
                messages.append(Message(
                    id=row["id"], thread_id=row["thread_id"],
                    agent_id=row["agent_id"], agent_role=Role(row["agent_role"]),
                    content=row["content"], msg_type=MessageType(row["msg_type"]),
                    evidence_block=eb,
                ))
        return messages

    # ── Task ────────────────────────────────────

    async def save_task(self, task: TaskCard) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO tasks (id, thread_id, decision_id, objective, "
            "definition_of_done, inputs, outputs, assignee_roles, tools_allowed, "
            "timebox_rounds, status, result, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (task.id, task.thread_id, task.decision_id, task.objective,
             task.definition_of_done, json.dumps(task.inputs),
             json.dumps(task.outputs), json.dumps([r.value for r in task.assignee_roles]),
             json.dumps(task.tools_allowed), task.timebox_rounds,
             task.status.value, task.result, task.created_at.isoformat()),
        )
        await self.db.commit()

    async def get_thread_tasks(self, thread_id: str) -> list[TaskCard]:
        tasks = []
        async with self.db.execute(
            "SELECT * FROM tasks WHERE thread_id = ? ORDER BY created_at", (thread_id,)
        ) as cur:
            async for row in cur:
                tasks.append(TaskCard(
                    id=row["id"], thread_id=row["thread_id"],
                    decision_id=row["decision_id"], objective=row["objective"],
                    definition_of_done=row["definition_of_done"],
                    inputs=json.loads(row["inputs"]), outputs=json.loads(row["outputs"]),
                    assignee_roles=[Role(r) for r in json.loads(row["assignee_roles"])],
                    tools_allowed=json.loads(row["tools_allowed"]),
                    timebox_rounds=row["timebox_rounds"],
                    status=TaskStatus(row["status"]), result=row["result"],
                ))
        return tasks

    # ── Decision ────────────────────────────────

    async def save_decision(self, decision: Decision) -> None:
        await self.db.execute(
            "INSERT OR REPLACE INTO decisions (id, thread_id, summary, options, "
            "chosen_option, reasoning, evidence, dissent, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (decision.id, decision.thread_id, decision.summary,
             json.dumps(decision.options), decision.chosen_option,
             decision.reasoning, json.dumps(decision.evidence),
             json.dumps(decision.dissent), decision.status.value,
             decision.created_at.isoformat()),
        )
        await self.db.commit()

    async def get_thread_decision(self, thread_id: str) -> "Decision | None":
        from .models import DecisionStatus
        async with self.db.execute(
            "SELECT * FROM decisions WHERE thread_id = ? ORDER BY created_at DESC LIMIT 1",
            (thread_id,),
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return Decision(
                id=row["id"], thread_id=row["thread_id"],
                summary=row["summary"],
                options=json.loads(row["options"]),
                chosen_option=row["chosen_option"],
                reasoning=row["reasoning"],
                evidence=json.loads(row["evidence"]),
                dissent=json.loads(row["dissent"]),
                status=DecisionStatus(row["status"]),
            )

    # ── Artifact ────────────────────────────────

    async def save_artifact(self, artifact: Artifact) -> None:
        await self.db.execute(
            "INSERT INTO artifacts (id, task_id, thread_id, artifact_type, title, "
            "content, file_path, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (artifact.id, artifact.task_id, artifact.thread_id,
             artifact.artifact_type.value, artifact.title,
             artifact.content, artifact.file_path, artifact.created_at.isoformat()),
        )
        await self.db.commit()

    async def get_artifact(self, artifact_id: str) -> Artifact | None:
        async with self.db.execute(
            "SELECT * FROM artifacts WHERE id = ?", (artifact_id,)
        ) as cur:
            row = await cur.fetchone()
            if not row:
                return None
            return Artifact(
                id=row["id"], task_id=row["task_id"], thread_id=row["thread_id"],
                artifact_type=ArtifactType(row["artifact_type"]),
                title=row["title"], content=row["content"], file_path=row["file_path"],
            )

    async def list_artifacts(
        self, thread_id: str | None = None, task_id: str | None = None
    ) -> list[Artifact]:
        sql = "SELECT * FROM artifacts WHERE 1=1"
        params: list = []
        if thread_id:
            sql += " AND thread_id = ?"
            params.append(thread_id)
        if task_id:
            sql += " AND task_id = ?"
            params.append(task_id)
        sql += " ORDER BY created_at DESC"

        artifacts = []
        async with self.db.execute(sql, params) as cur:
            async for row in cur:
                artifacts.append(Artifact(
                    id=row["id"], task_id=row["task_id"], thread_id=row["thread_id"],
                    artifact_type=ArtifactType(row["artifact_type"]),
                    title=row["title"], content=row["content"], file_path=row["file_path"],
                ))
        return artifacts

    async def delete_artifact(self, artifact_id: str) -> bool:
        """删除一个 artifact，返回是否成功"""
        cursor = await self.db.execute(
            "DELETE FROM artifacts WHERE id = ?", (artifact_id,)
        )
        await self.db.commit()
        return cursor.rowcount > 0

    # ── LLM Usage Log ──────────────────────────

    async def log_llm_usage(
        self,
        provider: str,
        model: str,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        total_tokens: int = 0,
        latency_ms: int = 0,
        thread_id: str | None = None,
        agent_role: str | None = None,
        response_model: str = "",
        request_id: str = "",
    ) -> None:
        """记录一次 LLM 调用的 token 用量（含来源证明）"""
        from datetime import datetime
        await self.db.execute(
            "INSERT INTO llm_usage_log "
            "(thread_id, agent_role, provider, model, response_model, request_id, "
            "prompt_tokens, completion_tokens, total_tokens, latency_ms, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (thread_id, agent_role, provider, model, response_model, request_id,
             prompt_tokens, completion_tokens, total_tokens, latency_ms,
             datetime.now().isoformat()),
        )
        await self.db.commit()

    async def get_usage_summary(
        self, thread_id: str | None = None
    ) -> dict:
        """获取 token 用量统计摘要"""
        sql = """
            SELECT
                provider, model,
                COUNT(*) as call_count,
                SUM(prompt_tokens) as total_prompt,
                SUM(completion_tokens) as total_completion,
                SUM(total_tokens) as total_tokens,
                AVG(latency_ms) as avg_latency_ms
            FROM llm_usage_log
        """
        params: list = []
        if thread_id:
            sql += " WHERE thread_id = ?"
            params.append(thread_id)
        sql += " GROUP BY provider, model"

        results = []
        async with self.db.execute(sql, params) as cur:
            async for row in cur:
                results.append({
                    "provider": row["provider"],
                    "model": row["model"],
                    "call_count": row["call_count"],
                    "total_prompt": row["total_prompt"] or 0,
                    "total_completion": row["total_completion"] or 0,
                    "total_tokens": row["total_tokens"] or 0,
                    "avg_latency_ms": round(row["avg_latency_ms"] or 0),
                })

        grand_total = sum(r["total_tokens"] for r in results)
        return {"by_model": results, "grand_total_tokens": grand_total}
