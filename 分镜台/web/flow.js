'use strict';
const asset=k=>B.assets.find(a=>a.key===k);
const nameOf=k=>asset(k)?.name||k;
const thumbKey=a=>'artFocus/v1/'+B.project+'/'+a.key+'/'+a.sha;
function thumbMode(a){
 try{const mode=localStorage.getItem(thumbKey(a));if(['center','fit','bl','br','tl','tr'].includes(mode))return mode}catch{}
 if(a.kind==='角色'&&a.ref===a.key+'.png')return 'bl';
 return a.kind==='道具'?'fit':'center'
}
// Only presentation views may opt in to unapproved artwork. Production and comparison use current images.
function previewArt(k,current){
 const candidate=!current&&pendingSrc(k);
 return {url:current||candidate,pending:!!candidate}
}
function previewImage({url,pending},name){
 return img(url,name)+(pending?'<span class="pendingPreview" title="候选原图，尚未采纳">待审</span>':'')
}
function assetThumb(a,allowPending=false){
 const art=allowPending?previewArt(a.key,assetSrc(a)):{url:assetSrc(a)};
 return `<span class="artThumb ${art.pending?'fit':thumbMode(a)}">${previewImage(art,a.name)}</span>`
}
function profilePreview(a,openDossier=false){
 const art=previewArt(a.key,assetSrc(a));
 const action=openDossier?'asset:'+a.key:art.url?'photo:'+art.url:'upload:frame:'+a.key;
 return `<button class="profileThumb" data-a="${esc(action)}">${previewImage(art,a.name)}</button>`
}
function thumbOptions(a){
 if(!a.sha)return '';
 const modes={center:'居中',fit:'完整',bl:'左下',br:'右下',tl:'左上',tr:'右上'};
 return `<div class="row">${assetThumb(a)}<label class="grow">缩略图取景 · 仅本浏览器<select id="artFocus">${chooseOptions(Object.keys(modes),thumbMode(a),k=>modes[k])}</select></label></div>`
}
const picked=(s,k)=>s.bindings?.find(x=>x.key===k);
const stateOf=(a,x)=>a?.profile?.states.find(t=>t.id===x?.state);
const assetColor=k=>({'角色':'#ffb27c','场景':'#79d5b9','道具':'#aeb9ff','转场':'#f0a8d6'})[k]||'#ccd1da';
const kindIcon=k=>({'角色':'user-round','场景':'panels-top-left','道具':'box','转场':'blend'})[k]||'image';
const badgeKind=a=>`<span class="kindText" style="color:${assetColor(a.kind)}">${I(kindIcon(a.kind))}${esc(a.kind)}</span>`;
const readableProposal=x=>x.kind==='harness'?'Harness · '+x.label:taskNames[x.kind];
let flowView='nodes',flowChoice='shot',canvasState=null,canvasObserver=null;
function flowBar(){
 const queue=artQueue(),keys=new Set(queue.map(p=>p.media.key));
 return `<div class="flowSteps">${D.flow.steps.map((x,i)=>{
  const waiting=x.key==='reference'?B.assets.filter(a=>keys.has(a.key)).length:
     x.key==='frames'?D.requiredFrames.filter(n=>keys.has(key(n))).length:0;
  const count=waiting?waiting+' 待审':x.key==='reference'&&!x.total?D.flow.counts.referenceImages+' 张':x.num+'/'+x.total;
  const complete=x.complete&&!waiting;
  return `<button data-a="${waiting?'artReview':'stage:'+x.key}" class="${complete?'finished':waiting||x.key===D.flow.next.step?'current':''}"><span>${complete?I('check'):z(i+1)}</span>${esc(x.name)}<small>${count}</small></button>`
 }).join('')}</div>`
}
function previewPair(i){
 return '<div class="nodePair">'+[false,true].map(end=>{
  const art=boardArt(i,end);
  return `<div>${previewImage(art,art.label)}<small>${esc(art.pending?key(i+Number(end))+(end?' 尾帧':' 首帧'):art.label)}</small></div>`
 }).join('')+'</div>'
}
function setFocus(i,choice='shot'){
 sel=Math.max(0,Math.min(i,B.shots.length-1));cursor=B.shots[sel]?.start||0;
 flowChoice=choice;flowView='nodes';go('flow')
}
function workflowPage(){
 const s=B.shots[sel],n=D.flow.counts,items=D.proposals.filter(x=>x.kind==='harness');
 const title=`<div class="flowTitle"><div class="row wrap"><h2>工作流</h2><div class="segment">${btn('showMap:nodes','节点画布','workflow',flowView==='nodes'?'on':'') }${btn('showMap:matrix','绑定表','table-2',flowView==='matrix'?'on':'')}${B.assets.length?btn('quickCompare','跨镜对照','columns-2'):''}</div>
 <small class="flowStats">${n.assets} 项资产　·　${n.bindings} 条绑定</small></div>
 <div class="group wrap">${sampleEntry()}${s?.inputPlan?btn('inputs:'+sel,'生成方案','layers-3','sm out'):''}${btn('checks',D.flow.issues.length?'检查 '+D.flow.issues.length:s?'检查通过':'待拆镜','list-checks',D.flow.issues.length?'sm active':'sm good')}
 ${btn('inbox','草案 '+items.length,'inbox',items.length?'sm active':'sm out') }${btn('harness','Harness','plug-zap','sm out') }${s?btn('bindings:'+sel,'编辑绑定','git-merge','hot sm'):''}</div></div>`;
 const strip=`<div class="flowStrip">${B.shots.map((sh,j)=>`<button data-a="focus:${j}" aria-current="${j===sel}">${shotThumb(j,sh.id)}<span><time>${sh.id} · ${sh.seconds}s</time><b>${esc(sh.name)}</b></span></button>`).join('')}</div>`;
 const content=!s?`<div class="p20">${noShots()}</div>`:flowView==='matrix'?bindingTable():`<div class="flowWork"><div class="mapArea"><div class="mapToolbar">
 <div class="row"><strong>${s.id}　${esc(s.name)}</strong><small>${esc(s.scene||'')}　·　${s.seconds}s</small></div>
 <div class="group">${icon('canvas:less','minus','缩小')}<span id="mapZoom">100%</span>${icon('canvas:more','plus','放大')}${icon('canvas:fit','scan','适配画布')}${icon('canvas:reset','rotate-ccw','恢复自动布局')}</div></div>
 <div id="flowPort" aria-label="镜头节点画布"><div id="graphLayer"></div></div>
 <div class="mapHint"><small>拖动节点或空白处　·　滚轮缩放　·　点击连线修改绑定</small>${btn('sheet:'+sel,'导演详单','notebook-pen','text')}</div></div>
 <aside class="flowDock scroll"></aside></div>`;
 return `<section class="flowPage">${title}${flowBar()}${content}${s?strip:''}</section>`
}
function bindingTable(){
 return `<div class="tableScroll scroll"><table class="bindingTable"><thead><tr><th>资产 / 镜头</th>${B.shots.map((s,j)=>`<th><button data-a="focus:${j}"><time>${s.id}</time> ${esc(s.name)}</button></th>`).join('')}</tr></thead>
 <tbody>${B.assets.map(a=>`<tr><th><button data-a="asset:${esc(a.key)}">${assetThumb(a,true)}<span>${badgeKind(a)}<b>${esc(a.name)}</b></span></button></th>
 ${B.shots.map((s,i)=>{const x=picked(s,a.key);return `<td><button class="${x?'bound':'unbound'}" style="--tint:${assetColor(a.kind)}" data-a="bindings:${i}:${a.key}" title="编辑 ${s.id} 与 ${esc(a.name)} 的绑定">${x?`<b>${esc(x.mode)}</b><small>${esc(stateOf(a,x)?.name)}</small>`:s.refs?.includes(a.key)?'待细分':I('plus')}</button></td>`}).join('')}</tr>`).join('')}</tbody></table></div>`
}
function mapModel(){
 const i=sel,s=B.shots[i],assets=(s.refs||[]).map(asset).filter(Boolean),h=Math.max(540,assets.length*87+22),nodes=[],edges=[];
 const add=(id,x,y,width,height,color,html,action)=>nodes.push({id,x,y,width,height,color,html,action});
 const wire=(a,b,color,key=null,dash=false)=>edges.push({a,b,color,key,dash});
 const rowOrder={'角色':0,'场景':1,'道具':2,'转场':3};
 assets.sort((a,b)=>rowOrder[a.kind]-rowOrder[b.kind]);
 assets.forEach((a,j)=>{
  const x=picked(s,a.key),v=stateOf(a,x),kind=a.kind,id='asset-'+a.key;
  add(id,20,(h-assets.length*87)/2+87*j+5,235,76,assetColor(kind),
   `<div class="nodeAsset">${assetThumb(a,true)}<span><span class="nodeKicker">${esc(kind)}　${esc(x?.mode||'待绑定')}</span><b>${esc(a.name)}</b><small>${esc(v?.name||a.key)}</small></span></div>`,'inspectNode:'+id);
  wire(id,'shot',assetColor(kind),a.key)
 });
 if(!assets.length)add('add',20,h/2-35,235,70,'#8ba8c6',`<div class="nodeFoot">${I('plus')} 选择本镜资产</div>`,'bindings:'+i);
 add('shot',352,h/2-154,235,308,'#feb56f',`<div class="nodeTitle">${I('clapperboard')} ${s.id}　${esc(s.name)}<time>${s.seconds}s</time></div>
 ${previewPair(i)}
 <div class="nodeFoot">${s.direction?.beats.length||0} 段表演　·　${s.lines?.length||0} 句台词</div>`,'inspectNode:shot');
 add('prompt',681,h/2-234,225,123,'#b3a2ff',`<div class="nodeTitle">${I('file-text')} 视频提示词</div><div class="nodeBody"><b>${esc(model().name)}</b><small>${s.inputPlan?D.inputs[sel].label+' · '+s.inputPlan.count+' 图':s.prompt.length+' 字符'} · ${B.settings.resolution}</small></div>`,'inspectNode:prompt');
 add('review',681,h/2-62,225,125,'#ffc676',`<div class="nodeTitle">${I('user-round-check')} 人工审核</div><div class="nodeBody"><b>${decisions[assigned(i)][0]}</b><small>本版通过 ${count()} / ${B.shots.length} 镜</small></div>`,'inspectNode:review');
 add('take',681,h/2+112,225,124,'#80d2c2',`<div class="nodeTitle">${I('film')} 实片接力</div><div class="nodeBody"><b>${i<done()?'已验收':i>done()?'等待 '+sid(i-1)+' 尾帧':ok()?'进入生成队列':'等待分镜通过'}</b><small>${i<B.shots.length-1?'验收后传给 '+sid(i+1):'最后一镜 · 剪辑交付'}</small></div>`,'inspectNode:take');
 wire('shot','prompt','#b3a2ff');wire('prompt','review','#ccaf7a');wire('review','take','#80d2c2',null,!ok());
 return {nodes,edges,width:926,height:h}
}
function isLinkedNode(id){
 if(!flowChoice.startsWith('asset-')||!id.startsWith('asset-'))return false;
 const s=B.shots[sel],k=flowChoice.slice(6),t=id.slice(6);
 return picked(s,k)?.link===t||picked(s,t)?.link===k
}
function recolorMap(){
 if(!canvasState)return;
 const {model:m}=canvasState,lookup=Object.fromEntries(m.nodes.map(n=>[n.id,n]));
 const lines=m.edges.map((e,ix)=>{
  const a=lookup[e.a],b=lookup[e.b],vertical=['prompt','review'].includes(e.a);
  const start=vertical?[a.x+a.width/2,a.y+a.height]:[a.x+a.width,a.y+a.height/2];
  const end=vertical?[b.x+b.width/2,b.y]:[b.x,b.y+(e.key?40+(ix+.5)*(b.height-80)/Math.max(1,m.edges.length-3):b.height/2)];
  const bend=vertical?[0,Math.max(22,Math.abs(end[1]-start[1])*.53)]:[Math.max(50,Math.abs(end[0]-start[0])*.48),0];
  const d=`M${start[0]},${start[1]} C${start[0]+bend[0]},${start[1]+bend[1]} ${end[0]-bend[0]},${end[1]-bend[1]} ${end[0]},${end[1]}`;
  const active=flowChoice===e.a||flowChoice===e.b||isLinkedNode(e.a);
  return `<g stroke="${e.color}" fill="none" opacity="${active?1:.52}" ${e.key?'data-a="bindings:'+sel+':'+e.key+'"':''}>
  <path d="${d}" class="wire" stroke-width="${active?2.4:1.6}" ${e.dash?'stroke-dasharray="5 5"':''}/><path class="hit" d="${d}" stroke-width="16" stroke="transparent"/>
  ${[start,end].map(([x,y])=>`<circle cx="${x}" cy="${y}" r="4" stroke-width="2" fill="#14181d"/>`).join('')}</g>`
 }).join('');
 $('#mapLines').innerHTML=lines;
 for(const node of m.nodes){
  const el=$('#nd-'+node.id);el.classList.toggle('linkedNode',isLinkedNode(node.id));el.style.left=node.x+'px';el.style.top=node.y+'px';el.setAttribute('aria-current',String(flowChoice===node.id))
 }
}
function updateMap(){
 const c=canvasState;if(!c||!$('#graphLayer'))return;
 $('#graphLayer').style.transform=`translate(${c.x}px,${c.y}px) scale(${c.z})`;$('#mapZoom').textContent=Math.round(c.z*100)+'%';
 $('#flowPort').style.backgroundPosition=c.x+'px '+c.y+'px'
}
function fitMap(){
 const c=canvasState,el=$('#flowPort');if(!el||!c)return;
 const l=Math.min(...c.model.nodes.map(n=>n.x))-15,t=Math.min(...c.model.nodes.map(n=>n.y))-15;
 const w=Math.max(...c.model.nodes.map(n=>n.x+n.width))+15-l,h=Math.max(...c.model.nodes.map(n=>n.y+n.height))+15-t;
 c.z=Math.min(1.36,el.clientWidth/w,el.clientHeight/h);c.x=(el.clientWidth-w*c.z)/2-l*c.z;c.y=(el.clientHeight-h*c.z)/2-t*c.z;
 updateMap()
}
function zoomMap(factor,px,py){
 const port=$('#flowPort'),c=canvasState,old=c.z;px??=port.clientWidth/2;py??=port.clientHeight/2;
 c.z=Math.max(.18,Math.min(2.3,c.z*factor));c.x=px-(px-c.x)*c.z/old;c.y=py-(py-c.y)*c.z/old;updateMap()
}
function wireMap(){
 canvasObserver?.disconnect();canvasState=null;
 const port=$('#flowPort');if(!port)return;
 const m=mapModel(),storage='layout/v1/'+B.project+'/'+sid(sel);
 let saved={};try{saved=JSON.parse(localStorage.getItem(storage)||'{}')}catch{}
 for(const n of m.nodes){
  const p=saved?.[n.id];if(Array.isArray(p)&&p.length===2&&p.every(x=>Number.isFinite(x)&&Math.abs(x)<5000))[n.x,n.y]=p
 }
 if(!m.nodes.some(n=>n.id===flowChoice))flowChoice='shot';
 const c=canvasState={model:m,z:1,x:0,y:0,storage};
 $('#graphLayer').innerHTML=`<svg id="mapLines" style="overflow:visible" width="926" height="${m.height}"></svg>`+m.nodes.map(n=>`<button id="nd-${n.id}" class="mapNode" data-node="${n.id}" data-a="${n.action}" style="--tint:${n.color};width:${n.width}px;height:${n.height}px">${n.html}</button>`).join('');
 recolorMap();dock();fitMap();
 canvasObserver=new ResizeObserver(()=>{if(canvasState===c)fitMap()});canvasObserver.observe(port);
 const act=$('.flowStrip [aria-current=true]');if(act)act.parentElement.scrollLeft=act.offsetLeft-act.parentElement.clientWidth/2+act.clientWidth/2;
 let drag=null,suppress=false;
 port.addEventListener('wheel',e=>{
  if(innerWidth<700&&!e.ctrlKey)return;
  e.preventDefault();const r=port.getBoundingClientRect();zoomMap(e.deltaY<0?1.09:1/1.09,e.clientX-r.left,e.clientY-r.top)
 },{passive:false});
 port.onpointerdown=e=>{
  if(e.button!==0||!e.isPrimary)return;suppress=false;
  const node=m.nodes.find(n=>n.id===e.target.closest('[data-node]')?.dataset.node);
  drag={node,px:e.clientX,py:e.clientY,x:node?node.x:c.x,y:node?node.y:c.y,id:e.pointerId}
 };
 port.onpointermove=e=>{
  if(!drag||e.pointerId!==drag.id||!e.buttons)return;
  const dx=e.clientX-drag.px,dy=e.clientY-drag.py;
  if(!suppress&&Math.hypot(dx,dy)<5)return;
  suppress=true;port.setPointerCapture(e.pointerId);port.classList.add('moving');
  if(drag.node){drag.node.x=Math.max(-1500,Math.min(2600,drag.x+dx/c.z));drag.node.y=Math.max(-1500,Math.min(Math.max(2600,c.model.height),drag.y+dy/c.z));recolorMap()}
  else {c.x=drag.x+dx;c.y=drag.y+dy;updateMap()}
 };
 port.onpointerup=port.onpointercancel=()=>{
  if(drag?.node&&suppress)try{localStorage.setItem(storage,JSON.stringify(Object.fromEntries(m.nodes.map(n=>[n.id,[n.x,n.y]]))))}catch{}
  port.classList.remove('moving');drag=null
 };
 port.addEventListener('click',e=>{if(suppress){e.stopPropagation();suppress=false}},true)
}

