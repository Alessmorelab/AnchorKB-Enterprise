"""离线验证结构化模型协议、冲突日期和 PDF 坐标。"""

import io
import json
from types import SimpleNamespace

import httpx
import pytest
from langchain_openai import ChatOpenAI
from PIL import Image, ImageOps
from reportlab.pdfgen.canvas import Canvas

from app.ingestion import knowledge, pdf
from app.services import wiki


@pytest.mark.asyncio
async def test_model_contract(monkeypatch):
    """走真实 LangChain 解析器，HTTP 层使用内存响应，禁止依赖模型密钥。"""
    source = "星桥系统依赖潮汐网关。"
    valid = dict(
        subject="星桥系统",
        relation="依赖",
        target="潮汐网关",
        summary=source,
        effective=None,
    )
    calls = []

    def respond(request):
        body = json.loads(request.content)
        name = body["tools"][0]["function"]["name"]
        calls.append(name)
        payload = (
            {"facts": [valid, {**valid, "target": "无依据的服务"}]}
            if name == "Extraction"
            else {"paragraphs": [{"text": source, "sources": [1]}]}
        )
        tool = dict(
            type="function",
            id="call_1",
            function=dict(name=name, arguments=json.dumps(payload)),
        )
        return httpx.Response(
            200,
            json=dict(
                id="chatcmpl-test",
                model="test",
                created=1,
                object="chat.completion",
                choices=[
                    dict(
                        index=0,
                        finish_reason="tool_calls",
                        message=dict(role="assistant", content=None, tool_calls=[tool]),
                    )
                ],
            ),
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
        model = ChatOpenAI(
            model="test",
            api_key="unused",
            base_url="http://localhost/v1",
            http_async_client=http,
            max_retries=0,
        )
        for module in (knowledge, wiki):
            monkeypatch.setattr(module, "get_chat_model", lambda: model)
            monkeypatch.setattr(
                module,
                "settings",
                SimpleNamespace(local_mode=False, chat_api_key="unused"),
            )
        method, claims = await knowledge.extract(source, "sample.md")
        assert method == "llm" and len(claims) == 1
        article, method = await wiki.synthesize(
            "星桥系统", [(claims[0], SimpleNamespace(content=source), None)]
        )
        assert method == "llm" and article.paragraphs[0].sources == [1]
        assert calls == ["Extraction", "Article"]


def test_effective_date():
    claim = next(knowledge.rules("2026-11-01 起，潮汐网关由远山团队维护。", "调整.md"))
    assert (claim.subject, claim.relation, claim.target) == (
        "潮汐网关",
        "维护团队",
        "远山团队",
    )
    assert claim.effective.isoformat() == "2026-11-01"


@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_rotated_page(rotation):
    data = io.BytesIO()
    c = Canvas(data, pagesize=(600, 800))
    c.setPageRotation(rotation)
    c.drawString(78, 320, "Graph test")
    c.showPage()
    c.showPage()
    c.save()
    records = pdf.extract("rot.pdf", data.getvalue())
    assert len(records) == 1
    page = Image.open(io.BytesIO(pdf.render(data.getvalue(), 1))).convert("L")
    x, y, r, b = records[0].metadata["boxes"][0]
    actual = ImageOps.invert(page).getbbox()
    expected = (x * page.width, y * page.height, r * page.width, b * page.height)
    assert actual == pytest.approx(expected, abs=5)


@pytest.mark.asyncio
async def test_document_header_fields_are_not_facts(monkeypatch):
    """每份制度都有编号和生效日期，当成事实会让无关的文件互相冲突。"""
    text = "文档编号：甲-001 生效日期：2026-01-01 列7：250\n云梯系统由甲组维护。"

    def claim(subject, target):
        return knowledge.Claim(
            subject=subject, relation="为", target=target, summary=text
        )

    async def ainvoke(_):
        return knowledge.Extraction(
            facts=[
                claim("文档编号", "甲-001"),
                claim("生效日期", "2026-01-01"),
                claim("列7", "250"),
                claim("云梯系统", "甲组"),
            ]
        )

    model = SimpleNamespace(
        with_structured_output=lambda *_, **__: SimpleNamespace(ainvoke=ainvoke)
    )
    monkeypatch.setattr(knowledge, "get_chat_model", lambda: model)
    monkeypatch.setattr(knowledge.settings, "local_mode", False)
    monkeypatch.setattr(knowledge.settings, "chat_api_key", "unit-test-only")
    method, claims = await knowledge.extract(text, "制度.md")
    assert method == "llm"
    assert [(c.subject, c.target) for c in claims] == [("云梯系统", "甲组")]
