// Apply a single schematic patch via SCH_Source* APIs and await both persist + canvas barriers.
// Expects `args` with: { projectId, schematicName, pageName, action, target, payload }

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
  // Fetch current component detail so we preserve non-internal properties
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
