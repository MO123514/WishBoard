if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.pcb);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No PCB tab');
const drc = await eda.pcb_Drc.checkDetailed({includeGroups: true});
const rats = await eda.pcb_Document.getRatlines();
return {drc, rats};
