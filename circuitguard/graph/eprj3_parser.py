"""Native read-only parser for JLCEDA Pro .eprj3 folder projects (.esch2 schematics).

Provides:
1. Full offline schematic extraction (components, properties, pins, reconstructed netlist)
   even when JLCEDA Pro desktop client is not running or not logged in.
2. Independent cross-verification against live CLI extraction.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
import json
import math
from pathlib import Path
from typing import Any

from circuitguard.graph.model import Component, DesignGraph, Net, Pin
from circuitguard.graph.power_tree import annotate_power_tree


def _transform_point(
    px: float, py: float, cx: float, cy: float, rotation: float, is_mirror: bool
) -> tuple[int, int]:
    """Transform symbol-local pin coordinates into schematic page coordinates (rounded to 1 unit)."""
    x, y = float(px), float(py)
    if is_mirror:
        x = -x
    rad = math.radians(float(rotation or 0.0))
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    rx = x * cos_a - y * sin_a
    ry = x * sin_a + y * cos_a
    return (int(round(cx + rx)), int(round(cy + ry)))


class _UnionFind:
    def __init__(self) -> None:
        self.parent: dict[Any, Any] = {}

    def find(self, x: Any) -> Any:
        if x not in self.parent:
            self.parent[x] = x
            return x
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: Any, b: Any) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[ra] = rb


def _parse_esch2_page(esch2_path: Path, sch_name: str, page_name: str) -> tuple[list[Component], dict[str, Net]]:
    """Parse one .esch2 file: symbol definitions + SCH_PAGE components, wires, and net flags."""
    doc_type: str | None = None
    doc_uuid: str = ""

    # symbol_uuid -> list of pin dicts {id, x, y, number, name, electrical_type}
    symbols_pins: dict[str, dict[str, dict[str, Any]]] = {}

    # SCH_PAGE records
    page_comps: list[tuple[str, dict[str, Any]]] = []
    page_attrs: dict[str, dict[str, Any]] = {}
    page_lines: list[tuple[str, dict[str, Any]]] = []

    with esch2_path.open("r", encoding="utf-8", errors="replace") as f:
        for raw_line in f:
            line = raw_line.strip()
            if "||" not in line:
                continue
            h_str, b_str = line.split("||", 1)
            b_str = b_str.rstrip("|").strip()
            if not b_str:
                continue
            try:
                h = json.loads(h_str)
                b = json.loads(b_str)
            except json.JSONDecodeError:
                continue

            rec_type = h.get("type")
            rec_id = str(h.get("id") or "")

            if rec_type == "DOCHEAD":
                doc_type = b.get("docType")
                doc_uuid = str(b.get("uuid") or "")
                if doc_type == "SYMBOL" and doc_uuid:
                    symbols_pins.setdefault(doc_uuid, {})
                continue

            if doc_type == "SYMBOL" and doc_uuid:
                if rec_type == "PIN":
                    symbols_pins[doc_uuid][rec_id] = {
                        "x": float(b.get("x") or 0.0),
                        "y": float(b.get("y") or 0.0),
                        "number": "",
                        "name": "",
                        "electrical_type": "",
                    }
                elif rec_type == "ATTR":
                    pid = str(b.get("parentId") or "")
                    if pid in symbols_pins[doc_uuid]:
                        k = b.get("key")
                        v = str(b.get("value") or "")
                        if k == "Pin Number":
                            symbols_pins[doc_uuid][pid]["number"] = v
                        elif k == "Pin Name":
                            symbols_pins[doc_uuid][pid]["name"] = v
                        elif k == "Pin Type":
                            symbols_pins[doc_uuid][pid]["electrical_type"] = v

            elif doc_type == "SCH_PAGE":
                if rec_type == "COMPONENT":
                    page_comps.append((rec_id, b))
                elif rec_type == "ATTR":
                    pid = str(b.get("parentId") or "")
                    if pid:
                        page_attrs.setdefault(pid, {})[str(b.get("key") or "")] = b.get("value")
                elif rec_type == "LINE":
                    page_lines.append((rec_id, b))

    # Build connectivity via Union-Find over 2D coordinates and wire groups
    uf = _UnionFind()
    group_names: dict[Any, set[str]] = {}

    def _pt_key(pt: tuple[int, int]) -> tuple[str, int, int]:
        return ("P", pt[0], pt[1])

    # 1. Wire segments (track segments for T-junction detection)
    wire_segments: list[tuple[int, int, int, int, tuple[str, int, int]]] = []
    all_points: set[tuple[int, int]] = set()
    for _, lb in page_lines:
        x1, y1 = int(round(float(lb.get("startX") or 0))), int(round(float(lb.get("startY") or 0)))
        x2, y2 = int(round(float(lb.get("endX") or 0))), int(round(float(lb.get("endY") or 0)))
        p1 = _pt_key((x1, y1))
        p2 = _pt_key((x2, y2))
        all_points.add((x1, y1))
        all_points.add((x2, y2))
        wire_segments.append((x1, y1, x2, y2, p1))
        wg = lb.get("lineGroup")
        uf.union(p1, p2)
        if wg:
            wg_key = ("W", str(wg))
            uf.union(p1, wg_key)
            w_attrs = page_attrs.get(str(wg)) or {}
            w_name = w_attrs.get("NET") or w_attrs.get("Name") or w_attrs.get("Net")
            if w_name:
                group_names.setdefault(wg_key, set()).add(str(w_name))

    # 1b. T-junction detection in O(S log P) using sorted x/y coordinate buckets
    ys_by_x: dict[int, list[int]] = {}
    xs_by_y: dict[int, list[int]] = {}
    for px, py in all_points:
        ys_by_x.setdefault(px, []).append(py)
        xs_by_y.setdefault(py, []).append(px)
    for ys in ys_by_x.values():
        ys.sort()
    for xs in xs_by_y.values():
        xs.sort()

    for x1, y1, x2, y2, seg_node in wire_segments:
        if x1 == x2:
            ylo, yhi = (y1, y2) if y1 <= y2 else (y2, y1)
            ys = ys_by_x.get(x1)
            if ys:
                lo_i = bisect_right(ys, ylo)
                hi_i = bisect_left(ys, yhi)
                for py in ys[lo_i:hi_i]:
                    uf.union(seg_node, _pt_key((x1, py)))
        elif y1 == y2:
            xlo, xhi = (x1, x2) if x1 <= x2 else (x2, x1)
            xs = xs_by_y.get(y1)
            if xs:
                lo_i = bisect_right(xs, xlo)
                hi_i = bisect_left(xs, xhi)
                for px in xs[lo_i:hi_i]:
                    uf.union(seg_node, _pt_key((px, y1)))

    # 2. Separate real components vs net flags vs drawing frames
    real_comps: list[tuple[Component, list[tuple[Pin, tuple[str, int, int]]]]] = []
    global_name_nodes: dict[str, Any] = {}

    for cid, cb in page_comps:
        attrs = page_attrs.get(cid) or {}
        sym_uuid = str(attrs.get("Symbol") or "")
        cx, cy = float(cb.get("x") or 0.0), float(cb.get("y") or 0.0)
        rot = float(cb.get("rotation") or 0.0)
        mirror = bool(cb.get("isMirror") or False)
        sym_pin_defs = list((symbols_pins.get(sym_uuid) or {}).values())

        # Net Flag / Power Port?
        global_net = attrs.get("Global Net Name")
        if global_net and not attrs.get("Designator"):
            gname = str(global_net)
            flag_key = ("G", gname)
            if gname in global_name_nodes:
                uf.union(flag_key, global_name_nodes[gname])
            else:
                global_name_nodes[gname] = flag_key
            group_names.setdefault(flag_key, set()).add(gname)
            # Connect flag origin & its symbol pins
            uf.union(flag_key, _pt_key((int(round(cx)), int(round(cy)))))
            for pdef in sym_pin_defs:
                pt = _transform_point(pdef["x"], pdef["y"], cx, cy, rot, mirror)
                uf.union(flag_key, _pt_key(pt))
            continue

        des = str(attrs.get("Designator") or "").strip()
        if not des:
            continue  # drawing border / title block

        val = str(
            attrs.get("Value")
            or attrs.get("Resistance")
            or attrs.get("Capacitance")
            or attrs.get("LCSC Part Name")
            or attrs.get("Manufacturer Part")
            or ""
        )
        # Append voltage rating to value if present separately (important for R01!)
        v_rating = str(attrs.get("Voltage Rating") or attrs.get("Voltage-Supply(Max)") or "").strip()
        if v_rating and v_rating not in val and des.upper().startswith("C"):
            val = f"{val} {v_rating}".strip()

        footprint = str(attrs.get("Supplier Footprint") or attrs.get("Footprint") or "")
        lcsc = str(attrs.get("Supplier Part") or "")
        mpn = str(attrs.get("Manufacturer Part") or attrs.get("LCSC Part Name") or val)

        pins: list[Pin] = []
        pin_coords: list[tuple[Pin, tuple[str, int, int]]] = []
        for pdef in sym_pin_defs:
            pin_obj = Pin(
                number=pdef["number"],
                name=pdef["name"] or pdef["number"],
                electrical_type=pdef["electrical_type"],
            )
            pins.append(pin_obj)
            pt = _transform_point(pdef["x"], pdef["y"], cx, cy, rot, mirror)
            pt_k = _pt_key(pt)
            uf.find(pt_k)
            pin_coords.append((pin_obj, pt_k))

        comp = Component(
            primitive_id=cid,
            designator=des,
            name=mpn,
            value=val,
            footprint=footprint,
            lcsc_id=lcsc,
            mpn=mpn,
            schematic_name=sch_name,
            page_name=page_name,
            properties=attrs,
            pins=pins,
        )
        real_comps.append((comp, pin_coords))

    # Unify nodes sharing the same explicit net name (global net labels across wires)
    name_to_root: dict[str, Any] = {}
    for node, names in group_names.items():
        for nm in names:
            if nm in name_to_root:
                uf.union(node, name_to_root[nm])
            else:
                name_to_root[nm] = node

    # Resolve canonical name for each connected component
    root_names: dict[Any, list[str]] = {}
    for node, names in group_names.items():
        r = uf.find(node)
        root_names.setdefault(r, []).extend(sorted(names))

    nets: dict[str, Net] = {}
    auto_net_idx = 0
    root_to_net_name: dict[Any, str] = {}

    for comp, pin_coords in real_comps:
        for pin_obj, pt_k in pin_coords:
            r = uf.find(pt_k)
            if r not in root_to_net_name:
                cands = root_names.get(r)
                if cands:
                    root_to_net_name[r] = cands[0]
                else:
                    auto_net_idx += 1
                    root_to_net_name[r] = f"NET_{auto_net_idx:04d}"
            net_name = root_to_net_name[r]
            pin_obj.net = net_name
            net_obj = nets.setdefault(net_name, Net(name=net_name))
            net_obj.pins.append((comp.designator, pin_obj.number, pin_obj.name))

    # Drop single-pin unnamed auto nets (actually unconnected pins!)
    for comp, _ in real_comps:
        for pin_obj in comp.pins:
            if pin_obj.net and pin_obj.net.startswith("NET_"):
                n_obj = nets.get(pin_obj.net)
                if n_obj and len(n_obj.pins) <= 1:
                    nets.pop(pin_obj.net, None)
                    pin_obj.net = None

    return [c for c, _ in real_comps], nets


def load_graph_from_eprj3(target: str | Path) -> DesignGraph:
    """Load a DesignGraph directly from a local .eprj3 file or its parent project folder."""
    p = Path(target).resolve()
    proj_dir = p.parent if p.is_file() else p
    manifest_files = list(proj_dir.glob("*.eprj3"))
    proj_name = proj_dir.name
    if manifest_files:
        try:
            manifest = json.loads(manifest_files[0].read_text(encoding="utf-8"))
            proj_name = str(manifest.get("name") or proj_name)
        except Exception:  # noqa: BLE001
            pass

    all_comps: list[Component] = []
    all_nets: dict[str, Net] = {}

    sch_root = proj_dir / "sch"
    esch2_files = sorted(sch_root.rglob("*.esch2")) if sch_root.exists() else sorted(proj_dir.rglob("*.esch2"))

    for ef in esch2_files:
        sch_name = ef.parent.name
        page_name = ef.stem
        comps, nets = _parse_esch2_page(ef, sch_name, page_name)
        all_comps.extend(comps)
        for nname, nobj in nets.items():
            existing = all_nets.setdefault(nname, Net(name=nname))
            existing.pins.extend(nobj.pins)

    graph = DesignGraph(
        project_id=proj_name,
        project_name=proj_name,
        project_path=str(proj_dir),
        components=all_comps,
        nets=all_nets,
    )
    return annotate_power_tree(graph)
