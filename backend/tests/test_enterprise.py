"""单元测试：逐句核验拆分、四档评测指标聚合与 PDF 表格重建。"""

from pathlib import Path
import io
from types import SimpleNamespace

import pytest
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle

from app.evaluation.dataset import DATASETS_DIR, load_dataset
from app.ingestion import pdf
from app.llm.answer_verifier import split_claims
from app.services.benchmark import aggregate


def test_split_claims_valid_and_out_of_range():
    chunks = [
        SimpleNamespace(content="会议室预约最长两小时。"),
        SimpleNamespace(content="设备借用最长七天。"),
    ]
    claims = split_claims("会议室预约最长为两小时[1]。设备借用最长七天。[2]", chunks)
    assert len(claims) == 2
    assert claims[0]["index"] == 1
    assert claims[0]["evidence"] == {"1": "会议室预约最长两小时。"}
    assert claims[1]["index"] == 2
    assert claims[1]["evidence"] == {"2": "设备借用最长七天。"}

    with pytest.raises(ValueError, match="缺少有效引用"):
        split_claims("这句话没有引用。", chunks)

    with pytest.raises(ValueError, match="缺少有效引用"):
        split_claims("引用越界[3]。", chunks)

    # 复杂企业法条回答：允许小标题/导语行与分号并列子句在句末统一标注引用
    structured = (
        "**一、试用期上限：**\n"
        "根据规定如下：\n"
        "- 不满一年不超过一个月；满一年不满三年不超过二个月[1]。\n"
        "- 设备借用最长七天[2]。"
    )
    structured_claims = split_claims(structured, chunks)
    assert len(structured_claims) == 2
    assert "1" in structured_claims[0]["evidence"]
    assert "2" in structured_claims[1]["evidence"]


def test_benchmark_aggregate_metrics():
    rows = [
        dict(
            recall=1.0,
            rr=1.0,
            accuracy=1,
            refusal=1,
            latency=100,
            tokens=500,
            cost=0.01,
            error=False,
        ),
        dict(
            recall=0.5,
            rr=0.5,
            accuracy=0,
            refusal=1,
            latency=200,
            tokens=700,
            cost=0.02,
            error=False,
        ),
        dict(
            recall=None,
            rr=None,
            accuracy=None,
            refusal=1,
            latency=400,
            tokens=300,
            cost=0.01,
            error=True,
        ),
    ]
    summary = aggregate(rows)
    assert summary["n"] == 3
    assert summary["recall"] == pytest.approx(0.75)
    assert summary["mrr"] == pytest.approx(0.75)
    assert summary["accuracy"] == pytest.approx(0.5)
    assert summary["refusal"] == pytest.approx(1.0)
    assert summary["p95"] == 400
    assert summary["errors"] == 1


def test_pdf_bordered_table_extraction():
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf)
    table = Table(
        [
            ["Service", "Owner", "Port"],
            ["Gateway", "Spruce", "8100"],
            ["Search", "Maple", "8200"],
        ]
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 1, colors.black),
            ]
        )
    )
    doc.build([table])
    records = pdf.extract("table.pdf", buf.getvalue())
    table_rows = [r for r in records if r.metadata.get("table")]
    assert len(table_rows) == 2
    assert "Service：Gateway" in table_rows[0].page_content
    assert "Owner：Spruce" in table_rows[0].page_content
    assert table_rows[0].metadata["section_path"] == "Service / Owner / Port"


def test_complex_crawled_dataset_integrity():
    cases = load_dataset("complex_crawled")
    assert len(cases) >= 30
    crawled_dir = Path(DATASETS_DIR) / "crawled_docs"
    assert crawled_dir.is_dir()
    if not any(p.name != "manifest.json" for p in crawled_dir.iterdir()):
        pytest.skip("尚未恢复可选的外部语料缓存")
    existing_files = {p.name for p in crawled_dir.iterdir() if p.is_file()}
    refusal_cases = [c for c in cases if c.should_refuse]
    multi_doc_cases = [c for c in cases if len(c.expected_document_names) >= 2]
    assert len(refusal_cases) >= 3
    assert len(multi_doc_cases) >= 5
    for case in cases:
        for doc_name in case.expected_document_names:
            assert doc_name in existing_files, f"缺失语料文件: {doc_name}"


def test_enterprise_standard_dataset_integrity():
    cases = load_dataset("enterprise_standard")
    assert len(cases) == 50
    ent_dir = Path(DATASETS_DIR) / "enterprise_docs"
    assert ent_dir.is_dir()
    if not any(p.name != "manifest.json" for p in ent_dir.iterdir()):
        pytest.skip("尚未恢复可选的外部语料缓存")
    existing_files = {p.name for p in ent_dir.iterdir() if p.is_file()}
    refusal_cases = [c for c in cases if c.should_refuse]
    multi_doc_cases = [c for c in cases if len(c.expected_document_names) >= 2]
    assert len(refusal_cases) == 5
    assert len(multi_doc_cases) >= 7
    exts = {
        Path(name).suffix.lower() for c in cases for name in c.expected_document_names
    }
    assert {".md", ".pdf", ".docx"}.issubset(exts)
    for case in cases:
        for doc_name in case.expected_document_names:
            assert doc_name in existing_files, f"缺失企业标准语料文件: {doc_name}"


def test_listed_company_dataset_integrity():
    cases = load_dataset("listed_company")
    assert len(cases) == 30
    listed_dir = Path(DATASETS_DIR) / "listed_company_docs"
    assert listed_dir.is_dir()
    existing_files = {p.name for p in listed_dir.iterdir() if p.is_file()}
    assert len([f for f in existing_files if f != "manifest.json"]) == 40
    refusal_cases = [c for c in cases if c.should_refuse]
    multi_doc_cases = [c for c in cases if len(c.expected_document_names) >= 2]
    assert len(refusal_cases) >= 3
    assert len(multi_doc_cases) >= 5
    exts = {
        Path(name).suffix.lower() for c in cases for name in c.expected_document_names
    }
    assert {".md", ".pdf", ".docx", ".html"}.issubset(exts)
    for case in cases:
        for doc_name in case.expected_document_names:
            assert doc_name in existing_files, f"缺失上市公司语料文件: {doc_name}"
