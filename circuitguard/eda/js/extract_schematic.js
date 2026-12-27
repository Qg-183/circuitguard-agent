// Extract project tree, schematic components, pins, netlist, and DRC status.
// Runs inside JLCEDA Pro CLI `invoke`.

await eda.dmt_Project.waitForReady();
const projectInfo = await eda.dmt_Project.getCurrentProjectInfo();
const schematics = await eda.dmt_Schematic.getAllSchematicsInfo();

const result = {
  project: projectInfo || {},
  schematics: [],
  netlistText: null,
  drcViolations: [],
};

for (const sch of schematics || []) {
  const schEntry = {
    name: sch.name,
    uuid: sch.uuid,
    pages: [],
  };
  const pages = sch.page || [];
  for (const page of pages) {
    const tabId = await eda.dmt_EditorControl.openDocument(page.uuid);
    if (tabId) {
      await eda.dmt_EditorControl.waitForDocumentReady(tabId);
    }
    await eda.sch_Document.waitForAllDocsConsistent();

    const comps = (await eda.sch_PrimitiveComponent.getAll()) || [];
    const compList = [];
    for (const c of comps) {
      const primId = typeof c.getState_PrimitiveId === "function" ? c.getState_PrimitiveId() : c.primitiveId;
      const designator = typeof c.getState_Designator === "function" ? c.getState_Designator() : c.designator;
      const name = typeof c.getState_Name === "function" ? c.getState_Name() : c.name;
      const otherProps = typeof c.getState_OtherProperty === "function" ? c.getState_OtherProperty() : (c.otherProperty || {});
      const compType = typeof c.getState_ComponentType === "function" ? c.getState_ComponentType() : c.componentType;
      const pinsRaw = primId ? (await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(primId)) || [] : [];
      const pins = pinsRaw.map((p) => ({
        number: typeof p.getState_PinNumber === "function" ? p.getState_PinNumber() : p.pinNumber,
        name: typeof p.getState_PinName === "function" ? p.getState_PinName() : p.pinName,
        electricalType: typeof p.getState_PinType === "function" ? p.getState_PinType() : p.pinType,
        net: typeof p.getState_Net === "function" ? p.getState_Net() : p.net,
        noConnect: typeof p.getState_NoConnect === "function" ? p.getState_NoConnect() : false,
      }));
      compList.push({
        primitiveId: primId,
        designator: designator || "",
        name: name || "",
        componentType: compType || "",
        properties: otherProps || {},
        pins,
      });
    }

    schEntry.pages.push({
      name: page.name,
      uuid: page.uuid,
      components: compList,
    });
  }
  result.schematics.push(schEntry);
}

await eda.sch_Document.waitForAllDocsConsistent();
try {
  result.netlistText = await eda.sch_Netlist.getNetlist("Protel2");
} catch (e) {
  result.netlistText = null;
}
try {
  const verbose = await eda.sch_Drc.check(true, false, true);
  result.drcViolations = Array.isArray(verbose) ? verbose : [];
} catch (e) {
  result.drcViolations = [];
}

return result;
