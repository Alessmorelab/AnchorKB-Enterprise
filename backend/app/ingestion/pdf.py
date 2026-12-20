"""PDFium 统一提取和渲染坐标系。左上角为原点，页面旋转和裁剪交给 PDFium。"""

import io
import threading

import pypdfium2 as pdf
from langchain_core.documents import Document

from app.core.config import settings

# PDFium 同一进程中不支持并行调用。
_lock = threading.Lock()


def _rect(conv, box):
    x, y, r, b = box
    a, c = conv.to_bitmap(x, y)
    d, e = conv.to_bitmap(r, b)
    return [
        min(1, max(0, v / 10000)) for v in (min(a, d), min(c, e), max(a, d), max(c, e))
    ]


def _lines(page, filename, number):
    text = page.get_textpage()
    conv = pdf.PdfPosConv(page, (0, 0, 10000, 10000, 0))
    n = text.count_chars()
    start = 0
    chars = []
    for i in range(n):
        code = pdf.raw.FPDFText_GetUnicode(text, i)
        if code and not 0xD800 <= code <= 0xDFFF:
            chars.append(chr(code))
        # 以句子为定位单位，跨行文字保留多个矩形。
        if (
            code not in (10, 0x3002, 0xFF01, 0xFF1F, 0xFF1B)
            and i + 1 < n
            and i - start + 1 < settings.chunk_size
        ):
            continue
        value = "".join(chars).strip()
        if value:
            count = text.count_rects(start, i - start + 1)
            boxes = [_rect(conv, text.get_rect(j)) for j in range(count)]
            boxes = [b for b in boxes if b[0] < b[2] and b[1] < b[3]]
            yield Document(
                page_content=value,
                metadata=dict(source=filename, page_no=number, boxes=boxes),
            )
        start = i + 1
        chars = []


def extract(filename: str, data: bytes) -> list[Document]:
    result = []
    missing = []
    with _lock, pdf.PdfDocument(data) as doc:
        for index in range(len(doc)):
            page = doc[index]
            rows = list(_lines(page, filename, index + 1))
            blank = not rows and next(page.get_objects(), None) is None
            page.close()
            if not rows and not blank:
                missing.append(index + 1)
            result.extend(rows)
    # 仅对无文本页调用多模态 VLM 识图或原有 Docling OCR。
    if missing:
        from docling.datamodel.base_models import DocumentStream
        from app.ingestion.parser import _get_converter

        for number in missing:
            vision_text = _vision_extract_page(data, number)
            if vision_text:
                result.append(
                    Document(
                        page_content=vision_text,
                        metadata=dict(
                            source=filename,
                            page_no=number,
                            section_path=f"第 {number} 页 · 视觉多模态解析",
                            boxes=[[0.04, 0.04, 0.96, 0.96]],
                            ocr=True,
                            vision=True,
                        ),
                    )
                )
                continue
            try:
                source = DocumentStream(name=filename, stream=io.BytesIO(data))
                parsed = (
                    _get_converter()
                    .convert(source, page_range=(number, number))
                    .document
                )
            except Exception as exc:
                raise ValueError(
                    f"PDF 第 {number} 页 OCR 失败，原版本保持不变"
                ) from exc
            for item, _ in parsed.iterate_items():
                value = getattr(item, "text", "")
                if not value and hasattr(item, "export_to_markdown"):
                    value = item.export_to_markdown(doc=parsed)
                if not value or not item.prov:
                    continue
                boxes = []
                for prov in item.prov:
                    size = parsed.pages[prov.page_no].size
                    b = prov.bbox.to_top_left_origin(page_height=size.height)
                    boxes.append(
                        [
                            max(0, b.l / size.width),
                            max(0, b.t / size.height),
                            min(1, b.r / size.width),
                            min(1, b.b / size.height),
                        ]
                    )
                result.append(
                    Document(
                        page_content=value,
                        metadata=dict(
                            source=filename, page_no=number, boxes=boxes, ocr=True
                        ),
                    )
                )
    try:
        result = _tables(data, filename, result)
    except Exception:
        import logging

        logging.getLogger(__name__).warning("表格识别失败，沿用文字层", exc_info=True)
    ordered = sorted(
        result,
        key=lambda item: (
            item.metadata["page_no"],
            (item.metadata.get("boxes") or [[0, 0]])[0][1],
        ),
    )
    return _merge_page_lines(ordered)