const chooseOptions=(items,current,label=x=>x,value=x=>x)=>items.map(x=>`<option value="${esc(value(x))}" ${value(x)===current?'selected':''}>${esc(label(x))}</option>`).join('');
const actorAsset=(speaker,keys)=>B.assets.find(a=>a.kind==='角色'&&keys.includes(a.key)&&[a.name,...(a.profile?.aliases||[])].includes(speaker));
const fieldView=(label,body)=>`<div class="spec"><small>${esc(label)}</small><p>${esc(body)}</p></div>`;
function profileFields(a){
 return a.profile?D.bindingGuide.fields.map((k,j)=>fieldView(D.bindingGuide.headings[a.kind][j],a.profile[k])).join(''):'<p class="hint">旧版资产只有概述，可在编辑设定中补齐档案。</p>'
}

const linkedTo=(s,k)=>(s.bindings||[]).filter(x=>x.link===k);
const relationText=(x,reverse=false)=>x.mode==='手持'?(reverse?'手持':'持握者'):x.mode==='屏中'||x.mode==='屏内'?(reverse?'画面内':'显示介质'):reverse?'关联资产':'关联对象';
function relationshipNotes(s,k,i){
 const incoming=linkedTo(s,k),direct=picked(s,k);
 const pair=(x,key,reverse)=>`<div class="row wrap"><small>${relationText(x,reverse)}</small>${btn('seeNode:'+i+':'+key,nameOf(key),'link-2','text')}</div>`;
 return (direct?.link?pair(direct,direct.link,false):'')+incoming.map(x=>pair(x,x.key,true)).join('')
}
function assetActivity(s,k,compact=false){
 const d=s.direction;if(!d)return '';
 const times=[];
 d.voices.forEach((v,j)=>{
  if(v.actor!==k)return;
  const [start,end,line]=s.lines[j];
  times.push({start,end,what:v.speaker+' · '+v.kind,body:'「'+line+'」',note:v.read,isVoice:true})
 });
 d.beats.forEach((c,j)=>{
  if(!c.subjects?.includes(k))return;
  times.push({start:cueStart(s,j),end:c.end,what:c.label,body:c.action,note:c.expression})
 });
 if(!times.length)return '';
 return `<div class="activityLog">${times.sort((a,b)=>a.start-b.start).map(t=>`<div class="activityLine ${t.isVoice?'isVoice':''}">
 <div><time>${t.start}–${t.end}s</time>　<b>${esc(t.what)}</b></div>
 <p>${esc(t.body)}</p>${compact?'':`<small>${esc(t.note)}</small>`}</div>`).join('')}</div>`
}
function compareAsset(k){
 const a=asset(k);if(!a)return;
 const used=usage(k);
 const cards=used.map(i=>{
  const s=B.shots[i],x=picked(s,k),st=stateOf(a,x);
  const log=assetActivity(s,k);
  const images=[linkFrame(i),frame(i+1)];
  const prior=used[used.indexOf(i)-1],same=prior!==undefined&&picked(B.shots[prior],k)?.state===x?.state;
  return `<article class="matchShot" style="--tint:${assetColor(a.kind)}">
  <div class="spread wrap"><div class="row wrap"><time>${s.id}　${tc(s.start)}　·　${s.seconds}s</time><h3>${esc(s.name)}</h3>${displayStatus(i)}</div>
   <div class="group">${btn('bindings:'+i+':'+k,'编辑绑定','pencil','text')+btn('seeNode:'+i+':'+k,'定位镜头','arrow-up-right','out sm')}</div></div>
  <div class="matchBody">
   <div class="matchFrames">${images.map((src,n)=>`<button data-a="${src?'photo:'+esc(src):'frame:'+(i+n)}">${img(src,key(i+n))}<small>${n?'目标尾帧 '+key(i+1):i&&i<=done()?'实片首帧':'计划首帧 '+key(i)}</small></button>`).join('')}</div>
   <div class="lines">
    <div class="row wrap">${tag(x?.mode||'未指定方式')}<b class="kindText">${esc(st?.name||'未指定状态')}</b>${prior!==undefined&&x?(same?tag('沿用 '+sid(prior),'green'):tag('状态变化','warn')):''}</div>
    <small>本镜 ${x?x.start+'–'+x.end+' 秒':'待分配'}　·　${esc(s.scene||'')} </small>
    <p>${esc(st?.note||a.note)}</p>
    ${x?fieldView('位置与动作',x.place+'　'+x.action):''}
    <div class="row wrap">${relationshipNotes(s,k,i)}</div>
    ${log?`<details><summary>查看相关表演和台词</summary>${log}</details>`:''}
   </div>
  </div></article>`
 }).join('');
 modal('跨镜对照 · '+a.name,`<div class="matchSummary">
   ${assetThumb(a)}<label class="grow">切换资产<select id="matchAsset">${chooseOptions(B.assets,k,o=>o.kind+' · '+o.name+'　'+usage(o.key).length+' 镜',o=>o.key)}</select></label>
   ${btn('asset:'+k,'完整设定','book-open','out')}</div>
   <div class="lines">${fieldView('统一特征',a.note)}${a.profile?fieldView('连续性要求',a.profile.limits):''}
   <small>画面用于比对构图。片中只出现一段时间的资产，可能在首帧或尾帧之外。镜内秒数从该镜起点计算。</small></div>
   ${cards||'<p class="hint">还没有使用这一资产。可以从绑定表选择镜头。</p>'}`,
   btn('showMap:matrix','打开绑定表','table-2','out')+btn('close','完成','check','hot'),'wide');
 $('#matchAsset').onchange=e=>compareAsset(e.target.value)
}

