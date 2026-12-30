'use strict';
const $ = id => document.getElementById(id);
const escapeHtml = s => String(s ?? '').replace(/[<>&"']/g, c => ({'<':'&lt;','>':'&gt;','&':'&amp;','"':'&quot;',"'":'&#39;'}[c]));
const h = escapeHtml;
const paths = {
  plus:'M12 5v14M5 12h14',minus:'M5 12h14',search:'M17 17l5 5M19 11a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  folder:'M3 19V5h7l2 3h9v11zM3 11h18',panel:'M3 4h18v16H3zM9 4v16',
  sliders:'M3 7h5m4 0h9M3 17h10m4 0h4M12 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 2.8q-1 .5-1 2M12 17v.2',
  spark:'M10 4q1 8 8 9-7 1-8 9-1-8-8-9 7-1 8-9M19 2v6m-3-3h6',
  arrow:'M4 12h16m-6-6 6 6-6 6',up:'M12 20V4m-6 6 6-6 6 6',down:'M6 9l6 6 6-6',
  moon:'M20 15A9 9 0 0 1 9 3a9.5 9.5 0 1 0 11 12Z',sun:'M17 12a5 5 0 1 1-10 0 5 5 0 1 1 10 0M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5',
  temp:'M14 14V5a3 3 0 1 0-6 0v9a5 5 0 1 0 6 0ZM11 9v8m0 0h.1M17 6h3m-3 4h2',
  board:'M3 4h18v16H3zM7 8h6v6H7zM16 8h1m-1 4h1M7 17h10',
  download:'M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5',close:'M6 6l12 12M6 18 18 6',
  history:'M3 4v6h6M3 10a9 9 0 1 1 2 8M12 7v5l3 2',fit:'M3 9V4h5M16 4h5v5M3 15v5h5m8 0h5v-5',
  chip:'M5 5h14v14H5zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3M9 9h6v6H9z'
};
const icon = name => `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="1.75"><path d="${paths[name]}"/></svg>`;
const kv = (a,b) => `<div class="kv"><span>${h(a)}</span><b>${h(b)}</b></div>`;
const button = (id,label,kind='soft full') => `<button type="button" id="${id}" class="${kind}">${label}</button>`;
const date = n => new Date(n).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false});
function modal(title,body) {
  $('modalTitle').textContent=title;
  $('modalBody').innerHTML=body;
  if (!$('modal').open) $('modal').showModal();
}
function details(title,data) {
  return `<details><summary>${h(title)}</summary><pre>${h(JSON.stringify(data,null,2))}</pre></details>`;
}
function pinInfo(ref) {
  const p=active.design.parts.find(v=>v.ref===ref);
  modal(`${p.ref} · ${p.value}`,`<p>立创商城编号 ${h(p.code)}</p>${kv('中心坐标 · mm',p.at.map(v=>(v*.0254).toFixed(2)).join(' , '))}<div class="card">${Object.entries(p.pins).map(([k,v])=>kv('引脚 '+k,v||'NC')).join('')}</div>${button('locate','定位到布局')}`);
  $('locate').onclick=()=>{
    $('modal').close(); draw('layout');
    const el=document.querySelector(`.part[data-part="${CSS.escape(ref)}"]`);
    el.classList.add('selected');
  };
}
function layout(d, angled=false, planned=null) {
  const W=d.width,H=d.height;
  const boxes={U1:[264,208],U2:[122,118],U3:[124,137],U4:[190,79],J1:[400,100],J2:[500,100]};
  const tags={U1:[90,-185],U2:[-113,8],U3:[97,-154],U4:[171,9],C1:[0,75],C2:[-106,9],
    C3:[-97,45],C4:[-97,9],C5:[140,9],C6:[0,-70],C7:[-100,9],R1:[86,10],R2:[86,10],
    R3:[138,8],R4:[-69,-60],D1:[0,-60],J1:[-270,10],J2:[-320,10]};
  const body=d.parts.map(p=>{
    const [w,t]=boxes[p.ref]||[78,42], pins=Object.keys(p.pins).length;
    const [x,y]=p.at,rotation=Number(p.rotation)||0;
    const [tx,ty]=tags[p.ref]||[0,-t/2-17];
    const newlyAdded=active.added?.includes(p.ref);
    let pads='';
    if(p.ref[0]==='J'){
      for(let i=0;i<pins;i++) pads+=`<rect x="${-w/2+i*100+21}" y="-29" height="58" width="58" fill="#ddb35c" rx="4"/><circle cx="${-w/2+i*100+50}" r="17" fill="#102538"/>`;
    }else if(p.ref==='U1'){
      for(let i=0;i<10;i++)for(let side of [-1,1])pads+=`<rect x="${i*25.59-122}" y="${side*115-27}" width="14" height="54" fill="#ccd9e5"/>`;
    }else if(pins===2){
      for(let side of [-1,1])pads+=`<rect x="${side*32-9}" y="-20" width="18" height="40" fill="#c6d5db"/>`;
    }
    const name=w>110?p.value.split('P6')[0].split('-')[0]:'';
    return `<g transform="translate(${+x},${H-y})" class="part" data-part="${h(p.ref)}" tabindex="0" role="button" aria-label="${h(p.ref+' '+p.value)}">
      <title>${h(p.ref+' · '+p.value+' · '+p.code)}</title>
      <g transform="rotate(${-rotation})">
      ${newlyAdded?`<rect x="${-w/2-12}" y="${-t/2-12}" width="${w+24}" height="${t+24}" rx="12" stroke="#f7cb72" fill="none" stroke-width="5"/>`:''}
      ${angled?`<rect x="${-w/2}" y="${-t/2+16}" width="${w}" height="${t}" rx="6" fill="#091827"/>`:''}
      <rect x="${-w/2}" y="${-t/2}" width="${w}" height="${t}" rx="6" fill="${p.ref[0]==='C'?'#bd9264':'#172330'}" stroke="#678090" stroke-width="2"/>
      ${pads}</g>
      ${name&&p.ref[0]==='U'?`<text y="8" font-size="${Math.min(w/name.length*1.5,31)}" fill="#bcc9cd">${h(name)}</text>`:''}
      <text x="${tx}" y="${ty}" fill="${newlyAdded?'#f7cb72':'white'}" paint-order="stroke" stroke="#105c57" stroke-width="7" font-size="34">${h(p.ref)}</text>
    </g>`;
  }).join('');
  const holes=d.holes.map(([x,y])=>`<circle cx="${x}" cy="${H-y}" r="${d.hole_diameter/2}" fill="var(--rail)" stroke="#96c2c0" stroke-width="6"/>`).join('');
  const copper=planned?planned.lines.map(t=>`<path d="M${+t.a[0]} ${H-t.a[1]} L${+t.b[0]} ${H-t.b[1]}" fill="none" stroke="${t.layer===1?'#71d6b0':'#ffb779'}" stroke-linecap="round" stroke-width="${+t.width}"/>`).join('')+planned.vias.map(v=>`<circle cx="${+v.x}" cy="${H-v.y}" r="${v.diameter/2}" stroke="#eed298" fill="#0a4146" stroke-width="5"/>`).join(''):'';
  return `<svg viewBox="${angled?'-70 -10 '+(W+480)+' '+(H+140):'-165 -175 '+(W+325)+' '+(H+365)}" text-anchor="middle" font-family="Consolas,monospace">
    <defs><linearGradient id="board" x2=".5" y2="1"><stop stop-color="#126f68"/><stop offset="1" stop-color="#095554"/></linearGradient></defs>
    <g transform="${angled?'translate(40 185) skewX(19) scale(.94 .68)':''}">
    ${angled?`<rect y="32" width="${W}" height="${H}" rx="6" fill="#083838"/>`:''}
    <rect width="${W}" height="${H}" rx="5" fill="url(#board)" stroke="#144d55" stroke-width="5"/>
    ${holes}${copper}${body}
    <g fill="#d0eee4" font-size="36"><text x="${W-350}" y="${H*.76}">WishBoard</text><text x="${W-350}" y="${H*.76+48}" font-size="26">STM32G030</text></g>
    <g fill="var(--muted)" font-size="37">
    <text x="${W/2}" y="${H+109}">${(W*.0254).toFixed(1)} mm</text>
    <text transform="translate(-83 ${H/2}) rotate(-90)">${(H*.0254).toFixed(1)} mm</text></g></g></svg>`;
}
function scene(markup,label) {
  const box=$('drawing');
  box.className='scene';
  box.innerHTML=`<div class="stage">${markup}</div><span class="float">${h(label)}</span>
    <div class="row tools"><button id="smaller" aria-label="缩小">${icon('minus')}</button><span id="zoom">100%</span><button id="larger" aria-label="放大">${icon('plus')}</button><button id="fit" title="适应窗口" aria-label="适应窗口">${icon('fit')}</button></div>`;
  const stage=box.firstElementChild;
  let scale=1,x=0,y=0,drag;
  const transform=()=>{stage.style.transform=`translate(${x}px,${y}px) scale(${scale})`;$('zoom').textContent=Math.round(scale*100)+'%'};
  const zoom=f=>{const next=Math.max(.5,Math.min(scale*f,12));x*=next/scale;y*=next/scale;scale=next;transform()};
  $('larger').onclick=()=>zoom(1.25); $('smaller').onclick=()=>zoom(.8);
  $('fit').onclick=()=>{scale=1;x=y=0;transform()};
  box.onwheel=e=>{e.preventDefault();zoom(e.deltaY<0?1.14:1/1.14)};
  stage.onpointerdown=e=>{
    if(e.target.closest('.part,[data-net]'))return;
    drag=[e.clientX-x,e.clientY-y];stage.setPointerCapture(e.pointerId);
  };
  stage.onpointermove=e=>{if(drag){x=e.clientX-drag[0];y=e.clientY-drag[1];transform()}};
  stage.onlostpointercapture=()=>drag=null;
  bindParts();
}
function bindParts(){
  document.querySelectorAll('[data-part]').forEach(el=>{
    el.onclick=()=>pinInfo(el.dataset.part);
    el.onkeydown=e=>{if(e.key==='Enter')el.click()};
  });
}
let tab='layout', imgUrl;
function checkCards(item){
  const {rules,routing,schematic,pcb,manufacture,format,revision}=item.checks||{};
  if(!rules||!routing||!schematic||!pcb||!manufacture||!format)return details('检查数据',item.checks);
  const card=(title,content)=>`<div class="card"><strong>${h(title)}</strong><hr>${content}</div>`;
  return `<div class="checkgrid">`+
    card('原理图与 PCB',kv('原理图检查项',schematic.issues)+kv('设计规则违规',rules.violations)+kv('未布通飞线',rules.ratlines)+kv('器件 / 焊盘 / 安装孔',[pcb.parts,pcb.pads,pcb.mounts].join(' / ')))+
    card('布线质量',kv('走线长度',routing.length_mm+' mm')+kv('走线 / 过孔',routing.segments+' / '+routing.vias)+kv('底层走线段',routing.bottom_tracks)+kv('短段 / 锐角',routing.short_segments+' / '+routing.acute.length))+
    card('制造资料',kv('BOM 件数 / 料号',manufacture.bom_parts+' / '+manufacture.bom_codes)+kv('贴片坐标',manufacture.positions)+kv('IPC 引脚',manufacture.ipc_pins)+kv('工程格式错误 / 警告',format.error+' / '+format.warning))+
    (revision?card('改版对照',kv('沿用器件',revision.preserved.components)+kv('原走线 / 过孔',revision.preserved.lines+' / '+revision.preserved.vias)+kv('新增器件',revision.added_refs.join('、'))+kv('增加线长',revision.extra_mm+' mm')):'')+
    '</div>'+details('原始复核数据',item.checks);
}
async function draw(name){
  const box=$('drawing'), item=active;
  const tabs={};
  if(item.design) {
    if(item.planned)tabs.proposal='布线预览';
    if(item.board)tabs.tracks='走线';
    if(item.trace)tabs.widths='线宽';
    if(item.files.includes('pcb'))tabs.pcb='PCB';
    if(item.files.includes('sheet'))tabs.sheet='原理图';
    tabs.layout='布局';tabs.angled='立体示意';tabs.bom='BOM';tabs.nets='网络';
  }
  if(!item.design&&item.trace)tabs.widths='线宽';
  tabs.results=item.built?'检查记录':'方案';
  tab=Object.hasOwn(tabs,name)?name:Object.keys(tabs)[0];
  $('tabs').innerHTML=Object.entries(tabs).map(([k,v])=>`<button data-tab="${k}" class="${tab===k?'active':''}">${v}</button>`).join('');
  $('tabs').querySelectorAll('button').forEach(el=>el.onclick=()=>draw(el.dataset.tab));
  box.className='';box.onwheel=null;box.scrollTop=0;
  $('footer').innerHTML=defaultFooter();
  if(imgUrl)URL.revokeObjectURL(imgUrl);
  if(tab==='proposal'){
    scene(layout(item.design,false,item.planned),'规划路径 · 待 EDA 检查');
    $('footer').innerHTML=`<span>预计 ${item.estimate.length_mm} mm</span><span>${item.estimate.vias} 个过孔</span><div class="spacer"></div><span>未生成工程</span>`;
  }else if(tab==='tracks'){
    boardView(item.board,item.design);
  }else if(tab==='widths'){
    widthView(item);
  }else if(tab==='layout'||tab==='angled'){
    scene(layout(item.design,tab==='angled'),tab==='layout'?(item.added?.length?'金色框为新增器件 · 点击查看引脚':'布局示意 · 点击器件查看引脚'):'外形示意 · 非精确 3D 模型');
  }else if(tab==='pcb'||tab==='sheet'){
    const kind=tab;
    box.innerHTML='<div class="table">正在读取工程图…</div>';
    try{
      const blob=await api('file',{id:item.id,name:kind},true);
      if(active!==item||tab!==kind)return;
      imgUrl=URL.createObjectURL(blob);
      scene(`<img src="${imgUrl}" draggable="false" alt="嘉立创 EDA 工程图">`,'EDA 导出 · 滚轮缩放，拖动平移');
      box.querySelector('img').onerror=()=>notify('图片解码失败，请复核工程文件。');
    }catch(e){box.textContent=e.message}
  }else if(tab==='results'){
    const p=item.preview;
    box.innerHTML=`<div class="table"><h3>${item.built?'最近一次工程复核':'需求分析'}</h3>
      <div class="card"><p>${h(p.summary)}</p>${(p.issues||[]).filter(v=>v!==p.summary).map(v=>`<p class="warn">${h(v)}</p>`).join('')}
      ${(p.changes||[]).map(v=>`<p>${h(v)}</p>`).join('')}</div>
      ${item.built?`<p class="good">上次复核通过${item.verified?' · '+date(item.verified):''}</p>${checkCards(item)}`:''}
      ${details('设计规格',p.spec)}${details('规划方式',p.model)}
      ${item.steps?.length?details('生成记录',item.steps):''}</div>`;
  }else {
    const bom=tab==='bom', nets=new Map();
    for(const p of item.design.parts)for(const [pin,net]of Object.entries(p.pins)){
      if(!net)continue;
      if(!nets.has(net))nets.set(net,[]);
      nets.get(net).push(p.ref+'.'+pin);
    }
    const rows=bom?item.design.parts.map(p=>[p.ref,p.value,p.code,Object.keys(p.pins).length]):[...nets].map(([k,a])=>[k,a.length,a.join(' · ')]);
    const names=bom?['位号','型号 / 参数','立创编号','引脚数']:['网络名','连接数','连接端点'];
    box.innerHTML=`<div class="table"><input id="filter" type="search" placeholder="${bom?'查找位号、型号或料号':'搜索网络或端点'}">
      <table><thead><tr>${names.map(s=>`<th>${s}</th>`).join('')}</tr></thead><tbody></tbody></table></div>`;
    const filter=()=>{
      const q=$('filter').value.toLowerCase();
      const html=rows.filter(r=>r.join(' ').toLowerCase().includes(q)).map(r=>`<tr ${bom?`data-part="${h(r[0])}" tabindex="0"`:''}>${r.map(c=>`<td>${h(c)}</td>`).join('')}</tr>`).join('');
      box.querySelector('tbody').innerHTML=html||`<tr><td colspan="${names.length}">没有匹配的条目</td></tr>`;
      bindParts();
    };
    $('filter').oninput=filter;filter();
  }
}
