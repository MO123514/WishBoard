'use strict';
// Positions are native editor readback (mil). Only display labels are repositioned.
function boardView(board,design,showBudget){
  const W=Number(design.width),H=Number(design.height);
  const components=board.components, traces=board.lines, vias=board.vias;
  const diff=active.diff;
  const showDelta=()=>$('delta')?.getAttribute('aria-pressed')==='true';
  const branches=(diff?.paths||[]).map(p=>({...traces[p.index],a:p.a,b:p.b}));
  const newVias=new Set((diff?.vias||[]).map(i=>vias[i]));
  const newParts=new Set(diff?.components||[]);
  const nets=[...new Set(components.flatMap(c=>c.pads.map(p=>p.net)).filter(Boolean))].sort();
  const opt=(name,value)=>`<option value="${h(value)}">${h(name)}</option>`;
  scene(`<svg viewBox="-70 -85 ${W+140} ${H+170}" id="copperMap" font-family="Consolas,monospace" aria-label="实际铜线与焊盘图"></svg>`,'');
  const top=$('drawing').querySelector('.float');
  top.className='layerbar row';
  top.innerHTML=`<select id="layer" aria-label="选择图层">${opt('双层','both')}${opt('顶层','1')}${opt('底层','2')}</select>
    <select id="netname" aria-label="高亮网络">${opt('全部网络','')}${nets.map(n=>opt(n,n)).join('')}</select>
    ${diff?'<button id="delta" aria-pressed="false" title="淡化保留部分，高亮改版新增器件、走线和过孔">看新增</button>':''}
    <button id="labels" aria-pressed="true">位号</button><button id="stats" title="查看走线数据">统计</button>`;
  const colors=['','#46dbc2','#ffab5e'], bg='#112338';
  const subset=(list,net,layer)=>list.filter(t=>(!net||t.net===net)&&(layer==='both'||Number(layer)===t.layer));
  const length=list=>list.reduce((sum,t)=>sum+Math.hypot(t.b[0]-t.a[0],t.b[1]-t.a[1])*.0254,0);
  const selected=()=>[$('netname').value,$('layer').value];
  const bounds=components.map(c=>{
    const boxes=c.pads.map(p=>{
      let [w,t]=p.shape.slice(1,3).map(Number);
      if(Math.abs(p.angle)%180===90)[w,t]=[t,w];
      return [Number(p.x)-w/2,H-p.y-t/2,Number(p.x)+w/2,H-p.y+t/2];
    });
    return [Math.min(...boxes.map(b=>b[0]))-8,Math.min(...boxes.map(b=>b[1]))-8,
      Math.max(...boxes.map(b=>b[2]))+8,Math.max(...boxes.map(b=>b[3]))+8];
  });
  const labelPositions=[];
  const obstacles=[...bounds,...board.holes.map(h=>[h.x-80,H-h.y-80,h.x+80,H-h.y+80]),
    ...vias.map(v=>[v.x-20,H-v.y-20,v.x+20,H-v.y+20])];
  // Sample the trace centres for label clearance, including diagonal runs.
  const wireZones=traces.flatMap(t=>{
    const count=Math.max(1,Math.ceil(Math.hypot(t.b[0]-t.a[0],t.b[1]-t.a[1])/15));
    return Array.from({length:count+1},(_,i)=>{
      const x=t.a[0]+(t.b[0]-t.a[0])*i/count,y=H-t.a[1]-(t.b[1]-t.a[1])*i/count,r=t.width/2+5;
      return [x-r,y-r,x+r,y+r];
    });
  });
  for(const [i,b] of bounds.entries()){
    const cx=(b[0]+b[2])/2, cy=(b[1]+b[3])/2;
    const width=components[i].ref.length*11+8;
    const options=[[cx,b[1]-31],[cx,b[3]+31],[b[2]+width+12,cy],[b[0]-width-12,cy],
      [b[0]-width-8,b[1]-24],[b[2]+width+8,b[1]-24],[b[0]-width-8,b[3]+24],[b[2]+width+8,b[3]+24]];
    const part=components[i];
    if(['R1','R2'].includes(part.ref)&&Math.abs(part.pads[0].y-part.pads[1].y)>1)
      options.unshift([cx+86,cy+(part.ref==='R1'?10:-10)]);
    if(part.label?.[0]?.visible&&part.label[0].anchor===5)
      options.unshift([part.label[0].at[0],H-part.label[0].at[1]]);
    const overlaps=([x,y],t)=>x+width>t[0]&&x-width<t[2]&&y+21>t[1]&&y-21<t[3];
    const valid=options.filter(([x,y])=>x-width>0&&x+width<W&&y>18&&y<H-18
      && !obstacles.some(t=>overlaps([x,y],t)));
    const point=valid.find(p=>!wireZones.some(t=>overlaps(p,t)))||valid[0];
    labelPositions.push(point);
    if(point)obstacles.push([point[0]-width,point[1]-21,point[0]+width,point[1]+21]);
  }
  function render(){
    const [net,layer]=selected();
    const focus=showDelta();
    const labels=$('labels').getAttribute('aria-pressed')==='true';
    const muted=n=>net&&n!==net ? .13 : 1;
    let html=`<rect width="${W}" height="${H}" fill="${bg}" stroke="#547793" stroke-width="4" rx="5"/>`;
    for(const hole of board.holes)html+=`<circle cx="${+hole.x}" cy="${H-hole.y}" r="${hole.hole[1]/2}" fill="var(--rail)" stroke="#8699a9" stroke-width="4"/>`;
    for(const l of [2,1]){
      if(layer!=='both'&&Number(layer)!==l)continue;
      function drawTrace(t,context=false){
        const path=`M${+t.a[0]} ${H-t.a[1]} L${+t.b[0]} ${H-t.b[1]}`;
        const added=focus&&!context;
        const opacity=muted(t.net)*(context ? .60 : 1);
        html+=`<path d="${path}" fill="none" stroke="${context?'#55708a':colors[l]}" stroke-width="${+t.width}" stroke-linecap="round" opacity="${opacity}" data-net="${h(t.net)}"${added?' data-added="line"':''}><title>${added?'新增 · ':''}${h(t.net)} · ${l===1?'顶层':'底层'} · ${+t.width} mil</title></path>`;
      }
      for(const t of traces)if(t.layer===l)drawTrace(t,focus);
      if(focus)for(const t of branches)if(t.layer===l)drawTrace(t);
    }
    for(const v of vias){
      const added=focus&&newVias.has(v);
      html+=`<g data-net="${h(v.net)}" opacity="${muted(v.net)}"${added?' data-added="via"':''}><circle cx="${+v.x}" cy="${H-v.y}" r="${v.diameter/2}" fill="${focus&&!added?'#55708a':'#f0c87a'}"/><circle cx="${+v.x}" cy="${H-v.y}" r="${v.drill/2}" fill="${bg}"/><title>${added?'新增 · ':''}${h(v.net)} · 过孔</title></g>`;
    }
    for(const [i,c]of components.entries()){
      const b=bounds[i],visible=c.pads.some(p=>(!net||p.net===net)&&(layer==='both'||p.layer===12||p.layer===+layer));
      const added=focus&&newParts.has(i),old=focus&&!added;
      if(!visible&&layer==='2'&&!net)continue;
      if(visible&&(added||labels&&!old))html+=`<rect x="${b[0]}" y="${b[1]}" width="${b[2]-b[0]}" height="${b[3]-b[1]}" stroke="${added?'#ffcf74':'#869eb6'}" stroke-width="${added?4:2}" rx="6" fill="none"${added?' data-added="part"':''}/>`;
      for(const p of c.pads){
        if(layer!=='both'&&p.layer!==12&&+layer!==p.layer)continue;
        const [shape,w,t]=p.shape;
        html+=`<g data-net="${h(p.net)}" transform="translate(${+p.x} ${H-p.y}) rotate(${-p.angle||0})" opacity="${muted(p.net)}">
        <rect x="${-w/2}" y="${-t/2}" width="${+w}" height="${+t}" rx="${shape==='RECT'?1:Math.min(w,t)/2}" fill="${old?'#516983':net===p.net&&net?'#fff':added?'#ffda90':'#e0c68f'}"/>
        <title>${h(c.ref)}.${h(p.num)} · ${h(p.net||'NC')}</title></g>`;
      }
      const point=labelPositions[i];
      if(labels&&visible&&point&&!old)html+=`<text x="${point[0]}" y="${point[1]+11}" text-anchor="middle" font-size="34" font-weight="bold" fill="${added?'#ffda90':'#f6f9ff'}" stroke="${bg}" stroke-width="9" paint-order="stroke">${h(c.ref)}</text>`;
    }
    $('copperMap').innerHTML=html;
    if(focus){
      const extra=subset(branches,net,layer);
      const count=[...newVias].filter(v=>!net||net===v.net).length;
      $('footer').innerHTML=`<span class="legend">新增 ${length(extra).toFixed(2)} mm</span><span>${count} 个新过孔</span><span class="legend kept">保留</span><div class="spacer"></div><span>按选中图层和网络统计 · 未显示铺铜</span>`;
      return;
    }
    const lines=subset(traces,net,layer);
    $('footer').innerHTML=`<span class="legend">顶层</span><span class="legend back">底层</span><span>${lines.length} 段 · ${length(lines).toFixed(1)} mm</span><span>${vias.filter(v=>!net||net===v.net).length} 个过孔</span><div class="spacer"></div><span>${active.planned?'规划预览 · 待 EDA 检查':'回读数据 · 未显示铺铜'}</span>`;
  }
  $('layer').onchange=$('netname').onchange=render;
  if(diff)$('delta').onclick=()=>{
    $('delta').setAttribute('aria-pressed',String(!showDelta()));render();
  };
  $('labels').onclick=()=>{
    $('labels').setAttribute('aria-pressed',String($('labels').getAttribute('aria-pressed')!=='true'));render();
  };
  $('copperMap').onclick=e=>{
    const target=e.target.closest('[data-net]');
    if(target){const n=target.dataset.net;$('netname').value=$('netname').value===n?'':n;render()}
  };
  $('stats').onclick=()=>{
    const [net,layer]=selected(), focus=showDelta(), list=subset(focus?branches:traces,net,layer);
    const holes=focus?[...newVias]:vias;
    modal(focus?'新增走线统计':'走线统计',`<p>${focus?'仅统计本次改版新增的路径。已扣除原有线段的重叠区间。':''}按当前图层和网络统计直线铜迹。铺铜和焊盘内部连接不计入长度，过孔按网络计数。</p>
    ${active.review?`<details open><summary>整板几何检查</summary>
      ${kv('底层线长',active.review.bottom_mm+' mm')}
      ${kv('非水平、垂直或 45° 的线段',active.review.other_angles)}
      ${kv('夹角小于 90° 的分支',active.review.acute_junctions.length)}
      ${active.review.acute_junctions.map(a=>kv(a.net,a.degrees+'° · '+a.mil.join(', ')+' mil')).join('')}
      ${active.diff?kv('走线 · 保留 / 新增 / 移除',[active.diff.lines_kept,active.diff.lines_new,active.diff.lines_removed].join(' / '))+kv('过孔 · 保留 / 新增 / 移除',[active.diff.vias_kept,active.diff.vias_new,active.diff.vias_removed].join(' / ')):''}
      <small>仅统计线段中心线，最终连通性和间距以嘉立创 DRC 为准。</small></details>`:''}
    <div class="card">${kv('总线长',length(list).toFixed(2)+' mm')}${kv('线宽',[...new Set(list.map(t=>t.width))].join(' / ')+(list.length?' mil':'—'))}${kv('短于 0.5 mm 的线段',list.filter(t=>length([t])<.5).length)}</div>
    <table><thead><tr><th>网络</th><th>段数</th><th>长度 mm</th><th>过孔</th></tr></thead><tbody>${nets.filter(n=>!net||net===n).map(n=>{
      const lines=list.filter(t=>t.net===n);
      return `<tr><td>${h(n)}</td><td>${lines.length}</td><td>${length(lines).toFixed(2)}</td><td>${holes.filter(v=>v.net===n).length}</td></tr>`;
    }).join('')}</tbody></table><p>位号为阅读方便自动排放，焊盘显示外形。实际丝印和钻孔请查看原始工程及制造文件。</p>`);
    if(active.trace&&typeof draw==='function'){
      const b=document.createElement('button');
      b.className='primary full';b.textContent='查看'+(net?' '+net+' ':'全部网络的')+'线宽依据';
      $('modalBody').appendChild(b);
      b.onclick=async()=>{
        $('modal').close();if(showBudget)showBudget();else await draw('widths');
        const target=[...document.querySelectorAll('.wr-net')].find(row=>row.dataset.name===net);
        if(target){target.open=true;target.scrollIntoView({block:'start'})}
      };
    }
  };
  render();
}