function currentBind(a,x,i){
 if(!x)return btn('bindings:'+i+':'+a.key,'设置本镜绑定','git-merge','out');
 const st=stateOf(a,x);
 return `<section class="bindBox" style="--tint:${assetColor(a.kind)}">
 <div class="spread"><b>${sid(i)}　${esc(x.mode)}</b><time>${x.start}–${x.end}s</time></div>
 <h4>${esc(st?.name)}</h4><p>${esc(st?.note)}</p>${fieldView('画面位置',x.place)}${fieldView('本镜动作',x.action)}
 ${relationshipNotes(B.shots[i],a.key,i)}
 ${btn('bindings:'+i+':'+a.key,'修改本镜绑定','pencil','out sm')}</section>`
}
function shotBoundList(s,i,panel=false){
 return `<div class="bindList">${(s.refs||[]).map(k=>{
  const a=asset(k),x=picked(s,k);
  return `<button class="miniAsset" data-a="${panel?'inspectNode:asset-':'asset:'}${esc(a.key)}" style="--tint:${assetColor(a.kind)}">
   ${assetThumb(a,true)}<span class="grow"><b>${esc(a.name)}</b><small>${esc(stateOf(a,x)?.name||a.key)}${x?.link?' · '+esc(nameOf(x.link)):''}</small></span>
   <span class="kindText">${esc(x?.mode||a.kind)}</span>${I('chevron-right')}</button>`
 }).join('')||'<p class="dim">此镜还未选择资产。</p>'}</div>`
}
function dock(){
 const box=$('.flowDock');if(!box)return;
 const i=sel,s=B.shots[i],a=flowChoice.startsWith('asset-')?asset(flowChoice.slice(6)):null;
 const stage=D.flow.next;
 const head=(t,extra='')=>`<div class="spread"><h3>${esc(t)}</h3>${extra}</div>`;
 let content;
 if(a){
  const x=picked(s,a.key),log=assetActivity(s,a.key,true);
  content=`<div class="spread">${badgeKind(a)}<time>${esc(a.key)}</time>${icon('inspectNode:shot','x','返回本镜')}</div>
  ${profilePreview(a,true)}
  ${head(a.name,btn('asset:'+a.key,'完整设定','book-open','text'))}
  <p>${esc(a.profile?.identity||a.note)}</p>
  ${artButton(a.key)}
  ${currentBind(a,x,i)}
  ${log?`<details><summary>相关表演与台词</summary>${log}</details>`:''}
  ${btn('compare:'+a.key,'跨镜对照 · '+usage(a.key).length+' 镜','columns-2','out')}
  <details><summary>查看造型与连续性</summary><div class="lines padtop">${profileFields(a)}</div></details>
  ${otherShots(a)}`
 }else if(flowChoice==='prompt'){
  content=head('生成输入',icon('inspectNode:shot','x','返回本镜'))+planSummary(i)+promptView(s,i)+btn('shotEdit:'+i,'编辑镜头','pencil','out')
 }else if(flowChoice==='review'){
  const review=D.form.decisions[i];
  content=`${head('分镜审核',displayStatus(i))}<p>${esc(s.intent)}</p>${fieldView('验收要点',s.check)}${review.note?fieldView('本版意见',review.note):''}
   <p class="hint">核对神态、动作、口型及画面连续性。审核由你在分镜页逐镜完成。</p>
   ${btn('sheet:'+i,'核对导演详单','notebook-pen','out')+btn('shot:'+i,'去分镜审核','arrow-right','hot')}`
 }else if(flowChoice==='take'){
  const real=i&&i<=done();
  content=`${head('实片接力',tag(done()+' / '+B.shots.length,'green'))}
   ${previewPair(i)}
   <p>${i?(real?'已接收 ':'等待 ')+sid(i-1)+' 验收实片的最后一帧。':'从 K00 起拍。'}${i<B.shots.length-1?'本镜实际尾帧接到 '+sid(i+1)+'，批量生成后逐镜验收。':'本镜是结尾。'}</p>
   ${fieldView('接戏要点',s.direction?.continuity||s.exit)}
   ${fieldView('本镜预算',cost(s.seconds)+' · '+s.seconds+' 秒')}
   ${btn('nav:shoot','查看生成与验收队列','clapperboard','out')}`
 }else{
  content=`${head(s.id+'　'+s.name,displayStatus(i))}${planSummary(i,true)}
   <p class="arcText">${esc(s.direction?.arc||s.intent||s.action)}</p>
   <div class="spread"><h4>本镜资产　<small>${s.bindings?.length||0} 条绑定</small></h4>${btn('bindings:'+i,'编辑','pencil','text')}</div>
   ${shotBoundList(s,i,true)}
   <div class="row wrap">${btn('sheet:'+i,'导演详单','notebook-pen','out sm')+btn('inspectNode:prompt','视频提示词','file-text','out sm')}</div>
   <section class="dockNext"><small>${stage.owner==='human'?'下一步 · 人工确认':stage.owner==='done'?'当前进度':'下一步 · 可交给 Harness'}</small><p>${esc(stage.action)}</p>
    ${stage.step==='proposal'?btn('inbox','查看草案','inbox','out'):btn('shot:'+i,'审核本镜','arrow-right','hot')}</section>`
 }
 box.innerHTML=content;box.scrollTop=0
}
function otherShots(a){
 return `<div class="lines"><small>关联镜头 · ${usage(a.key).length}</small><div class="row wrap">${usage(a.key).map(i=>btn('seeNode:'+i+':'+a.key,sid(i)+' '+(picked(B.shots[i],a.key)?.mode||B.shots[i].name),'','usage')).join('')||'尚未使用'}</div></div>`
}
function showDossier(k){
 const a=asset(k);if(!a)return;
 const p=a.profile,st=p?.states||[],ids=usage(k);
 const voices=ids.flatMap(i=>(B.shots[i].direction?.voices||[]).flatMap((v,j)=>v.actor===k?[
  `<div class="voiceRef"><small>${sid(i)} · ${esc(v.speaker)} · ${esc(v.kind)}</small><p>${esc(B.shots[i].lines[j][2])}</p><small>${esc(v.read)}</small></div>`]:[]));
 const bindings=ids.map(i=>{
  const x=picked(B.shots[i],k);
  return `<button class="profileUse" data-a="seeNode:${i}:${k}"><span><time>${sid(i)}</time> ${esc(B.shots[i].name)}</span><span>${esc(x?x.mode+' · '+stateOf(a,x).name:'未分配状态')}</span>${I('arrow-up-right')}</button>`
 }).join('');
 modal(a.kind+'　·　'+a.name,`<div class="detail dossier">
 <div class="stack">
 ${profilePreview(a)}
 ${localAudition(pendingArt(k)?.media)}
 <div class="spread">${badgeKind(a)}<time>${esc(a.key)}</time></div>
 ${thumbOptions(a)}
 ${p?.aliases?.length?fieldView('别名',p.aliases.join('、')):''}
 ${fieldView('视觉锚点',a.note)}
 <div class="lines"><h4>出场记录　<small>${ids.length} 镜</small></h4>${bindings||'未分配镜头'}</div>
 <details><summary>设定图绘制要求</summary><pre id="refPrompt">${esc(D.bindingGuide.prompts[k])}</pre>${btn('copyField:refPrompt','复制绘制要求','copy','out')}</details>
 <small>${B.settings.model===kling45?'可灵插件支持首帧接力和首尾帧。绑定图供造型和场景对照，实际接力取上一镜实片尾帧。':'全能参考按清单发送选中的图片。首尾帧模式只发两张镜头图。'}</small>
 </div>
 <div class="stack"><div class="spread"><h2>${esc(a.name)}</h2>${tag(p?'已建设定':'待完善',p?'green':'warn')}</div>
 <div class="profileFields">${profileFields(a)}</div>
 ${st.length?`<h3>造型与状态　<small>${st.length} 种</small></h3>
 ${st.map(v=>`<article class="specState"><div class="spread"><h4>${esc(v.name)}</h4><time>${esc(v.id)}</time></div><p>${esc(v.note)}</p>
 <div class="row wrap">${ids.filter(i=>picked(B.shots[i],k)?.state===v.id).map(i=>btn('bindings:'+i+':'+k,sid(i),'link-2','usage')).join('')||'<small>待使用</small>'}</div></article>`).join('')}`:''}
 ${voices.length?`<details><summary>台词归属　${voices.length} 句</summary>${voices.join('')}</details>`:''}</div></div>`,
 btn('compare:'+k,'跨镜对照','columns-2','out')+btn('assetEdit:'+k,'编辑设定','pencil','out')+artButton(k)+btn('upload:frame:'+k,a.sha?'更换参考图':'上传参考图','upload','hot'),'wide');
 const picker=$('#artFocus');
 if(picker)picker.onchange=()=>{
  try{localStorage.setItem(thumbKey(a),picker.value)}catch{return alertMsg('无法保存缩略图偏好',true)}
  $('.dossier .artThumb').className='artThumb '+picker.value;draw()
 }
}
function stateEditor(v={},used=[]){
 return `<div class="stateEdit"><div class="row">
 <label>状态编号<input data-v="id" maxlength="36" value="${esc(v.id)}" placeholder="如 night" ${used.length?'readonly':''}></label>
 <label class="grow">名称<input data-v="name" maxlength="44" value="${esc(v.name)}" placeholder="如 夜间常服"></label>
 ${used.length?tag(idList(used)):icon('removeState','minus','移除该状态')}</div>
 <label>此状态的画面说明<textarea data-v="note" maxlength="300" rows="2">${esc(v.note)}</textarea></label></div>`
}
function editProfile(k){
 const a=asset(k)||{kind:'角色'},p=a.profile||{},kinds=Object.keys(D.bindingGuide.modes);
 modal(a.key?'编辑设定 · '+a.name:'新建资产',`<div class="half">
 ${field('assetName','名称',a.name)}
 <label>分类<select id="assetKind" ${a.key?'disabled':''}>${chooseOptions(kinds,a.kind)}</select></label>
 <label>固定编号 · 英文、数字、下划线或短横线<input id="assetKey" maxlength="36" value="${esc(a.key||'a'+Date.now())}" ${a.key?'readonly':''}></label>
 ${field('assetAliases','别名 · 用顿号分隔',(p.aliases||[]).join('、'))}</div>
 ${field('assetNote','视觉锚点 · 用一句话写清每次入画都要保持的特征',a.note,2)}
 <div class="half">${D.bindingGuide.fields.map((f,j)=>field('prof-'+f,D.bindingGuide.headings[a.kind][j],p[f],3)).join('')}</div>
 <div class="spread"><h3>造型与状态</h3>${btn('addState','添加状态','plus','text')}</div>
 <div class="lines" id="stateEditors">${(p.states||[{id:'base',name:'标准状态',note:a.note}]).map(v=>stateEditor(v,usage(k).filter(i=>picked(B.shots[i],k)?.state===v.id))).join('')}</div>
 <small>每个状态可跨镜复用。保存后在工作流的绑定表里选择镜头、状态和出现方式。已引用的编号保持不变。</small>`,
 actions('saveAsset:'+k,'预览修改','scan-eye'),'wide');
 $('#assetKind').onchange=()=>D.bindingGuide.fields.forEach((f,j)=>$('#prof-'+f).parentElement.firstChild.nodeValue=D.bindingGuide.headings[val('assetKind')][j])
}
async function saveProfile(k){
 const story=clone(),list=story.assets??=[],name=val('assetName'),states=$$('.stateEdit').map(e=>Object.fromEntries(Array.from(e.querySelectorAll('[data-v]'),el=>[el.dataset.v,el.value.trim()])));
 let a=list.find(x=>x.key===k);
 if(!a){
  const id=val('assetKey');if(asset(id)||id==='new'||!/^[a-zA-Z0-9_-]{1,36}$/.test(id)||/^K\d\d$/.test(id))throw Error('请使用未占用的资产编号');
  a={key:id};list.push(a)
 }
 if(!name||!val('assetNote'))throw Error('请填写名称与视觉锚点');
 a.name=name;a.note=val('assetNote');a.kind=val('assetKind');
 a.profile={...a.profile,...Object.fromEntries(D.bindingGuide.fields.map(f=>[f,val('prof-'+f)])),aliases:[...new Set(val('assetAliases').split(/[，,、\n]/).map(x=>x.trim()).filter(x=>x&&x!==name))],states};
 for(const s of story.shots)for(const v of s.direction?.voices||[])if(v.actor===k&&!a.profile.aliases.includes(v.speaker))v.speaker=name;
 return diff(story,'修改资产 · '+name)
}

