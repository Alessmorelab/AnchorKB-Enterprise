"""PDF 按页记录证据框，Markdown 直接解码，其余格式使用 Docling。"""

import asyncio
import io

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from docling.document_converter import DocumentConverter
from langchain_core.documents import Document

from app.core.exceptions import AppException
from app.core.logging import get_logger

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
    if filename.lower().endswith((".md", ".markdown")):
        return content.decode("utf-8-sig")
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
                raise ValueError("PDF 没有可提取的内容")
            return pages
        markdown = await asyncio.to_thread(_convert_sync, filename, content)
    except Exception as exc:
        logger.exception("docling parse failed: %s", filename)
        raise DocumentParseError(f"Docling 解析失败：{exc}") from exc

    if not markdown.strip():
        raise DocumentParseError("解析结果为空，文档可能损坏或不受支持")

    return [
        Document(
            page_content=markdown,
            metadata={"source": filename},
        )
    ]
