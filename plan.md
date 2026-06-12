# 🏢 Agent Company — 开发计划

## 📊 项目健康检查 (2026-04-07)

| 检查项 | 结果 | 说明 |
|--------|------|------|
| pytest | ✅ 109 passed / 4.56s | 全部通过 |
| ruff lint | ✅ All checks passed | 无代码规范问题 |
| 前端 build | ✅ built in 495ms | TypeScript 编译 + Vite 构建正常 |
| 代码量 | 86 文件 / 10,275 行 | 后端 5,166 + 测试 1,887 + 前端 3,222 |
| 提交数 | 4 commits | 2026-04-02 ~ 04-03 两天构建 |

## 🔍 深度审计发现

### 存储层 (`core/storage.py`) — ⚠️ 风险较高
- ❌ 无数据库迁移机制，只有 `CREATE TABLE IF NOT EXISTS`
- ❌ 未启用 `PRAGMA foreign_keys = ON`，外键约束不生效
- ❌ 无索引（`thread_id`, `created_at` 等热查询列）
- ❌ Artifact 只有写入，无查询/更新/删除 API
- ❌ 无事务边界管理

### LLM 层 (`llm/`) — ⚠️ 功能缺失
- ❌ 无 Token 用量追踪（返回纯 `str`，无 usage 元数据）
- ❌ Provider 接口无 `stream_chat()` 方法（SSE 层面可用但 LLM 层不支持）
- ❌ `chat()` 无异常捕获/重试/退避
- ❌ 无请求超时配置
- ❌ GitHub Provider 依赖 `gh auth token` 外部命令

### 工作流层 (`workflow/`) — ⚠️ 偏浅
- ⚠️ 5 种工作流都是 **Prompt 编排**，无真正的代码执行/测试反馈循环
- ⚠️ 无收敛判定机制（仅靠 `max_rounds` 硬截断）
- ⚠️ 无中间产物持久化和结构化校验
- ⚠️ 错误处理仅 top-level try/except，失败即终止

### 记忆系统 (`memory/`) — ⚠️ 初级
- ❌ 无向量/Embedding 检索
- ❌ `find_related()` 仅 LIKE 分词匹配，中文搜索弱
- ❌ `_migrate()` 静默吞异常
- ❌ 无分页、去重、版本控制

### 工具层 (`tools/`) — ⚠️ 安全风险
- ⚠️ 允许列表包含 `python/node/npm/pip/git/make` — 可执行任意代码
- ❌ 无参数级限制（`python -c "..."` 可绕过）
- ❌ 无沙箱/容器隔离、无文件系统限制
- ❌ 测试/Lint 结果无结构化解析

### 前端 (`web/`) — ⚠️ 基础可用
- ⚠️ 纯本地 `useState` 管理状态，无全局 store
- ❌ 无数据缓存层（无 SWR/TanStack Query）
- ❌ SSE 解析简陋（假设单行 `data:`）
- ❌ 无测试、无错误边界

### 测试质量 — ⚠️ 覆盖不均
- ✅ 工作流/Pipeline/Memory/Storage 有集成测试
- ❌ 无 LLM Provider 契约测试
- ❌ 无工具层安全测试
- ❌ 无前端测试
- ❌ 极少失败路径测试

---

## 🎯 里程碑 v0.2.0 — "夯实地基"

**目标**: 把 v0.1.0 的"能跑"提升到"可靠 + 可观测 + 可维护"

### Sprint 1：基础设施加固