function bindEditor(a,s,open){
 const x=picked(s,a.key),bound=s.refs?.includes(a.key),p=a.profile;
 const modes=D.bindingGuide.modes[a.kind]||[];
 const options=B.assets.filter(t=>t.key!==a.key&&t.profile);
 const pos=(key,label,def)=>`<label>${label}<input type="number" step=".01" min="0" max="${s.seconds}" data-bind="${key}" value="${x?.[key]??def}"></label>`;
 const text=(key,label,h)=>`<label>${label}<textarea rows="2" data-bind="${key}" placeholder="${h}">${esc(x?.[key])}</textarea></label>`;
 return `<details class="linkEdit ${bound?'linked':''}" data-item="${esc(a.key)}" ${open?'open':''}>
 <summary><span class="row"><input type="checkbox" class="useLink" aria-label="绑定 ${esc(a.name)}" ${bound?'checked':''} ${!p?'disabled':''}>${assetThumb(a,true)}<span class="grow"><b>${esc(a.name)}</b><small> ${esc(a.key)}</small></span>${badgeKind(a)}
 <span class="editMeta">${p?esc(x?x.mode+' · '+stateOf(a,x)?.name:bound?'待细分':'未绑定'):'先补设定'}</span></span></summary>
 ${p?`<fieldset ${bound?'':'disabled'}>
 <div class="bindSettings">
 <label>出现方式<select data-bind="mode">${chooseOptions(modes,x?.mode)}</select></label>
 <label>状态<select data-bind="state">${chooseOptions(p.states,x?.state,v=>v.name,v=>v.id)}</select></label>
 <label>持握者 / 关联对象<select data-bind="link"><option value="">无</option>${chooseOptions(options,x?.link,b=>b.name,b=>b.key)}</select></label>
 ${pos('start','入点 / 秒',0)}${pos('end','出点 / 秒',s.seconds)}
 </div>
 <p class="stateHelp dim">${esc(stateOf(a,x)?.note||p.states[0].note)}</p>
 <div class="half">${text('place','画面位置 / 声音来源','如 屏内右下方')+text('action','本镜动作 / 变化','如 只用拇指扣紧边框')}</div>
 </fieldset>`:`<div class="p16">请在资产库补充设定，再选择本镜状态。${btn('assetEdit:'+a.key,'编辑设定','pencil','text')}</div>`}</details>`
}
function bindEditorOpen(i,focus){
 const s=B.shots[i],d=s.direction;
 const first=focus||s.refs?.[0]||B.assets[0]?.key;
 const list=[...(s.refs||[]).map(asset),...B.assets.filter(a=>!s.refs?.includes(a.key))];
 const roles=B.assets.filter(a=>a.kind==='角色'&&a.profile);
 const speakers=d?.voices.map((v,j)=>{
  const [start,end,txt]=s.lines[j],actor=v.actor||actorAsset(v.speaker,s.refs||[])?.key;
  return `<div class="bindSpeaker"><div><small>${start}–${end}s · ${esc(v.speaker)}</small><p>${esc(txt)}</p></div>
   <label>说话角色<select class="voiceActor"><option value="">选择角色</option>${chooseOptions(roles,actor,a=>a.name,a=>a.key)}</select></label>
   <label>方式<select class="voiceMode">${chooseOptions(['画外','口型','独白','背身'],v.kind)}</select></label></div>`
 }).join('');
 const beats=d?.beats.map((c,j)=>`<div class="bindSubject"><div><b>${esc(c.label)}</b>　<small>${cueStart(s,j)}–${c.end}s</small><p>${esc(c.action)}</p></div>
 <div class="row wrap">${list.filter(a=>a.profile).map(a=>`<label class="pickActor"><input type="checkbox" value="${a.key}" ${c.subjects?.includes(a.key)?'checked':''}>${esc(a.name)}</label>`).join('')}</div></div>`).join('');
 modal(s.id+'　·　'+s.name+'　/　编辑绑定',`<div class="spread wrap"><div><h3>镜内资产　<small id="bindCount"></small></h3><p class="dim">勾选资产后展开设定。主场景只能有一个，手持道具需选持握者。</p></div>
 ${btn('assetEdit:new','新建资产','plus','out sm')}</div>
 <div id="bindEditors">${list.map(a=>bindEditor(a,s,first===a.key)).join('')||'<p class="hint">先建立场景、角色和道具设定。</p>'}</div>
 ${speakers?`<section class="lines"><h3>台词归属</h3>${speakers}</section>`:''}
 ${beats?`<section class="lines"><h3>分段动作主体</h3><small>选择参与该段动作的画面主体，允许多人或人和物共同参与。</small>${beats}</section>`:'<small>分镜尚未填写表演设计。添加后可在此分配动作主体与台词。</small>'}
 <div class="hint">状态和画面位置会进入实际提示词。仅声音、仅提及的资产不入画。背身、局部、倒影采用本镜状态，避免误加正脸。</div>`,
 actions('bindingSave:'+i,'检查并预览','scan-eye',!list.length),'wide');
 const refresh=()=>{
  const selected=$$('.useLink:checked').map(el=>el.closest('.linkEdit').dataset.item);
  $('#bindCount').textContent=selected.length+' 项 · '+s.seconds+' 秒';
  for(const item of $$('.linkEdit')){
   const a=asset(item.dataset.item),enabled=selected.includes(a.key),form=item.querySelector('fieldset');if(!form)continue;
   form.disabled=!enabled;item.classList.toggle('linked',enabled);
   const st=item.querySelector('[data-bind=state]').value,mode=item.querySelector('[data-bind=mode]').value;
   const v=a.profile.states.find(t=>t.id===st);
   item.querySelector('.stateHelp').textContent=v.note;
   item.querySelector('.editMeta').textContent=enabled?mode+' · '+v.name:'未绑定';
   for(const o of item.querySelectorAll('[data-bind=link] option'))o.disabled=!!o.value&&(!selected.includes(o.value)||mode==='手持'&&asset(o.value).kind!=='角色')
  }
  for(const el of $$('.pickActor input'))el.parentElement.hidden=!selected.includes(el.value);
  for(const o of $$('.voiceActor option'))o.disabled=!!o.value&&!selected.includes(o.value)
 };
 $('#bindEditors').onchange=e=>{
  const row=e.target.closest('.linkEdit');
  if(e.target.matches('.useLink'))row.open=e.target.checked;
  refresh()
 };
 refresh();
 if(focus)requestAnimationFrame(()=>$('.linkEdit[open]')?.scrollIntoView({block:'nearest'}))
}
function readBindings(i){
 const story=clone(),s=story.shots[i];
 const selected=$$('.linkEdit').filter(r=>r.querySelector('.useLink').checked);
 s.bindings=selected.map(r=>{
  const a=asset(r.dataset.item);
  if(!a?.profile)throw Error(a.name+' 还没有完整设定');
  const x={...picked(s,a.key),key:a.key};
  for(const el of r.querySelectorAll('[data-bind]')){
   if(el.type==='number'&&!el.value)throw Error('请填写 '+a.name+' 的镜内时间');
   if(el.tagName==='SELECT'&&el.selectedOptions[0]?.disabled)throw Error(a.name+' 需要重新选择已绑定的关联对象');
   x[el.dataset.bind]=el.type==='number'?Number(el.value):el.value.trim()
  }
  return x
 });
 s.refs=s.bindings.map(x=>x.key);
 if(s.generation?.keys)s.generation.keys=s.generation.keys.filter(k=>s.bindings.some(x=>x.key===k&&!['仅声音','仅提及'].includes(x.mode)));
 if(s.direction){
  $$('.voiceActor').forEach((el,j)=>{
   const v=s.direction.voices[j],a=asset(el.value);
   if(!a||!s.refs.includes(a.key))throw Error('第 '+(j+1)+' 句需要已绑定的说话角色');
   v.actor=a.key;v.kind=$$('.voiceMode')[j].value;
   if(![a.name,...a.profile.aliases].includes(v.speaker))v.speaker=a.name
  });
  $$('.bindSubject').forEach((row,j)=>s.direction.beats[j].subjects=Array.from(row.querySelectorAll('input:checked'),el=>el.value).filter(k=>s.refs.includes(k)))
 }
 return diff(story,'修改 '+sid(i)+' · '+s.name+' 的资产与表演绑定')
}

