"""自动更新 memory.md — 扫描项目状态并生成最新记忆快照

用法:
    python scripts/update_memory.py          # 直接运行
    python scripts/update_memory.py --dry-run # 仅打印不写入

由 Windows 计划任务每天 17:00 自动调用
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MEMORY_FILE = PROJECT_ROOT / "memory.md"


def run_cmd(cmd: list[str], cwd: Path = PROJECT_ROOT) -> str:
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, cwd=cwd, timeout=30
        )
        return result.stdout.strip()
    except Exception:
        return ""


def count_files(directory: Path, extensions: list[str]) -> tuple[int, int]:
    """返回 (文件数, 总行数)"""
    file_count = 0
    line_count = 0
    for ext in extensions:
        for f in directory.rglob(f"*{ext}"):
            if "node_modules" in str(f) or "__pycache__" in str(f) or ".git" in str(f):
                continue
            file_count += 1
            try:
                line_count += len(f.read_text(encoding="utf-8", errors="ignore").splitlines())
            except Exception:
                pass
    return file_count, line_count


def get_git_log() -> list[dict]:
    raw = run_cmd(["git", "--no-pager", "log", "--format=%h|%ai|%s", "--all"])
    entries = []
    for line in raw.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            entries.append({"hash": parts[0], "date": parts[1][:10], "msg": parts[2]})
    return entries


def get_git_branch() -> str:
    return run_cmd(["git", "--no-pager", "branch", "--show-current"]) or "master"


def get_recent_changes() -> str:
    return run_cmd(["git", "--no-pager", "diff", "--stat", "HEAD"])


def get_test_count() -> int:
    test_dir = PROJECT_ROOT / "tests"
    if not test_dir.exists():
        return 0
    count = 0
    for f in test_dir.rglob("test_*.py"):
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")
            count += content.count("\ndef test_") + content.count("\n    async def test_")
        except Exception:
            pass
    return count


def scan_directory_structure() -> str:
    """生成简化目录树"""
    agent_company = PROJECT_ROOT / "agent_company"
    lines = ["agent-company/"]

    # 后端模块
    if agent_company.exists():
        for sub in sorted(agent_company.iterdir()):
            if sub.name.startswith(("__", ".")):
                continue
            if sub.is_dir():
                py_files = list(sub.glob("*.py"))
                py_names = [f.stem for f in py_files if f.stem != "__init__"]
                lines.append(f"├── agent_company/{sub.name}/  ({len(py_files)} files: {', '.join(py_names[:5])})")
            elif sub.suffix == ".py":
                lines.append(f"├── agent_company/{sub.name}")

    # 前端
    web_src = PROJECT_ROOT / "web" / "src"
    if web_src.exists():
        for sub in sorted(web_src.iterdir()):
            if sub.is_dir() and not sub.name.startswith("."):
                tsx_files = list(sub.glob("*.tsx")) + list(sub.glob("*.ts"))
                lines.append(f"├── web/src/{sub.name}/  ({len(tsx_files)} files)")

    # 顶级文件
    top_files = [f.name for f in PROJECT_ROOT.iterdir()
                 if f.is_file() and f.suffix in (".py", ".toml", ".yml", ".md", ".json")
                 and not f.name.startswith(".")]
    lines.append(f"├── (top-level) {', '.join(sorted(top_files))}")

    return "\n".join(lines)


def read_daily_log_section() -> str:
    """从现有 memory.md 读取每日更新日志部分，保留历史"""
    if not MEMORY_FILE.exists():
        return ""
    content = MEMORY_FILE.read_text(encoding="utf-8", errors="ignore")
    marker = "## 📅 每日更新日志"
    idx = content.find(marker)
    if idx == -1:
        return ""
    return content[idx + len(marker):]


def generate_memory() -> str:
    today = datetime.now().strftime("%Y-%m-%d")
    branch = get_git_branch()
    git_log = get_git_log()
    py_files, py_lines = count_files(PROJECT_ROOT / "agent_company", [".py"])
    test_py_files, test_py_lines = count_files(PROJECT_ROOT / "tests", [".py"])
    ts_files, ts_lines = count_files(PROJECT_ROOT / "web" / "src", [".ts", ".tsx"])
    test_count = get_test_count()
    dir_tree = scan_directory_structure()
    uncommitted = get_recent_changes()
    daily_log = read_daily_log_section()

    # 构建 git 历史表
    git_table_rows = ""
    for entry in git_log[:20]:
        git_table_rows += f"| {entry['hash']} | {entry['date']} | {entry['msg']} |\n"

    md = f"""# 🧠 Agent Company — 项目记忆

> ⚠️ 本文件由 `scripts/update_memory.py` 自动维护，每天 17:00 更新。也可手动运行。
> 最后更新: {today}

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
| Python 后端 (agent_company/) | {py_files} | {py_lines:,} |
| Python 测试 (tests/) | {test_py_files} | {test_py_lines:,} |
| 前端 TS/TSX (web/src/) | {ts_files} | {ts_lines:,} |
| **合计** | **{py_files + test_py_files + ts_files}** | **{py_lines + test_py_lines + ts_lines:,}** |

- 测试用例数: ~{test_count}
- Git 提交数: {len(git_log)}
- 当前分支: {branch}

## 📁 目录结构

```
{dir_tree}
```

## 📝 Git 历史 (最近 20 条)

| 提交 | 日期 | 说明 |
|------|------|------|
{git_table_rows}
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
"""

    # 未提交变更
    if uncommitted:
        md += f"""
## 🔄 未提交变更

```
{uncommitted}
```
"""

    md += f"""
## 📅 每日更新日志
{daily_log}"""

    return md


def main():
    parser = argparse.ArgumentParser(description="更新 memory.md")
    parser.add_argument("--dry-run", action="store_true", help="仅打印不写入")
    args = parser.parse_args()

    content = generate_memory()

    if args.dry_run:
        print(content)
        print(f"\n--- [dry-run] 未写入文件 ---")
    else:
        MEMORY_FILE.write_text(content, encoding="utf-8")
        print(f"✅ memory.md 已更新 ({len(content)} chars) — {datetime.now():%Y-%m-%d %H:%M:%S}")


if __name__ == "__main__":
    main()
