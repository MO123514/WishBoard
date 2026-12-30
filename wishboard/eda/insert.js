// This script operates on a new project or a staging copy only.
const {projectId, schematicName, pageName, parts, notes} = input;
const page = {projectId, schematicName, pageName};
const project = await eda.dmt_Project.getCurrentProjectInfo();
if (!projectId || project?.uuid !== projectId || !eda.sys_Environment.isHalfOfflineMode())
  throw Error('Unexpected editor or project');
function confirm(r, label) {
  if (!r?.ok) throw Error(label + ' ' + JSON.stringify(r?.error));
  return r.value;
}
const devices = {};
for (const p of parts) {
  if (devices[p.code]) continue;
  const matches = await eda.lib_Device.getByLcscIds(p.code, undefined, true);
  const list = Array.isArray(matches) ? matches : [matches];
  const d = list.find(m => m?.otherProperty?.['Supplier Part'] === p.code);
  if (!d?.libraryUuid || !d.name || !d.footprint || !d.symbol) throw Error('No exact LCSC match for ' + p.code);
  const symbol = await eda.lib_Symbol.getGeometry(d.symbol.uuid, d.symbol.libraryUuid);
  const footprint = await eda.lib_Footprint.getGeometry(d.footprint.uuid, d.footprint.libraryUuid);
  const expected = Object.keys(p.pins).sort().join();
  if (symbol.pins.map(k => k.pinNumber).sort().join() !== expected ||
      footprint.pads.map(k => k.padNumber).sort().join() !== expected)
    throw Error('Symbol or footprint pin mismatch for ' + p.code);
  devices[p.code] = {name: d.name, libraryUuid: d.libraryUuid, model: d.otherProperty['Manufacturer Part'],
    package: d.otherProperty['Supplier Footprint'], footprint: d.footprint.uuid, symbol: d.symbol.uuid,
    pinNames: Object.fromEntries(symbol.pins.map(k => [k.pinNumber, k.pinName]))};
  if (p.ref === 'D1' && (devices[p.code].pinNames['1'] !== 'A' || devices[p.code].pinNames['2'] !== 'K'))
    throw Error('D1 polarity changed in the library');
}
const placed = [];
for (const p of parts) {
  const {name, libraryUuid} = devices[p.code];
  const added = confirm(await eda.sch_SourcePrimitiveComponent.add({...page, name, libraryUuid,
      x: p.sheet[0], y: p.sheet[1], rotation: p.sheet_angle, designator: p.ref}), 'Place ' + p.ref);
  if (!added.primitiveId || added.designator !== p.ref) throw Error('Unexpected reference ' + JSON.stringify(added));
  placed.push({ref: p.ref, primitiveId: added.primitiveId});
}
confirm(await eda.sch_SourceDocument.waitForPersistReady({projectId}), 'Place and persist');
return {placed, devices};