function checkFlow(){
 const n=D.flow.counts,items=D.flow.issues;
 const issues=items.map(x=>{
  const i=B.shots.findIndex(s=>s.id===x.id);
  return `<div class="item">${tag(x.id||'全片',x.severity==='info'?'':'warn')}<div class="grow">${esc(x.message)}</div>${i>=0?btn('focus:'+i,'定位','arrow-right','text'):asset(x.id)?btn('asset:'+x.id,'查看','arrow-right','text'):''}</div>`
 }).join('');
 modal('工作流检查',`<h2>${B.shots.length?items.length?items.length+' 项提示':'结构检查通过':'尚未拆镜'}</h2>
 <p>${n.profiled} / ${n.assets} 份设定　·　${n.bindings} 条绑定　·　${n.beats} 段表演　·　${n.voices} 句台词</p>
 ${issues}<p class="hint">检查资产引用、状态、主场景、手持对象、镜内时间、口型、动作主体和关键帧。画面语义、表演质量和实际接帧还需要你看片确认。</p>
 <div class="lines"><small>建议下一步</small><p>${esc(D.flow.next.action)}</p></div>`,btn('close','完成','check','hot'))
}
async function copyField(k){
 const el=$('#'+k),content=el.value??el.textContent;
 try{await navigator.clipboard.writeText(content);alertMsg('已复制到剪贴板')}
 catch{modal('复制文字',field('copyData','按 Ctrl+C 复制以下内容',content,9));$('#copyData').select()}
}
function showHarness(){
 const conf=D.harnessConfig,tool=conf.mcpServers.jingqian,invoke=`& '${tool.command.replaceAll("'","''")}' -X utf8 '${tool.args[2].replaceAll("'","''")}'`;
 modal('连接 Harness',`<div class="spread"><h2>镜前 · 本地工具</h2>${tag('MCP · stdio','green')}</div>
 <p>将配置合并到支持 MCP 的客户端，开启会话后先调用 studio_list 和 studio_status，再按需读取镜头、图片和审核意见。</p>
 <div class="spread"><h4>MCP 服务配置</h4>${btn('copyField:confText','复制配置','copy','text')}</div>
 <pre id="confText">${esc(JSON.stringify(conf,null,2))}</pre>
 <div class="spread"><h4>PowerShell 查询当前项目</h4>${btn('copyField:cliText','复制命令','copy','text')}</div>
 <pre id="cliText">${esc(invoke)} studio_status --project ${esc(B.project)}${B.shots.length?'\n'+esc(invoke)+' studio_shot --project '+esc(B.project)+' --shot '+sid(sel):''}</pre>
 <div class="spread"><h4>给智能体的任务</h4>${btn('copyField:agentTask','复制任务','copy','text')}</div>
 <pre id="agentTask">打开镜前项目 ${esc(B.project)}，用 studio_status 核对当前版本。${B.shots.length?'读取 '+sid(sel)+' 的镜头设计及关联资产，检查台词归属、动作主体、手持关系和接帧。':'从 studio_story 读取简报和 schema，编写有设定与绑定的完整分镜。'}有修改时先用 studio_preview 验证，然后用 studio_propose 提交草案，将 humanReview 链接交给我。等我确认，保留现有审核记录。${usingKling()?'在分镜通过后拟出可灵生成计划，将审核链接交给我。仅当我在生成页授权本批次后，才使用 studio_kling_run 执行一次。生成后等我逐镜验收，全部通过后再本地剪辑。':''}</pre>
 <div class="hint">命令行可独立运行。用 studio_seedream 预览生图并交给用户确认。图片通过 studio_image 按需读取，studio_stage_png 可送审本地图片。分镜审核和实片验收由你完成。可灵仅可执行你在生成页明确授权的一次性计划。</div>`,
 btn('inbox','查看草案','inbox','out')+btn('close','完成','check','hot'),'wide')
}
async function openInbox(){
 await pull(B.project);
 const items=D.proposals.filter(x=>x.kind==='harness');
 modal('Harness 草案箱',`<div class="spread"><h3>待你决定　${items.length}</h3>${btn('inbox','刷新','refresh-cw','text')}</div>
 ${artQueue().length?btn('artReview','对照审核全部候选图','images','hot'):''}
 ${items.map(x=>`<div class="item">${I(x.media?'image':'file-text')}<div class="grow"><b>${esc(x.label)}</b><p class="dim">${time(x.time)} · ${esc(x.media?.key||'剧本与设定')} · ${esc(x.impact.direct.join('、')||'项目设定')}</p></div>${btn('proposal:'+x.id,'查看变化','arrow-up-right','out')}</div>`).join('')||'<p>本版暂无待审草案。提交草案后点刷新，或直接打开工具返回的审核链接。</p>'}
 <p class="hint">只显示基于当前版本与本次审核的待审稿。采纳后生成新版本，其他旧稿自动过期。退回时可写明理由供智能体读取。</p>`,btn('harness','接入说明','plug-zap','out')+btn('close','关闭'))
}

