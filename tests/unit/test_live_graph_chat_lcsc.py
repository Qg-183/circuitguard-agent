"""Tests for live-canvas review, AI schematic chat copilot, and LCSC BOM recommendations."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from circuitguard.knowledge.lcsc_catalog import recommend_lcsc_for_finding
from circuitguard.web.app import app

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_lcsc_recommendation_matching() -> None:
    rec_cap = recommend_lcsc_for_finding({
        "rule_id": "R01",
        "message": "电容 C1 施加电压约 12.00V，低于 1.5x 降额要求（需 ≥ 18.00V）",
        "fix": {"summary": "将 C1 耐压升级至 25V (22uF 25V)"},
    })
    assert rec_cap is not None
    assert rec_cap["lcsc_id"].startswith("C")
    assert "szlcsc.com" in rec_cap["url"]

    rec_res = recommend_lcsc_for_finding({
        "rule_id": "R09",
        "message": "Type-C CC1 缺少 5.1k 下拉电阻",
        "fix": {"summary": "添加 5.1k 下拉电阻"},
    })
    assert rec_res is not None
    assert rec_res["lcsc_id"] == "C23186"


def test_live_graph_review_and_bom_csv() -> None:
    client = TestClient(app)
    raw = json.loads((REPO_ROOT / "cases" / "case1_power_buck_charger" / "schematic.json").read_text(encoding="utf-8"))
    resp = client.post("/api/review-live-graph", json={"raw_schematic": raw, "enable_llm": False})
    assert resp.status_code == 200
    data = resp.json()
    assert data["mode"] == "live_eda_iframe"
    assert len(data["findings"]) == 3
    assert all("lcsc" in f for f in data["findings"])
    assert data["topology_svg"].startswith("<svg")

    # Verify upgraded BOM CSV includes LCSC columns
    csv_resp = client.get(data["csv_report_url"])
    assert csv_resp.status_code == 200
    assert "推荐立创料号(LCSC)" in csv_resp.text
    assert "szlcsc.com" in csv_resp.text


def test_chat_copilot_with_real_schematic() -> None:
    client = TestClient(app)
    target = str(REPO_ROOT / "cases" / "eprj3_real_power" / "cg-real-power.eprj3")
    resp = client.post(
        "/api/chat",
        json={
            "target": target,
            "question": "请帮我汇总立创基础库替料 BOM 清单，并说明 C1 为什么有风险？",
            "model": "__force_offline_fallback__",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert "C1" in data["answer"]
    assert "C5674" in data["answer"] or "C15850" in data["answer"]
