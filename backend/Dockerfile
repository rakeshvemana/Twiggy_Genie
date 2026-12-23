# syntax=docker/dockerfile:1
#
# Build context is ./backend (see docker-compose.yml and ../render.yaml).
#   docker build -t twiggy-genie-backend backend/                 # production image (last stage)
#   docker build --target dev -t twiggy-genie-backend:dev backend/  # dev image with test/lint tools
#
# The production stage is deliberately LAST so Render, which builds the final stage by default,
# gets it without any extra configuration.

FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app

# ---------------------------------------------------------------------------- dev
FROM base AS dev
COPY requirements-dev.lock ./
RUN pip install -r requirements-dev.lock
COPY . .
EXPOSE 8000
# --reload watches the bind-mounted source in docker-compose.yml.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--reload-dir", "/app/app"]

# ---------------------------------------------------------------------------- prod
FROM base AS prod
COPY requirements.lock ./
RUN pip install -r requirements.lock
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini ./

# Run as an unprivileged user.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin twiggy \
    && chown -R twiggy:twiggy /app
USER twiggy

# Render injects PORT (default 10000); locally it falls back to 8000.
ENV PORT=8000
EXPOSE 8000

# Python-based probe: the slim image has neither curl nor wget.
HEALTHCHECK --interval=15s --timeout=4s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import os,sys,urllib.request as u; sys.exit(0 if u.urlopen('http://127.0.0.1:%s/health' % os.environ.get('PORT','8000'), timeout=3).status == 200 else 1)"]

# Shell form is required for ${PORT} expansion; `exec` replaces the shell so uvicorn is PID 1
# and receives SIGTERM directly (graceful shutdown). The 10s drain keeps long-lived SSE/MCP
# streams from delaying a deploy indefinitely.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --timeout-graceful-shutdown 10"]
