"""Build 4th real JLCEDA Pro .eprj3 case with real LCSC ICs: TP4056 (R13) + Type-C 16P (R09)."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from circuitguard.eda import EdaBridge


def main() -> None:
    bridge = EdaBridge()
    sid = bridge.get_alive_user_session()
    if not sid:
        raise RuntimeError("未找到已登录的嘉立创EDA桌面窗口会话")

    slug = f"cg-real-ic-charger-{int(time.time())}"
    dest_dir = Path("cases/eprj3_real_ic_charger").resolve()
    proj_uuid = None
    proj_disk_dir = None

    try:
        res = bridge.invoke_code(
            sid,
            f"""
            const paths = await eda.sys_FileSystem.getProjectsPaths();
            const uuid = await eda.dmt_Project.createProject(
                '{slug}', '{slug}', undefined, undefined,
                'CircuitGuard real IC .eprj3 case: TP4056 PROG overcurrent (R13) + Type-C missing CC 5.1k (R09)',
                undefined, EDMT_ProjectFileFormat.EPRJ3
            );
            await eda.dmt_Project.openProject(uuid);
            await eda.dmt_Project.waitForReady();

            const schs = await eda.dmt_Schematic.getAllSchematicsInfo();
            let schInfo = (schs && schs.length) ? schs[0] : null;
            if (!schInfo) {{
                const schUuid = await eda.dmt_Schematic.createSchematic();
                await eda.dmt_Schematic.createSchematicPage(schUuid);
                await eda.dmt_Project.waitForReady();
                schInfo = (await eda.dmt_Schematic.getAllSchematicsInfo())[0];
            }}
            const schName = schInfo.name;
            const pageName = (schInfo.page && schInfo.page[0]) ? schInfo.page[0].name : 'P1';

            // Real LCSC ICs: TP4056 (C16581), Type-C 16P (C2765186), 0402 Resistor (C25905)
            const devs = await eda.lib_Device.getByLcscIds(['C16581', 'C2765186', 'C25905']);
            const tpDev = devs.find((d) => String(d.supplierId || '').includes('C16581')) || devs[0];
            const usbcDev = devs.find((d) => String(d.supplierId || '').includes('C2765186')) || devs[1];
            const resDev = devs.find((d) => String(d.supplierId || '').includes('C25905')) || devs[2];

            async function wirePinsByName(pid, netByName) {{
                const geo = await eda.sch_SourcePin.getGeometry({{
                    projectId: uuid, schematicName: schName, pageName: pageName, primitiveId: pid,
                }});
                const pins = (geo && geo.ok && Array.isArray(geo.value)) ? geo.value : [];
                for (const p of pins) {{
                    const pname = String(p.name || p.pinName || p.number || '').toUpperCase();
                    let targetNet = null;
                    for (const [k, v] of Object.entries(netByName)) {{
                        if (pname === k || pname.includes(k)) {{ targetNet = v; break; }}
                    }}
                    if (!targetNet) continue;
                    const dx = (p.side === 'left') ? -30 : (p.side === 'right' ? 30 : 0);
                    const dy = (p.side === 'top') ? 30 : (p.side === 'bottom' ? -30 : 0);
                    const ex = (dx === 0 && dy === 0) ? p.x + 30 : p.x + dx;
                    const ey = p.y + dy;
                    await eda.sch_SourcePrimitiveWire.add({{
                        projectId: uuid, schematicName: schName, pageName: pageName,
                        line: [[p.x, p.y], [ex, ey]], net: targetNet,
                    }});
                }}
                return pins.map((p) => ({{ n: p.number, name: p.name || p.pinName }}));
            }}

            // 1. Place TP4056 (U1) and wire VCC->5V, GND->GND, PROG->PROG_NET
            const u1 = await eda.sch_SourcePrimitiveComponent.add({{
                projectId: uuid, schematicName: schName, pageName: pageName,
                libraryUuid: tpDev.libraryUuid, name: tpDev.name,
                x: 260, y: 260, designator: 'U1', properties: {{}},
            }});
            const u1Pins = await wirePinsByName(u1.value.primitiveId, {{ 'VCC': '5V', 'GND': 'GND', 'PROG': 'PROG_NET' }});

            // 2. Place R_PROG (R1 = 600R -> 2.0A > 1.0A -> R13 CRITICAL!)
            const r1 = await eda.sch_SourcePrimitiveComponent.add({{
                projectId: uuid, schematicName: schName, pageName: pageName,
                libraryUuid: resDev.libraryUuid, name: resDev.name,
                x: 260, y: 120, designator: 'R1', properties: {{ Value: '600R' }},
            }});
            const r1Geo = await eda.sch_SourcePin.getGeometry({{
                projectId: uuid, schematicName: schName, pageName: pageName, primitiveId: r1.value.primitiveId,
            }});
            const r1Pins = (r1Geo && r1Geo.ok) ? r1Geo.value : [];
            const rNets = ['PROG_NET', 'GND'];
            for (let i = 0; i < Math.min(2, r1Pins.length); i++) {{
                const p = r1Pins[i];
                const dx = (p.side === 'left') ? -30 : 30;
                await eda.sch_SourcePrimitiveWire.add({{
                    projectId: uuid, schematicName: schName, pageName: pageName,
                    line: [[p.x, p.y], [p.x + dx, p.y]], net: rNets[i],
                }});
            }}

            // 3. Place Type-C 16P (J1) leaving CC1/CC2 unconnected -> R09 ERROR!
            const j1 = await eda.sch_SourcePrimitiveComponent.add({{
                projectId: uuid, schematicName: schName, pageName: pageName,
                libraryUuid: usbcDev.libraryUuid, name: usbcDev.name,
                x: 560, y: 260, designator: 'J1', properties: {{}},
            }});
            const j1Pins = await wirePinsByName(j1.value.primitiveId, {{ 'VBUS': '5V', 'GND': 'GND' }});

            await eda.sch_SourceDocument.waitForPersistReady({{ projectId: uuid }});
            await eda.sch_Document.waitForAllDocsConsistent();
            return {{ paths, uuid, u1Pins, j1Pins }};
            """,
            tag="build_real_ic_case",
            timeout=60.0,
        )
        val = res.value
        proj_uuid = val["uuid"]
        print("Built real IC .eprj3:", json.dumps(val, ensure_ascii=False)[:400])

        for root in val.get("paths") or []:
            cand = Path(root) / slug
            if cand.exists():
                proj_disk_dir = cand
                break
        if not proj_disk_dir:
            raise RuntimeError(f"未找到落盘目录 {slug}")

        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.copytree(proj_disk_dir, dest_dir)
        for f in dest_dir.glob("*.eprj3"):
            f.rename(dest_dir / "cg-real-ic-charger.eprj3")
        (dest_dir / "expected.json").write_text(
            json.dumps(
                {
                    "description": "真实多引脚芯片 .eprj3 工程：TP4056(C16581) PROG=600R 过流(R13) + Type-C 16P(C2765186) CC1/CC2 漏 5.1k 下拉(R09)",
                    "expected_rules": ["R09", "R13"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print("Saved:", dest_dir)
    finally:
        if proj_uuid:
            try:
                bridge.invoke_code(
                    sid,
                    f"await eda.dmt_Project.deleteProject({json.dumps(proj_uuid)}); return true;",
                    tag="cleanup_ic_tmp",
                )
            except Exception:
                pass
        if proj_disk_dir and proj_disk_dir.exists():
            shutil.rmtree(proj_disk_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
