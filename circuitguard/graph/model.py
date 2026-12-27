"""Design Graph data models and engineering value parsers."""

from __future__ import annotations

import math
import re
from typing import Any, Optional

from pydantic import BaseModel, Field

E24_BASE = [
    1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
    3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1,
]

E96_BASE = [
    1.00, 1.02, 1.05, 1.07, 1.10, 1.13, 1.15, 1.18, 1.21, 1.24, 1.27, 1.30,
    1.33, 1.37, 1.40, 1.43, 1.47, 1.50, 1.54, 1.58, 1.62, 1.65, 1.69, 1.74,
    1.78, 1.82, 1.87, 1.91, 1.96, 2.00, 2.05, 2.10, 2.15, 2.21, 2.26, 2.32,
    2.37, 2.43, 2.49, 2.55, 2.61, 2.67, 2.74, 2.80, 2.87, 2.94, 3.01, 3.09,
    3.16, 3.24, 3.32, 3.40, 3.48, 3.57, 3.65, 3.74, 3.83, 3.92, 4.02, 4.12,
    4.22, 4.32, 4.42, 4.53, 4.64, 4.75, 4.87, 4.99, 5.11, 5.23, 5.36, 5.49,
    5.62, 5.76, 5.90, 6.04, 6.19, 6.34, 6.49, 6.65, 6.81, 6.98, 7.15, 7.32,
    7.50, 7.68, 7.87, 8.06, 8.25, 8.45, 8.66, 8.87, 9.09, 9.31, 9.53, 9.76,
]

PACKAGE_POWER_W: dict[str, float] = {
    "0201": 0.05,
    "0402": 0.0625,
    "0603": 0.1,
    "0805": 0.125,
    "1206": 0.25,
    "1210": 0.5,
    "2010": 0.75,
    "2512": 1.0,
}


def nearest_standard_value(val: float, series: list[float] = E96_BASE) -> float:
    if val <= 0:
        return 0.0
    exp = math.floor(math.log10(val))
    mantissa = val / (10**exp)
    best = min(series, key=lambda s: abs(s - mantissa))
    return round(best * (10**exp), 6)


def format_resistance(ohms: float) -> str:
    if ohms >= 1e6:
        return f"{ohms / 1e6:g}M"
    if ohms >= 1e3:
        return f"{ohms / 1e3:g}k"
    return f"{ohms:g}R"


def parse_resistance(text: str) -> Optional[float]:
    """Parse resistance strings like '10k', '4.7kΩ', '5.1K', '220R', '4R7', '1M', '100'."""
    if not text:
        return None
    s = text.strip().replace("Ω", "").replace("ohm", "").replace("OHM", "").replace(" ", "")
    # Notation like 4K7, 2R2, 1M5
    m_mid = re.fullmatch(r"(\d+)([RrKkMm])(\d+)", s)
    if m_mid:
        base = float(f"{m_mid.group(1)}.{m_mid.group(3)}")
        unit = m_mid.group(2).upper()
        mult = {"R": 1.0, "K": 1e3, "M": 1e6}[unit]
        return base * mult
    m = re.match(r"^(\d+(?:\.\d+)?)([RrKkMm]?)(?:$|[^A-Za-z0-9])", s)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).upper()
    mult = {"": 1.0, "R": 1.0, "K": 1e3, "M": 1e6}[unit]
    return val * mult


def parse_capacitance(text: str) -> Optional[float]:
    """Parse capacitance strings like '10uF', '100nF', '22pF', '0.1uF' -> Farads."""
    if not text:
        return None
    s = text.strip().replace("µ", "u").replace("μ", "u")
    m = re.search(r"(\d+(?:\.\d+)?)\s*([pnuµm]?)\s*F", s, re.IGNORECASE)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    mult = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "": 1.0}[unit]
    return val * mult


def parse_voltage_rating(text: str) -> Optional[float]:
    """Extract voltage rating like '6.3V', '16V', '50V', '25VDC'."""
    if not text:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*V(?:DC|AC)?\b", text, re.IGNORECASE)
    if m:
        return float(m.group(1))
    return None


def parse_package_power(footprint: str, properties: dict[str, Any]) -> float:
    """Infer resistor rated power in Watts from properties or SMD footprint."""
    for key in ("Power", "Rated Power", "功率", "额定功率"):
        val = str(properties.get(key, "")).strip()
        if val:
            m = re.search(r"(\d+(?:\.\d+)?)\s*(m?)W", val, re.IGNORECASE)
            if m:
                w = float(m.group(1))
                return w / 1000.0 if m.group(2).lower() == "m" else w
            m_frac = re.search(r"(\d+)/(\d+)\s*W", val, re.IGNORECASE)
            if m_frac:
                return float(m_frac.group(1)) / float(m_frac.group(2))
    fp = (footprint or "").upper()
    for pkg, watts in PACKAGE_POWER_W.items():
        if pkg in fp:
            return watts
    return 0.1  # default 0603 conservative assumption


class Pin(BaseModel):
    number: str
    name: str = ""
    electrical_type: str = ""
    net: Optional[str] = None
    no_connect: bool = False


class Component(BaseModel):
    primitive_id: str = ""
    designator: str
    name: str = ""
    value: str = ""
    footprint: str = ""
    lcsc_id: str = ""
    mpn: str = ""
    schematic_name: str = "Schematic1"
    page_name: str = "P1"
    properties: dict[str, Any] = Field(default_factory=dict)
    pins: list[Pin] = Field(default_factory=list)

    @property
    def prefix(self) -> str:
        m = re.match(r"^([A-Za-z]+)", self.designator or "")
        return m.group(1).upper() if m else ""

    def pin_by_name(self, *candidates: str) -> list[Pin]:
        upper_cands = [c.upper() for c in candidates]
        out: list[Pin] = []
        for p in self.pins:
            pn = (p.name or "").upper()
            if any(c == pn or c in pn.split("/") for c in upper_cands):
                out.append(p)
        return out


class Net(BaseModel):
    name: str
    pins: list[tuple[str, str, str]] = Field(default_factory=list)  # (designator, pin_number, pin_name)
    is_ground: bool = False
    is_power: bool = False
    voltage: Optional[float] = None
    voltage_confidence: float = 0.0
    voltage_source: str = ""


class DesignGraph(BaseModel):
    project_id: str = ""
    project_name: str = ""
    project_path: str = ""
    components: list[Component] = Field(default_factory=list)
    nets: dict[str, Net] = Field(default_factory=dict)
    drc_violations: list[dict[str, Any]] = Field(default_factory=list)

    def component_map(self) -> dict[str, Component]:
        return {c.designator: c for c in self.components}

    def net_voltage(self, net_name: Optional[str]) -> Optional[float]:
        if not net_name:
            return None
        net = self.nets.get(net_name)
        return net.voltage if net else None

    def components_on_net(self, net_name: str) -> list[tuple[Component, Pin]]:
        cmap = self.component_map()
        out: list[tuple[Component, Pin]] = []
        net = self.nets.get(net_name)
        if not net:
            return out
        for des, pnum, _ in net.pins:
            comp = cmap.get(des)
            if not comp:
                continue
            for p in comp.pins:
                if p.number == pnum:
                    out.append((comp, p))
                    break
        return out
