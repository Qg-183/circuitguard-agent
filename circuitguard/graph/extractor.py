"""Extract DesignGraph from live JLCEDA Pro session or offline JSON fixture."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from circuitguard.graph.model import Component, DesignGraph, Net, Pin
from circuitguard.graph.power_tree import annotate_power_tree


def build_graph_from_raw(raw: dict[str, Any], project_path: str = "") -> DesignGraph:
    """Convert raw EDA extraction dict (or offline fixture JSON) into a DesignGraph."""
    proj = raw.get("project") or {}
    graph = DesignGraph(
        project_id=str(proj.get("uuid") or proj.get("projectId") or ""),
        project_name=str(proj.get("friendlyName") or proj.get("name") or Path(project_path).name),
        project_path=project_path,
        drc_violations=list(raw.get("drcViolations") or []),
    )

    components: list[Component] = []
    nets: dict[str, Net] = {}

    for sch in raw.get("schematics") or []:
        sch_name = str(sch.get("name") or "Schematic1")
        for page in sch.get("pages") or []:
            page_name = str(page.get("name") or "P1")
            for c in page.get("components") or []:
                props = dict(c.get("properties") or {})
                value = str(
                    c.get("value")
                    or props.get("Value")
                    or props.get("Resistance")
                    or props.get("Capacitance")
                    or props.get("值")
                    or c.get("name")
                    or ""
                )
                footprint = str(
                    c.get("footprint")
                    or props.get("Footprint")
                    or props.get("Package")
                    or props.get("封装")
                    or ""
                )
                lcsc = str(
                    c.get("lcsc_id")
                    or props.get("Supplier Part")
                    or props.get("LCSC")
                    or props.get("立创商城编号")
                    or ""
                )
                mpn = str(
                    c.get("mpn")
                    or props.get("Manufacturer Part")
                    or props.get("MPN")
                    or c.get("name")
                    or value
                )
                pins: list[Pin] = []
                for p in c.get("pins") or []:
                    pin_obj = Pin(
                        number=str(p.get("number") or ""),
                        name=str(p.get("name") or ""),
                        electrical_type=str(p.get("electricalType") or p.get("electrical_type") or ""),
                        net=p.get("net") or None,
                        no_connect=bool(p.get("noConnect") or p.get("no_connect") or False),
                    )
                    pins.append(pin_obj)
                    if pin_obj.net:
                        net_obj = nets.setdefault(pin_obj.net, Net(name=pin_obj.net))
                        net_obj.pins.append((str(c.get("designator") or ""), pin_obj.number, pin_obj.name))

                comp = Component(
                    primitive_id=str(c.get("primitiveId") or c.get("primitive_id") or ""),
                    designator=str(c.get("designator") or ""),
                    name=str(c.get("name") or ""),
                    value=value,
                    footprint=footprint,
                    lcsc_id=lcsc,
                    mpn=mpn,
                    schematic_name=sch_name,
                    page_name=page_name,
                    properties=props,
                    pins=pins,
                )
                components.append(comp)

    graph.components = components
    graph.nets = nets
    return annotate_power_tree(graph)


def load_graph_from_json_file(path: str | Path) -> DesignGraph:
    p = Path(path)
    raw = json.loads(p.read_text(encoding="utf-8"))
    return build_graph_from_raw(raw, project_path=str(p.parent))
