// Style the functional areas after all source-level edits have been persisted.
if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.page);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No schematic tab');
const sync = async () => {
  if (!(await eda.sch_Document.waitForAllDocsConsistent()).ok) throw Error('Schematic not consistent');
};
await sync();
for (const [ref, x, top, w, h, caption] of input.frames) {
  if (!input.parts.some(p => p.ref === ref)) continue;
  const box = await eda.sch_PrimitiveRectangle.create(x, top, w, h, 0, 0, '#94B9BA', null, 1, 0, 'None');
  const title = await eda.sch_PrimitiveText.create(x+12, top-16, caption, 0, '#135669', 'Arial',
    10, true, false, false, 2);
  if (!box || !title) throw Error('Cannot create section ' + caption);
}
await sync();
if (!await eda.sch_Document.save()) throw Error('Schematic save failed');
return {boxes: (await eda.sch_PrimitiveRectangle.getAll()).length};
