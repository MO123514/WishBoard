const {projectId, schematicName, pageName, placed, parts, notes} = input;
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
function confirm(r, label) {
  if (!r?.ok) throw Error(label + ' ' + JSON.stringify(r?.error));
  return r.value;
}
const vector = {left: [-1, 0], right: [1, 0], top: [0, 1], bottom: [0, -1]};
const page = {projectId, schematicName, pageName};
const occupied = new Map();
const pinsByRef = new Map();
const operations = [];
for (const p of parts) {
  const {primitiveId} = placed.find(f => f.ref === p.ref);
  const origin = {...page, primitiveId};
  const pins = confirm(await eda.sch_SourcePin.getGeometry(origin), p.ref);
  if (pins.map(k => k.pinNumber).sort().join() !== Object.keys(p.pins).sort().join())
    throw Error('Unexpected symbol pins at ' + p.ref);
  for (const pin of pins) {
    const net = p.pins[pin.pinNumber];
    if (net === null) {
      operations.push({nc: {...origin, pinId: pin.pinId, noConnect: true}});
      continue;
    }
    const key = [pin.x, pin.y].join();
    if (occupied.has(key)) throw Error('Overlapping pins at ' + key);
    occupied.set(key, net);
    pinsByRef.set(p.ref + '.' + pin.pinNumber, {pin, net});
  }
}
function link(first, waypoints, last, label = true) {
  const a = pinsByRef.get(first);
  if (!a) return;
  const b = pinsByRef.get(last);
  if (last && b?.net !== a.net) throw Error('Link endpoints disagree ' + first + ' ' + last);
  const line = [[a.pin.x, a.pin.y], ...waypoints];
  if (b) line.push([b.pin.x, b.pin.y]);
  for (let i = 1; i < line.length; ++i)
    if (line[i-1][0] !== line[i][0] && line[i-1][1] !== line[i][1]) throw Error('Non-orthogonal ' + first);
  operations.push({wire: {...page, line, ...(label ? {net:a.net} : {})}});
  pinsByRef.delete(first);
  if (last) pinsByRef.delete(last);
}
link('U2.3', [[390,675]], 'C1.1');
link('U2.2', [[685,695]], 'C2.1');
// The three wires must end at the junction. A bend alone can appear joined on screen.
link('U2.1', [[630,655],[630,600]], null);
link('C1.2', [[390,600],[630,600]], null);
link('C2.2', [[685,600],[630,600]], null);
link('C3.1', [], 'C4.1');
link('C3.2', [], 'C4.2');
link('R1.1', [[865,675],[865,605]], 'R2.1');
link('R3.2', [[235,285],[235,235]], 'C5.1');
link('C6.1', [[860,495],[860,425]], 'U3.2');
link('C6.2', [[1050,495],[1050,425]], 'U3.5');
link('R4.2', [], 'D1.1');
for (const [key,{pin, net}] of pinsByRef) {
  const [dx,dy] = vector[pin.side.toLowerCase()];
  const length = /^[UJ]/.test(key) ? 75 : 50;
  const line = [[pin.x,pin.y],[pin.x+length*dx,pin.y+length*dy]];
  operations.push({wire: {...page,line,net}});
}
for (const op of operations) {
  if (op.nc) confirm(await eda.sch_SourcePin.setNoConnect(op.nc), 'No connect');
  else confirm(await eda.sch_SourcePrimitiveWire.add(op.wire), op.wire.net);
}
for (const [x, y, text] of notes)
  confirm(await eda.sch_SourcePrimitiveText.add({...page, x, y, text}), text);
confirm(await eda.sch_SourceDocument.waitForPersistReady({projectId}), 'Persist nets');
return {wired: occupied.size, noConnect: operations.length - occupied.size};
