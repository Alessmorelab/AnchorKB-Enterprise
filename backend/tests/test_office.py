"""表格、演示文稿与文本解析，以及上传文件的安全检查。"""

import io
import zipfile
from datetime import datetime

import pytest
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from app.core.exceptions import ValidationError
from app.ingestion import filetype, office, parser, splitter


def _xlsx(build) -> bytes:
    book = Workbook()
    build(book)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


@pytest.mark.asyncio
async def test_spreadsheet_rows_carry_their_headers():
    def build(book):
        sheet = book.active
        sheet.title = "报销标准"
        sheet.append(["2026 年差旅标准"])
        sheet.append([])
        sheet.append(["城市", "住宿上限", None, "生效日期"])
        for i in range(60):
            sheet.append([f"城市{i}", 500.0 + i, "含税", datetime(2026, 1, 1)])
        hidden = book.create_sheet("草稿")
        hidden.append(["不应出现"])
        hidden.sheet_state = "hidden"

    documents = await parser.parse("标准.xlsx", _xlsx(build))
    chunks = splitter.split(documents)
    assert len(chunks) > 3
    joined = "\n".join(c.page_content for c in chunks)
    assert "不应出现" not in joined
    # 切到任何位置，每行都保留列名
    last = next(c for c in chunks if "城市59" in c.page_content)
    assert "城市：城市59；住宿上限：559；第 3 列：含税；生效日期：2026-01-01" in (
        last.page_content
    )
    assert "00:00:00" not in joined
    assert {c.metadata["section_path"] for c in chunks} == {"报销标准：2026 年差旅标准"}


@pytest.mark.asyncio
async def test_csv_and_text_in_gbk():
    data = "姓名;部门\n陈立;信息部\n".encode("gb18030")
    [document] = await parser.parse("人员.csv", data)
    assert "姓名：陈立；部门：信息部" in document.page_content
    [document] = await parser.parse("说明.txt", "报销须知".encode("gb18030"))
    assert document.page_content == "报销须知"


def test_spreadsheet_row_limit(monkeypatch):
    monkeypatch.setattr(office, "MAX_ROWS", 3)
    rows = "a,b\n" + "1,2\n" * 4
    with pytest.raises(ValidationError, match="超过 3 行"):
        office.extract("大表.csv", rows.encode())


@pytest.mark.asyncio
async def test_slides_keep_page_numbers():
    deck = Presentation()
    first = deck.slides.add_slide(deck.slide_layouts[1])
    first.shapes.title.text = "入职流程"
    first.placeholders[1].text = "第一天领取工牌"
    first.notes_slide.notes_text_frame.text = "提醒带身份证"
    deck.slides.add_slide(deck.slide_layouts[6])  # 空白页
    third = deck.slides.add_slide(deck.slide_layouts[6])
    table = third.shapes.add_table(2, 2, Inches(1), Inches(1), Inches(4), Inches(1)).table
    for (r, c), text in {(0, 0): "部门", (0, 1): "电话", (1, 0): "行政", (1, 1): "8001"}.items():
        table.cell(r, c).text = text
    out = io.BytesIO()
    deck.save(out)
    chunks = splitter.split(await parser.parse("入职.pptx", out.getvalue()))
    assert [c.metadata["page_no"] for c in chunks] == [1, 3]
    assert chunks[0].metadata["section_path"] == "入职流程"
    assert "备注：提醒带身份证" in chunks[0].page_content
    assert "部门：行政；电话：8001" in chunks[1].page_content


@pytest.mark.asyncio
async def test_broken_file_gives_readable_error():
    with pytest.raises(parser.DocumentParseError, match="已损坏或加密") as error:
        await parser.parse("坏.xlsx", b"PK\x03\x04 broken")
    assert "zip" not in error.value.message.lower()


def _zip(**files) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in files.items():
            archive.writestr(name.replace("__", "/"), data)
    return out.getvalue()


@pytest.mark.parametrize(
    "suffix, content, message",
    [
        (".pdf", b"<html>", "不是 PDF"),
        (".md", b"\x00\x01binary", "不是文本"),
        (".xlsx", b"not a zip", "损坏"),
        (".xlsx", _zip(**{"word__document.xml": "x"}), "不符"),
        (".docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "加密"),
    ],
)
def test_content_must_match_extension(suffix, content, message):
    with pytest.raises(ValidationError, match=message):
        filetype.inspect(suffix, content)


def test_zip_bomb_is_rejected(monkeypatch):
    monkeypatch.setattr(filetype, "_MAX_UNPACKED", 1024)
    bomb = _zip(**{"xl__workbook.xml": b"0" * 100_000})
    assert len(bomb) < 1024
    with pytest.raises(ValidationError, match="过大"):
        filetype.inspect(".xlsx", bomb)


def test_legacy_formats_explain_what_to_do():
    with pytest.raises(ValidationError, match="另存为 .xlsx"):
        filetype.resolve("旧表.XLS", "application/vnd.ms-excel")
    assert filetype.resolve("a.MD", "application/octet-stream") == ("text/markdown", ".md")
    with pytest.raises(ValidationError):
        filetype.resolve("setup.exe", "text/html")
