if (!eda.sys_Environment.isHalfOfflineMode()) throw Error('Use half-offline mode');
const version = eda.sys_Environment.getEditorCurrentVersion();
// Let the first invocation finish while the new renderer opens its project.
// Repeated waits inside that invocation can block the initial editor load.
if (input.probe) return {version};
let project = await eda.dmt_Project.getCurrentProjectInfo();
if (input.blank || !project?.uuid) return {version, project: project ?? null};
if (!await eda.dmt_Project.waitForReady(project.uuid, 15000)) return {version, project: null};
const loaded = project.uuid;
project = await eda.dmt_Project.getCurrentProjectInfo();
const boards = await eda.dmt_Board.getAllBoardsInfo();
if (project?.uuid !== loaded || boards.length !== 1 || !boards[0].pcb || boards[0].schematic?.page?.length !== 1)
  throw Error('Expected a single WishBoard PCB and schematic');
return {project, boards, version};
