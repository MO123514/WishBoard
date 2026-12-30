'use strict';
const token=location.hash.slice(1)||sessionStorage.getItem('session');
if(token){sessionStorage.setItem('session',token);history.replaceState(null,'',location.pathname)}
const examples=[
  ['temp','温湿度采集板','AHT20 · 串口输出','做一块 50×32 mm 的 STM32G030 温湿度采集板，5V 供电，保留串口和 SWD。'],
  ['sun','光照采集板','VEML7700 · I²C','设计 50×32 mm 的 STM32G030 光照采集板，VEML7700，5V 输入，带串口和 SWD'],
  ['chip','多传感器板','温湿度 · 光照 · LED','设计 50×32 mm 的 STM32G030 温湿度和光照采集板，5V 输入，带串口、SWD 和 LED 状态灯']
];
const files={review:'WishBoard-走线检查.html',board:'Board.json',pcb:'PCB.png',sheet:'Schematic.png',bom:'BOM.tsv',pick:'PickPlace.tsv',gerber:'Gerber.zip',test:'Test.ipc',report:'report.json'};
Object.assign(files,{widths:'TraceWidths.json',widths_md:'TraceWidths.md'});
let state={projects:[],env:{},job:{}},active,processing=false,toastTimer,failed='',loading=0;
let provider='rules';
const mode=()=>({rules:'本地规则',api:'模型 API',qwen:'Qwen · 本机',liquid:'LiquidAI · 本机'})[provider]||provider;
const narrow=()=>innerWidth<=990;
function notify(message){
  clearTimeout(toastTimer);$('toast').textContent=message;$('toast').hidden=false;
  toastTimer=setTimeout(()=>$('toast').hidden=true,4900);
}
async function api(route,params={},blob=false){
  const response=await fetch('/'+route,{method:'POST',headers:{'X-Wish-Key':token,'Content-Type':'application/json'},body:JSON.stringify(params)});
  if(!response.ok)throw new Error((await response.json()).error||'调用失败');
  return blob?response.blob():response.json();
}
function setTheme(n){
  document.documentElement.classList.toggle('dark',n);
  $('theme').innerHTML=icon(n?'sun':'moon');
  localStorage.setItem('dark',n?'1':'0');
}
function fill(text){
  const el=active?$('change'):$('wish');
  el.value=text;el.focus();
}
function home(){
  if(processing)return notify('当前任务仍在执行，完成后可切换工程。');
  ++loading; active=null;failed='';
  $('home').hidden=false;$('work').hidden=$('out').hidden=true;
  $('crumb').textContent='工作台';
  $('change').value='';$('wish').value='';
  if(narrow())$('rail').hidden=true;
  projectList();$('wish').focus();
}
function family(key){
  const index=new Map(state.projects.map(p=>[p.id,p.parent]));
  const seen=new Set();
  while(index.get(key)&&!seen.has(key)){seen.add(key);key=index.get(key)}
  return key;
}
function versions(id){
  return state.projects.filter(p=>family(p.id)===family(id)).reverse();
}
function projectList(){
  const q=$('query').value.trim().toLowerCase(),seen=new Set();
  const filtered=state.projects.filter(p=>{
    if(q)return (p.wish+p.title).toLowerCase().includes(q);
    const id=family(p.id);
    if(seen.has(id))return false;
    seen.add(id);return true;
  });
  $('projects').innerHTML=filtered.map(p=>`<button data-id="${h(p.id)}" class="${active&&family(active.id)===family(p.id)?'active':''}" title="${h(p.wish)}">${icon('board')}<span>${h(p.title)}<small>${p.built?'已生成':'方案'} · ${date(p.created)}</small></span></button>`).join('')||`<p class="empty">${q?'没有匹配的版本':'首次生成方案后，工程会自动保存在这里。'}</p>`;
  $('projects').querySelectorAll('button').forEach(b=>b.onclick=()=>select(b.dataset.id));
  if(state.examples?.length){
    $('projects').insertAdjacentHTML('beforeend','<div class="railtitle">已验证示例</div>');
    for(const n of state.examples){
      const names={'base':'温湿度工程','light':'增设光照工程','widths/strict':'自动线宽 · 18 mil','widths/combined':'薄铜 · 12 网校核'};
      const b=document.createElement('button'); b.innerHTML=icon('folder')+h(names[n]||n);
      b.dataset.sample=n;
      b.onclick=()=>start('example',{name:n});
      $('projects').appendChild(b);
    }
  }
}
async function select(key,preferred){
  if(processing)return notify('任务运行中，请稍后切换。');
  const counter=++loading;
  const item=await api('detail',{id:key});
  if(counter!==loading)return;
  active=item;failed='';
  if(narrow())$('rail').hidden=true;
  $('home').hidden=true;$('work').hidden=$('out').hidden=false;
  $('crumb').textContent=`${active.title}  /  V${versions(key).findIndex(p=>p.id===key)+1}`;
  $('change').value='';
  projectList(); renderAssistant();draw(preferred);
}
function showHistory(){
  const list=versions(active.id);
  modal('版本历史',`<p>选中旧版即可查看或从该版继续修改。已有工程会完整保留。</p>`+list.map((p,i)=>`<button class="listbtn ${active.id===p.id?'active':''}" data-id="${h(p.id)}"><b>V${i+1}</b><span class="clip">${h(p.title)}<br><small>${date(p.created)} · ${p.built?'已生成':'方案'} ${p.parent?' · 基于 V'+(list.findIndex(t=>t.id===p.parent)+1):''}</small></span></button>`).reverse().join(''));
  $('modalBody').querySelectorAll('button').forEach(b=>b.onclick=()=>{$('modal').close();select(b.dataset.id)});
}
function defaultFooter(){
  return active.design?`<span>${active.design.parts.length} 个器件</span><span>${new Set(active.design.parts.flatMap(v=>Object.values(v.pins)).filter(Boolean)).size} 个网络</span><div class="spacer"></div><span>${active.built?'已生成':'方案预览 · 未生成工程'}</span>`:'等待确认需求';
}
function renderAssistant(){
  if(!active)return;
  const p=active.preview,s=p.spec||{},ready=p.status==='ready',job=state.job;
  const hints=ready&&active.built?[
    ...(!s.modules.includes('VEML7700')?[['增加光照','原板接口和安装孔都不要动，增加光照强度采集。']]:[]),
    ...(!s.modules.includes('AHT20')?[['增加温湿度','增加一个 AHT20 温湿度传感器，保留已有接口和安装孔。']]:[]),
    ['测试地址冲突','同一条 I2C 总线再接一颗 '+(s.modules.includes('AHT20')?'AHT20':'VEML7700')+'。']
  ]:[];
  const modules=s.modules||[];
  const alerts=(p.issues||[]).filter(v=>v!==p.summary);
  const changes=(p.changes||[]).map(c=>`<p>· ${h(c)}</p>`).join('');
  const model=p.model?.mode==='rules'?'本地规则 · 未调用模型':[p.model?.provider,p.model?.name].filter(Boolean).join(' / ');
  const meta=ready?`<div class="card">${kv('主控','STM32G030F6')}${kv('尺寸',s.size_mm.join(' × ')+' mm')}${kv('供电',(s.input_v||5)+' V → 3.3 V')}<hr>${modules.map(m=>kv(m,({AHT20:'温湿度 · 0x38',VEML7700:'光照 · 0x10',LED:'状态灯 · PA4'})[m]||m)).join('')}</div>`:'';
  let actions='';
  if(processing){
    actions=`<div class="row"><span class="busy"></span>${job.paused?'等待恢复':'正在处理'}</div><ul class="steps">${(job.steps||[]).map(v=>`<li>${h(v)}</li>`).join('')}</ul>`;
    if(job.action==='build')actions+=button('pause',job.paused?'继续生成':'在下一步骤前暂停');
  }else if(active.built){
    actions=`<div class="good">已生成 · 上次复核通过</div>${button('openproject',icon('arrow')+'打开可编辑副本','primary full')}<div class="row">${button('folder',icon('folder')+'工程目录')}${button('verify','重新复核')}</div>`;
  }else if(ready){
    actions=button('build',active.origin?'确认改版，生成新工程':'确认并生成工程','primary full')+'<small>将在本机调用嘉立创 EDA，过程可能需要几分钟。</small>';
  }else{
    actions=(p.suggestions||[]).map(v=>`<p class="muted">${h(v)}</p>`).join('');
    if(active.origin)actions+=button('back','返回原工程');
    else actions+=button('rewrite','修改原始需求');
    if(p.model?.mode&&p.model.mode!=='rules')
      actions+=button('rules','按原需求用本地规则复查');
  }
  if(failed)actions+=`<div class="card warn">${h(failed)}</div>${ready&&!active.built?button('copy','复制方案后重试'):''}`;
  const evidence=p.evidence||{};
  const trace=p.model?.mode&&p.model.mode!=='rules'&&p.decision?`<details><summary>查看模型判断${evidence.elapsed_ms?' · '+h(evidence.elapsed_ms)+' ms':''}</summary><small>原始响应</small><pre>${h(evidence.raw||JSON.stringify(p.decision,null,2))}</pre><small>结构化选择</small><pre>${h(JSON.stringify(p.decision,null,2))}</pre></details>`:'';
  $('messages').innerHTML=`<div class="chat">${h(active.wish)}</div><div class="meta">${h(model||'工程记录')}</div>${trace}<p class="${ready?'':'warn'}">${h(p.summary)}</p>
  ${alerts.map(v=>`<p class="warn">${h(v)}</p>`).join('')}${meta}${changes?`<div class="card"><b>变更清单</b>${changes}</div>`:''}
  ${active.trace&&!processing?button('goWidths',icon('sliders')+'线宽与电流预算 · '+active.trace.nets.length+' 网'):''}
  ${actions}<div class="chips">${processing?'':hints.map(([label,text],i)=>`<button title="${h(text)}" data-hint="${i}">${h(label)}</button>`).join('')}</div>`;
  if($('goWidths'))$('goWidths').onclick=()=>draw('widths');
  $('messages').querySelectorAll('[data-hint]').forEach(b=>b.onclick=()=>fill(hints[b.dataset.hint][1]));
  if($('rewrite'))$('rewrite').onclick=()=>{const text=active.wish;home();fill(text)};
  if($('back'))$('back').onclick=()=>select(active.origin);
  if($('rules'))$('rules').onclick=()=>start('plan',{id:active.origin||'',wish:active.wish,provider:'rules'});
  for(const name of ['verify','build','folder','openproject','pause','copy']){
    if(!$(name))continue;
    $(name).onclick=async()=>{
      if(name==='pause')return api('pause',{pause:!state.job.paused});
      if(name==='folder'||name==='openproject')return api(name==='folder'?'folder':'open',{id:active.id});
      if(name==='copy')return start('plan',{id:active.origin||'',wish:active.wish,provider});
      start(name,{id:active.id});
    };
  }
  if(processing||failed)$('messages').scrollTop=$('messages').scrollHeight;
}
function status(){
  const s=state.env;
  $('connection').classList.toggle('ok',!!s.ok);
  $('connection').querySelector('span').textContent=s.ok?'EDA 可用':s.message?.includes('正在')?'正在检测':'检查 EDA';
  $('connection').title=s.message||'';
  $('engine').querySelector('span').textContent=mode();$('editmode').textContent=mode()+'  ›';
  $('submit').disabled=processing;$('change').disabled=processing;
  $('submit').innerHTML=processing?'<span class="busy"></span> 处理中':'生成方案 '+icon('arrow');
}
async function follow(ticket){
  let previous='';
  for(;;){
    state=await api('state');
    const job=state.job;
    if(job.ticket!==ticket)throw new Error('任务已变动，请刷新工作台。');
    const sig=[job.active,job.paused,job.steps.length].join();
    if(!job.active)break;
    if(previous!==sig){
      if(job.action==='setup')showModelProgress(job);
      else renderAssistant();
      previous=sig;
    }
    await new Promise(resolve=>setTimeout(resolve,600));
  }
  const {id,error,action}=state.job;
  processing=false;status();projectList();
  if(action==='setup'){
    const open=$('modal').open&&$('modelProgress');
    if(open)modelManager(state.job);
    else notify(error||'本机模型校验完成，可在设置中选择。');
    return;
  }
  if(error)throw new Error(error);
  if(id)await select(id,action==='verify'?'results':action==='tune'||(action==='example'&&state.job.showWidths)?'widths':undefined);
  else renderAssistant();
  if(action==='verify'||action==='build')notify(action==='verify'?'工程复核通过':'工程已生成并通过复核。');
}
async function start(action,data={}){
  if(processing)return notify('上一项任务还在执行。');
  processing=true;failed='';status();
  try{
    const {ticket}=await api(action,data);
    await follow(ticket);
  }catch(e){
    processing=false;failed=e.message;status();renderAssistant();
    if(!active)modal('当前操作未完成',`<p>${h(e.message)}</p>${button('ok','返回修改')}`);
    if($('ok'))$('ok').onclick=()=>$('modal').close();
  }
}
function settings(){
  if(processing&&state.job.action==='setup')return showModelProgress(state.job,true);
  const s=state.env;
  modal('工作台设置',`<label for="provider">需求解析方式</label>
  <select id="provider">${Object.entries(state.local||{}).map(([k,v])=>`<option value="${h(k)}">本机 · ${h(v.replace('-GGUF',''))}</option>`).join('')}<option value="rules">本地规则 · 不调用模型</option><option value="api">模型 API · 本机或远程</option></select>
  <p>本机模型在电脑上运行，无需密钥。选择模型 API 后，需求和相关设计信息会发往已配置的服务。</p>
  ${button('modelManager','管理本机模型')}
  <section id="modelbox">
    <p>${state.model?.model?'本次运行已配置 '+h(state.model.model):s.model_configured?'已检测到环境变量。留空会使用启动配置。':'填写兼容服务的基础地址和模型名称。'}</p>
    <label>服务地址<input id="url" autocomplete="off" placeholder="http://127.0.0.1:8080/v1" value="${h(state.model?.url)}"></label>
    <label>模型名称<input id="modelname" autocomplete="off" placeholder="填写服务中的模型标识" value="${h(state.model?.model)}"></label>
    <label>API 密钥<input id="apikey" type="password" autocomplete="off" placeholder="${state.model?.model?'更换服务或模型时重新填写':'本地服务可留空'}"></label>
    <p>密钥只保留在当前服务进程中。修改地址或模型时请重新输入。仅连接你信任的服务。</p>
    ${state.model?.model?button('clearModel','清除临时配置'):''}
  </section>
  <div role="alert" id="invalid" class="warn"></div>
  <div class="card">${kv('嘉立创 EDA',s.version||'未就绪')}<p>${h(s.message)}<br>${h(s.eda)}</p>${button('redetect','重新检测')}</div>
  <p>工程保存位置<br>${h(state.path)}</p>${button('apply','应用设置','primary full')}`);
  $('provider').value=provider;
  $('provider').onchange=()=>{
    $('modelbox').hidden=$('provider').value!=='api';
    $('modelManager').hidden=!$('modelbox').hidden;
  };
  $('modelManager').onclick=()=>processing?notify('请等当前任务完成。'):modelManager();
  $('provider').onchange();
  if($('clearModel'))$('clearModel').onclick=async()=>{
    state.model=await api('model',{clear:true});provider='rules';status();settings();
  };
  $('apply').onclick=async()=>{
    try{
      const mode=$('provider').value;
      if(mode==='api'){
        const cfg={url:$('url').value.trim(),model:$('modelname').value.trim(),key:$('apikey').value};
        const unchanged=state.model?.model&&cfg.model===state.model.model&&cfg.url===state.model.url&&!cfg.key;
        if(!unchanged&&(cfg.url||cfg.model||cfg.key||!s.model_configured))state.model=await api('model',cfg);
      }
      provider=mode;status();$('modal').close();
    }catch(e){$('invalid').textContent=e.message}
  };
  $('redetect').onclick=()=>{$('modal').close();start('doctor')};
}
const modelList={
  qwen:['Qwen2.5 · 1.5B','约 1.12 GB','Qwen/Qwen2.5-1.5B-Instruct-GGUF'],
  liquid:['LiquidAI LFM2.5 · 1.2B','约 731 MB','LiquidAI/LFM2.5-1.2B-Instruct-GGUF']
};
function modelManager(job=null){
  const message=job?.error?`<div role="alert" class="warn">${h(job.error)}</div>`:
    job?`<p role="status" id="setupOk">${modelList[job.model][0]} 和运行时均已通过校验。</p>`:'';
  modal('本机模型',`<p>CPU 运行，无需密钥。下载目录为 ${h(state.model_home)}，两款模型共用一份约 27 MB 的运行时。</p>
    ${message}
    ${Object.entries(modelList).map(([key,[name,size,repo]])=>{
      const found=!!state.local[key];
      return `<div class="card">${kv(name,found?'已检测到':size)}
        <p>${found?'离线检查权重和运行时文件。':'按需从 Hugging Face 下载。'}
        <a class="upstream" target="_blank" rel="noreferrer noopener" href="https://huggingface.co/${repo}">模型与许可 ↗</a></p>
        <div class="row">${button('setup-'+key,found?'离线校验':'查看下载')}
        ${found?button('choose-'+key,'使用模型','primary full'):''}</div></div>`;
    }).join('')}
    ${button('modelBack','返回设置')}`);
  $('modelBack').onclick=settings;
  for(const [key,[name,size,repo]] of Object.entries(modelList)){
    if($('choose-'+key))$('choose-'+key).onclick=()=>{
      provider=key;status();$('modal').close();notify('已切换到 '+name);
    };
    $('setup-'+key).onclick=()=>{
      if(state.local[key])return runSetup(key,false);
      modal('确认下载',`${kv(name,size)}
        <p>获取 <a class="upstream" target="_blank" rel="noreferrer noopener" href="https://huggingface.co/${repo}">模型权重</a> 和
        <a class="upstream" target="_blank" rel="noreferrer noopener" href="https://github.com/ggml-org/llama.cpp/releases/tag/b13368">llama.cpp b13368</a>。请先查看上游许可和磁盘空间。若首次安装，还需下载约 27 MB 的运行时并解压。</p>
        <p>保存在 ${h(state.model_home)}。下载后校验 SHA-256，不覆盖已存在的正式文件。</p>
        <div class="row">${button('cancelSetup','返回')}${button('confirmSetup','确认下载','primary full')}</div>`);
      $('cancelSetup').onclick=()=>modelManager();
      $('confirmSetup').onclick=()=>runSetup(key,true);
    };
  }
}
function showModelProgress(job,open=false){
  if(open){
    modal(job.mode==='check'?'离线校验':'下载本机模型',
      `<p>${modelList[job.model][0]}</p><div class="card" id="modelProgress" aria-live="polite"></div>
       <p>关闭此面板后任务会继续，可从工作台设置查看进度。</p>
       ${job.mode==='download'?button('cancelDownload','停止下载'):''}`);
    if($('cancelDownload'))$('cancelDownload').onclick=async e=>{
      e.currentTarget.disabled=true;
      await api('cancel-download',{ticket:job.ticket});
      notify('将在当前数据块读完后停止。');
    };
  }
  if($('modelProgress'))$('modelProgress').textContent=job.steps.at(-1)||'正在准备文件…';
}
async function runSetup(model,download){
  if(processing)return;
  processing=true;status();
  const mode=download?'download':'check';
  try{
    const {ticket}=await api('setup',{model,mode,confirmed:download});
    state.job={action:'setup',ticket,model,mode,steps:[],active:true};
    showModelProgress(state.job,true);
    await follow(ticket);
  }catch(e){
    processing=false;status();modelManager({model,error:e.message});
  }
}
function guide(){
  modal('选择传感板参数',`<p>先勾选模块，自动填好需求后还能继续编辑。</p>
  <form id="options">
    <label class="toggleline"><input id="temp" type="checkbox" checked>温湿度采集 <span class="spacer"></span><small>AHT20 · 0x38</small></label>
    <label class="toggleline"><input id="light" type="checkbox">环境光检测 <span class="spacer"></span><small>VEML7700 · 0x10</small></label>
    <label class="toggleline"><input id="led" type="checkbox">状态指示灯 <span class="spacer"></span><small>LED · PA4</small></label>
    <div class="row dimsize"><label>板宽 · mm<input id="width" type="number" min="46" max="65" step="0.1" value="50" required></label>
    <label>板高 · mm<input id="height" type="number" min="30" max="45" step="0.1" value="32" required></label></div>
    <p>可选范围为 46–65 × 30–45 mm。默认配置串口、SWD 和四个安装孔。</p>
    <div class="warn" role="alert" id="guideError"></div><button class="primary full">填入需求</button>
  </form>`);
  $('options').onsubmit=e=>{
    e.preventDefault();
    const items=[$('temp').checked?'温湿度':'',$('light').checked?'光照':''].filter(Boolean);
    if(!items.length){$('guideError').textContent='至少选择一种测量功能。';return}
    const wish=`做一块 ${$('width').value}×${$('height').value} mm 的 STM32G030 ${items.join('和')}采集板，5V 供电，保留串口和 SWD${$('led').checked?'，配一个状态指示灯':''}。`;
    $('modal').close();fill(wish);
  };
}
function saveAs(blob,name){
  const a=document.createElement('a');a.download=name;a.href=URL.createObjectURL(blob);a.click();setTimeout(()=>URL.revokeObjectURL(a.href),15000);
}
function downloads(){
  modal('导出当前版本',`<p>${active.built?'制造文件来自本版本的 EDA 输出。压缩包包含完整输出目录，请先检查内容再分享。投板前仍需人工复核。':'当前只有方案，生成工程后可导出制造文件。'}</p>
  ${active.built?button('archive',icon('download')+'下载完整工程 · ZIP','primary full'):''}
  <div id="exportError" class="warn" role="alert"></div>
  ${active.design?button('spec','设计规格 · JSON'):''}${button('decision','需求与规划记录 · JSON')}
  ${active.files.map(k=>`<button data-file="${k}" class="listbtn">${icon('download')}${files[k]}</button>`).join('')}`);
  const json=v=>new Blob([JSON.stringify(v,null,2)],{type:'application/json'});
  if($('archive'))$('archive').onclick=async e=>{
    const b=e.currentTarget;
    const old=b.innerHTML;
    b.disabled=true;b.textContent='正在复核并打包…';
    try{
      const id=active.id;
      const blob=await api('file',{id,name:'archive'},true);
      saveAs(blob,'WishBoard-'+id.slice(0,8)+'.zip');
    }catch(err){if($('exportError'))$('exportError').textContent=err.message}
    finally{b.disabled=false;b.innerHTML=old}
  };
  if($('spec'))$('spec').onclick=()=>saveAs(json(active.preview.spec),'WishBoard-spec.json');
  $('decision').onclick=()=>saveAs(json({wish:active.wish,...active.preview}),'WishBoard-plan.json');
  $('modalBody').querySelectorAll('[data-file]').forEach(el=>el.onclick=async()=>{
    const k=el.dataset.file;
    const file=await api('file',{id:active.id,name:k},true);saveAs(file,files[k]);
  });
}
function bind(){
  document.querySelectorAll('[data-icon]').forEach(el=>el.outerHTML=icon(el.dataset.icon));
  setTheme(localStorage.getItem('dark')==='1');
  $('rail').hidden=narrow();
  matchMedia('(max-width:990px)').addEventListener('change',()=>{$('rail').hidden=narrow()});
  $('examples').innerHTML=examples.map(([pic,title,sub],i)=>`<button data-example="${i}"><span class="tile">${icon(pic)}</span><span><strong>${title}</strong><small>${sub}</small></span></button>`).join('');
  $('examples').querySelectorAll('button').forEach(el=>el.onclick=()=>fill(examples[el.dataset.example][3]));
  $('collapse').onclick=()=>$('rail').hidden=!$('rail').hidden;
  const resize=width=>{
    const max=Math.min(560,Math.max(290,$('work').offsetWidth-360));
    const next=Math.max(290,Math.min(max,width));
    $('assistant').style.width=next+'px';
    $('divider').setAttribute('aria-valuenow',next);
  };
  $('divider').onpointerdown=e=>$('divider').setPointerCapture(e.pointerId);
  $('divider').onpointermove=e=>{if($('divider').hasPointerCapture(e.pointerId))resize(innerWidth-e.clientX)};
  $('divider').onkeydown=e=>{
    if(['ArrowLeft','ArrowRight'].includes(e.key)){
      e.preventDefault();resize($('assistant').offsetWidth+(e.key==='ArrowLeft'?20:-20));
    }
  };
  $('divider').ondblclick=()=>$('assistant').style.removeProperty('width');
  $('new').onclick=$('brand').onclick=home;
  $('guide').onclick=guide;
  $('settings').onclick=$('engine').onclick=$('editmode').onclick=$('connection').onclick=settings;
  $('theme').onclick=()=>setTheme(!document.documentElement.classList.contains('dark'));
  $('close').onclick=()=>$('modal').close();
  $('modal').onclose=()=>{if(!$('modal').open)$('modalBody').replaceChildren()};
  $('find').onclick=()=>{$('query').hidden=!$('query').hidden;$('query').value='';projectList();$('query').focus()};
  $('query').oninput=projectList;
  $('history').onclick=showHistory;$('out').onclick=downloads;
  $('import').onclick=()=>{
    modal('导入设计',`<p>从本程序导出的 JSON 重新填写需求，或复核并载入含 manifest.json 的完整 WishBoard 输出目录。</p>${button('importSpec','选择规格 JSON')}${button('importProject','选择工程目录')}`);
    $('importSpec').onclick=()=>{$('modal').close();$('jsonfile').click()};
    $('importProject').onclick=()=>{$('modal').close();start('import')};
  };
  $('jsonfile').onchange=async()=>{
    const f=$('jsonfile').files[0];$('jsonfile').value='';
    if(!f||processing)return;
    if(f.size>24000)return notify('文件太大，请选择规格 JSON。');
    try{
      const value=JSON.parse(await f.text());
      const {wish}=await api('describe',{spec:value.spec||value});
      home();fill(wish);
    }catch(e){notify('规格读取失败，'+e.message)}
  };
  $('help').onclick=()=>modal('如何使用 WishBoard',`<h3>1　描述传感板</h3><p>从首页选择示例，按需修改尺寸、温湿度、光照或指示灯。当前参考设计使用 STM32G030 和 5 V 供电。</p>
    <h3>2　检查方案</h3><p>点击布局中的器件查看引脚。在「线宽」中调整电流、成品铜厚、温升和压降。点击网络查看计算过程及所选宽度，再另存方案。生成前请将嘉立创 EDA 专业版切到半离线模式。</p>
    <h3>3　生成并改版</h3><p>生成后可查看工程图和文件。可输入“加光照传感器”，或尝试“同一总线再加一颗 AHT20”。点击助手右上角的历史按钮切换版本。</p>
    <p>Ctrl + K 新建设计，Enter 发送，Shift + Enter 换行。暂停在下一步生效。请保持窗口开启直到生成完成。</p>`);
  document.addEventListener('keydown',e=>{if(e.ctrlKey&&e.key.toLowerCase()==='k'&&!$('modal').open){e.preventDefault();home()}});
  for(const [form,id] of [['prompt','wish'],['edit','change']]){
    $(id).onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();$(form).requestSubmit()}};
    $(form).onsubmit=e=>{
      e.preventDefault();
      const wish=$(id).value.trim();
      if(!wish)return notify('请先描述要做的硬件。');
      start('plan',{wish,provider,id:active?.id||''});
    };
  }
}
window.addEventListener('unhandledrejection',e=>notify(e.reason?.message||'操作遇到问题，请稍后重试。'));
async function init(){
  bind();
  state=await api('state');
  provider=Object.keys(state.local||{})[0]||'rules';
  status();projectList();
  if(state.broken)notify('有损坏的历史记录，已跳过并保留原文件。');
  if(state.job.active){
    if(state.job.id)await select(state.job.id);
    processing=true;status();
    try{await follow(state.job.ticket)}finally{processing=false;status()}
  }
  if(state.env.message?.includes('正在')){
    for(let i=0;i<35;i++){
      await new Promise(r=>setTimeout(r,1000));
      if(processing)break;
      state=await api('state');status();
      if(!state.env.message?.includes('正在'))break;
    }
  }
}
setInterval(()=>api('ping').catch(()=>notify('本地服务已断开，请重新启动软件。')),30000);
init();
