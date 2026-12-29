// Capture geometry from the editor, never infer pad centres from a picture.
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.pcb);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No PCB tab');
const components = [];
const attributes = await eda.pcb_PrimitiveAttribute.getAll();
for (const c of await eda.pcb_PrimitiveComponent.getAll()) {
  const id = c.getState_PrimitiveId();
  const pads = await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  const label = attributes.filter(a => a.getState_ParentPrimitiveId() === id && a.getState_Key() === 'Designator');
  components.push({id, ref: c.getState_Designator(), code: c.getState_SupplierId(),
    uid: c.getState_UniqueId(), at: [c.getState_X(), c.getState_Y()], rotation: c.getState_Rotation(),
    layer: c.getState_Layer(), locked: c.getState_PrimitiveLock(),
    label: label.map(a => ({at: [a.getState_X(), a.getState_Y()], angle: a.getState_Rotation(),
        size: a.getState_FontSize(), anchor: a.getState_AlignMode(), visible: a.getState_ValueVisible()})),
    pads: pads.map(p => ({num: p.getState_PadNumber(), x: p.getState_X(), y: p.getState_Y(),
      net: p.getState_Net(), layer: p.getState_Layer(), angle: p.getState_Rotation(), shape: p.getState_Pad()}))});
}
const holes = (await eda.pcb_PrimitivePad.getAll()).filter(p => p.getState_Hole() &&
  !p.getState_Metallization()).map(p => ({id: p.getState_PrimitiveId(),
  x: p.getState_X(), y: p.getState_Y(), shape: p.getState_Pad(), hole: p.getState_Hole(),
  metal: p.getState_Metallization(), layer: p.getState_Layer(), locked: p.getState_PrimitiveLock()}));
const outlines = (await eda.pcb_PrimitivePolyline.getAll()).map(p => ({id: p.getState_PrimitiveId(),
  layer: p.getState_Layer(), path: p.getState_Polygon().getSource(),
  width: p.getState_LineWidth(), locked: p.getState_PrimitiveLock()}));
const lines = (await eda.pcb_PrimitiveLine.getAll()).map(t => ({id: t.getState_PrimitiveId(),
  net: t.getState_Net(), layer: t.getState_Layer(), a: [t.getState_StartX(), t.getState_StartY()],
  b: [t.getState_EndX(), t.getState_EndY()], width: t.getState_LineWidth(), locked: t.getState_PrimitiveLock()}));
const vias = (await eda.pcb_PrimitiveVia.getAll()).map(v => ({id: v.getState_PrimitiveId(),
  net: v.getState_Net(), x: v.getState_X(), y: v.getState_Y(), drill: v.getState_HoleDiameter(),
  diameter: v.getState_Diameter(), locked: v.getState_PrimitiveLock()}));
const silk = (await eda.pcb_PrimitiveString.getAll()).map(t => ({id: t.getState_PrimitiveId(),
  text: t.getState_Text(), x: t.getState_X(), y: t.getState_Y(), size: t.getState_FontSize(),
  width: t.getState_LineWidth(), layer: t.getState_Layer(), angle: t.getState_Rotation()}));
const pours = (await eda.pcb_PrimitivePour.getAll()).map(p => ({id: p.getState_PrimitiveId(),
  net: p.getState_Net(), layer: p.getState_Layer(), path: p.getState_ComplexPolygon().getSource(),
  width: p.getState_LineWidth(), preserveSilos: p.getState_PreserveSilos()}));
return {components, holes, outlines, lines, vias, silk, pours};
