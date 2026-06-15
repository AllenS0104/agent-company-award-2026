# syntax=docker/dockerfile:1.7
# ---------- Stage 1: Build frontend ----------
FROM node:22-alpine AS web-builder

WORKDIR /web
# Leverage Docker layer cache: install deps first
COPY web/package.json web/package-lock.json ./
RUN npm ci
# Copy sources and build
COPY web/ ./
RUN npm run build

# ---------- Stage 2: Python runtime ----------
FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install minimal system deps (curl for healthcheck, git for gitpython)
RUN apt-get update \
 && apt-get install -y --no-install-recommends curl git \
 && rm -rf /var/lib/apt/lists/*

# Create non-root user
RUN groupadd --system --gid 1000 app \
 && useradd --system --uid 1000 --gid app --home /app --shell /bin/bash app

WORKDIR /app

# Install Python dependencies first (cache-friendly)
COPY pyproject.toml README.md ./
# README is referenced by pyproject (readme = "README.md")
RUN mkdir -p agent_company \
 && touch agent_company/__init__.py \
 && pip install --no-cache-dir -e ".[web,gemini,claude]" \
 && rm -rf agent_company

# Copy application sources
COPY agent_company/ ./agent_company/
COPY prompts/ ./prompts/

# Copy built frontend from stage 1 to where server.py expects it
# server.py: dist_dir = Path(__file__).parent.parent.parent / "web" / "dist"
COPY --from=web-builder /web/dist ./web/dist

# Persistent data dir (mounted as volume in docker-compose)
RUN mkdir -p /app/data \
 && chown -R app:app /app

USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost:8000/api/modes || exit 1

CMD ["uvicorn", "agent_company.api.server:app", "--host", "0.0.0.0", "--port", "8000"]
