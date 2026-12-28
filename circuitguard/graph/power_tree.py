"""Power-tree voltage domain inference and topological voltage propagation."""

from __future__ import annotations

import re
from typing import Optional

from circuitguard.graph.model import DesignGraph, parse_resistance
from circuitguard.knowledge.parts_db import lookup_builtin_part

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
    m_v = re.search(r"(?:^|[^0-9A-Z])(\d+)V(\d+)(?:$|[^0-9])", u)
    if m_v:
        return float(f"{m_v.group(1)}.{m_v.group(2)}")
    m_plain = re.search(r"(?:^|[^0-9.])(\d+(?:\.\d+)?)V(?:$|[^A-Z0-9])", u)
    if m_plain:
        return float(m_plain.group(1))
    if u in {"VCC", "VDD"}:
        return 3.3
    return None


def annotate_power_tree(
    graph: DesignGraph,
    voltage_overrides: Optional[dict[str, float]] = None,
) -> DesignGraph:
    """Classify ground/power nets, apply optional What-If overrides, and propagate voltages topologically."""
    overrides_upper = {k.strip().upper(): float(v) for k, v in (voltage_overrides or {}).items()}

    # Pass 0: Name-based seeding + explicit What-If overrides
    for net_name, net in graph.nets.items():
        u = net_name.strip().upper()
        if u in overrides_upper:
            net.is_power = True
            net.is_ground = overrides_upper[u] == 0.0
            net.voltage = overrides_upper[u]
            net.voltage_confidence = 1.0
            net.voltage_source = "whatif_override"
            continue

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

    # Pass 1..4: Fixed-point topological propagation through LDOs and adjustable Buck converters
    for _ in range(4):
        changed = False
        for comp in graph.components:
            spec = lookup_builtin_part(comp.mpn, comp.name, comp.value)
            if not spec or spec.category not in ("ldo", "buck"):
                continue

            # Fixed-output LDO propagation: VIN -> VOUT
            if spec.v_out_fixed is not None:
                vout_pins = comp.pin_by_name("VOUT", "OUT")
                for vp in vout_pins:
                    if not vp.net or vp.net not in graph.nets:
                        continue
                    out_net = graph.nets[vp.net]
                    if out_net.voltage is None or out_net.voltage_source == "propagated_ldo":
                        if out_net.voltage != spec.v_out_fixed:
                            out_net.is_power = True
                            out_net.voltage = spec.v_out_fixed
                            out_net.voltage_confidence = 0.95
                            out_net.voltage_source = f"propagated_ldo:{comp.designator}"
                            changed = True

            # Adjustable Buck/LDO propagation via FB divider: Vout = Vfb * (1 + R1/R2)
            if spec.v_fb is not None:
                fb_pins = comp.pin_by_name("FB", "ADJ", "VFB")
                if not fb_pins or not fb_pins[0].net:
                    continue
                fb_net = fb_pins[0].net
                r_top_net: Optional[str] = None
                r_top_ohm: Optional[float] = None
                r_bot_ohm: Optional[float] = None
                for other, _ in graph.components_on_net(fb_net):
                    if other.prefix != "R" or len(other.pins) < 2:
                        continue
                    ohms = parse_resistance(other.value)
                    if not ohms:
                        continue
                    other_net = other.pins[1].net if other.pins[0].net == fb_net else other.pins[0].net
                    if not other_net or other_net not in graph.nets:
                        continue
                    if graph.nets[other_net].is_ground:
                        r_bot_ohm = ohms
                    else:
                        r_top_net = other_net
                        r_top_ohm = ohms

                if r_top_net and r_top_ohm and r_bot_ohm:
                    v_calc = round(spec.v_fb * (1.0 + r_top_ohm / r_bot_ohm), 3)
                    out_net = graph.nets[r_top_net]
                    # Propagate computed voltage to unnamed/generic output nets (e.g. V_SYS, BUCK_OUT)
                    if out_net.voltage is None:
                        out_net.is_power = True
                        out_net.voltage = v_calc
                        out_net.voltage_confidence = 0.92
                        out_net.voltage_source = f"propagated_fb:{comp.designator}"
                        changed = True
        if not changed:
            break

    return graph
