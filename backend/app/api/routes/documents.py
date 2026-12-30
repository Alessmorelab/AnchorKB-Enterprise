"""文档管理 API：上传、列表、详情、删除、重试、下载/预览、chunk 浏览、改权限标签、重新索引。

第 11 章接入认证与权限：
- 读接口（list / get / chunks / download）→ CurrentUser，按 permission_tags 过滤
- 写接口（upload / delete / retry / update tags / reindex）→ Editor
"""

import json
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import Manager, Editor, CurrentUser, DbSession, RateLimited
from app.api.schemas.documents import (
    DocumentChunkDetail,
    EvidenceRead,
    DocumentChunkListResponse,
    DocumentChunkRead,
    DocumentChunkStats,
    DocumentFormatValue,
    DocumentListResponse,
    DocumentPermissionTagsUpdate,
    DocumentRead,
    DocumentStatusValue,
    IngestionTaskRead,
)
from app.db.models import Document, DocumentStatus, IngestionTask
from app.ingestion.filetype import INLINE_MIMES, MIME_BY_SUFFIX, SUPPORTED_LABEL
from app.services import audit
from app.services.document_service import DocumentService
from app.services.permission_service import (
    compute_user_permission_tags,
    is_admin,
)

router = APIRouter(prefix="/documents", tags=["documents"])


def _viewer_tags(user) -> list[str] | None:  # type: ignore[no-untyped-def]
    """admin 视角传 None（service 内部转为不限）；普通用户传合并后的有效标签。"""
    return None if is_admin(user) else compute_user_permission_tags(user)


async def _to_document_read(
    document: Document, service: DocumentService
) -> DocumentRead:
    """组装 DocumentRead：附带 latest_task，前端轮询时直接展示任务进度卡片。"""
    return _document_read(document, await service.get_latest_task(document.id))


def _document_read(document: Document, latest: IngestionTask | None) -> DocumentRead:
    return DocumentRead.model_validate(
        {
            **{c.name: getattr(document, c.name) for c in document.__table__.columns},
            "latest_task": IngestionTaskRead.model_validate(latest)
            if latest is not None
            else None,
        }
    )


@router.post(
    "", response_model=DocumentRead, status_code=201, operation_id="uploadDocument"
)
async def upload_document(
    admin: Editor,
    _rate_limit: RateLimited,
    session: DbSession,
    file: UploadFile = File(
        ..., description=f"待上传文档，支持 {SUPPORTED_LABEL}"
    ),
    permission_tags: str | None = Form(
        default=None,
        description='JSON 数组字符串，例如 ["public","hr"]；空 / 不传视为公开',
    ),
) -> DocumentRead:
    """上传文档：写入 COS、落库后立即返回，解析与向量化由 Celery worker 异步执行。"""
    tags: list[str] = []
    if permission_tags:
        try:
            parsed = json.loads(permission_tags)
        except json.JSONDecodeError:
            # 直接当做单标签字符串吞下，提升使用容错
            parsed = [permission_tags]
        if isinstance(parsed, list):
            tags = [str(t) for t in parsed]

    service = DocumentService(session)
    document = await service.upload(
        file,
        created_by=admin.id,
        permission_tags=tags,
        viewer_tags=_viewer_tags(admin),
    )
    return await _to_document_read(document, service)


@router.get("", response_model=DocumentListResponse, operation_id="listDocuments")
async def list_documents(
    user: CurrentUser,
    session: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: DocumentStatusValue | None = Query(None, description="按文档状态筛选"),
    q: str | None = Query(None, max_length=200, description="按文档名搜索"),
    file_format: DocumentFormatValue | None = Query(
        None, alias="format", description="按文件格式筛选"
    ),
) -> DocumentListResponse:
    service = DocumentService(session)
    items, total = await service.list_documents(
        page,
        page_size,
        status=DocumentStatus(status) if status else None,
        name_query=q,
        file_format=file_format,
        permission_tags=_viewer_tags(user),
    )
    latest = await service.get_latest_tasks([d.id for d in items])
    return DocumentListResponse(
        items=[_document_read(d, latest.get(d.id)) for d in items],
        total=total,
        page=page,
        page_size=page_size,
        status_counts=await service.count_by_status(
            permission_tags=_viewer_tags(user)
        ),
    )


