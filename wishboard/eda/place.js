// The PCB already belongs to this schematic. Only add the requested components.
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.pcb);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('PCB not ready');
const before = await eda.pcb_PrimitiveComponent.getAll();
if (input.initial !== false && before.length) throw Error('Target PCB is not empty');
const existing = new Set(before.map(c => c.getState_Designator()));
// This C2286 revision keeps the two lead outlines on a named custom layer.
// Without that layer the headless importer can wait on a layer mapping dialog.
// A pending import may already list all components but lose them on reopen.
const leadLayer = input.initial === true &&
  input.parts.some(p => p.ref === 'D1' && p.code === 'C2286') &&
  input.devices?.C2286?.footprint === '62b10f25130548cc8d861cd3df9de79c';
if (leadLayer) {
  const current = (await eda.pcb_Layer.getAllLayers()).find(l => l.id === 71);
  if (!current || current.layerStatus === 0) {
    const id = await eda.pcb_Layer.addCustomLayer();
    if (id !== 71 || !await eda.pcb_Layer.modifyLayer(id, {name:'LeadShapeLayer', color:'#cc9999'}))
      throw Error('Cannot create D1 lead drawing layer');
  }
  const layer = (await eda.pcb_Layer.getAllLayers()).find(l => l.id === 71);
  if (layer?.type !== 'CUSTOM' || layer.name !== 'LeadShapeLayer' || ![1,2].includes(layer.layerStatus))
    throw Error('D1 lead drawing layer mismatch');
}
if (!await eda.pcb_Document.importChanges(input.schematic, true)) throw Error('Schematic import failed');
if (leadLayer && !await eda.pcb_Layer.setLayerInvisible(71))
  throw Error('Cannot hide D1 lead drawing layer');
const components = await eda.pcb_PrimitiveComponent.getAll();
if (components.length !== existing.size + input.parts.length) throw Error('Imported component count mismatch');
for (const p of input.parts) {
  const c = components.find(c => c.getState_Designator() === p.ref);
  if (!c || existing.has(p.ref)) throw Error('Missing or existing part ' + p.ref);
  if (c.getState_SupplierId() !== p.code) throw Error('LCSC mismatch ' + p.ref + ' ' + c.getState_SupplierId());
  await eda.pcb_PrimitiveComponent.modify(c.getState_PrimitiveId(),
    {x: p.at[0], y: p.at[1], layer: 1, rotation: p.rotation, primitiveLock: p.ref.startsWith('J')});
}
if (input.initial !== false) {
  const {width: w, height: h, holes, hole_diameter: d} = input;
  const path = eda.pcb_MathPolygon.createPolygon([0, 0, 'L', w, 0, w, h, 0, h, 0, 0]);
  if (!path || !await eda.pcb_PrimitivePolyline.create('', 11, path, 4, true)) throw Error('Outline failed');
  for (const [x, y] of holes) {
    const hole = await eda.pcb_PrimitivePad.create(12, '', x, y, 0, ['ELLIPSE', d, d], '',
        ['ROUND', d], 0, 0, 0, false, 0, undefined, undefined, undefined, true);
    if (!hole) throw Error('NPTH creation failed');
  }
}
if (!await eda.pcb_Document.save()) throw Error('Layout save failed');
return {added: input.parts.map(p => p.ref), old: [...existing]};
