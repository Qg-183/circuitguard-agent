"""Tests for JLCEDA Pro embedded panel (.eext), compact embed mode, and CORS."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from circuitguard.web.app import app

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_health_and_cors_headers() -> None:
    client = TestClient(app)
    resp = client.get("/api/health", headers={"Origin": "https://pro.lceda.cn"})
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert resp.headers.get("access-control-allow-origin") == "*"
    assert resp.headers.get("x-frame-options") is None


def test_index_supports_embed_mode() -> None:
    client = TestClient(app)
    resp = client.get("/?embed=1")
    assert resp.status_code == 200
    assert "body.embed" in resp.text
    assert "get('embed') === '1'" in resp.text


def test_eext_package_integrity() -> None:
    eext_path = REPO_ROOT / "extensions" / "circuitguard-panel.eext"
    assert eext_path.exists(), "extensions/circuitguard-panel.eext should be built"

    with zipfile.ZipFile(eext_path, "r") as zf:
        names = set(zf.namelist())
        assert {"extension.json", "dist/index.js", "iframe/index.html", "images/logo.png"}.issubset(names)

        manifest = json.loads(zf.read("extension.json").decode("utf-8"))
        assert manifest["name"] == "circuitguard-panel"
        assert manifest["entry"] == "./dist/index"
        assert "sch" in manifest["headerMenus"]
        assert any(
            item.get("registerFn") == "openPanel"
            for menu in manifest["headerMenus"]["sch"]
            for item in menu.get("menuItems", [])
        )

        entry_js = zf.read("dist/index.js").decode("utf-8")
        assert "edaEsbuildExportName" in entry_js
        assert "eda.sys_IFrame.openIFrame" in entry_js

        iframe_html = zf.read("iframe/index.html").decode("utf-8")
        assert "/?embed=1" in iframe_html
        assert "/api/health" in iframe_html
        assert "cg:apply-fixes" in iframe_html
        assert "eda.sch_PrimitiveComponent.modify" in iframe_html
        assert "cg_backend_base_url" in iframe_html
        assert manifest["version"] == "2.0.0"


def test_prefix_user_confirmation_modal_present() -> None:
    client = TestClient(app)
    resp = client.get("/?embed=1&host=jlceda")
    assert resp.status_code == 200
    assert "fixConfirmModal" in resp.text
    assert "requestFixWithConfirm" in resp.text
    assert "executeConfirmedFix" in resp.text
    assert "cg:apply-fixes" in resp.text


def test_builtin_case_autofix_uses_demo_sandbox() -> None:
    client = TestClient(app)
    orig_path = REPO_ROOT / "cases" / "case1_power_buck_charger" / "schematic.json"
    before_text = orig_path.read_text(encoding="utf-8")

    resp = client.post(
        "/api/run",
        json={"target": str(orig_path), "auto_fix": True, "enable_llm": False},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["sandbox_demo"] is True
    assert data["fix_report"]["before_findings"] == 3
    assert data["fix_report"]["after_findings"] == 0
    # Built-in fixture must remain untouched for repeatable demos
    assert orig_path.read_text(encoding="utf-8") == before_text


def test_bench_latest_endpoint() -> None:
    client = TestClient(app)
    resp = client.get("/api/bench/latest")
    assert resp.status_code == 200
    data = resp.json()
    assert "ok" in data and "rows" in data


def test_bespoke_graphic_button_assets_served() -> None:
    client = TestClient(app)
    for asset in ("brand_shield.png", "btn_audit.png", "btn_fix.png", "btn_whatif.png", "btn_copilot.png"):
        r = client.get(f"/static/assets/{asset}")
        assert r.status_code == 200
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"

    for btn_svg in (
        "btn_scan.svg", "btn_fix.svg", "btn_whatif.svg", "btn_copilot.svg",
        "btn_run_whatif.svg", "btn_send_chat.svg", "btn_run_bench.svg", "btn_refresh_hist.svg",
        "btn_clear_img.svg", "btn_preset_5_24.svg", "btn_preset_12_24.svg", "btn_preset_3v3_5.svg",
        "btn_ask_burn.svg", "btn_ask_bom.svg", "btn_ask_check.svg", "btn_ask_volt.svg",
    ):
        r = client.get(f"/static/assets/buttons/{btn_svg}")
        assert r.status_code == 200
        assert r.headers.get("content-type", "").startswith("image/svg+xml")
        assert "<svg" in r.text and "<text" in r.text


def test_window_pin_toggle_endpoint() -> None:
    client = TestClient(app)
    r1 = client.post("/api/window-pin", json={"pinned": True})
    assert r1.status_code == 200 and r1.json()["pinned"] is True
    r2 = client.get("/api/window-pin")
    assert r2.status_code == 200 and r2.json()["pinned"] is True
    r3 = client.post("/api/window-pin", json={"pinned": False})
    assert r3.status_code == 200 and r3.json()["pinned"] is False
