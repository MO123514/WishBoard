if (!eda.sys_Environment.isHalfOfflineMode()) throw Error('Use half-offline mode');
const version = eda.sys_Environment.getEditorCurrentVersion();
const roots = await eda.sys_FileSystem.getProjectsPaths();
if (input.blank) return {version, roots, project: (await eda.dmt_Project.getCurrentProjectInfo()) ?? null};
let project = await eda.dmt_Project.getCurrentProjectInfo();
for (let i=0; i < 160 && !project?.uuid; i++) {
  await new Promise(resolve => setTimeout(resolve, 250));
  project = await eda.dmt_Project.getCurrentProjectInfo();
}
if (!project?.uuid || !await eda.dmt_Project.waitForReady(project.uuid)) throw Error('Project is not ready');
project = await eda.dmt_Project.getCurrentProjectInfo();
const boards = await eda.dmt_Board.getAllBoardsInfo();
if (!project || boards.length !== 1 || !boards[0].pcb || boards[0].schematic?.page?.length !== 1)
  throw Error('Expected a single WishBoard PCB and schematic');
return {project, boards, version, roots};