@router.get("/{document_id}", response_model=DocumentRead, operation_id="getDocument")
async def get_document(
    document_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> DocumentRead:
    service = DocumentService(session)
    document = await service.get(document_id, permission_tags=_viewer_tags(user))
    return await _to_document_read(document, service)


@router.delete("/{document_id}", status_code=204, operation_id="deleteDocument")
async def delete_document(
    actor: Manager,
    document_id: UUID,
    session: DbSession,
) -> Response:
    service = DocumentService(session)
    await service.get(document_id, permission_tags=_viewer_tags(actor))
    await service.delete(document_id)
    return Response(status_code=204)


@router.post(
    "/{document_id}/retry",
    response_model=DocumentRead,
    operation_id="retryDocument",
)
async def retry_document(
    actor: Editor,
    document_id: UUID,
    session: DbSession,
) -> DocumentRead:
    service = DocumentService(session)
    await service.get(document_id, permission_tags=_viewer_tags(actor))
    document = await service.retry(document_id)
    return await _to_document_read(document, service)


@router.post(
    "/{document_id}/reindex",
    response_model=DocumentRead,
    operation_id="reindexDocument",
)
async def reindex_document(
    actor: Editor,
    _rate_limit: RateLimited,
    document_id: UUID,
    session: DbSession,
    file: UploadFile = File(..., description="新版本文件（MIME 必须与原文档一致）"),
) -> DocumentRead:
    """上传新版本文件，触发按 chunk_hash 对齐的增量重建。"""
    service = DocumentService(session)
    await service.get(document_id, permission_tags=_viewer_tags(actor))
    document = await service.reindex(document_id, file)
    return await _to_document_read(document, service)


@router.patch(
    "/{document_id}/permission-tags",
    response_model=DocumentRead,
    operation_id="updateDocumentPermissionTags",
)
async def update_permission_tags(
    actor: Manager,
    document_id: UUID,
    session: DbSession,
    payload: DocumentPermissionTagsUpdate,
) -> DocumentRead:
    service = DocumentService(session)
    await service.get(document_id, permission_tags=_viewer_tags(actor))
    document = await service.update_permission_tags(
        document_id, payload.permission_tags
    )
    return await _to_document_read(document, service)


@router.get("/{document_id}/file", operation_id="downloadDocument")
async def download_document(
    user: CurrentUser,
    document_id: UUID,
    session: DbSession,
    download: int = Query(0, ge=0, le=1, description="1=强制下载, 0=尝试内联预览"),
) -> Response:
    """仅接受请求头中的凭证，避免令牌写入浏览历史和访问日志。"""
    service = DocumentService(session)
    document = await service.get(document_id, permission_tags=_viewer_tags(user))
    content = await service.file_service.download(document.cos_object_key)

    if download:
        audit.record(
            session,
            "document.download",
            target_id=document.id,
            target_name=document.name,
        )
        await session.commit()
    force_attachment = download == 1 or document.mime_type not in INLINE_MIMES
    disposition = "attachment" if force_attachment else "inline"
    # RFC 5987 编码非 ASCII 文件名，避免中文文件名报错
    filename_quoted = quote(document.name, safe="")

    return Response(
        content=content,
        media_type=document.mime_type,
        headers={
            "Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'",
            "Referrer-Policy": "no-referrer",
            "Content-Disposition": (
                f"{disposition}; filename*=UTF-8''{filename_quoted}"
            ),
        },
    )


@router.get(
    "/{document_id}/chunks",
    response_model=DocumentChunkListResponse,
    operation_id="listDocumentChunks",
)
async def list_document_chunks(
    document_id: UUID,
    user: CurrentUser,
    session: DbSession,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    full: bool = Query(False, description="返回片段全文，而不只是开头"),
) -> DocumentChunkListResponse:
    service = DocumentService(session)
    items, total, stats = await service.list_chunks(
        document_id, page, page_size, permission_tags=_viewer_tags(user)
    )
    return DocumentChunkListResponse(
        items=[DocumentChunkRead.from_orm_chunk(c, full) for c in items],
        total=total,
        page=page,
        page_size=page_size,
        stats=DocumentChunkStats(
            total=stats.total,
            avg_length=stats.avg_length,
            min_length=stats.min_length,
            max_length=stats.max_length,
        )
        if stats is not None
        else None,
    )


@router.get(
    "/{document_id}/chunks/{chunk_id}",
    response_model=DocumentChunkDetail,
    operation_id="getDocumentChunk",
)
async def get_document_chunk(
    document_id: UUID,
    chunk_id: UUID,
    user: CurrentUser,
    session: DbSession,
) -> DocumentChunkDetail:
    service = DocumentService(session)
    chunk = await service.get_chunk(
        document_id, chunk_id, permission_tags=_viewer_tags(user)
    )
    return DocumentChunkDetail.from_orm_chunk(chunk)


@router.get(
    "/{document_id}/chunks/{chunk_id}/evidence",
    operation_id="getEvidence",
    response_model=EvidenceRead,
)
async def evidence(
    document_id: UUID, chunk_id: UUID, user: CurrentUser, session: DbSession
) -> dict:
    """按当前切片重新定位。换版后复用的切片可能已经移到了另一页。"""
    import asyncio
    import base64
    from app.core.exceptions import NotFoundError
    from app.ingestion.pdf import render

    service = DocumentService(session)
    tags = _viewer_tags(user)
    doc = await service.get(document_id, permission_tags=tags)
    if doc.status != DocumentStatus.READY:
        raise NotFoundError("原文正在更新或已失效")
    chunk = await service.get_chunk(document_id, chunk_id, permission_tags=tags)
    result = dict(
        name=doc.name,
        version=doc.version,
        page=chunk.page_no,
        quote=chunk.content,
        boxes=chunk.extra_metadata.get("boxes", []),
        image=None,
        ocr=bool(chunk.extra_metadata.get("ocr")),
    )
    if doc.mime_type == "application/pdf" and chunk.page_no:
        data = await service.file_service.download(doc.cos_object_key)
        png = await asyncio.to_thread(render, data, chunk.page_no)
        result["image"] = base64.b64encode(png).decode()
    await session.refresh(doc)
    if doc.status != DocumentStatus.READY or doc.version != result["version"]:
        raise NotFoundError("原文已更新，请重新定位")
    await service.get(document_id, permission_tags=tags)
    return result


@router.get("/{document_id}/versions")
async def versions(document_id: UUID, user: CurrentUser, session: DbSession):
    doc = await DocumentService(session).get(
        document_id, permission_tags=_viewer_tags(user)
    )
    return {
        "current": doc.version,
        "pending": bool(doc.pending),
        "items": [
            {k: v[k] for k in ("version", "name", "size", "file_hash")}
            for v in doc.versions
        ],
    }


@router.post("/{document_id}/versions/{number}/restore")
async def restore(document_id: UUID, number: int, user: Manager, session: DbSession):
    from app.core.exceptions import ConflictError

    service = DocumentService(session)
    doc = await service.get(document_id, permission_tags=_viewer_tags(user))
    version = next((v for v in doc.versions if v["version"] == number), None)
    if not version or version["file_hash"] == doc.file_hash:
        raise ConflictError("版本不存在或与当前版本相同")
    await service.stage(doc, version)
    return {"scheduled": True}


class ChunkPatchRequest(BaseModel):
    content: str = Field(min_length=1, max_length=12000)
    section_path: str | None = Field(default=None, max_length=900)


class ImportUrlRequest(BaseModel):
    url: str = Field(min_length=8, max_length=2000)
    filename: str | None = Field(default=None, max_length=200)
    permission_tags: list[str] = Field(default_factory=list)


@router.patch(
    "/{document_id}/chunks/{chunk_id}",
    response_model=DocumentChunkDetail,
    operation_id="updateDocumentChunk",
)
async def update_document_chunk(
    document_id: UUID,
    chunk_id: UUID,
    payload: ChunkPatchRequest,
    user: Editor,
    _rate_limit: RateLimited,
    session: DbSession,
) -> DocumentChunkDetail:
    """在线微调切片正文，同步重算向量与图谱事实（全文索引由数据库自动维护）。"""
    chunk = await DocumentService(session).update_chunk(
        document_id,
        chunk_id,
        content=payload.content,
        section_path=payload.section_path,
        permission_tags=_viewer_tags(user),
    )
    return DocumentChunkDetail.from_orm_chunk(chunk)


@router.delete(
    "/{document_id}/chunks/{chunk_id}",
    status_code=204,
    operation_id="deleteDocumentChunk",
)
async def delete_document_chunk(
    document_id: UUID,
    chunk_id: UUID,
    user: Editor,
    session: DbSession,
) -> Response:
    """删除低质量/空白切片，关联的图谱事实随外键级联清除。"""
    await DocumentService(session).delete_chunk(
        document_id, chunk_id, permission_tags=_viewer_tags(user)
    )
    return Response(status_code=204)


@router.post(
    "/import-url",
    response_model=DocumentRead,
    status_code=201,
    operation_id="importDocumentFromUrl",
)
async def import_document_from_url(
    payload: ImportUrlRequest,
    user: Editor,
    _rate_limit: RateLimited,
    session: DbSession,
) -> DocumentRead:
    """外部数据源连接器：安全抓取公网 Markdown / HTML / PDF 文档并入库编译。"""
    import io
    from pathlib import PurePosixPath
    from urllib.parse import urlparse

    from starlette.datastructures import Headers
    from starlette.datastructures import UploadFile as StarletteUploadFile

    from app.services.url_import import fetch_public_file

    # 下载期间不占用数据库连接
    await session.commit()
    fetched = await fetch_public_file(payload.url)
    data, ctype = fetched.data, fetched.content_type
    raw_name = (payload.filename or "").strip()
    if not raw_name:
        tail = PurePosixPath(urlparse(fetched.url).path).name
        raw_name = tail or "remote-doc"
    if PurePosixPath(raw_name).suffix.lower() not in MIME_BY_SUFFIX:
        if "pdf" in ctype:
            raw_name += ".pdf"
        elif "markdown" in ctype or "text/plain" in ctype:
            raw_name += ".md"
        else:
            raw_name += ".html"
    upload = StarletteUploadFile(
        file=io.BytesIO(data),
        filename=raw_name,
        headers=Headers({"content-type": ctype}),
    )
    service = DocumentService(session)
    document = await service.upload(
        upload,
        created_by=user.id,
        permission_tags=[str(t) for t in payload.permission_tags],
        viewer_tags=_viewer_tags(user),
    )
    return await _to_document_read(document, service)
