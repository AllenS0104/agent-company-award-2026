"""FastAPI Web 服务"""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from ..config import config
from ..workflow.pipeline import Pipeline
from .auth import router as auth_router
from .routes import router

_pipeline: Pipeline | None = None


def get_pipeline() -> Pipeline:
    if _pipeline is None:
        raise RuntimeError("Pipeline not initialized")
    return _pipeline


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pipeline
    _pipeline = Pipeline()
    await _pipeline.setup()
    yield
    await _pipeline.teardown()
    _pipeline = None


app = FastAPI(
    title="Agent Company",
    description=(
        "🏢 多AI协作讨论与执行框架 API\n\n"
        "## 功能\n"
        "- **讨论**: 发起多 Agent 协作讨论（同步/SSE 流式）\n"
        "- **工作流**: 5 种协作模式（Debate/Pair/RedBlue/SpecFirst/TDD）\n"
        "- **记忆**: 项目知识库，跨讨论检索\n"
        "- **Agent**: 9 个专业角色 + 自定义 Agent\n"
        "- **LLM**: 4 个 Provider（GitHub Models/OpenAI/Gemini/Claude）\n"
    ),
    version="0.2.0",
    lifespan=lifespan,
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    openapi_tags=[
        {"name": "Discussion", "description": "发起和管理讨论"},
        {"name": "Threads", "description": "讨论线程管理"},
        {"name": "Memory", "description": "项目记忆系统"},
        {"name": "Artifacts", "description": "产出物管理"},
        {"name": "Config", "description": "配置和 Provider 管理"},
        {"name": "Agents", "description": "自定义 Agent 管理"},
        {"name": "Auth", "description": "GitHub OAuth 认证"},
    ],
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router, prefix="/api")
app.include_router(auth_router)

# Serve built frontend in production (Docker)
dist_dir = Path(__file__).parent.parent.parent / "web" / "dist"
if dist_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        file_path = dist_dir / full_path
        if file_path.exists() and file_path.is_file():
            return FileResponse(str(file_path))
        return FileResponse(str(dist_dir / "index.html"))


def start_server(host: str = "0.0.0.0", port: int = 8000):
    import uvicorn
    uvicorn.run(app, host=host, port=port)
