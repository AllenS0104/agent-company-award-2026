# 🧠 Agent Company — 项目记忆

> ⚠️ 本文件由 `scripts/update_memory.py` 自动维护，每天 17:00 更新。也可手动运行。
> 最后更新: 2026-04-08

---

## 📌 项目概述

- **项目名**: Agent Company — 多 AI 协作讨论与执行框架
- **仓库**: https://github.com/AllenS0104/agent-company.git
- **License**: MIT
- **技术栈**: Python 3.11+ / FastAPI / Pydantic / aiosqlite / React 19 / Vite / Tailwind / TypeScript

## 👥 团队

- **原始作者**: Allen Song (Beyondsoft) <v-songjun@microsoft.com>
- **当前团队**: 见 plan.md

## 📊 代码统计

| 类别 | 文件数 | 行数 |
|------|--------|------|
| Python 后端 (agent_company/) | 59 | 6,936 |
| Python 测试 (tests/) | 12 | 2,114 |
| 前端 TS/TSX (web/src/) | 29 | 4,355 |
| **合计** | **100** | **13,405** |

- 测试用例数: ~41
- Git 提交数: 15
- 当前分支: master

## 📁 目录结构

```
agent-company/
├── agent_company/agents/  (12 files: architect, base, coder, custom, devops)
├── agent_company/api/  (4 files: auth, routes, server)
├── agent_company/cli/  (3 files: app, display)
├── agent_company/config.py
├── agent_company/core/  (6 files: message_bus, models, protocols, storage, thread)
├── agent_company/llm/  (8 files: base, claude_provider, factory, gemini_provider, github_provider)
├── agent_company/memory/  (2 files: project_memory)
├── agent_company/orchestration/  (5 files: judge, moderator, planner, state_machine)
├── agent_company/tools/  (7 files: artifact_store, base, executor, exporter, linter)
├── agent_company/workflow/  (10 files: base, convergence, debate, pair_programming, pipeline)
├── web/src/__tests__/  (4 files)
├── web/src/api/  (2 files)
├── web/src/assets/  (0 files)
├── web/src/components/  (7 files)
├── web/src/i18n/  (3 files)
├── web/src/pages/  (7 files)
├── web/src/stores/  (3 files)
├── web/src/types/  (1 files)
├── (top-level) README.md, docker-compose.yml, memory.md, plan.md, pyproject.toml
```

## 📝 Git 历史 (最近 20 条)

| 提交 | 日期 | 说明 |
|------|------|------|
| 075fa20 | 2026-04-08 | 🧭 Persistent discussion state + sidebar quick access |
| 011f8fc | 2026-04-08 | 👁️ Discussion transparency: real-time progress visibility |
| d4c8245 | 2026-04-08 | 🔐 Model provenance: 3-layer trust system for model authenticity |
| 856b969 | 2026-04-08 | 📱 Responsive UI: mobile-first adaptive layout |
| 1b4d400 | 2026-04-08 | 🌐 i18n: Workflow modes + controls follow system language |
| 9144fcb | 2026-04-07 | ⏯️ Add pause/stop/resume controls for discussions |
| e119613 | 2026-04-07 | 📦 Dynamic model registry with API refresh + caching |
| 169e1d7 | 2026-04-07 | 🔌 Auto-detect LLM providers from environment |
| cd98a94 | 2026-04-07 | 🎯 Sprint 3: Observability & experience (v0.2.0) |
| fbc14ff | 2026-04-07 | ⚡ Sprint 2: Core capabilities (v0.2.0) |
| e3ff22f | 2026-04-07 | 🏗️ Sprint 1: Infrastructure hardening (v0.2.0) |
| 4437536 | 2026-04-03 | 🔗 Add model connection test/verify feature |
| ae5053c | 2026-04-03 | 🚀 Phase 6: SSE streaming, i18n, custom agents, workflow visualization |
| ce70149 | 2026-04-02 | 📦 Clean up project, update README, add prompt files |
| 9a794b9 | 2026-04-02 | 🏢 Agent Company v0.1.0 — Multi-AI Collaboration Framework |

## 🔑 关键设计决策

1. **消息总线解耦**: Agent 之间通过发布/订阅通信，不直接调用
2. **证据优先协议**: 每条消息包含 claim/evidence/risk/next_step 结构化块
3. **状态机驱动**: 讨论线程 open→discussing→deciding→executing→reviewing→closed
4. **工厂模式 LLM**: 统一接口适配多 Provider，运行时可切换
5. **Pydantic 数据模型**: 强类型 Role/Message/Thread/TaskCard/Decision/Vote
6. **SSE 流式推送**: 讨论过程实时推送到前端

## ⚠️ 已知待改进

- 存储层无数据库迁移机制
- 记忆系统缺少向量检索
- 工具层缺少安全沙箱
- 无 CI/CD 流水线
- 前端无测试
- 无 Token 用量追踪

## 📋 当前迭代目标

见 `plan.md`

## 📅 每日更新日志

### 2026-05-20
- **AI 大奖申报策略会议**
  - 评估 Beyondsoft 博彦科技 2026 AI 大奖适配度：Agent Company 与“发现 · 表彰 · 规模化影响力”主题高度契合。
  - 首选申报类别建议为“AI项目成功奖（团队）”，备选“AI英雄奖（团队）”，补充个人贡献可拆分申报“AI贡献奖”。
  - 报名前需补强可验证影响力证据、真实案例闭环、复用资产包、团队协作记录和 Demo/部署材料。
- **AI 大奖技术资产评估**
  - 已具备可复用 AI 加速器雏形：9 个专业 Agent、5 种协作工作流、多 Provider LLM 抽象、证据优先协议、记忆/导出/API/Web/CLI/Docker/CI。
  - 当前工程验证：pytest 133 passed、ruff passed、web build passed、前端 Vitest 13 passed。
  - 申报前需补强：生产/试点案例、量化影响指标、复用包清单、演示脚本、客户/团队协作证据、Agent 训练优化记录和安全边界说明。












### 2026-04-07
- 项目回顾完成，重新评估现有模块成熟度
- 制定 5 人开发团队重组计划 (plan.md)
- 建立项目记忆系统 (memory.md + 自动更新脚本)
- **团队会议：深度审计 + Sprint 规划**
  - 健康检查: pytest ✅ 109 passed / ruff ✅ / web build ✅
  - 识别 7 大风险区: 存储无迁移、LLM 无 token 追踪、工作流偏浅、记忆无向量、工具无沙箱、前端无状态管理、测试覆盖不均
  - 制定 v0.2.0 里程碑 "夯实地基"，分 3 个 Sprint 共 21 个任务
  - Sprint 1 (8 项) 可立即启动 6 项，2 项有依赖
