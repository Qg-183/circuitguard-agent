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