def _merge_page_lines(items: list[Document]) -> list[Document]:
    """把同页连续普通文本行合并至接近 chunk_size，避免英文/双栏 PDF 碎成几十字符的行片段。

    表格行与 OCR 块保持独立，合并后的文本保留全部行级归一化边界框用于原页高亮。
    """
    merged: list[Document] = []
    for item in items:
        is_atomic = bool(item.metadata.get("table") or item.metadata.get("ocr"))
        if (
            not is_atomic
            and merged
            and not (merged[-1].metadata.get("table") or merged[-1].metadata.get("ocr"))
            and merged[-1].metadata.get("page_no") == item.metadata.get("page_no")
            and len(merged[-1].page_content) + 1 + len(item.page_content)
            <= settings.chunk_size
        ):
            prev = merged[-1]
            prev.page_content = f"{prev.page_content}\n{item.page_content}"
            prev.metadata["boxes"] = [
                *prev.metadata.get("boxes", []),
                *item.metadata.get("boxes", []),
            ]
        else:
            merged.append(
                Document(
                    page_content=item.page_content,
                    metadata={
                        **item.metadata,
                        "boxes": list(item.metadata.get("boxes", [])),
                    },
                )
            )
    return merged


def _vision_extract_page(data: bytes, number: int) -> str | None:
    """可选视觉多模态解析（如 qwen-vl-plus）：抽取扫描页、柱状图与架构图中的文字和数字。"""
    if (
        settings.local_mode
        or not settings.vision_model
        or not settings.chat_api_key
    ):
        return None
    import base64
    import logging
    import httpx

    try:
        png = render(data, number)
        b64 = base64.b64encode(png).decode("ascii")
        url = settings.chat_base_url.rstrip("/") + "/chat/completions"
        payload = {
            "model": settings.vision_model,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": "请完整、忠实地提取这一页企业文档或图表中的所有文字、表格数据、指标数值与架构节点关系，使用简洁的中文 Markdown 输出，不要编造未出现的内容。",
                        },
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{b64}"},
                        },
                    ],
                }
            ],
        }
        headers = {"Authorization": f"Bearer {settings.chat_api_key}"}
        with httpx.Client(timeout=45.0, trust_env=False) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            body = resp.json()
        text = (
            body.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
            .strip()
        )
        return text or None
    except Exception:
        logging.getLogger(__name__).warning(
            "PDF 第 %d 页 VLM 多模态解析失败，回退 Docling OCR", number, exc_info=True
        )
        return None


def render(data: bytes, number: int) -> bytes:
    with _lock, pdf.PdfDocument(data) as doc:
        page = doc[number - 1]
        bitmap = page.render(scale=1800 / max(page.get_size()))
        output = io.BytesIO()
        bitmap.to_pil().save(output, format="PNG")
        bitmap.close()
        page.close()
        return output.getvalue()


def _tables(data, filename, lines):
    """对有边框的表按表头重建行；保留每行框，并去掉重叠的碎片文字。"""
    import pdfplumber

    with pdfplumber.open(io.BytesIO(data)) as pdf_file:
        for number, page in enumerate(pdf_file.pages, 1):
            if page.rotation:
                continue
            for table in page.find_tables():
                cells = table.extract()
                if len(cells) < 2 or len(cells[0]) < 2:
                    continue

                def clean(v):
                    return " ".join((v or "").split())

                headers = [clean(col) or f"列{i + 1}" for i, col in enumerate(cells[0])]
                left, top, right, bottom = table.bbox
                rows = []
                previous = [""] * len(headers)
                for row, values in zip(table.rows[1:], cells[1:]):
                    values = [
                        previous[i] if v is None else clean(v)
                        for i, v in enumerate(values)
                    ]
                    previous = values
                    if not any(values):
                        continue
                    box = row.bbox
                    rows.append(
                        Document(
                            page_content="；".join(
                                f"{k}：{v}" for k, v in zip(headers, values) if v
                            ),
                            metadata=dict(
                                source=filename,
                                page_no=number,
                                section_path=" / ".join(headers)[:900],
                                boxes=[
                                    [
                                        box[0] / page.width,
                                        box[1] / page.height,
                                        box[2] / page.width,
                                        box[3] / page.height,
                                    ]
                                ],
                                table=True,
                            ),
                        )
                    )
                if not rows:
                    continue

                def inside(line):
                    boxes = line.metadata.get("boxes", [])
                    return (
                        line.metadata["page_no"] == number
                        and boxes
                        and all(
                            left <= (a + c) * page.width / 2 <= right
                            and top <= (b + d) * page.height / 2 <= bottom
                            for a, b, c, d in boxes
                        )
                    )

                lines = [line for line in lines if not inside(line)] + rows
    return lines
