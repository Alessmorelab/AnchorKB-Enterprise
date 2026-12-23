"""数据库与 Redis 测试的公共夹具。未配置一次性实例时，相关用例跳过。"""

import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core import redis as redis_module
from app.core.config import settings
from app.core.rate_limiter import get_rate_limiter
from app.core.scope import base_id
from app.db.models import Library
from app.ingestion import embedder, pipeline, recovery
from app.ingestion import knowledge as extraction
from app.ingestion.local import LocalEmbeddings
from app.services import knowledge

DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
REDIS_URL = os.environ.get("TEST_REDIS_URL")
needs_db = pytest.mark.skipif(not DATABASE_URL, reason="未配置 TEST_DATABASE_URL")
needs_redis = pytest.mark.skipif(not REDIS_URL, reason="未配置 TEST_REDIS_URL")


@pytest.fixture
def redis(monkeypatch):
    """客户端绑定事件循环，每个用例重新创建。"""
    monkeypatch.setattr(settings, "redis_url", REDIS_URL)
    for cached in (redis_module.get_redis, get_rate_limiter):
        cached.cache_clear()
    yield
    for cached in (redis_module.get_redis, get_rate_limiter):
        cached.cache_clear()


@pytest.fixture(scope="session")
def migrated():
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "DATABASE_URL": DATABASE_URL},
        check=True,
        capture_output=True,
    )


@pytest_asyncio.fixture
async def db(migrated, monkeypatch):
    """每个用例使用独立知识库。模型调用全部替换为离线实现。"""
    engine = create_async_engine(DATABASE_URL, poolclass=NullPool)
    sessions = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    for module in (pipeline, recovery, knowledge):
        monkeypatch.setattr(module, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(embedder, "get_embeddings", LocalEmbeddings)
    monkeypatch.setattr(extraction.settings, "chat_api_key", "")
    monkeypatch.setattr(settings, "semantic_cache_enabled", False)
    monkeypatch.setattr(settings, "disk_storage", True)
    async with sessions() as session:
        library = Library(name=f"test-{uuid4().hex}", archived=False)
        session.add(library)
        await session.commit()
    token = base_id.set(library.id)
    yield sessions
    base_id.reset(token)
    await engine.dispose()
