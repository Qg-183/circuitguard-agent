"""EDA Bridge package for communicating with JLCEDA Pro / EasyEDA Pro CLI."""

from circuitguard.eda.bridge import CliResponse, EdaBridge, EdaBridgeError
from circuitguard.eda.detector import EdaInstallation, detect_eda_cli

__all__ = [
    "CliResponse",
    "EdaBridge",
    "EdaBridgeError",
    "EdaInstallation",
    "detect_eda_cli",
]
