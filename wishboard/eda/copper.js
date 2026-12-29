if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.pcb);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No PCB tab');
for (const t of input.lines) {
  if (!await eda.pcb_PrimitiveLine.create(t.net, t.layer, ...t.a, ...t.b, t.width, false))
    throw Error('Trace failed ' + JSON.stringify(t));
}
for (const v of input.vias) {
  if (!await eda.pcb_PrimitiveVia.create(v.net, v.x, v.y, v.drill, v.diameter))
    throw Error('Via failed ' + JSON.stringify(v));
}
if (input.initial !== false) {
  const w = input.width, h = input.height, s = 16;
  for (const layer of [2, 1]) {
    // A chamfered copper setback keeps all four M3 screw heads clear.
    const a = 265, b = 185;
    const path = eda.pcb_MathPolygon.createComplexPolygon([a,s,'L',w-a,s,w-a,b,w-b,a,w-s,a,
      w-s,h-a,w-b,h-a,w-a,h-b,w-a,h-s,a,h-s,a,h-b,b,h-a,s,h-a,s,a,b,a,a,b,a,s]);
    if (!path || !await eda.pcb_PrimitivePour.create('GND', layer, path, 'solid', false,
                                                'GND L' + layer, 1, 8, true)) throw Error('Pour failed');
  }
}
const regions = await eda.pcb_PrimitivePour.rebuildAllCopperRegions();
if (!await eda.pcb_Document.save()) throw Error('Copper save failed');
return {traces: input.lines.length, vias: input.vias.length, regions: regions.length};
