// Offline contract for the EDA 4.1.123 custom-layer import path.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const place = new AsyncFunction('eda','input',fs.readFileSync(path.join(__dirname,'../wishboard/eda/place.js'),'utf8'));
const layer = {id:71, type:'CUSTOM', name:'LeadShapeLayer', layerStatus:1};
const lamp = {ref:'D1',code:'C2286',at:[10,20],rotation:180};
const matched = '62b10f25130548cc8d861cd3df9de79c';
const calls = [];

function run({initial=true, footprint=matched, part=lamp, current=null, allocated=71,
              rename=true, imported=true, hidden=true, occupied=false}={}) {
  calls.length=0;
  let active=current;
  const component={getState_Designator:()=>part.ref,getState_SupplierId:()=>part.code,getState_PrimitiveId:()=>'one'};
  let parts=occupied?[component]:[];
  return place({
    sys_Environment:{isHalfOfflineMode:()=>true},
    dmt_Project:{getCurrentProjectInfo:async()=>({uuid:'test'})},
    dmt_EditorControl:{openDocument:async()=>'tab',waitForDocumentReady:async()=>true},
    pcb_PrimitiveComponent:{getAll:async()=>parts,modify:async()=>calls.push('place')},
    pcb_Layer:{
      getAllLayers:async()=>active?[active]:[],
      addCustomLayer:async()=>{calls.push('add');return allocated},
      modifyLayer:async(id,props)=>{
        calls.push('name');
        assert.equal(id,71);assert.equal(props.name,layer.name);
        if(rename) active=layer;
        return rename;
      },
      setLayerInvisible:async id=>{assert.equal(id,71);calls.push('hide');return hidden}
    },
    pcb_Document:{
      importChanges:async(sch,force)=>{
        calls.push('import');
        assert.equal(sch,'sch');assert.equal(force,true);parts=[component];return imported;
      },
      save:async()=>{calls.push('save');return true}
    },
    pcb_MathPolygon:{createPolygon:p=>p},pcb_PrimitivePolyline:{create:async()=>true}
  },{projectId:'test',schematic:'sch',pcb:'pcb',initial,parts:[part],devices:{C2286:{footprint}},
     width:10,height:10,holes:[]});
}
(async()=>{
  const normal=['import','place','save'];
  await run();
  assert.deepEqual(calls,['add','name','import','hide','place','save']);
  await run({current:{...layer,layerStatus:0}});
  assert.deepEqual(calls,['add','name','import','hide','place','save']);
  await run({current:layer});
  assert.deepEqual(calls,['import','hide','place','save']);
  for(const opts of [{initial:false},{footprint:'other'},{part:{...lamp,ref:'C1',code:'C0000'}}]){
    await run(opts);
    assert.deepEqual(calls,normal);
  }
  for(const opts of [{current:{...layer,name:'Documentation'}},{current:{...layer,type:'SIGNAL'}},
                     {allocated:72},{rename:false},{occupied:true}]){
    await assert.rejects(()=>run(opts),/drawing layer|not empty/);
    assert(!calls.includes('import'));
  }
  for(const opts of [{hidden:false},{imported:false}]){
    await assert.rejects(()=>run(opts),/drawing layer|Schematic import failed/);
    assert.equal(calls.filter(c=>c==='import').length,1);
    assert(!calls.includes('place')&&!calls.includes('save'));
  }
  console.log('LED layer contracts passed. 6 valid paths, 7 guarded failures.');
})().catch(error=>{console.error(error);process.exitCode=1});
