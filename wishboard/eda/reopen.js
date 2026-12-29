if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId ||
    !eda.sys_Environment.isHalfOfflineMode()) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.pcb);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No PCB tab');
if (!await eda.pcb_Document.save()) throw Error('Cannot persist PCB');
if (!await eda.dmt_EditorControl.closeDocument(tab)) throw Error('Cannot release PCB');
return true;
