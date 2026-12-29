// This runs only in a new empty CLI window.
if (await eda.dmt_Project.getCurrentProjectInfo()) throw Error('Expected a blank editor');
if (!eda.sys_Environment.isHalfOfflineMode()) throw Error('Use half-offline mode for the local project');
const id = await eda.dmt_Project.createProject(
  input.name, input.name.toLowerCase(), undefined, undefined,
  'WishBoard / STM32 sensor node', undefined, EDMT_ProjectFileFormat.EPRJ3,
);
if (!id || !(await eda.dmt_Project.openProject(id)) || !(await eda.dmt_Project.waitForReady(id))) {
  throw Error('Could not open new local project ' + id);
}
// Half-offline builds can create Board1 while the project is opening.
let boards = await eda.dmt_Board.getAllBoardsInfo();
for (let t = 0; t < 80 && (!boards[0]?.schematic?.page?.length || !boards[0]?.pcb); ++t) {
  await new Promise(resolve => setTimeout(resolve, 250));
  boards = await eda.dmt_Board.getAllBoardsInfo();
}
if (boards.length !== 1) throw Error('Expected one board, got ' + boards.length);
if (!boards[0].pcb?.uuid || !boards[0].schematic?.page?.length) throw Error('Default board is not ready');
return {
  project: await eda.dmt_Project.getCurrentProjectInfo(),
  boards,
  schematics: await eda.dmt_Schematic.getAllSchematicsInfo(),
  roots: await eda.sys_FileSystem.getProjectsPaths(),
};
