// Return raw bytes to the calling process. No untrusted file paths are used in the editor.
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId) throw Error('Wrong project');
const sch = input.kind === 'schematic';
const tab = await eda.dmt_EditorControl.openDocument(sch ? input.page : input.pcb);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No export tab');
const files = {};
async function collect(key, file) {
  if (!file || !file.size) throw Error('Empty export ' + key);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let text = '';
  for (let i = 0; i < bytes.length; i += 16384)
    text += String.fromCharCode(...bytes.subarray(i, i+16384));
  files[key] = btoa(text);
}
if (sch) {
  if (!(await eda.sch_Document.waitForAllDocsConsistent()).ok) throw Error('Unsynced sheet');
  await collect('Schematic.png', await eda.sch_ManufactureData.getPngFile('Schematic', {width: 2400}));
  await collect('Schematic.svg', await eda.sch_ManufactureData.getSvgFile('Schematic'));
} else if (input.kind === 'manufacture') {
  const api = eda.pcb_ManufactureData;
  await collect('BOM.tsv', await api.getBomFile('BOM','csv'));
  await collect('PickPlace.tsv', await api.getPickAndPlaceFile('PickPlace','csv','mm'));
  await collect('Gerber.zip', await api.getGerberFile('Gerber'));
  await collect('Test.ipc', await api.getIpcD356AFile('Test'));
} else if (input.kind === 'viewport') {
  await eda.pcb_Document.zoomToBoardOutline();
  await new Promise(resolve => setTimeout(resolve, 500));
  await collect('PCB.png', await eda.dmt_EditorControl.getCurrentRenderedAreaImage(tab));
} else if (input.kind === 'mechanical') {
  await collect('Board.step', await eda.pcb_ManufactureData.get3DFile('Board', 'step',
      ['Via', 'Component Model', 'Silkscreen'], 'Parts', false));
} else throw Error('Unknown export type');
return files;
