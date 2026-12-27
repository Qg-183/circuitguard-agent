"""Power-tree voltage domain inference and ground/power net classification."""

from __future__ import annotations

import re
from typing import Optional

from circuitguard.graph.model import DesignGraph

GROUND_NAMES = {"GND", "AGND", "DGND", "PGND", "VSS", "GND_POWER", "0V", "EARTH"}


def infer_voltage_from_net_name(name: str) -> Optional[float]:
    """Infer nominal DC voltage from conventional schematic net names."""
    if not name:
        return None
    u = name.strip().upper().lstrip("+")
    if u in GROUND_NAMES or u.startswith("GND"):
        return 0.0
    if u in {"VBUS", "USB_5V", "VUSB", "VCC_5V"}:
        return 5.0
    if u in {"VBAT", "VBATT", "BAT+", "BATT", "V_BAT"}:
        return 4.2  # max Li-ion charging voltage (conservative for derating)
    # Patterns like 3V3, 1V8, 2V5, 5V0, VCC_3V3, VDD_3V3
    m_v = re.search(r"(?:^|[^0-9A-Z])(\d+)V(\d+)(?:$|[^0-9])", u)
    if m_v:
        return float(f"{m_v.group(1)}.{m_v.group(2)}")
    # Patterns like 5V, 12V, 24V, +12V, VCC12V, VIN_12V, 3.3V
    m_plain = re.search(r"(?:^|[^0-9.])(\d+(?:\.\d+)?)V(?:$|[^A-Z0-9])", u)
    if m_plain:
        return float(m_plain.group(1))
    if u in {"VCC", "VDD"}:
        return 3.3
    return None


def annotate_power_tree(graph: DesignGraph) -> DesignGraph:
    """Classify ground/power nets and infer nominal voltages on every net."""
    for net_name, net in graph.nets.items():
        u = net_name.strip().upper()
        if u in GROUND_NAMES or u.startswith("GND"):
            net.is_ground = True
            net.is_power = True
            net.voltage = 0.0
            net.voltage_confidence = 1.0
            net.voltage_source = "net_name"
            continue

        inferred = infer_voltage_from_net_name(net_name)
        if inferred is not None:
            net.is_power = True
            net.voltage = inferred
            net.voltage_confidence = 0.9 if u not in {"VCC", "VDD"} else 0.6
            net.voltage_source = "net_name"
    return graph
