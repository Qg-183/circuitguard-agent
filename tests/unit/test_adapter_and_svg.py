"""Unit tests for ModelAdapter (OpenAI/Anthropic/temp-fallback/retries) and SVG topology renderer."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from circuitguard.graph.extractor import build_graph_from_raw
from circuitguard.graph.svg_render import render_topology_svg
from circuitguard.llm.adapter import ModelAdapter, ModelConfig, load_models_config
from circuitguard.review.rules import RuleEngine


def _mock_http_response(status_code: int, body: dict | str):
    resp = MagicMock()
    resp.status_code = status_code
    if isinstance(body, dict):
        resp.json.return_value = body
        resp.text = json.dumps(body)
    else:
        resp.text = body
    return resp


def test_adapter_openai_success_and_temp_auto_fallback(monkeypatch):
    monkeypatch.setenv("TEST_KEY", "dummy-key")
    cfg = ModelConfig(
        key="k",
        vendor="TestVendor",
        protocol="openai",
        model="kimi-test",
        base_url="https://api.example.com/v1",
        api_key_env="TEST_KEY",
    )
    # First attempt returns 400 "only 1 is allowed", second succeeds with temp=1.0
    err_resp = _mock_http_response(400, {"error": {"message": "invalid temperature: only 1 is allowed"}})
    ok_resp = _mock_http_response(
        200,
        {
            "choices": [{"message": {"content": '[{"title":"ok"}]'}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
    )
    with patch("httpx.Client.post", side_effect=[err_resp, ok_resp]) as mock_post:
        res = ModelAdapter(cfg, max_retries=2).chat_json("sys", "usr", temperature=0.1)
    assert res.ok is True
    assert res.parsed_json == [{"title": "ok"}]
    assert res.prompt_tokens == 10
    assert mock_post.call_count == 2
    # Second call used temperature=1.0
    assert mock_post.call_args_list[1].kwargs["json"]["temperature"] == 1.0


def test_adapter_anthropic_protocol_and_missing_key(monkeypatch):
    monkeypatch.delenv("MISSING_KEY", raising=False)
    cfg_missing = ModelConfig(
        key="m", vendor="V", protocol="openai", model="m", base_url="http://x", api_key_env="MISSING_KEY"
    )
    res_miss = ModelAdapter(cfg_missing).chat_json("s", "u")
    assert res_miss.ok is False and "未配置" in res_miss.error

    monkeypatch.setenv("ANT_KEY", "dummy-ant")
    cfg_ant = ModelConfig(
        key="a",
        vendor="Anthropic",
        protocol="anthropic",
        model="claude-test",
        base_url="https://api.anthropic.com",
        api_key_env="ANT_KEY",
    )
    ok_ant = _mock_http_response(
        200,
        {"content": [{"type": "text", "text": "[]"}], "usage": {"input_tokens": 8, "output_tokens": 2}},
    )
    with patch("httpx.Client.post", return_value=ok_ant):
        res_ant = ModelAdapter(cfg_ant, max_retries=0).chat_json("s", "u")
    assert res_ant.ok is True and res_ant.parsed_json == []


def test_load_models_config_reads_project_yaml():
    default_key, models = load_models_config("models.yaml")
    assert default_key != ""
    assert "deepseek-chat" in models and "qwen-plus" in models


def test_render_topology_svg_highlights_faults_and_healthy():
    raw = json.loads(Path("cases/case1_power_buck_charger/schematic.json").read_text(encoding="utf-8"))
    graph = build_graph_from_raw(raw)
    findings = RuleEngine().run_all(graph)
    svg = render_topology_svg(graph, findings)
    assert svg.startswith("<svg ") and svg.endswith("</svg>")
    assert "#ef4444" in svg  # faulty component highlight
    assert "12V" in svg and "3V3" in svg
