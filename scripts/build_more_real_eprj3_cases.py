"""Build 2 additional real JLCEDA Pro .eprj3 test cases (eprj3_real_clean & eprj3_real_led_dup)."""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

from circuitguard.eda import EdaBridge


def _build_one(bridge: EdaBridge, sid: str, folder_name: str, manifest_name: str, items_js: str, expected: dict) -> None:
    slug = f"{folder_name}-{int(time.time())}"
    dest_dir = Path("cases") / folder_name
    proj_uuid = None
    proj_disk_dir = None

    try:
        res = bridge.invoke_code(
            sid,
            f"""
            const paths = await eda.sys_FileSystem.getProjectsPaths();
            const uuid = await eda.dmt_Project.createProject(
                '{slug}', '{slug}', undefined, undefined,
                'CircuitGuard real .eprj3 test case', undefined,
                EDMT_ProjectFileFormat.EPRJ3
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

            const devs = await eda.lib_Device.getByLcscIds(['C45783', 'C25905', 'C2286']);
            const capDev = devs.find((d) => String(d.supplierId || '').includes('C45783')) || devs[0];
            const resDev = devs.find((d) => String(d.supplierId || '').includes('C25905')) || devs[1];
            const ledDev = devs.find((d) => String(d.supplierId || '').includes('C2286')) || devs[2] || resDev;

            async function placeAndWire(dev, des, x, y, props, net1, net2) {{
                const add = await eda.sch_SourcePrimitiveComponent.add({{
                    projectId: uuid, schematicName: schName, pageName: pageName,
                    libraryUuid: dev.libraryUuid, name: dev.name,
                    x, y, designator: des, properties: props,
                }});
                if (!add || !add.ok) throw new Error('add failed ' + des + ': ' + JSON.stringify(add));
                const pid = add.value.primitiveId;
                const geo = await eda.sch_SourcePin.getGeometry({{
                    projectId: uuid, schematicName: schName, pageName: pageName, primitiveId: pid,
                }});
                const pins = (geo && geo.ok && Array.isArray(geo.value)) ? geo.value : [];
                const nets = [net1, net2];
                for (let i = 0; i < Math.min(2, pins.length); i++) {{
                    const p = pins[i];
                    const px = p.x, py = p.y;
                    const dx = (p.side === 'left') ? -30 : (p.side === 'right' ? 30 : 0);
                    const dy = (p.side === 'top') ? 30 : (p.side === 'bottom' ? -30 : 0);
                    const ex = (dx === 0 && dy === 0) ? px + 30 : px + dx;
                    const ey = py + dy;
                    await eda.sch_SourcePrimitiveWire.add({{
                        projectId: uuid, schematicName: schName, pageName: pageName,
                        line: [[px, py], [ex, ey]], net: nets[i],
                    }});
                }}
                return {{ des, pid }};
            }}

            {items_js}

            await eda.sch_SourceDocument.waitForPersistReady({{ projectId: uuid }});
            await eda.sch_Document.waitForAllDocsConsistent();
            return {{ paths, uuid, slug: '{slug}' }};
            """,
            tag=f"build_{folder_name}",
            timeout=60.0,
        )
        val = res.value
        proj_uuid = val["uuid"]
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
            f.rename(dest_dir / manifest_name)
        (dest_dir / "expected.json").write_text(
            json.dumps(expected, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        print(f"Created real .eprj3 case: {dest_dir / manifest_name}")
    finally:
        if proj_uuid:
            try:
                bridge.invoke_code(
                    sid,
                    f"await eda.dmt_Project.deleteProject({json.dumps(proj_uuid)}); return true;",
                    tag="cleanup_tmp",
                )
            except Exception:
                pass
        if proj_disk_dir and proj_disk_dir.exists():
            shutil.rmtree(proj_disk_dir, ignore_errors=True)


def main() -> None:
    bridge = EdaBridge()
    sid = bridge.get_alive_user_session()
    if not sid:
        raise RuntimeError("未找到已登录的嘉立创EDA桌面窗口会话")

    # Real Case 2: LED directly across 5V-GND (R11) + 6.3V cap on 5V (R01: 5*1.5=7.5V > 6.3V)
    _build_one(
        bridge,
        sid,
        folder_name="eprj3_real_led_cap",
        manifest_name="cg-real-led-cap.eprj3",
        items_js="""
            await placeAndWire(ledDev, 'LED1', 200, 200, { Value: 'LED_RED' }, '5V', 'GND');
            await placeAndWire(capDev, 'C1', 380, 200, { Value: '22uF', 'Voltage Rating': '6.3V' }, '5V', 'GND');
        """,
        expected={
            "description": "真实 .eprj3 工程：LED1 直连 5V-GND 无限流电阻(R11) + C1 6.3V 电容接 5V 降额不足(R01)",
            "expected_rules": ["R01", "R11"],
        },
    )

    # Real Case 3: Clean control real .eprj3 (zero false positives)
    _build_one(
        bridge,
        sid,
        folder_name="eprj3_real_clean",
        manifest_name="cg-real-clean.eprj3",
        items_js="""
            await placeAndWire(capDev, 'C1', 200, 200, { Value: '22uF', 'Voltage Rating': '25V' }, '5V', 'GND');
            await placeAndWire(resDev, 'R1', 380, 200, { Value: '5.1k' }, '5V', 'GND');
        """,
        expected={
            "description": "真实 .eprj3 正确对照工程（25V 电容 + 5.1k 电阻接 5V-GND），期望零误报",
            "expected_rules": [],
        },
    )


if __name__ == "__main__":
    main()
