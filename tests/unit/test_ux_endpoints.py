"""Unit tests for real-world UX endpoints: discover-local, drag-drop upload, and board health score."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from circuitguard.web.app import _compute_health_score, app as web_app


def test_health_score_tiers():
    assert _compute_health_score([])["score"] == 100
    assert _compute_health_score([])["level"] == "perfect"
    d = _compute_health_score([{"severity": "致命"}, {"severity": "错误"}])
    assert d["score"] == 55 and d["level"] == "danger"


def test_discover_local_and_drag_drop_upload():
    client = TestClient(web_app)
    r_loc = client.get("/api/discover-local")
    assert r_loc.status_code == 200
    assert isinstance(r_loc.json(), list)

    sample = Path("cases/case0_clean_control/schematic.json").read_bytes()
    r_up = client.post(
        "/api/upload",
        files={"file": ("my_board_test.json", sample, "application/json")},
    )
    assert r_up.status_code == 200
    up_path = r_up.json()["path"]
    assert Path(up_path).exists()

    # Run review on uploaded file and verify health score == 100
    r_run = client.post("/api/run", json={"target": up_path, "auto_fix": False, "enable_llm": False})
    assert r_run.status_code == 200
    assert r_run.json()["health"]["score"] == 100


def test_eda_guide_route_and_approval_modal_reasons():
    client = TestClient(web_app)
    routes = {r.path for r in web_app.routes}
    assert "/api/eda-guide" in routes
    assert "/api/sync-eda-canvas" in routes

    html = client.get("/").text
    assert 'id="fixConfirmModal"' in html
    assert 'id="minWinBtn"' in html
    assert "/api/window-state" in routes
    assert "修改理由" in html
    assert "审核通过 · 自动在嘉立创中修复" in html
    assert "grid-template-columns: repeat(2, minmax(0, 1fr))" in html
