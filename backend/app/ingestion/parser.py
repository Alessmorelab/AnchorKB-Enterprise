"""PDF 按页记录证据框，表格、演示文稿和文本直接读取，其余格式使用 Docling。"""

import asyncio
import io
from pathlib import PurePath
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docling.document_converter import DocumentConverter
from langchain_core.documents import Document

from app.core.exceptions import AppException
from app.core.logging import get_logger
from app.ingestion import office

logger = get_logger(__name__)


class DocumentParseError(AppException):
    code = "document_parse_error"
    message = "文档解析失败"
    http_status = 400


_converter: "DocumentConverter | None" = None


def _get_converter() -> "DocumentConverter":
    """单例：DocumentConverter 内部会加载模型，初始化较重。

    macOS Apple Silicon 下显式使用 CPU，避免 Docling/Torch MPS 不支持 float64 导致 OCR 报错。
    """
    global _converter
    if _converter is None:
        from docling.datamodel.accelerator_options import (
            AcceleratorDevice,
            AcceleratorOptions,
        )
        from docling.datamodel.base_models import InputFormat
        from docling.datamodel.pipeline_options import PdfPipelineOptions
        from docling.document_converter import DocumentConverter, PdfFormatOption

        pdf_options = PdfPipelineOptions(
            accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU)
        )
        _converter = DocumentConverter(
            format_options={
                InputFormat.PDF: PdfFormatOption(pipeline_options=pdf_options)
            }
        )
    return _converter


def _convert_sync(filename: str, content: bytes) -> str:
    from docling.datamodel.base_models import DocumentStream

    source = DocumentStream(name=filename, stream=io.BytesIO(content))
    result = _get_converter().convert(source)
    return result.document.export_to_markdown()


async def parse(filename: str, content: bytes) -> list[Document]:
    """解析并转成 LangChain Document 列表。"""
    try:
        if content.startswith(b"%PDF-") or filename.lower().endswith(".pdf"):
            from app.ingestion.pdf import extract
            pages = await asyncio.to_thread(extract, filename, content)
            if not pages:
                raise DocumentParseError("PDF 中没有可提取的文字")
            return pages
        if PurePath(filename).suffix.lower() in office.SUPPORTED:
            documents = await asyncio.to_thread(office.extract, filename, content)
            if not documents:
                raise DocumentParseError("文件中没有可提取的文字")
            for document in documents:
                document.metadata["source"] = filename
            return documents
        markdown = await asyncio.to_thread(_convert_sync, filename, content)
    except AppException:
        raise
    except Exception as exc:
        # 具体原因写入日志。第三方库的英文报错对上传者没有帮助
        logger.exception("document parse failed: %s", filename)
        raise DocumentParseError("无法读取文件内容，文件可能已损坏或加密") from exc

    if not markdown.strip():
        raise DocumentParseError("解析结果为空，文档可能损坏或不受支持")

    return [
        Document(
            page_content=markdown,
            metadata={"source": filename},
        )
    ]
