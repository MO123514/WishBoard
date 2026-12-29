// Keep designators outside courtyards and away from traces' layer transitions.
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.pcb);
if (!tab || !await eda.dmt_EditorControl.waitForDocumentReady(tab)) throw Error('No PCB tab');
const offsets = {
  U1:[104,207], U2:[-128,0], U3:[92,164], U4:[196,0],
  C1:[-150,0], C2:[-128,0], C3:[-100,-20], C4:[-100,0], C5:[140,0],
  C6:[0,90], C7:[-126,0], R1:[81,0], R2:[81,0], R3:[140,0], R4:[-75,84], D1:[0,84],
  J1:[-255,0], J2:[-305,0],
};
const components = await eda.pcb_PrimitiveComponent.getAll();
const labels = await eda.pcb_PrimitiveAttribute.getAll();
const refs = new Set(input.parts.map(p => p.ref));
const names = [];
for (const c of components) {
  const ref = c.getState_Designator();
  if (!refs.has(ref)) continue;
  const [dx,dy] = offsets[ref];
  const attr = labels.find(a => a.getState_ParentPrimitiveId() === c.getState_PrimitiveId() &&
                               a.getState_Key() === 'Designator');
  if (!attr) throw Error('Missing designator ' + ref);
  await eda.pcb_PrimitiveAttribute.modify(attr.getState_PrimitiveId(), {
    x: c.getState_X() + dx, y: c.getState_Y() + dy, layer: 3, alignMode: 5, rotation: 0,
    fontSize: 32, lineWidth: 6, valueVisible: true, keyVisible: false,
  });
  names.push(ref);
}
if (input.initial !== false) {
  const [x,y] = input.parts.find(p => p.ref === 'U1').at;
  const marks = [[x+490, y-225, 'WISHBOARD', 56], [x+490, y-300, 'STM32G030', 32],
                 [x+379, 110, 'UART 3V3', 32], [x+391, input.height-110, 'SWD', 32]];
  ['5V', 'GND', 'TX', 'RX'].forEach((t,i) => marks.push([x-140+i*100,210,t,31]));
  ['REF', 'CLK', 'IO', 'RST', 'GND'].forEach((t,i) => marks.push([x-190+i*100,input.height-210,t,31]));
  for (const [a,b,text,size] of marks) {
    if (!await eda.pcb_PrimitiveString.create(3,a,b,text,'default',size,size>40?8:6,5,0,false,0,false,true))
      throw Error('Missing legend ' + text);
  }
}
if (!await eda.pcb_Document.save()) throw Error('Legend save failed');
return names;
