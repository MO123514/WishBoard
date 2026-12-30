// Optional Node.js contract tests. No EDA, build records, or manufacturing data are produced.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const AsyncFunction = Object.getPrototypeOf(async function(){}).constructor;
const connect = new AsyncFunction('eda','input',fs.readFileSync(path.join(__dirname,'../wishboard/eda/connect.js'),'utf8'));
const input = {
  projectId:'test', schematicName:'sch',pageName:'page',notes:[],
  parts:[{ref:'R4',pins:{1:'LED_IO',2:'LED_A'}},
         {ref:'D1',code:'C2286',pins:{1:'LED_A',2:'GND'},sheet:[625,240],sheet_angle:180}],
  placed:[{ref:'D1',primitiveId:'lamp'},{ref:'R4',primitiveId:'resistor'}],
  devices:{C2286:{pinNames:{1:'A',2:'K'}}}
};
const ok = value => ({ok:true,value});
const diode = {x:625,y:240,properties:{'Supplier Part':'C2286','Manufacturer Part':'KT-0603R'},
  pins:[{pinNumber:'2',pinName:'K',x:645,y:240},{pinNumber:'1',pinName:'A',x:605,y:240}]};
const resistor = [{pinNumber:'2',x:445,y:240,side:'right'},{pinNumber:'1',x:405,y:240,side:'left'}];
const calls=[];
function run(lamp,geometry=[]){
  calls.length=0;
  return connect({
    sys_Environment:{isHalfOfflineMode:()=>true},
    dmt_Project:{getCurrentProjectInfo:async()=>({uuid:'test'})},
    sch_SourcePin:{getGeometry:async q=>ok(q.primitiveId==='lamp'?geometry:resistor)},
    sch_SourcePrimitiveComponent:{get:async()=>ok(lamp)},
    sch_SourcePrimitiveWire:{add:async w=>{calls.push([w.net,w.line]);return ok(true)}},
    sch_SourceDocument:{waitForPersistReady:async()=>ok(true)}
  },input);
}
(async()=>{
  await run(diode);
  const expected=[['LED_A',[[445,240],[605,240]]],['LED_IO',[[405,240],[355,240]]],['GND',[[645,240],[695,240]]]];
  assert.deepEqual(calls,expected);
  await run(null,diode.pins.map(p=>({...p,side:p.x<625?'left':'right'})));
  assert.deepEqual(calls,expected);
  for(const mismatch of [d=>d.pins[0].pinName='A',d=>d.pins[0].x=605,d=>d.pins[1].y=242,
                         d=>d.properties['Supplier Part']='C0000',d=>d.pins.pop(),d=>d.pins.reverse().pop()]){
    const d=JSON.parse(JSON.stringify(diode));mismatch(d);
    await assert.rejects(()=>run(d),/mismatch/);
    assert.equal(calls.length,0);
  }
  await assert.rejects(()=>run(diode,[diode.pins[0]]),/Unexpected symbol pins/);
  assert.equal(calls.length,0);
  console.log('LED pin contracts passed. 2 valid sources, 7 rejected before writes.');
})().catch(error=>{console.error(error);process.exitCode=1});