function storyChanges(a,b){
 const labels={shots:'分镜',assets:'资产',refs:'引用',bindings:'绑定',direction:'表演',profile:'设定',states:'状态',key:'编号',seconds:'秒数',beats:'分段',voices:'声演',place:'位置',action:'动作',mode:'出现方式',start:'入点',end:'出点',link:'关联',name:'名称',state:'状态',note:'说明',label:'段落',subjects:'动作主体',lines:'台词',actor:'说话人',kind:'形式',read:'语气',expression:'神态',camera:'摄影',arc:'表演变化',appearance:'外形',identity:'身份',design:'设计',sound:'声音',limits:'连续性',behavior:'表现',aliases:'别名',title:'片名',idea:'故事',look:'风格',blocking:'站位',light:'光影',subtext:'潜台词',continuity:'接戏',speaker:'称呼'};
 const diffRows=[];
 const visit=(x,y,p=[],depth=0)=>{
  if(x===y)return;
  if(x&&y&&typeof x==='object'&&typeof y==='object'&&depth<12){
   for(const k of new Set([...Object.keys(x),...Object.keys(y)])){
    const obj=y[k]??x[k],where=p[p.length-1];
    const name=Array.isArray(y)?where==='分镜'?sid(+k):obj?.name||obj?.label||(obj?.key?nameOf(obj.key):String(+k+1)):Object.hasOwn(labels,k)?labels[k]:k;
    visit(x[k],y[k],[...p,name],depth+1)
   }
  }else{
   const repr=v=>v===undefined?'—':typeof v==='string'?v:JSON.stringify(v,null,2);
   diffRows.push(`<div class="changeRow"><small>${esc(p.join(' / '))}</small><div class="half"><pre>${esc(repr(x))}</pre><pre>${esc(repr(y))}</pre></div></div>`)
  }
 };
 visit(a,b);
 return `<div class="spread"><h3>修改明细　${diffRows.length} 处</h3><small>左侧为当前稿，右侧为草案</small></div>${diffRows.join('')}`
}

function readableFirstDraft(p){
 const doc=p.data,assets=Object.fromEntries((doc.assets||[]).map(a=>[a.key,a]));
 const art=Object.keys(assets).length,seconds=doc.shots.reduce((t,s)=>t+s.seconds,0);
 const guide=Object.values(assets).map(a=>`<details class="specState">
  <summary>${esc(a.kind)}　${esc(a.name)}　<small>${esc(a.key)}</small></summary>
  <div class="lines padtop">${fieldView('视觉锚点',a.note)+profileFields(a)}
  ${(a.profile?.states||[]).map(v=>fieldView(v.name,v.note)).join('')}</div></details>`).join('');
 const shots=doc.shots.map((s,i)=>`<article class="matchShot">
  <div class="row wrap"><time>${sid(i)}　${s.seconds}s</time><h3>${esc(s.name)}</h3><small>${esc(s.scene)}</small></div>
  <p>${esc(s.action)}</p><p class="dim">${esc(s.direction?.arc||s.intent)}</p>
  <div class="row wrap">${(s.bindings||[]).map(x=>`<span class="tag" style="color:${assetColor(assets[x.key].kind)}">${esc(assets[x.key].name)} · ${esc(x.mode)}</span>`).join('')}</div>
  <div class="half">${fieldView('计划首帧',s.entry)+fieldView('目标尾帧',s.exit)}</div>
  <details><summary>查看镜内位置与关系</summary><div class="lines padtop">${(s.bindings||[]).map(x=>fieldView(assets[x.key].name+' · '+stateOf(assets[x.key],x).name+'　'+x.start+'–'+x.end+'s',x.place+'　'+x.action+(x.link?'　'+relationText(x)+' '+assets[x.link].name:''))).join('')}</div></details>
  <details><summary>查看表演、摄影与台词</summary><div class="lines padtop">${staging(s)}${cueList(s,false,k=>assets[k]?.name||k)}${lines(s)}${fieldView('声音',s.sound)}</div></details>
 </article>`).join('');
 return `<div class="lines"><div class="spread wrap"><h2>《${esc(doc.title)}》</h2>${tag(doc.shots.length+' 镜 · '+seconds+' 秒 · '+art+' 项资产')}</div>
 <p>${esc(doc.idea)}</p><p class="dim">${esc(doc.look)}</p></div>
 <details><summary>角色、场景和道具设定 · ${art} 项</summary><div class="lines padtop">${guide}</div></details>
 ${shots}<details><summary>查看完整数据变更</summary><div class="stack padtop">${storyChanges(D.story,doc)}</div></details>`
}

