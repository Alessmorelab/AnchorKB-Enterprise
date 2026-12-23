# API、Celery Worker 与数据库迁移共用此镜像，由 compose 的 command 区分
FROM python:3.12-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /srv/backend
# 先装依赖再拷代码，改代码时不重装
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim-bookworm
# OpenCV（docling 依赖）需要的系统库
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --uid 10001 --home-dir /var/lib/rag-kb ragkb \
    && install -d -o ragkb -g ragkb /var/lib/rag-kb
COPY --from=build /srv/backend/.venv /srv/backend/.venv
WORKDIR /srv/backend
COPY . .
ENV PATH=/srv/backend/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HOME=/var/lib/rag-kb RAG_STORAGE_DIR=/var/lib/rag-kb
USER ragkb
VOLUME /var/lib/rag-kb
EXPOSE 8100
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8100"]
