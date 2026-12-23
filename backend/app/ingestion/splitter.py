"""文本切分：递归字符切分。

PRD 第一阶段方案：chunk_size 500-800 中文字符，overlap 60，分隔优先级
标题→段落→句号→换行→字符。第二阶段会增加标题切分和语义切分。
"""

import hashlib

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings


def content_hash(content: str) -> str:
    """切片指纹，与 document_chunks.chunk_hash（32 位）对应。"""
    return hashlib.md5(content.encode("utf-8")).hexdigest()


def _build_splitter() -> RecursiveCharacterTextSplitter:
    return RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        # 中文场景下默认分隔符过于偏英文，这里加入中文标点；空串作为兜底
        separators=["\n\n", "\n", "。", "！", "？", "；", "，", " ", ""],
        length_function=len,
        is_separator_regex=False,
    )


def split(documents: list[Document]) -> list[Document]:
    """切分并补齐 chunk 级 metadata。"""
    splitter = _build_splitter()
    chunks = splitter.split_documents(documents)

    heading = ""
    import re

    for index, chunk in enumerate(chunks):
        if not chunk.metadata.get("page_no"):
            titles = re.findall(r"^#{1,6}\s+(.+)$", chunk.page_content, re.M)
            if titles:
                heading = titles[-1][:900]
            if heading:
                chunk.metadata["section_path"] = heading
        # chunk_index 用于排序与定位；chunk_hash 给后续增量索引比对
        chunk.metadata["chunk_index"] = index
        chunk.metadata["chunk_hash"] = content_hash(chunk.page_content)

    return chunks
