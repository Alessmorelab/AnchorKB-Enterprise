"""Excel、CSV、PowerPoint 与纯文本解析。

表格逐行展开为“列名：值”。切片只会截取表格的一部分，每行自带列名才能被检索到，
也不会让模型面对一串不知含义的数字。演示文稿按页切分，引用可以指回具体页。
"""

import csv
import io
import re
from collections.abc import Iterable
from pathlib import PurePath

from langchain_core.documents import Document

from app.core.exceptions import ValidationError

MAX_ROWS = 20_000
MAX_COLUMNS = 200

SPREADSHEETS = frozenset({".xlsx", ".csv"})
SUPPORTED = SPREADSHEETS | {".pptx", ".txt", ".md", ".markdown"}


def decode(content: bytes) -> str:
    """Windows 上另存的 CSV、TXT 常为 GBK 编码。"""
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValidationError("无法识别文件编码，请另存为 UTF-8 后重试")


def _text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if hasattr(value, "hour") and hasattr(value, "year"):
        # 只有日期的单元格读出来也带零点，去掉以免干扰检索
        value = value.isoformat(sep=" ").removesuffix(" 00:00:00")
    return re.sub(r"\s+", " ", str(value)).strip()


def _table(name: str, rows: Iterable[Iterable[object]]) -> Document | None:
    header: list[str] = []
    title = ""
    lines: list[str] = []
    for row in rows:
        cells = [_text(v) for v in list(row)[:MAX_COLUMNS]]
        filled = [c for c in cells if c]
        if not filled:
            continue
        if not header:
            # 首行只有一个单元格时通常是表名，真正的表头在下一行
            if len(filled) == 1 and not title:
                title = filled[0]
                continue
            header = [c or f"第 {i} 列" for i, c in enumerate(cells, 1)]
            continue
        if len(lines) >= MAX_ROWS:
            raise ValidationError(
                f"“{name}”超过 {MAX_ROWS} 行，请拆分后上传，或只保留需要问答的内容"
            )
        lines.append(
            "；".join(
                f"{header[i] if i < len(header) else f'第 {i + 1} 列'}：{c}"
                for i, c in enumerate(cells)
                if c
            )
        )
    if not lines:
        # 只有一行内容，没有数据行，按普通文字保留
        text = "，".join([t for t in (title, *header) if t])
        if not text:
            return None
        return Document(page_content=text, metadata={"section_path": name})
    label = f"{name}：{title}" if title else name
    return Document(
        page_content=f"{label}\n\n" + "\n".join(lines),
        metadata={"section_path": label[:900]},
    )


def _xlsx(content: bytes) -> list[Document]:
    from openpyxl import load_workbook

    # data_only 读取公式的计算结果，而不是公式本身
    book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        tables = [
            _table(sheet.title, sheet.iter_rows(values_only=True))
            for sheet in book.worksheets
            if sheet.sheet_state == "visible"
        ]
    finally:
        book.close()
    return [t for t in tables if t]


def _csv(name: str, content: bytes) -> list[Document]:
    text = decode(content)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    table = _table(PurePath(name).stem, csv.reader(io.StringIO(text), dialect))
    return [table] if table else []


def _shape_text(shapes) -> list[str]:
    parts: list[str] = []
    for shape in shapes:
        if shape.shape_type == 6:  # 组合形状，内容在子形状中
            parts += _shape_text(shape.shapes)
        elif shape.has_text_frame:
            parts += [t for p in shape.text_frame.paragraphs if (t := _text(p.text))]
        elif getattr(shape, "has_table", False) and shape.has_table:
            table = _table("", ([c.text for c in row.cells] for row in shape.table.rows))
            if table:
                parts.append(table.page_content.lstrip("\n"))
    return parts


def _pptx(content: bytes) -> list[Document]:
    from pptx import Presentation

    slides = []
    for number, slide in enumerate(Presentation(io.BytesIO(content)).slides, 1):
        parts = _shape_text(slide.shapes)
        if slide.has_notes_slide:
            notes = _text(slide.notes_slide.notes_text_frame.text)
            if notes:
                parts.append(f"备注：{notes}")
        if not parts:
            continue
        title = slide.shapes.title
        heading = _text(title.text) if title is not None else ""
        slides.append(
            Document(
                page_content="\n".join(parts),
                metadata={"page_no": number, "section_path": heading[:900] or None},
            )
        )
    return slides


def extract(name: str, content: bytes) -> list[Document]:
    suffix = PurePath(name).suffix.lower()
    if suffix == ".xlsx":
        return _xlsx(content)
    if suffix == ".csv":
        return _csv(name, content)
    if suffix == ".pptx":
        return _pptx(content)
    text = decode(content)
    return [Document(page_content=text, metadata={})] if text.strip() else []
