// Apply a single schematic patch via SCH_Source* APIs and await both persist + canvas barriers.
// Expects injected `args` with: { projectId, schematicName, pageName, action, target, payload }

const p = typeof args === "string" ? JSON.parse(args) : args;
const identity = {
  projectId: p.projectId,
  schematicName: p.schematicName,
  pageName: p.pageName,
};

const INTERNAL_KEYS = new Set([
  "Symbol", "SymbolName", "Device", "DeviceName", "Devices",
  "Footprint", "FootprintName", "Footprints", "Unique ID",
]);

function sanitizeProps(props) {
  const clean = {};
  for (const [k, v] of Object.entries(props || {})) {
    if (!INTERNAL_KEYS.has(k)) {
      clean[k] = v;
    }
  }
  return clean;
}

let opResult = null;

if (p.action === "update_value") {
  const detail = await eda.sch_SourcePrimitiveComponent.get({
    ...identity,
    primitiveId: p.target.primitiveId,
  });
  if (!detail || !detail.ok) {
    return { applied: false, error: detail?.error || "component not found" };
  }
  const merged = sanitizeProps(detail.value?.properties || {});
  for (const [k, v] of Object.entries(p.payload.properties || {})) {
    if (!INTERNAL_KEYS.has(k)) {
      merged[k] = v;
    }
  }
  opResult = await eda.sch_SourcePrimitiveComponent.update({
    ...identity,
    primitiveId: p.target.primitiveId,
    properties: merged,
  });
} else if (p.action === "set_no_connect") {
  opResult = await eda.sch_SourcePin.setNoConnect({
    ...identity,
    primitiveId: p.target.primitiveId,
    pinNumber: String(p.target.pinNumber),
    noConnect: Boolean(p.payload.noConnect ?? true),
  });
} else if (p.action === "add_net_label") {
  opResult = await eda.sch_SourcePrimitiveAttribute.addNetLabel({
    ...identity,
    x: p.payload.x,
    y: p.payload.y,
    net: p.payload.net,
  });
} else if (p.action === "add_component") {
  // Real LCSC basic part placement + pin geometry wiring + net labels
  const ctype = String(p.payload.type || "resistor").toLowerCase();
  const lcscId = p.payload.lcscId || (ctype === "capacitor" ? "C45783" : "C25905");
  const devs = await eda.lib_Device.getByLcscIds([lcscId]);
  const dev = devs && devs[0];
  if (!dev) {
    return { applied: false, error: `LCSC part ${lcscId} unavailable (login required)` };
  }
  const x = Number(p.payload.x ?? 600);
  const y = Number(p.payload.y ?? 200);
  const des = String(p.payload.designator || (ctype === "capacitor" ? "C901" : "R901"));
  const props = { Value: String(p.payload.value || (ctype === "capacitor" ? "100nF" : "4.7k")) };
  opResult = await eda.sch_SourcePrimitiveComponent.add({
    ...identity,
    libraryUuid: dev.libraryUuid,
    name: dev.name,
    x,
    y,
    designator: des,
    properties: props,
  });
  if (opResult && opResult.ok) {
    const pid = opResult.value.primitiveId;
    const geo = await eda.sch_SourcePin.getGeometry({ ...identity, primitiveId: pid });
    const pins = (geo && geo.ok && Array.isArray(geo.value)) ? geo.value : [];
    const nets = [p.payload.net_a || "", p.payload.net_b || ""];
    for (let i = 0; i < Math.min(2, pins.length); i++) {
      if (!nets[i]) continue;
      const pin = pins[i];
      const dx = pin.side === "left" ? -30 : (pin.side === "right" ? 30 : 0);
      const dy = pin.side === "top" ? 30 : (pin.side === "bottom" ? -30 : 0);
      const ex = (dx === 0 && dy === 0) ? pin.x + 30 : pin.x + dx;
      const ey = pin.y + dy;
      await eda.sch_SourcePrimitiveWire.add({
        ...identity,
        line: [[pin.x, pin.y], [ex, ey]],
        net: String(nets[i]),
      });
    }
  }
} else {
  return { applied: false, error: `unsupported action: ${p.action}` };
}

if (!opResult || !opResult.ok) {
  return { applied: false, error: opResult?.error || "source api failed" };
}

await eda.sch_SourceDocument.waitForPersistReady({ projectId: p.projectId });
await eda.sch_Document.waitForAllDocsConsistent();

return {
  applied: true,
  result: opResult.value,
};
