"""Unit tests for EDA Bridge JSON parsing and session ownership safety."""

from pathlib import Path
from unittest.mock import patch

import pytest

from circuitguard.eda.bridge import EdaBridge, EdaBridgeError
from circuitguard.eda.detector import EdaInstallation


def _fake_install() -> EdaInstallation:
    return EdaInstallation(
        executable=Path("C:/fake/lceda-pro.exe"),
        version="4.1.140.8cc86230",
        edition="mainland",
        source="test",
    )


def test_extract_json_clean_and_noisy():
    assert EdaBridge._extract_json('{"ok":true,"value":{"a":1}}') == {
        "ok": True,
        "value": {"a": 1},
    }
    noisy = 'some banner\n{"ok":true,"value":42}\n'
    assert EdaBridge._extract_json(noisy) == {"ok": True, "value": 42}
    assert EdaBridge._extract_json("not json") is None


def test_close_session_ignores_unowned_user_window():
    with patch("circuitguard.eda.bridge.detect_eda_cli", return_value=_fake_install()):
        bridge = EdaBridge()
    with patch.object(bridge, "_run_json") as mock_run:
        bridge.close_session("user-session-123", destroy=True)
        mock_run.assert_not_called()


def test_bridge_raises_when_missing_executable():
    with patch("circuitguard.eda.bridge.detect_eda_cli", return_value=None):
        with pytest.raises(EdaBridgeError):
            EdaBridge()
