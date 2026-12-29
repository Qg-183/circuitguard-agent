"""LCSC (立创商城) SMT Basic Library recommendation & replacement BOM matching."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Optional


@dataclass(frozen=True)
class LcscPart:
    lcsc_id: str
    category: str
    value: str
    package: str
    spec: str
    is_basic: bool = True

    @property
    def url(self) -> str:
        return f"https://so.szlcsc.com/global.html?k={self.lcsc_id}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "lcsc_id": self.lcsc_id,
            "category": self.category,
            "value": self.value,
            "package": self.package,
            "spec": self.spec,
            "is_basic": self.is_basic,
            "url": self.url,
        }


# Curated JLCPCB / LCSC SMT Basic Library parts (免换料费基础库常用料号)
LCSC_CAPACITORS: list[tuple[str, float, LcscPart]] = [
    # (cap_token, voltage_v, part)
    ("100nF", 50.0, LcscPart("C14663", "贴片电容", "100nF", "0603", "100nF 50V X7R ±10% 0603 (立创基础库)")),
    ("0.1uF", 50.0, LcscPart("C14663", "贴片电容", "100nF", "0603", "100nF 50V X7R ±10% 0603 (立创基础库)")),
    ("1uF", 25.0, LcscPart("C15849", "贴片电容", "1uF", "0603", "1uF 25V X5R ±10% 0603 (立创基础库)")),
    ("1uF", 50.0, LcscPart("C28323", "贴片电容", "1uF", "0805", "1uF 50V X7R ±10% 0805 (立创基础库)")),
    ("10uF", 16.0, LcscPart("C19702", "贴片电容", "10uF", "0805", "10uF 16V X5R ±10% 0805 (立创基础库)")),
    ("10uF", 25.0, LcscPart("C15850", "贴片电容", "10uF", "0805", "10uF 25V X5R ±10% 0805 (立创基础库)")),
    ("10uF", 50.0, LcscPart("C13585", "贴片电容", "10uF", "1206", "10uF 50V X7R ±10% 1206 (立创基础库)")),
    ("22uF", 16.0, LcscPart("C45783", "贴片电容", "22uF", "0805", "22uF 16V X5R ±10% 0805 (立创基础库)")),
    ("22uF", 25.0, LcscPart("C5674", "贴片电容", "22uF", "1206", "22uF 25V X5R ±10% 1206 (立创基础库)")),
    ("22uF", 50.0, LcscPart("C38523", "贴片电容", "22uF", "1210", "22uF 50V X7R ±10% 1210 (立创扩展推荐)")),
]

LCSC_RESISTORS: dict[str, LcscPart] = {
    "330": LcscPart("C23138", "贴片电阻", "330Ω", "0603", "330Ω ±1% 1/10W 0603 (立创基础库)"),
    "470": LcscPart("C23179", "贴片电阻", "470Ω", "0603", "470Ω ±1% 1/10W 0603 (立创基础库)"),
    "1k": LcscPart("C21190", "贴片电阻", "1kΩ", "0603", "1kΩ ±1% 1/10W 0603 (立创基础库)"),
    "1.2k": LcscPart("C22765", "贴片电阻", "1.2kΩ", "0603", "1.2kΩ ±1% 1/10W 0603 (立创基础库)"),
    "2k": LcscPart("C22975", "贴片电阻", "2kΩ", "0603", "2kΩ ±1% 1/10W 0603 (立创基础库)"),
    "3k": LcscPart("C23018", "贴片电阻", "3kΩ", "0603", "3kΩ ±1% 1/10W 0603 (立创基础库)"),
    "3.3k": LcscPart("C22978", "贴片电阻", "3.3kΩ", "0603", "3.3kΩ ±1% 1/10W 0603 (立创基础库)"),
    "4.7k": LcscPart("C23162", "贴片电阻", "4.7kΩ", "0603", "4.7kΩ ±1% 1/10W 0603 (立创基础库)"),
    "5.1k": LcscPart("C23186", "贴片电阻", "5.1kΩ", "0603", "5.1kΩ ±1% 1/10W 0603 (立创基础库)"),
    "10k": LcscPart("C25804", "贴片电阻", "10kΩ", "0603", "10kΩ ±1% 1/10W 0603 (立创基础库)"),
    "12k": LcscPart("C22790", "贴片电阻", "12kΩ", "0603", "12kΩ ±1% 1/10W 0603 (立创基础库)"),
    "30.9k": LcscPart("C23007", "贴片电阻", "30.9kΩ", "0603", "30.9kΩ ±1% 1/10W 0603 (立创基础库)"),
    "33k": LcscPart("C4216", "贴片电阻", "33kΩ", "0603", "33kΩ ±1% 1/10W 0603 (立创基础库)"),
    "100k": LcscPart("C25803", "贴片电阻", "100kΩ", "0603", "100kΩ ±1% 1/10W 0603 (立创基础库)"),
}

LCSC_SPECIAL_ICS: dict[str, LcscPart] = {
    "LEVEL_SHIFT": LcscPart("C8545", "MOS管电平转换", "2N7002", "SOT-23", "2N7002 60V 115mA N-MOS 双向电平转换 (立创基础库)"),
    "BUCK_3V3": LcscPart("C14259", "同步降压DC-DC", "MP1584EN", "SOIC-8", "MP1584EN 4.5-28V输入 3A降压替代高压差LDO (立创常用)"),
}


def _norm_res_key(text: str) -> Optional[str]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(k|K|Ω|ohm|R|r)?", text)
    if not m:
        return None
    num = m.group(1)
    unit = (m.group(2) or "").lower()
    if unit == "k":
        key = f"{num}k"
    else:
        key = num
    return key if key in LCSC_RESISTORS else None


def recommend_lcsc_for_finding(finding: dict[str, Any]) -> Optional[dict[str, Any]]:
    """Return a curated LCSC SMT Basic Library recommendation for a finding dict, if applicable."""
    rule_id = str(finding.get("rule_id") or "").upper()
    fix = finding.get("fix") or {}
    summary = str(fix.get("summary") or "")
    msg = str(finding.get("message") or "")
    text = f"{summary} {msg}"

    # Capacitor rules: R01 (voltage rating), R10 (decoupling), R18 (output bulk cap)
    if rule_id in {"R01", "R10", "R18"}:
        vm = re.search(r"(\d+(?:\.\d+)?)\s*V", summary) or re.search(r"需\s*≥\s*(\d+(?:\.\d+)?)\s*V", msg)
        target_v = float(vm.group(1)) if vm else (50.0 if rule_id == "R10" else 25.0)
        cm = re.search(r"(\d+(?:\.\d+)?)\s*(uF|µF|nF)", summary, re.IGNORECASE)
        cap_tok = f"{cm.group(1)}{cm.group(2).replace('µ', 'u')}" if cm else ("100nF" if rule_id == "R10" else "10uF")
        # Normalize token matching
        for tok, volt, part in LCSC_CAPACITORS:
            if tok.lower() == cap_tok.lower() and volt >= target_v:
                return part.to_dict()
        # Fallback: any cap >= target_v with closest standard capacitance
        for _, volt, part in LCSC_CAPACITORS:
            if volt >= target_v:
                return part.to_dict()
        return LCSC_CAPACITORS[-1][2].to_dict()

    # Resistor rules: R02 (power), R03 (FB divider), R05/R06 (I2C pullup), R09 (CC 5.1k), R11 (LED), R13 (TP4056 PROG)
    if rule_id in {"R02", "R03", "R05", "R06", "R08", "R09", "R11", "R13"}:
        if rule_id == "R09":
            return LCSC_RESISTORS["5.1k"].to_dict()
        if rule_id in {"R05", "R06"}:
            return LCSC_RESISTORS["4.7k"].to_dict()
        if rule_id == "R13":
            return LCSC_RESISTORS["1.2k"].to_dict()
        if rule_id == "R08":
            return LCSC_RESISTORS["10k"].to_dict()
        # Try extracting target resistance from fix summary
        for candidate in re.findall(r"\d+(?:\.\d+)?\s*[kKΩR]?", summary):
            k = _norm_res_key(candidate)
            if k:
                return LCSC_RESISTORS[k].to_dict()
        return LCSC_RESISTORS["10k"].to_dict()

    if rule_id == "R07":
        return LCSC_SPECIAL_ICS["LEVEL_SHIFT"].to_dict()
    if rule_id == "R21":
        return LCSC_SPECIAL_ICS["BUCK_3V3"].to_dict()

    return None


def attach_lcsc_recommendations(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach `lcsc` recommendation dict to each finding in-place and return the list."""
    for f in findings:
        rec = recommend_lcsc_for_finding(f)
        if rec:
            f["lcsc"] = rec
    return findings
