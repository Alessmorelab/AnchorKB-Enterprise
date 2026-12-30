"""审核之后，只隔离写着失效说法的那一行或那一句，同一段里的其他内容照常可查。

一段原文常常同时写着好几件事，例如一张列出所有系统维护团队的表。其中一条被新文件取代时，
整段隔离会让其他仍然有效的内容也查不到。这里把失效的几句拆成单独的切片，恢复旧说法时随之恢复。
认不准失效说法在哪一句时不拆，继续隔离整段。
"""

import re
from uuid import UUID

from sqlalchemy import select

from app.core.logging import get_logger
from app.db.models import Document, DocumentChunk, DocumentStatus, KnowledgeFact
from app.ingestion import embedder
from app.ingestion.splitter import content_hash

logger = get_logger(__name__)

STALE = ("archived", "rejected")

_HEADING = re.compile(r"\s*#{1,6}\s")
_ROW = re.compile(r"\s*\|")
_RULE = re.compile(r"\s*\|?\s*:?-{3,}[\s:|-]*$")
# 表格文件按“列名：值；列名：值”入库，拆开后就不知道说的是谁
_RECORD = re.compile(r"[^；：]+：[^；]*；[^；：]+：")
_SENTENCE = re.compile(r"[^。！？；!?;]*[。！？；!?;]+|[^。！？；!?;]+")
# 承接上一句的话离开上文会指错对象，跟着上一句走
_FOLLOWS = re.compile(r"\s*(?:其|该|此|这|上述|前述|以上|它|他|她|同时|并|且|前者|后者)")
_ORG = re.compile(r"(?:团队|小组|组|部门|部|中心|办公室|公司|处|科)$")


def _compact(text: str) -> str:
    return re.sub(r"[\s*_`]", "", text).casefold()


def _marks(target: str) -> list[re.Pattern]:
    """失效取值在原文里可能的写法。机构名常省去“团队”等后缀；数字前后不能还有数字。"""
    text = _compact(target)
    names = [text]
    core = _ORG.sub("", text)
    if core != text and re.fullmatch(r"[一-鿿]{2,}", core):
        names.append(core)
    return [
        re.compile(
            (r"(?<![\d.])" if name[0].isdigit() else "")
            + re.escape(name)
            + (r"(?![\d.])" if name[-1].isdigit() else "")
        )
        for name in names
        if name
    ]


def _checker(facts):
    stale = [(_compact(f.subject), _marks(f.target)) for f in facts if f.state in STALE]
    active = [
        (_compact(f.subject), _compact(f.target)) for f in facts if f.state == "active"
    ]

    def outdated(unit: str) -> bool:
        text = _compact(unit)
        for subject, marks in stale:
            if not any(m.search(text) for m in marks):
                continue
            # 同一个团队还在维护别的系统时，那一行仍然有效
            vouched = any(s in text and t in text for s, t in active)
            if subject in text or not vouched:
                return True
        return False

    return outdated


def split_outdated(content: str, facts) -> tuple[str, str] | None:
    """返回 (仍然有效的部分, 写着失效说法的部分)。找不到原话或拆开后没有剩余内容时返回 None。"""
    if not any(f.state in STALE for f in facts):
        return None
    outdated = _checker(facts)
    kept: list[str] = []
    held: list[str] = []
    solid = False  # 保留部分除了标题和表头，还有没有实际内容
    heading: str | None = None

    def hold(*lines: str) -> None:
        nonlocal heading
        if heading is not None:
            held.append(heading)
            heading = None
        held.extend(lines)

    lines = content.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if _ROW.match(line):
            block = []
            while i < len(lines) and _ROW.match(lines[i]):
                block.append(lines[i])
                i += 1
            head = block[:2] if len(block) > 1 and _RULE.match(block[1]) else []
            if head and outdated(head[0]):
                return None
            rows = block[len(head) :]
            bad = [r for r in rows if outdated(r)]
            good = [r for r in rows if r not in bad]
            if good:
                kept += head + good
                solid = True
            if bad:
                hold(*head, *bad)
            continue
        i += 1
        if _HEADING.match(line):
            if outdated(line):
                return None
            heading = line
            kept.append(line)
            continue
        good, bad = "", ""
        after_bad = False
        for part in [line] if _RECORD.search(line) else _SENTENCE.findall(line):
            after_bad = outdated(part) or (after_bad and bool(_FOLLOWS.match(part)))
            if after_bad:
                bad += part
            else:
                good += part
        if bad:
            hold(bad)
        if good.strip():
            kept.append(good)
            solid = True
        elif not bad:
            kept.append(line)  # 空行

    if not held or not solid:
        return None
    return _tidy(kept), _tidy(held)


def _tidy(lines: list[str]) -> str:
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _evidence_in(fact, text: str) -> bool:
    return _compact(fact.subject) in text and _compact(fact.target) in text


async def narrow(session, chunk_ids) -> None:
    """缩小隔离范围。审核结果已经提交，这里失败只会让整段继续隔离。"""
    for chunk_id in set(chunk_ids):
        try:
            await _narrow(session, chunk_id)
        except Exception:
            await session.rollback()
            logger.exception("缩小隔离范围失败，切片 %s 整段继续隔离", chunk_id)


async def _narrow(session, chunk_id: UUID) -> None:
    from app.services.knowledge import lock

    def facts_of():
        return select(KnowledgeFact).where(KnowledgeFact.chunk_id == chunk_id)

    chunk = await session.get(DocumentChunk, chunk_id)
    if chunk is None:
        return
    parts = split_outdated(chunk.content, (await session.scalars(facts_of())).all())
    if parts is None:
        return
    digest = chunk.chunk_hash
    # 向量服务较慢，先释放数据库连接，在锁外完成
    await session.commit()
    vectors = await embedder.get_embeddings().aembed_documents(list(parts))

    await lock(session)
    doc = await session.get(Document, chunk.document_id, with_for_update=True)
    await session.refresh(chunk)
    facts = (
        await session.scalars(facts_of().execution_options(populate_existing=True))
    ).all()
    if (
        doc.status != DocumentStatus.READY
        or doc.pending
        or chunk.chunk_hash != digest
        or split_outdated(chunk.content, facts) != parts
    ):
        await session.rollback()
        return

    kept, held = parts
    hashes = [content_hash(text) for text in parts]
    outdated = DocumentChunk(
        document_id=chunk.document_id,
        content=held,
        embedding=vectors[1],
        page_no=chunk.page_no,
        section_path=chunk.section_path,
        chunk_index=chunk.chunk_index,
        chunk_hash=hashes[1],
        extra_metadata={**chunk.extra_metadata, "chunk_hash": hashes[1]},
    )
    session.add(outdated)
    await session.flush()
    chunk.content = kept
    chunk.embedding = vectors[0]
    chunk.chunk_hash = hashes[0]
    chunk.extra_metadata = {**chunk.extra_metadata, "chunk_hash": hashes[0]}
    text = _compact(kept)
    for fact in facts:
        # 依据在哪一段，事实就跟着哪一段
        if fact.state in STALE or not _evidence_in(fact, text):
            fact.chunk_id = outdated.id
    await session.commit()
