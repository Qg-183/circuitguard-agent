"""Pure-SVG offline Circuit Topology & Power-Tree visualizer for reports and Web UI."""

from __future__ import annotations

import html
from typing import Iterable

from circuitguard.graph.model import DesignGraph
from circuitguard.review.finding import Finding


def render_topology_svg(
    graph: DesignGraph,
    findings: Iterable[Finding] = (),
    max_components: int = 18,
) -> str:
    """Render a clean, self-contained dark-theme SVG showing power rails, components, and fault highlights."""
    faulty_des = {f.location.designator for f in findings if f.location.designator}
    faulty_nets = {f.location.net for f in findings if f.location.net}

    power_nets = [n for n in graph.nets.values() if n.is_power]
    power_nets.sort(key=lambda n: (n.is_ground, -(n.voltage or 0.0), n.name))

    comps = list(graph.components[:max_components])
    n_left = max(len(power_nets), 1)
    n_right = max(len(comps), 1)
    row_h = 42
    height = max(220, max(n_left, n_right) * row_h + 70)
    width = 860

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'style="width:100%;max-width:{width}px;background:#0b1220;border:1px solid #334155;border-radius:10px">',
        '<text x="20" y="26" fill="#38bdf8" font-size="14" font-weight="700">电源树电压域 (Power Rails)</text>',
        '<text x="480" y="26" fill="#38bdf8" font-size="14" font-weight="700">器件与故障定位 (Components)</text>',
    ]

    rail_pos: dict[str, tuple[int, int]] = {}
    for idx, net in enumerate(power_nets):
        y = 56 + idx * row_h
        rail_pos[net.name] = (230, y + 14)
        is_bad = net.name in faulty_nets
        stroke = "#ef4444" if is_bad else ("#64748b" if net.is_ground else "#22c55e")
        fill = "#450a0a" if is_bad else "#1e293b"
        v_str = f"{net.voltage:g}V" if net.voltage is not None else "?"
        label = html.escape(f"{net.name} ({v_str}) · {len(net.pins)} pins")
        parts.append(
            f'<rect x="20" y="{y}" width="210" height="28" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
            f'<text x="32" y="{y+18}" fill="#f8fafc" font-size="12">{label}</text>'
        )

    comp_pos: dict[str, tuple[int, int]] = {}
    for idx, comp in enumerate(comps):
        y = 56 + idx * row_h
        comp_pos[comp.designator] = (480, y + 14)
        is_bad = comp.designator in faulty_des
        stroke = "#ef4444" if is_bad else "#38bdf8"
        fill = "#450a0a" if is_bad else "#1e293b"
        badge = "⚠ " if is_bad else "✓ "
        label = html.escape(f"{badge}{comp.designator}  {comp.mpn or comp.value}"[:36])
        parts.append(
            f'<rect x="480" y="{y}" width="350" height="28" rx="6" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
            f'<text x="492" y="{y+18}" fill="#f8fafc" font-size="12">{label}</text>'
        )

    # Draw edges from power rails to connected components
    edges_drawn: set[tuple[str, str]] = set()
    for comp in comps:
        if comp.designator not in comp_pos:
            continue
        cx, cy = comp_pos[comp.designator]
        for pin in comp.pins:
            if pin.net and pin.net in rail_pos:
                key = (pin.net, comp.designator)
                if key in edges_drawn:
                    continue
                edges_drawn.add(key)
                rx, ry = rail_pos[pin.net]
                is_bad = (comp.designator in faulty_des) or (pin.net in faulty_nets)
                color = "#ef4444" if is_bad else "#475569"
                sw = "2" if is_bad else "1.2"
                mx = (rx + cx) // 2
                parts.append(
                    f'<path d="M {rx} {ry} C {mx} {ry}, {mx} {cy}, {cx} {cy}" '
                    f'fill="none" stroke="{color}" stroke-width="{sw}" opacity="0.85"/>'
                )

    if len(graph.components) > max_components:
        parts.append(
            f'<text x="480" y="{height - 12}" fill="#94a3b8" font-size="11">'
            f'... 共 {len(graph.components)} 个器件（展示前 {max_components} 个）</text>'
        )

    parts.append("</svg>")
    return "\n".join(parts)
