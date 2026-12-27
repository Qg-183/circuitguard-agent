"""Unit tests for LLM adapter JSON extraction and evidence enforcement."""

from unittest.mock import MagicMock

from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.llm.adapter import LlmResponse, extract_json_payload
from circuitguard.review.finding import Severity
from circuitguard.review.llm_review import run_llm_semantic_review


def test_extract_json_payload_fenced():
    txt = 'Here is the result:\n```json\n[{"title": "TX/RX未交叉"}]\n```'
    assert extract_json_payload(txt) == [{"title": "TX/RX未交叉"}]


def test_llm_review_downgrades_findings_without_evidence():
    graph = build_graph_from_raw({"project": {"name": "demo"}, "schematics": []})
    mock_adapter = MagicMock()
    mock_adapter.chat_json.return_value = LlmResponse(
        ok=True,
        parsed_json=[
            {
                "title": "CH340 V3引脚接法错误",
                "severity": "致命",
                "designator": "U3",
                "pin": "V3",
                "net": "5V",
                "message": "5V供电时V3应接0.1uF电容到地而非直连5V",
                "quote": "CH340 datasheet p.5: 5V供电时V3接退耦电容",
                "confidence": 0.92,
            },
            {
                "title": "无证据猜测",
                "severity": "致命",
                "designator": "U9",
                "message": "感觉不对",
                "quote": "",
                "confidence": 0.95,
            },
        ],
    )
    findings, _ = run_llm_semantic_review(graph, [], mock_adapter)
    assert len(findings) == 2
    assert findings[0].severity == Severity.CRITICAL
    assert findings[0].confidence == 0.92
    # Second finding has no quote -> downgraded to INFO & confidence <= 0.5
    assert findings[1].severity == Severity.INFO
    assert findings[1].confidence <= 0.5
