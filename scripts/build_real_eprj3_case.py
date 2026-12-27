"""Build a real JLCEDA Pro .eprj3 test project (cases/eprj3_real_power/) via the logged-in desktop app."""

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
        raise RuntimeError("未找到已登录的嘉立创EDA桌面窗口会话，请先打开并登录嘉立创EDA专业版。")

    slug = f"cg-real-power-{int(time.time())}"
    dest_dir = Path("cases/eprj3_real_power").resolve()

    proj_uuid = None
    proj_disk_dir = None
    try:
        res = bridge.invoke_code(
            sid,
            f"""
            const paths = await eda.sys_FileSystem.getProjectsPaths();
            const uuid = await eda.dmt_Project.createProject(
                '{slug}',
                '{slug}',
                undefined,
                undefined,
                'CircuitGuard real .eprj3 test case (R01 cap derating + R02 resistor power)',
                undefined,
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
                const schs2 = await eda.dmt_Schematic.getAllSchematicsInfo();
                schInfo = schs2[0];
            }}
            const schName = schInfo.name;
            const pageName = (schInfo.page && schInfo.page[0]) ? schInfo.page[0].name : 'P1';

            const devs = await eda.lib_Device.getByLcscIds(['C45783', 'C25905']);
            const capDev = devs.find((d) => String(d.supplierId || '').includes('C45783')) || devs[0];
            const resDev = devs.find((d) => String(d.supplierId || '').includes('C25905')) || devs[1];

            async function placeAndWire(dev, des, x, y, props, net1, net2) {{
                const add = await eda.sch_SourcePrimitiveComponent.add({{
                    projectId: uuid,
                    schematicName: schName,
                    pageName: pageName,
                    libraryUuid: dev.libraryUuid,
                    name: dev.name,
                    x, y,
                    designator: des,
                    properties: props,
                }});
                if (!add || !add.ok) throw new Error('add failed ' + des + ': ' + JSON.stringify(add));
                const pid = add.value.primitiveId;
                const geo = await eda.sch_SourcePin.getGeometry({{
                    projectId: uuid,
                    schematicName: schName,
                    pageName: pageName,
                    primitiveId: pid,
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
                        projectId: uuid,
                        schematicName: schName,
                        pageName: pageName,
                        line: [[px, py], [ex, ey]],
                        net: nets[i],
                    }});
                }}
                return {{ des, pid, pinCount: pins.length }};
            }}

            // C1: 22uF 6.3V across 12V & GND -> R01 CRITICAL
            const c1 = await placeAndWire(capDev, 'C1', 200, 200, {{ Value: '22uF', 'Voltage Rating': '6.3V' }}, '12V', 'GND');
            // R1: 100R 0402 across 12V & GND -> 1.44W >> 62.5mW -> R02 CRITICAL
            const r1 = await placeAndWire(resDev, 'R1', 200, 320, {{ Value: '100R' }}, '12V', 'GND');
            // C2: 22uF 25V across 5V & GND -> Healthy control component
            const c2 = await placeAndWire(capDev, 'C2', 420, 200, {{ Value: '22uF', 'Voltage Rating': '25V' }}, '5V', 'GND');

            await eda.sch_SourceDocument.waitForPersistReady({{ projectId: uuid }});
            await eda.sch_Document.waitForAllDocsConsistent();
            return {{ paths, uuid, slug: '{slug}', schName, pageName, items: [c1, r1, c2] }};
            """,
            tag="build_real_case",
            timeout=60.0,
        )
        val = res.value
        proj_uuid = val["uuid"]
        print("Built in JLCEDA Pro:", json.dumps(val, ensure_ascii=False, indent=2))

        # Locate persisted .eprj3 folder and copy to E:\比赛\嘉立创\circuitguard-agent\cases\eprj3_real_power
        for root in val.get("paths") or []:
            cand = Path(root) / slug
            if cand.exists():
                proj_disk_dir = cand
                break
        if not proj_disk_dir:
            raise RuntimeError(f"未在工程目录找到已落盘的 {slug}")

        if dest_dir.exists():
            shutil.rmtree(dest_dir)
        shutil.copytree(proj_disk_dir, dest_dir)

        # Normalize .eprj3 manifest filename for clean reproduction
        for f in dest_dir.glob("*.eprj3"):
            f.rename(dest_dir / "cg-real-power.eprj3")

        (dest_dir / "expected.json").write_text(
            json.dumps(
                {
                    "description": "真实嘉立创EDA .eprj3 工程：C1(6.3V 接 12V -> R01) + R1(100R 0402 接 12V -> R02) + C2(25V 接 5V 正常对照)",
                    "expected_rules": ["R01", "R02"],
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"Saved real .eprj3 test case to: {dest_dir}")
    finally:
        # Clean up temporary project from JLCEDA default C: projects folder
        if proj_uuid:
            try:
                bridge.invoke_code(
                    sid,
                    f"await eda.dmt_Project.deleteProject({json.dumps(proj_uuid)}); return true;",
                    tag="cleanup_temp_real_case",
                )
            except Exception:
                pass
        if proj_disk_dir and proj_disk_dir.exists():
            shutil.rmtree(proj_disk_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