| ID | 任务 | 负责 | 验收标准 |
|----|------|------|----------|
| S1-1 | 存储层：Schema 版本化迁移 | Backend | 有 `schema_version` 表；新增字段走迁移脚本；旧库可自动升级 |
| S1-2 | 存储层：启用 FK + 添加索引 | Backend | `PRAGMA foreign_keys=ON`；`thread_id`/`created_at` 上有索引 |
| S1-3 | LLM：返回结构化响应 | AI/LLM | `chat()` 返回 `LLMResponse(text, usage, latency_ms)`；所有 Provider 统一 |
| S1-4 | LLM：Token 追踪与统计 API | AI/LLM | 每次调用记录 token 消耗；新增 `/api/usage` 端点 |
| S1-5 | LLM：异常捕获 + 重试 | AI/LLM | 指数退避重试 3 次；超时 30s；统一 `LLMError` 异常类 |
| S1-6 | 前端：全局状态管理 | Frontend | 引入 Zustand；config/session/讨论状态集中管理 |
| S1-7 | 前端：SSE 解析加固 | Frontend | 支持多行 data、自动重连、错误边界 |
| S1-8 | CI/CD：GitHub Actions | Platform | PR 触发 pytest + ruff + tsc build；badge 展示 |

### Sprint 2：核心能力增强

| ID | 任务 | 负责 | 验收标准 |
|----|------|------|----------|
| S2-1 | LLM：`stream_chat()` 接口 | AI/LLM | 所有 Provider 支持逐 token 流式；SSE 端到端打通 |
| S2-2 | 工作流：工具执行反馈循环 | Backend | Debate/TDD 可调用 pytest/ruff 并将结果反馈给 Agent |
| S2-3 | 工具层：安全加固 | Platform | 参数白名单校验；工作目录限制；命令审计日志 |
| S2-4 | 记忆：全文搜索增强 | AI/LLM | SQLite FTS5 支持；中文分词；替代 LIKE 查询 |
| S2-5 | 存储层：Artifact CRUD 完善 | Backend | Artifact 查询/列表/更新/删除 API + 测试 |
| S2-6 | 前端：讨论页 UX 打磨 | Frontend | 打字动画、角色头像、证据块折叠、Markdown 代码高亮 |
| S2-7 | 测试：补充失败路径 + Provider 契约 | All | 每个 Provider 至少 5 个错误场景测试；工具层安全测试 |

### Sprint 3：可观测 + 体验

| ID | 任务 | 负责 | 验收标准 |
|----|------|------|----------|
| S3-1 | 仪表盘页面 | Frontend | 讨论统计、Token 用量图表、Agent 活跃度 |
| S3-2 | 工作流收敛判定 | Backend | 基于内容相似度/共识度自动判定收敛，非纯 max_rounds |
| S3-3 | 记忆：Embedding 向量检索 | AI/LLM | 可选 OpenAI/本地 Embedding；语义相似搜索 |
| S3-4 | 前端测试基础 | Frontend | Vitest 搭建；关键页面至少各 3 个用例 |
| S3-5 | Docker 优化 | Platform | 多阶段构建瘦身；health check 端点；compose 一键启动验证 |
| S3-6 | API 文档自动生成 | Backend | FastAPI 自带 Swagger UI 启用并完善 Schema 描述 |

---

## 👥 团队编制（5 人）

| 代号 | 角色 | 职责领域 | Sprint 1 任务 |
|------|------|----------|--------------|
| **Backend** | 后端核心 | `core/` `workflow/` `orchestration/` | S1-1, S1-2 |
| **AI/LLM** | AI 工程师 | `llm/` `prompts/` `memory/` | S1-3, S1-4, S1-5 |
| **Frontend** | 前端工程师 | `web/` | S1-6, S1-7 |
| **Platform** | DevOps | `tools/` Docker CI/CD | S1-8 |
| **TechLead** | 技术负责人 | 全局架构 + Review | 协调 + Code Review |

---

## 📐 技术约定

- **分支策略**: `feature/S1-1-schema-migration` 格式
- **提交规范**: `feat(core): add schema migration` (Conventional Commits)
- **PR 规则**: 至少 1 人 Review；CI 通过；测试覆盖新代码
- **代码质量**: `ruff check` 零告警；新代码必须有测试
- **文档**: API 变更同步更新 Swagger schema 描述
