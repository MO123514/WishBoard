// Library aliases can be literal part numbers instead of a field expression.
// Keep the actual MPN, LCSC code, symbol, footprint and designator intact.
const {projectId, schematicName, pageName, placed} = input;
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
const systemKeys = new Set(['Symbol', 'SymbolName', 'Device', 'DeviceName', 'Devices',
  'Footprint', 'FootprintName', 'Footprints', 'Unique ID', 'Designator']);
const updated = [];
for (const {primitiveId, ref} of placed) {
  const q = {projectId, schematicName, pageName, primitiveId};
  const c = await eda.sch_SourcePrimitiveComponent.get(q);
  if (!c.ok) throw Error(JSON.stringify(c.error));
  const properties = Object.fromEntries(Object.entries(c.value.properties).filter(([k]) => !systemKeys.has(k)));
  const display = properties.Value && /^[RC]/.test(ref) ? '={Value}' : '={Manufacturer Part}';
  if (properties.Name === display && ref !== 'D1') continue;
  properties.Name = display;
  const edit = await eda.sch_SourcePrimitiveComponent.update({...q, properties});
  if (!edit.ok) throw Error(JSON.stringify(edit.error));
  const x = c.value.x + (ref === 'C3' ? 15 : ref === 'D1' ? 24 : ref.startsWith('U') ? -25 : -10);
  const y = c.value.y - (ref === 'C3' ? 10 : ref.startsWith('U') ? 39 : 22);
  const name = await eda.sch_SourcePrimitiveComponent.updateAttribute({
    ...q, key: 'Name', x, y, valueVisible: true, keyVisible: false,
  });
  if (!name.ok) throw Error(JSON.stringify(name.error));
  updated.push(ref);
}
const saved = await eda.sch_SourceDocument.waitForPersistReady({projectId});
if (!saved.ok) throw Error(JSON.stringify(saved.error));
return updated;
