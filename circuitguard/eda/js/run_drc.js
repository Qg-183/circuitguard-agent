// Wait for canvas rebuild and run schematic DRC (verbose).
await eda.sch_Document.waitForAllDocsConsistent();
const violations = await eda.sch_Drc.check(true, false, true);
const passed = await eda.sch_Drc.check(true, false, false);
return {
  passed: Boolean(passed),
  violationCount: Array.isArray(violations) ? violations.length : 0,
  violations: Array.isArray(violations) ? violations : [],
};
