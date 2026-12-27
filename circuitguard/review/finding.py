"""Unified Finding, Evidence, and Patch data models."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class Severity(str, Enum):
    CRITICAL = "致命"
    ERROR = "错误"
    WARNING = "警告"
    INFO = "建议"


class Location(BaseModel):
    designator: str = ""
    pin: str = ""
    net: str = ""
    schematic_name: str = "Schematic1"
    page_name: str = "P1"
    primitive_id: str = ""


class Evidence(BaseModel):
    source: str  # "deterministic_calc" | "datasheet" | "builtin_parts_db" | "llm"
    calculation: str = ""
    datasheet_page: Optional[int] = None
    quote: str = ""


class PatchOp(BaseModel):
    action: str  # update_value | add_component | set_no_connect | add_net_label | replace_component
    summary: str
    target: dict[str, Any] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)


class Finding(BaseModel):
    id: str
    rule_id: str  # "R01".."R14" or "LLM"
    title: str
    severity: Severity
    location: Location
    message: str
    evidence: Evidence
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    fix: Optional[PatchOp] = None
