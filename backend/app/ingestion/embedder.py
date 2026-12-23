"""Embedding 客户端：DashScope 走 OpenAI 兼容协议。

DashScope text-embedding-v3 单批最多 10 条，超过会 400；这里在 batch_size 上做约束，
真正的分批由 pipeline 负责，embedder 只暴露统一接口。
"""

from collections import OrderedDict

from langchain_core.embeddings import Embeddings
from langchain_openai import OpenAIEmbeddings

from app.core.config import settings
from app.core.exceptions import ConfigurationError

_embeddings: Embeddings | None = None

# 同一问题在缓存查询和各轮检索中会反复用到，保留最近的查询向量
_QUERY_CACHE_SIZE = 256
_query_cache: OrderedDict[tuple[str, int, str], list[float]] = OrderedDict()


def get_embeddings() -> Embeddings:
    global _embeddings
    if _embeddings is not None:
        return _embeddings

    if settings.local_mode:
        from app.ingestion.local import LocalEmbeddings
        _embeddings = LocalEmbeddings()
        return _embeddings
    if not settings.embedding_api_key:
        raise ConfigurationError("Embedding API key 未配置，请在 .env 设置 EMBEDDING_API_KEY")

    _embeddings = OpenAIEmbeddings(
        model=settings.embedding_model,
        api_key=settings.embedding_api_key,
        base_url=settings.embedding_base_url,
        dimensions=settings.embedding_dim,
        chunk_size=settings.embedding_batch_size,
        check_embedding_ctx_length=False,
    )
    return _embeddings


async def embed_query(text: str) -> list[float]:
    key = (settings.embedding_model, settings.embedding_dim, text)
    if key in _query_cache:
        _query_cache.move_to_end(key)
        return _query_cache[key]
    vector = await get_embeddings().aembed_query(text)
    _query_cache[key] = vector
    while len(_query_cache) > _QUERY_CACHE_SIZE:
        _query_cache.popitem(last=False)
    return vector
