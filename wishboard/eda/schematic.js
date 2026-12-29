if ((await eda.dmt_Project.getCurrentProjectInfo())?.uuid !== input.projectId) throw Error('Wrong project');
const tab = await eda.dmt_EditorControl.openDocument(input.page);
if (!tab || !(await eda.dmt_EditorControl.waitForDocumentReady(tab))) throw Error('No schematic tab');
const synced = await eda.sch_Document.waitForAllDocsConsistent();
if (!synced?.ok) throw Error('Schematic not consistent ' + JSON.stringify(synced));
const netlist = JSON.parse(await eda.sch_Netlist.getNetlist());
const drc = await eda.sch_Drc.check(true, false, true);
return {netlist, drc};
