"""上传文件的类型判定与基本安全检查。"""

import io
import zipfile
from pathlib import PurePath

from app.core.exceptions import ValidationError

_OOXML = "application/vnd.openxmlformats-officedocument"
MIME_BY_SUFFIX: dict[str, str] = {
    ".pdf": "application/pdf",
    ".docx": f"{_OOXML}.wordprocessingml.document",
    ".xlsx": f"{_OOXML}.spreadsheetml.sheet",
    ".pptx": f"{_OOXML}.presentationml.presentation",
    ".csv": "text/csv",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".html": "text/html",
    ".htm": "text/html",
}
_SUFFIX_BY_MIME = {
    **{mime: suffix for suffix, mime in reversed(MIME_BY_SUFFIX.items())},
    "text/x-markdown": ".md",
    "application/xhtml+xml": ".html",
}
SUPPORTED_LABEL = "PDF、Word、Excel、PowerPoint、CSV、TXT、Markdown 和网页"
# 浏览器只能直接显示这些类型，其余一律作为附件下载
INLINE_MIMES = frozenset({"application/pdf", "text/plain", "text/markdown", "text/html"})

_LEGACY = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pptx", ".wps": ".docx", ".et": ".xlsx"}
# Office 文件的主文档，用于识别改了扩展名的文件
_OFFICE_ENTRY = {
    ".docx": "word/document.xml",
    ".xlsx": "xl/workbook.xml",
    ".pptx": "ppt/presentation.xml",
}
_MAX_UNPACKED = 512 * 1024 * 1024


def resolve(filename: str | None, content_type: str | None) -> tuple[str, str]:
    """返回 (MIME, 扩展名)。浏览器常把 .md 报成 octet-stream，因此以扩展名为准。"""
    suffix = PurePath(filename or "").suffix.lower()
    if suffix in MIME_BY_SUFFIX:
        return MIME_BY_SUFFIX[suffix], suffix
    if suffix in _LEGACY:
        raise ValidationError(
            f"暂不支持 {suffix} 格式，请用 Office 或 WPS 另存为 {_LEGACY[suffix]} 后上传"
        )
    mime = (content_type or "").split(";")[0].strip().lower()
    if not suffix and mime in _SUFFIX_BY_MIME:
        return mime, _SUFFIX_BY_MIME[mime]
    raise ValidationError(
        f"不支持的文件类型：{filename or '未命名文件'}。支持 {SUPPORTED_LABEL}"
    )


def inspect(suffix: str, content: bytes) -> None:
    """核对内容与扩展名，并在解压前拦截压缩炸弹。"""
    if suffix == ".pdf":
        # 规范允许文件头之前有少量其他字节
        if b"%PDF-" not in content[:1024]:
            raise ValidationError("文件内容不是 PDF，请检查扩展名")
        return
    entry = _OFFICE_ENTRY.get(suffix)
    if entry is None:
        if b"\x00" in content[:4096]:
            raise ValidationError("文件内容不是文本，请检查扩展名")
        return
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        raise ValidationError("文件已加密或是旧版格式，请取消密码并另存为新格式后上传")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            infos = archive.infolist()
    except zipfile.BadZipFile as exc:
        raise ValidationError("文件已损坏，或扩展名与内容不符") from exc
    if entry not in {i.filename for i in infos}:
        raise ValidationError("文件内容与扩展名不符")
    if sum(i.file_size for i in infos) > _MAX_UNPACKED:
        raise ValidationError("文件解压后过大，请拆分后上传")
