'use strict';
// All sizing and acceptance decisions come from the same Python code as the router.
const units = {
  copper_um:['成品铜厚','µm',5,210], ambient_c:['环境温度','°C',-40,85],
  rise_c:['允许温升','°C',.01,100], drop_mv:['每网允许压降','mV',.001,300],
  margin_pct:['电流余量','%',0,500]
};
const precision=(n,sig=5)=>n==null?'不足':Number(Number(n).toPrecision(sig)).toString();
const widthSignal=n=>n.widths_mil.map(Number).join(' / ');
const widthNumber=(value,d=5)=>h(precision(value,d));
const budgetRatio=n=>n.drop_mv/n.target_mv;
const sourceLink=(name,url)=>{
  if(!/^https:\/\/(?:www\.(?:st|vishay|aosong|ipc|ti)\.(?:com|org)|product\.torexsemi\.com|docs\.kicad\.org)\//.test(url||''))return h(name);
  return `<a href="${h(url)}" target="_blank" rel="noopener noreferrer">${h(name)} ↗</a>`;
};

function widthView(item, showBoard){
  const data=item.trace,c=data.config;
  const worst=data.nets.reduce((n,p)=>budgetRatio(p)>budgetRatio(n)?p:n);
  const stage=item.retrospective?'旧版工程 · 按默认参数复算':item.built?'EDA 实际走线回读':'布线预估 · 待 EDA 复核';
  const close=!data.issues.length&&budgetRatio(worst)>=.9;
  const status=data.issues.length?'需调整':close?'接近限值':'预算内';
  const fraction=n=>widthNumber(100*budgetRatio(n),4)+'%';
  const metric=(label,value,unit)=>`<div><small>${h(label)}</small><b>${h(value)} <em>${h(unit)}</em></b></div>`;
  const inputs=Object.entries(units).map(([k,[title,u]])=>`<span>${h(title)} <b>${h(c[k])} ${h(u)}</b></span>`).join('');
  const row=n=>{
    const ratio=budgetRatio(n), problems=n.issues.length;
    return `<details class="wr-net" data-name="${h(n.net)}">
      <summary class="wr-row">
        <b>${icon('down')}${h(n.net)}</b><span>${widthNumber(n.current_ma,4)}</span>
        <strong>${h(widthSignal(n))}</strong><span>${widthNumber(n.drop_mv)} / ${widthNumber(n.target_mv)}</span>
        <span class="wr-bar ${problems||ratio>=.9?'over':''}"><i><i style="width:${Math.min(100,100*ratio)}%"></i></i>${problems?'超限':fraction(n)}</span>
      </summary>${netDetail(n,!!item.board)}</details>`;
  };
  $('drawing').innerHTML=`<article class="widths">
    <div class="row wr-head"><h2>线宽设计依据</h2><div class="spacer"></div>
    <button class="soft" id="wrExport" title="下载逐网计算过程（Markdown）">${icon('download')}报告</button>
    <button class="primary" id="wrEdit">${icon('sliders')}调整参数</button></div>
    <div class="wr-params">${inputs}</div>
    <section class="wr-metrics">${metric('5 V 输入预算',precision(data.input_ma),'mA')}
    ${metric('3.3 V 输出预算',precision(data.output_ma),'mA')}
    ${metric('压降占比最高 · '+worst.net,fraction(worst),'')}</section>
    ${close?`<p class="wr-warning">${h(worst.net)} 压降余量约 ${widthNumber(worst.target_mv-worst.drop_mv,4)} mV，请核对成品铜厚和实际负载。</p>`:''}
    ${data.issues.length?`<div class="wr-error">${data.issues.map(i=>`<p>${h(i)}</p>`).join('')}</div>`:''}
    <div class="row wr-switch"><button aria-pressed="true" id="wrNets">逐网计算 · ${data.nets.length}</button><button aria-pressed="false" id="wrLoads">器件电流</button>
    <button aria-pressed="false" id="wrMath">公式与边界</button></div>
    <section id="wrList"><div class="wr-scroll"><div class="wr-grid">
    <div class="wr-row wr-label"><span>网络</span><span>电流 mA</span><span>线宽 mil</span><span>压降 / 限值 mV</span><span>预算占用</span></div>
    ${data.nets.map(row).join('')}</div></div>
    <p class="wr-tip">点击网络查看每段线宽的决定因素。总铜长仅用于统计，压降按端点路径计算。</p></section>
    <section id="wrLoadList" hidden>${loadDetails(data)}</section>
    <section id="wrTheory" hidden>${widthMath(data)}</section>
    <p class="wr-note">${h(data.notes[0])}</p></article>`;
  $('footer').innerHTML=`<span class="${data.issues.length||close?'warn':'good'}">${status}</span><span>${h(stage)}</span><div class="spacer"></div><span>1 mil = 0.0254 mm</span>`;
  const pages={wrNets:'wrList',wrLoads:'wrLoadList',wrMath:'wrTheory'};
  for(const id of Object.keys(pages))$(id).onclick=()=>{
    for(const [k,p] of Object.entries(pages)){$(p).hidden=k!==id;$(k).setAttribute('aria-pressed',String(k===id))}
  };
  if(showBoard){
    $('wrEdit').remove();$('wrExport').remove();
  }else{
    $('wrEdit').onclick=()=>editWidths(item);
    $('wrExport').onclick=async()=>{
      try{saveAs(await api('width-report',{id:item.id},true),'WishBoard-线宽设计依据.md')}
      catch(e){notify(e.message)}
    };
  }
  document.querySelectorAll('[data-wire]').forEach(b=>b.onclick=async()=>{
    if(showBoard)showBoard();else await draw('tracks');
    if($('netname')){$('netname').value=b.dataset.wire;$('netname').dispatchEvent(new Event('change'))}
  });
}

function netDetail(n,board){
  const sections=n.sections.map(s=>`<tr><td>${h(s.label)}</td><td>${widthNumber(s.current_ma,4)}</td>
    <td>${widthNumber(s.length_mm,4)}</td><td>${widthNumber(s.thermal_mil,4)}</td><td>${widthNumber(s.drop_mil,5)}</td>
    <td>${h(s.floor_mil)}–${h(s.cap_mil)}</td><td><b>${h(s.width_mil)}</b> · ${h(s.reason)}</td></tr>`).join('');
  const paths=n.paths.map(p=>`<details><summary>${h(p.to)}　${widthNumber(p.drop_mv)} mV</summary>
    ${p.legs.map(l=>`<div class="wr-equation">${h(n.sections.find(s=>s.id===l.section).label)} · ${widthNumber(l.length_mm,4)} mm × ${h(l.width_mil)} mil
    <br>${widthNumber(l.current_ma)} mA × ${widthNumber(l.resistance_mohm)} mΩ ÷ 1000 ≈ ${widthNumber(l.drop_mv)} mV</div>`).join('')}</details>`).join('');
  return `<div class="wr-detail">
    <div class="row"><b>${h(n.net)}　·　线宽 ${n.widths_mil.map(w=>widthNumber(w*.0254)).join(' / ')} mm</b><div class="spacer"></div>
    ${board?`<button class="soft" data-wire="${h(n.net)}">高亮走线 ${icon('arrow')}</button>`:''}</div>
    <p>${h(n.note)}</p><p class="muted">铜长 ${widthNumber(n.length_mm)} mm　·　${n.pins.map(h).join('　')}</p>
    <div class="wr-scroll"><table><thead><tr><th>区段</th><th>mA</th><th>mm</th><th>温升 mil</th><th>压降 mil</th><th>范围 mil</th><th>选取 mil</th></tr></thead>
    <tbody>${sections}</tbody></table></div>
    ${n.readback?`<p class="good">已回读　${n.readback.map(s=>h(s.width_mil)+' mil × '+widthNumber(s.length_mm)+' mm').join('　')}</p>`:''}
    <small>压降列为其余区段保持选定宽度时的要求。点击端点展开逐段计算。</small>${paths}</div>`;
}

function loadDetails(data){
  return `<p class="wr-tip">U2 输出汇总 3.3 V 负载，另加 U2 自耗得到输入电流。上拉按同时拉低计算，串联状态灯计一次。表内设计电流已包含 ${h(data.config.margin_pct)}% 余量。</p>
    ${data.loads.map(p=>`<section class="wr-source"><div class="row"><strong>${h(p.ref)}　${sourceLink(p.part,p.url)}</strong><div class="spacer"></div><b>${widthNumber(p.nominal_ma)} → ${widthNumber(p.design_ma)} mA</b></div>
    <p><span>${h(p.kind)}</span>　${h(p.source)}</p></section>`).join('')}`;
}

function widthMath(d){
  return `<section class="wr-formulas"><h3>外层走线温升</h3>
    <p>截面积 A = [ I ÷ (0.048 × ΔT<sup>0.44</sup>) ]<sup>1/0.725</sup></p><p>电流以安培计，温升以摄氏度计。截面积（mil²）除以铜厚（mil）得到最小线宽。</p>
    <h3>热态电阻与压降</h3><p>ρ = 1.7241 × 10⁻⁸ × [1 + 0.0039 × (环境温度 + 温升 − 20)]</p>
    <p>本次 ρ 为 ${widthNumber(d.rho_nohm_m,7)} nΩ·m。尺寸换算成米后，R = ρL ÷ (线宽 × 铜厚)，到各负载的压降为沿途 I × R 之和。</p>
    <h3>宽度取整</h3><p>取布线下限和热约束中的较大值。逐次给能最大程度降低压降的区段增加 1 mil，再去除多余宽度。遇到原线锁定或通道不足会停止生成。</p>
    ${d.notes.slice(1).map(p=>`<p>${h(p)}</p>`).join('')}
    ${d.sources.map(([n,url])=>`<p>${sourceLink(n,url)}</p>`).join('')}</section>`;
}

function editWidths(item){
  if(processing)return notify('请等待当前任务完成。');
  const data=item.trace,c=data.config;
  const input=(k,label,unit,val,min,max,ph='')=>`<label>${h(label)} · ${h(unit)}
    <input type="number" name="${h(k)}" step="any" min="${min}" max="${max}" value="${h(val)}" placeholder="${h(ph)}" ${ph===''?'required':''}></label>`;
  const props=Object.entries(units).map(([k,[label,u,min,max]])=>input(k,label,u,c[k],min,max)).join('');
  const loads=data.loads.filter(p=>/^(U[1-4]|J2)$/.test(p.ref));
  const ma=loads.map(p=>input('ma-'+p.ref,p.ref+' '+(p.ref==='U2'?'自身消耗':p.ref==='J2'?'电压检测':p.part.split('F6')[0]),'mA',c.currents_ma[p.ref]??'',.000001,35000,p.default_ma)).join('');
  const byNet=data.nets.map(n=>input('mv-'+n.net,n.net,'mV',c.net_drop_mv[n.net]??'',.001,300,c.drop_mv)).join('');
  modal('调整线宽参数',`<form id="wrForm">
    <p>${item.built?'将按当前器件清单新建同配置方案，原工程完整保留。':item.origin?'改版会保留原走线，若电流超出预算会指出受限路径。':'改变参数即可预览结果。另存后再确认是否生成 PCB。'}</p>
    <div class="wr-fields">${props}</div>
    <details><summary>设定器件电流 · 余量前</summary><p>留空使用设计预算。U1 只填芯片自身电流，状态灯和外部驱动另计。</p><div class="wr-fields">${ma}</div></details>
    <details><summary>单独设置某个网络的压降</summary><p>留空跟随每网限值。单独设置的数值优先。</p><div class="wr-fields">${byNet}</div></details>
    <div class="wr-commit"><div id="wrSample" aria-live="polite"></div>
    <div class="row"><button type="button" id="wrReset" class="soft">恢复默认</button><div class="spacer"></div>
    <button id="wrSave" class="primary" disabled>另存为新方案</button></div></div></form>`);
  const form=$('wrForm'), box=$('wrSample'), save=$('wrSave');
  let timer,revision=0,verified=null;
  const values=()=>{
    const cfg={currents_ma:{},net_drop_mv:{}};
    for(const [k,v] of new FormData(form)){
      if(v==='')continue;
      if(k.startsWith('ma-'))cfg.currents_ma[k.slice(3)]=Number(v);
      else if(k.startsWith('mv-'))cfg.net_drop_mv[k.slice(3)]=Number(v);
      else cfg[k]=Number(v);
    }
    return cfg;
  };
  const recalc=()=>{
    save.disabled=true;verified=null;clearTimeout(timer);const counter=++revision;
    form.querySelectorAll('[name^="mv-"]').forEach(el=>el.placeholder=form.elements.drop_mv.value);
    if(!form.checkValidity()){box.textContent='请检查输入数值及范围。';return}
    box.textContent='正在复算…';
    timer=setTimeout(async()=>{
      try{
        const cfg=values();
        const result=await api('sizing',{id:item.id,routing:cfg});
        if(counter!==revision||!form.isConnected)return;
        const t=result.trace;
        const changed=t.nets.flatMap(net=>net.sections.filter(s=>data.widths_mil[s.id]!==s.width_mil)
             .map(s=>h(s.label)+'　'+h(data.widths_mil[s.id])+' → '+h(s.width_mil)+' mil'));
        const worst=t.nets.reduce((a,b)=>budgetRatio(a)>budgetRatio(b)?a:b);
        const lines=t.issues.length?t.issues.slice(0,3).map(h):changed.length?changed:['当前线宽已满足预算，无需加宽。'];
        box.innerHTML=`<b class="${t.issues.length?'warn':'good'}">${t.issues.length?'受限 · 无法生成':'预算内'}　${widthNumber(t.output_ma)} mA · 3.3 V 主干 ${h(t.widths_mil.output)} mil</b>
          <div>${h(worst.net)}　${widthNumber(worst.drop_mv,6)} / ${widthNumber(worst.target_mv)} mV</div>
          ${lines.map(s=>`<div>${s}</div>`).join('')}`;
        if(!t.issues.length&&result.status==='ready'){verified=cfg;save.disabled=false}
      }catch(e){if(counter===revision)box.textContent=e.message}
    },210);
  };
  form.oninput=recalc;
  $('wrReset').onclick=()=>{
    for(const [k,v] of Object.entries(item.trace_defaults))form.elements[k].value=v;
    form.querySelectorAll('[name^="ma-"],[name^="mv-"]').forEach(el=>el.value='');
    recalc();
  };
  form.onsubmit=e=>{
    e.preventDefault();
    if(!verified||processing)return;
    $('modal').close();
    start('tune',{id:item.id,routing:verified});
  };
  recalc();
}
