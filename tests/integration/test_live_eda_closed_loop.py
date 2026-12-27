"""Live end-to-end integration test against a running, logged-in JLCEDA Pro desktop client."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from circuitguard.eda import EdaBridge, EdaBridgeError
from circuitguard.graph.extractor import build_graph_from_raw


def test_live_eda_create_place_extract_patch_drc(tmp_path: Path):
    """Prove full live read -> write -> wait-barriers -> re-verify -> DRC on JLCEDA Pro."""
    try:
        bridge = EdaBridge(evidence_dir=tmp_path / "evidence")
        doc = bridge.doctor()
    except EdaBridgeError as exc:
        pytest.skip(f"JLCEDA Pro CLI 不可用: {exc}")

    if not doc.ok or not (doc.value or {}).get("connected"):
        pytest.skip("JLCEDA Pro 桌面客户端未运行")

    resp = bridge._run_json(["open", "--headless"], tag="open_live_demo", timeout=45.0)
    assert resp.ok
    sid = resp.value["sessionId"]
    bridge._owned_sessions.add(sid)
    proj_uuid = None

    try:
        # 1. Create real .eprj3 project & place real LCSC components via Source API
        proj_slug = f"cg-live-{int(time.time())}"
        try:
            setup = bridge.invoke_code(
            sid,
            f"""
            const uuid = await eda.dmt_Project.createProject(
                '{proj_slug}',
                '{proj_slug}',
                undefined,
                undefined,
                'CircuitGuard live closed-loop integration test',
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

            let resDev = null;
            for (let attempt = 0; attempt < 6; attempt++) {{
                try {{
                    const sysLib = await eda.lib_LibrariesList.getSystemLibraryUuid();
                    const devs = await eda.lib_Device.search('0402', sysLib, undefined, undefined, 5, 1);
                    if (devs && devs.length) {{ resDev = devs[0]; break; }}
                }} catch (e) {{
                    await new Promise((r) => setTimeout(r, 1000));
                }}
            }}
            if (!resDev) {{
                throw new Error('无法从系统库获取测试器件 0402');
            }}
            const addRes = await eda.sch_SourcePrimitiveComponent.add({{
                projectId: uuid,
                schematicName: schName,
                pageName: pageName,
                libraryUuid: resDev.libraryUuid,
                name: resDev.name,
                x: 200,
                y: 200,
                designator: 'R1',
                properties: {{ Value: '35k' }},
            }});
            await eda.sch_SourceDocument.waitForPersistReady({{ projectId: uuid }});
            await eda.sch_Document.waitForAllDocsConsistent();
            return {{ uuid, schName, pageName, addRes }};
            """,
            tag="setup_and_place",
        )
        except EdaBridgeError as exc:
            if "尚未登录" in str(exc):
                pytest.skip("嘉立创EDA专业版客户端尚未登录账号，登录后即可运行器件库放置与原地写回闭环测试")
            raise
        val = setup.value
        proj_uuid = val["uuid"]
        assert val["addRes"]["ok"] is True
        prim_id = val["addRes"]["value"]["primitiveId"]
        sch_name = val["schName"]
        page_name = val["pageName"]

        # 2. Extract LIVE via our extract_schematic.js template
        ext = bridge.invoke_template(sid, "extract_schematic.js")
        graph = build_graph_from_raw(ext.value or {}, project_path="live")
        r1 = next((c for c in graph.components if c.designator == "R1"), None)
        assert r1 is not None, f"R1 not found in extracted components: {[c.designator for c in graph.components]}"

        # 3. Apply live patch via our apply_patch.js template (35k -> 30.9k)
        patch_resp = bridge.invoke_template(
            sid,
            "apply_patch.js",
            args_obj={
                "projectId": proj_uuid,
                "schematicName": sch_name,
                "pageName": page_name,
                "action": "update_value",
                "target": {"designator": "R1", "primitiveId": prim_id},
                "payload": {"properties": {"Value": "30.9k"}},
            },
        )
        assert patch_resp.value["applied"] is True

        # 4. Verify updated property persisted in Source API & run DRC
        verify = bridge.invoke_code(
            sid,
            f"""
            const detail = await eda.sch_SourcePrimitiveComponent.get({{
                projectId: {json.dumps(proj_uuid)},
                schematicName: {json.dumps(sch_name)},
                pageName: {json.dumps(page_name)},
                primitiveId: {json.dumps(prim_id)},
            }});
            return detail;
            """,
            tag="verify_updated_value",
        )
        assert verify.value["ok"] is True
        assert verify.value["value"]["properties"]["Value"] == "30.9k"

        drc = bridge.invoke_template(sid, "run_drc.js")
        assert "violationCount" in drc.value
    finally:
        if proj_uuid:
            try:
                bridge.invoke_code(
                    sid,
                    f"await eda.dmt_Project.deleteProject({json.dumps(proj_uuid)}); return true;",
                    tag="cleanup_project",
                )
            except Exception:
                pass
        bridge.close_session(sid, destroy=True)