function harnessProposal(p){
 const m=p.media,number=m&&/^K\d\d$/.test(m.key)?+m.key.slice(1):-1;
 const compare=m?`<div class="compareArt">${[number>=0?frame(number):assetSrc(asset(m.key)),'/api/proposal-image?id='+encodeURIComponent(B.project)+'&proposal='+p.id].map((src,j)=>`<div><small>${j?'草案 · '+m.width+' × '+m.height:'当前 · '+esc(m.key)}</small>${img(src,'参考图')}</div>`).join('')}</div>`:B.shots.length?storyChanges(D.story,p.data):readableFirstDraft(p);
 const ids=arr=>esc(arr?.join('、')||'无');
 modal('Harness 草案　·　'+time(p.time),`<h2>${esc(p.label)}</h2>
 <div class="lines"><p>直接影响　${ids(p.impact.direct)}　 ·　接帧重检　${ids(p.impact.relay)}</p>
 ${m?'':'<p>提示词变化　'+ids(p.impact.changedPrompts)+'</p>'}</div>
 ${compare}
 ${m&&artQueue().length>1?`<div class="hint">单独采纳会让其他候选过期。如需保留多张，请一起审核。${btn('artReview','审核全部 '+artQueue().length+' 张原图','images','active')}</div>`:''}
 ${m?.origin?`<details><summary>Seedream 文生图原件 · 核对提示词与来源</summary><p>${esc(m.origin.model)}　·　${time(m.origin.created)}</p><pre>${esc(m.origin.prompt)}</pre><small>SHA-256　${esc(m.sha)}</small></details>`:''}
 ${p.impact.issues?.length?`<details><summary>场记提示 · ${p.impact.issues.length} 项</summary><div class="lines padtop">${p.impact.issues.map(d=>`<p>${esc(d.id)}　${esc(d.message)}</p>`).join('')}</div></details>`: ''}
 <div class="hint">采纳会保留当前版本，另存新版本并重新审核分镜。采纳不会触发视频生成。</div>
 ${field('hFeedback','退回意见 · 仅退回时必填','',2)}`,
 btn('declineDraft:'+p.id,'退回修改','undo-2','out',!!D.busy)+btn((m?'acceptArt:':'apply:')+p.id,m?'采纳图片并保存新版本':'预览提示词与影响','scan-eye','hot',!!D.busy),'wide')
}
const flowActs=new Set(['inputs','tune','saveInput','decide','quickCompare','compare','focus','seeNode','stage','showMap','inspectNode','canvas','checks','inbox','harness','bindings','bindingSave','addState','removeState','copyField','declineDraft','acceptArt']);
function routeFlow(a,k,x,trigger){
 switch(a){
 case 'inputs':return showInput(+k);
 case 'decide':return decideInput(+k,x);
 case 'tune':return tuneInput(+k);
 case 'saveInput':return saveInput(+k);
 case 'quickCompare':return compareAsset(flowChoice.startsWith('asset-')?flowChoice.slice(6):B.shots[sel]?.refs?.[0]||B.assets[0]?.key);
 case 'compare':return compareAsset(k);
 case 'focus':return setFocus(+k);
 case 'seeNode':return setFocus(+k,'asset-'+x);
 case 'stage':
   if(k==='frames'){category='关键帧';return go('assets')}
   if(k==='assets'||k==='reference'){category='全部';return go('assets')}
   if(k==='bindings'){flowView='matrix';return go('flow')}
   if(k==='review'&&B.shots.length)return select(next()>=0?next():sel);
   return go(D.flow.steps.find(t=>t.key===k).action);
 case 'showMap':flowView=k;return go('flow');
 case 'inspectNode':
  flowChoice=k;recolorMap();dock();icons();
  if(innerWidth<860)$('.flowDock').scrollIntoView({block:'nearest'});
  return;
 case 'canvas':
  if(k==='reset'){try{localStorage.removeItem(canvasState.storage)}catch{}return draw()}
  return k==='fit'?fitMap():zoomMap(k==='less'?1/1.2:1.2);
 case 'checks':return checkFlow();
 case 'inbox':return openInbox();
 case 'harness':return showHarness();
 case 'bindings':return bindEditorOpen(+k,x);
 case 'bindingSave':return readBindings(+k);
 case 'addState':
  if($$('.stateEdit').length>=32)throw Error('最多可设 32 个状态');
  $('#stateEditors').insertAdjacentHTML('beforeend',stateEditor());icons();return $$('.stateEdit').at(-1).querySelector('input').focus();
 case 'removeState':
  if($$('.stateEdit').length<2)throw Error('请保留至少一个状态');
  return trigger.closest('.stateEdit').remove();
 case 'copyField':return copyField(k);
 case 'declineDraft':return commit('decline',{proposal:k,note:val('hFeedback')},'已退回，可通过工具读取修改意见');
 case 'acceptArt':return commit('apply',{proposal:k},'已采纳图片，新版本待审核')
 }
}
/* The sheet and the submit dialog share the same ordered server manifest. */
function imagePlan(i,compact=false){
 const input=D.inputs?.[i];if(!input)return '';
 return `<div class="inputPics ${compact?'dense':''}">${input.images.map(x=>{
  const waiting=x.source==='waiting_for_tail';
  const source=x.sha?x.file:waiting&&B.frames[i]?.sha?x.preview:null;
  const url=source?media(source)+'?v='+(x.sha||B.frames[i]?.sha||''):'';
  return `<button class="inputPic ${waiting?'notReady':''}" ${url?'data-a="photo:'+esc(url)+'"':'disabled'} title="图片${x.number} · ${esc(x.name)} · ${esc(x.role)}">
    ${img(url,x.name)}<b>${x.number}</b><span>${esc(waiting?(source?'计划图 · 待接力':'待上镜尾帧'):x.name)}</span></button>`
 }).join('')}</div>`
}
function planSummary(i,mini=false){
 const s=B.shots[i],p=s?.inputPlan,input=D.inputs?.[i];
 if(!p||!input)return '';
 const opening=i===0&&!frame(0)&&pendingArt('K00');
 return `<div class="autoPlan"><button data-a="inputs:${i}" class="inspectInput">
 ${I('layers-3')}<b>${input.label} · ${p.count} 张</b><span>${input.issues.length?'需处理':p.policy==='auto'?'自动选择':'手动指定'}</span>${I('chevron-right')}</button>
 ${mini?'':imagePlan(i,true)}${opening?btn('artReview','K00 起始画面待采纳','images','text sm'):''}${input.issues.length?`<small class="red">${esc(input.issues.filter(x=>!(opening&&x==='缺少起始画面')).join('、'))}</small>`:''}</div>`
}
function voiceSamples(refs){
 if(!refs?.length)return '';
 return refs.map(x=>`<div class="lines voiceSample"><small>${x.number?'音频 '+x.number+' · ':''}${esc(x.name)}　${esc(x.shot)} · ${x.start.toFixed(2)}–${x.end.toFixed(2)} 秒</small>
 ${x.file?`<audio controls preload="none" src="${media(x.file)}"></audio>`:''}</div>`).join('')
}
function orderedPlan(i,batch=false){
 const s=B.shots[i],p=s.inputPlan,r=D.inputs[i];
 const plugin=usingKling(),opening=i===0&&!frame(0)&&pendingArt('K00');
 const skip=p?.candidates.filter(x=>!x.selected)||[];
 return `<div class="planInfo">
 <div class="spread wrap"><div class="row wrap"><h2>${r.label}</h2>${tag(p?.policy==='auto'?'Harness 自动选择':'指定模式',p?.policy==='auto'?'green':'warn')}${tag(r.images.length+' 张图片')}</div>
 <small>${esc(model().name)}　·　${r.settings.resolution}　·　${s.seconds} 秒　·　${soundLabel()}</small></div>
 ${r.audio?.length?`<div class="hint">沿用首镜声线 · ${p?.mode==='frames'?'原首尾帧改作两张全能参考图，不能硬锁端点。':''}只参考音色，不复述样本。${voiceSamples(r.audio)}</div>`:p?`<p>${p.policy!=='auto'&&!plugin?'自动建议'+({frames:'首尾帧',relay:'尾帧接力',reference:'全能参考'}[p.auto]||r.label)+'。':''}${plugin?'首帧接力只传起幅，首尾帧另传指定尾图。':esc(p.reason)}</p>`:''}
 ${r.extracts?.length?`<div class="hint">生成后按以下台词时间从实片提取角色声音，供后续镜头复用。${voiceSamples(r.extracts)}</div>`:''}
 ${opening?`<div class="hint">K00 候选图尚未采纳，当前没有正式的起始画面。${btn('artReview','审核原图','images','active')}</div>`:imagePlan(i)}
 ${plugin?'<small>在生成页审核并授权可灵插件，也可手动下载制作包后导回原片。绑定的角色、场景和道具图仅供美术对照。</small>':artOrigins(r)}
 <p class="planLimit">${p?.mode==='relay'?'无需预设尾图。'+(r.images[0].role==='first_frame'?'单张首帧约束起幅。':'全能参考引导起幅，可能偏移。'):r.mode==='reference'?'所有图片按编号作为参考图发送。图片 1、2 引导起止构图，模型可能偏离指定画面，验收时需对照。':'只发送首帧和尾帧。角色、场景与道具设定通过画面及提示词体现。'}</p>
 ${r.images[0].source==='waiting_for_tail'?`<div class="hint">${frame(i)?'图片 1 暂用 '+key(i)+' 预览。':'无需补这张图，等待上镜原始尾帧。'}${batch?'本批次自动使用 '+sid(i-1)+' 的真实尾帧，不再逐镜确认费用。':'单镜提交需等 '+sid(i-1)+' 验收，批量生成按授权自动接力。'}</div>`:''}
 ${skip.length?`<small>未单独发送　${skip.map(x=>esc(x.name)+(r.mode==='frames'?'':'（'+esc(x.excluded)+'）')).join('、')}</small>`:''}
 ${r.issues.filter(x=>!(opening&&x==='缺少起始画面')).map(x=>`<p class="red">${esc(x)}</p>`).join('')}
 ${r.settings.generate_audio?`<details open><summary>原声试听要求 · ${s.lines?.length?s.lines.length+' 句台词':'仅环境音与音效'}</summary><div class="lines padtop">${lines(s)}<small>${esc(s.sound)}</small></div></details>`:''}
 <details><summary>实际提示词 · ${r.prompt.length} 字符</summary><pre class="videoPrompt">${esc(r.prompt)}</pre></details>
 <details><summary>核对图片顺序与接口参数${r.bytes?' · '+(r.bytes/1e6).toFixed(2)+' MB':''}</summary>
 <pre>${esc(JSON.stringify({settings:r.settings,audio:r.audio,images:r.images.map(({number,role,file,sha})=>({number,role,file,sha}))},null,2))}</pre></details>
 </div>`
}
function showInput(i){
 const s=B.shots[i],p=s.inputPlan;
 if(!p||!D.inputs?.[i])return sheet(i);
 const strip=`<div class="inputTabs">${B.shots.map((sh,j)=>`<button data-a="inputs:${j}" aria-current="${j===i}"><span>${sh.id}　${D.inputs[j].label}</span><small>${sh.inputPlan?.count||2} 图 · ${decisions[assigned(j)][0]}</small></button>`).join('')}</div>`;
 modal('生成前审核　·　'+s.id+' '+s.name,strip+orderedPlan(i)+
 `<details><summary>核对表演和台词</summary>${cueList(s)}${B.settings.generate_audio?'':lines(s)}</details>
 ${field('planNote','分镜意见 · 通过仅保存审核结果，不提交生成',drafts[i]??D.form.decisions[i].note,2)}`,
 btn('tune:'+i,'调整模式与图片','sliders-horizontal','out',(!p.limit&&!usingKling())||!!D.busy)+btn('sheet:'+i,'导演详单','notebook-pen','out')+
 btn('decide:'+i+':change','退回修改','undo-2','out',!D.complete||!!D.busy)+btn('decide:'+i+':approve','通过本镜','check','hot',!D.complete||!!D.busy||!!D.inputs[i].issues.length),'wide inputDialog');
 $('#planNote').oninput=e=>drafts[i]=e.target.value;
 const tab=$('.inputTabs [aria-current=true]');tab.parentElement.scrollLeft=tab.offsetLeft-tab.parentElement.clientWidth/2
}
async function decideInput(i,decision){
 const note=val('planNote'),form=structuredClone(D.form);
 if(decision==='change'&&!note)throw Error('请填写修改意见');
 form.decisions[i]={id:sid(i),note,decision};
 await post('review',{base:form.time||null,form});
 delete drafts[i];hide();await pull(B.project);
 const j=form.decisions.findIndex((x,n)=>n>i&&x.decision==='pending'),k=j<0?form.decisions.findIndex(x=>x.decision==='pending'):j;
 if(k>=0&&B.shots[k]?.inputPlan){if(page==='flow')showInput(k);else if(page==='board')select(k)}
 alertMsg(ok()?'分镜全部通过。请前往生成页核对输入和费用。':sid(i)+' · '+decisions[decision][0])
}
function tuneInput(i){
 const s=B.shots[i],p=s.inputPlan;
 const cards=p.candidates.map(c=>`<label class="pickImg"><input type="checkbox" value="${c.key}" ${(p.custom&&['reference','relay'].includes(p.mode)?c.selected:c.default)?'checked':''}>
 ${assetThumb(asset(c.key))}<span>${esc(c.name)}<small>${esc(c.mode+' · '+c.state)}${c.sha?'':' · 缺图'}</small></span></label>`).join('');
 modal(s.id+'　·　调整模式与图片',`<div class="inputModes">${[['auto','Harness 自动选择',usingKling()?'采用首帧接力':'按出场方式和转场决定'],['frames','首尾帧','精确控制起止构图'],['reference','全能参考','指定角色、场景和道具图'],['relay','尾帧接力','只需起幅，按文字结束']].filter(([k])=>!usingKling()||k!=='reference').map(([k,t,sub])=>`<label><input name="inputMode" value="${k}" type="radio" ${k===p.policy?'checked':''}>${t}<small>${sub}</small></label>`).join('')}</div>
 <p>${usingKling()?'可灵仅发送起幅或首尾帧，不额外传送绑定图和音频。':'自动建议'+(p.auto==='frames'?'首尾帧':'全能参考')+'。'+esc(p.reason)}</p>
 <div id="customImages" class="lines"><h4>选择本镜参考图</h4><small id="pickTip"></small>
 <div class="refChoices">${cards||'本镜没有可用绑定'}</div></div>
 <div id="modeCount"></div><small>调整后先看影响范围，保存为新版本后需重新审核。</small>`,
 btn('inputs:'+i,'返回','arrow-left','out')+btn('saveInput:'+i,'预览修改','scan-eye','hot'),'wide inputDialog');
 const update=()=>{
  const mode=$('input[name=inputMode]:checked').value,custom=mode==='reference'||mode==='relay',relay=mode==='relay';
  if(usingKling()){
   $('#customImages').hidden=true;
   $('#modeCount').textContent=mode==='frames'?'2 张 · 起幅和指定尾图':'1 张 · 首镜用 K00，其余用上一镜实片尾帧';
   return
  }
  $('#pickTip').textContent=relay?'只用一张起幅，首镜用 K00，后续接上镜原始尾帧。额外勾选资产或复用声线时改用全能参考，起幅可能偏移。':'前两张保留给起止画面。局部、倒影和背身通常不需要完整人物图。';
  $('#customImages').hidden=!custom;
  const n=custom?$$('.pickImg input:checked').length+(relay?1:2):mode==='frames'||p.auto==='frames'?2:2+p.candidates.filter(x=>x.default).length;
  $('#modeCount').textContent='合计 '+n+' 张图片　·　模型全能参考上限 '+p.limit+' 张';
  $('button[data-a="saveInput:'+i+'"]').disabled=custom&&((!relay&&n===2)||n>p.limit||$$('.pickImg input:checked').some(el=>!asset(el.value).sha))
 };
 $$('.inputModes input,.pickImg input').forEach(el=>el.onchange=()=>{
  if(el.name==='inputMode')$$('.pickImg input').forEach((c,j)=>c.checked=el.value===p.mode?p.candidates[j].selected:el.value==='reference'&&p.candidates[j].default);
  update()
 });update()
}
function saveInput(i){
 const doc=clone(),s=doc.shots[i],mode=$('input[name=inputMode]:checked').value;
 if(mode==='auto')delete s.generation;
 else s.generation=mode==='frames'||usingKling()?{mode}:{mode,keys:$$('.pickImg input:checked').map(el=>el.value)};
 return diff(doc,'调整 '+sid(i)+' 的生成模式与图片')
}
function diffPlans(d){
 return (d.plans||[]).map((p,i)=>p&&d.direct.includes(i)?`<div class="hint">${sid(i)}　${p.label} · ${p.count} 张　${esc(p.candidates.filter(c=>c.selected).map(c=>'图'+c.number+' '+c.name).join('、'))}
 ${p.issues.map(x=>`<p class="red">${esc(x)}</p>`).join('')}</div>`:'').join('')
}
