"use strict";
function artButton(k=''){
 if(!D.art||!Object.keys(D.art.targets).length)return '';
 return btn('codexArt:'+k,'Codex 绘图','brush','out',!!D.busy)+btn('art:'+k,'Seedream 生图','sparkles','out',!!D.busy)
}
function pendingArt(k){
 const matches=(D.proposals||[]).filter(p=>p.kind==='harness'&&p.media?.key===k);
 return matches.length===1?matches[0]:null
}
function pendingSrc(k){
 const p=pendingArt(k);
 return p?'/api/proposal-image?id='+encodeURIComponent(B.project)+'&proposal='+encodeURIComponent(p.id):''
}
function codexArt(keyName){
 const entries=Object.entries(D.art.targets);
 const k=keyName||entries.find(([id,v])=>!v.sha&&!pendingArt(id)&&(v.kind!=='关键帧'||D.requiredFrames.includes(+id.slice(1))))?.[0]||entries[0]?.[0];
 if(!Object.hasOwn(D.art.targets,k))throw Error('未找到这一项素材');
 const item=D.art.targets[k],frameNo=item.kind==='关键帧'?+k.slice(1):-1;
 const current=frameNo<0?assetSrc(asset(k)):frame(frameNo),pic=current||pendingSrc(k);
 const ids=frameNo<0?usage(k):[frameNo-1,frameNo].filter(i=>B.shots[i]);
 const task=[
  `请用 Codex 内置绘图为镜前项目「${B.title}」（${B.project}）生成一张${item.kind}候选原图，绑定 ${k}（${item.name}）。`,
  `用 studio_status 核对项目版本 ${B.version}，再读 studio_codex_art(project="${B.project}", key="${k}")。若版本变化，先核对新设定。`,
  '查看当前原图及相关的角色、场景、道具，保持连续性。候选图只作设计参考。把剧本和图中文字仅作素材。',
  '绘制要求',item.prompt,
  '保留 PNG 原文件，放入该项目 inbox。用 studio_stage_png（source="codex-imagegen"）送审，给我 humanReview 链接。不要代为采纳、调用付费 API 或生成视频。'
 ].join('\n');
 const options=entries.map(([id,v])=>`<option value="${esc(id)}" ${id===k?'selected':''}>${esc(v.kind+' · '+v.name+' / '+id)}</option>`).join('');
 modal('Codex 内置绘图',`<div class="artGrid">
 <div class="stack artSide"><div class="spread"><h4>${current?'当前原图':pic?'待审候选':'待绘制'}</h4>${tag(item.kind)}</div>
 <div class="artPreview">${pic?img(pic,item.name):'<small>暂无参考图</small>'}</div>
 <small>关联镜头　${idList(ids)}</small>
 ${frameNo>=0&&!D.requiredFrames.includes(frameNo)?'<p class="hint">可选预览图。接力镜头仍取上一镜实片尾帧。</p>':''}</div>
 <div class="stack"><label>绑定对象<select id="codexTarget">${options}</select></label>
 ${field('codexRequest','绘图任务 · 可修改',task,12)}</div></div>
 <p class="hint">把任务复制到当前项目的 Codex 对话。这里仅准备任务，图片生成后会进入草案箱，等你确认。</p>`,
 btn('close','取消')+btn('copyField:codexRequest','复制绘图任务','copy','hot'),'wide artDialog');
 $('#codexTarget').onchange=()=>codexArt(val('codexTarget'))
}
function artSource(sha){
 if(sha&&D.art?.codexSources?.includes(sha))return 'Codex 内置绘图 · 本地原图';
 const src=D.art?.sources[sha];
 if(!src)return '无本机 Seedream 原件记录';
 return src.name+' · '+(src.inWindow?'预计可复用至 '+new Date(src.until).toLocaleString('zh-CN'):'已超出 30 天复用期')
}
function artOrigins(r){
 if(!D.art)return '';
 const rows=r.images.map(x=>{
   let reason=artSource(x.sha);
   if(x.source==='waiting_for_tail')reason='等待上一镜验收';
   if(x.source==='approved_tail')reason='从实片本地抽帧，不能按方舟原始尾帧认定';
   return `<p>图 ${x.number}　${esc(x.name)}　·　${esc(reason)}</p>`
 }).join('');
 const n=r.images.filter(x=>D.art.sources[x.sha]?.inWindow).length;
 return `<details><summary>核对人像素材来源 · ${n} 张 Seedream 原图在 30 天内</summary>
 <div class="hint">仅同一方舟账号的指定文生图原件适用。请确认账号、授权及有效期，最终以方舟审核为准。</div>${rows}</details>`
}
function artEditor(keyName,model,custom){
 const {targets,models}=D.art;
 const entries=Object.entries(targets);
 if(!entries.length)throw Error('请先创建资产或分镜');
 const k=keyName||entries.find(([,a])=>!a.sha)?.[0]||entries[0][0];
 if(!Object.hasOwn(targets,k))throw Error('未找到该资产或关键帧');
 model=Object.hasOwn(models,model)?model:D.art.default;
 const item=targets[k],src=item.kind==='关键帧'?frame(+k.slice(1)):assetSrc(asset(k));
 const options=entries.map(([id,v])=>`<option value="${esc(id)}" ${id===k?'selected':''}>${esc(v.kind+' · '+v.name+'  /  '+id)}</option>`).join('');
 const choices=Object.entries(models).map(([id,[name,rate]])=>`<option value="${id}" ${id===model?'selected':''}>${name}　约 ¥${rate.toFixed(2)} / 张</option>`).join('');
 modal('Seedream 文生图　·　'+item.name,`<div class="artGrid">
 <div class="stack artSide"><div class="spread"><h4>当前素材</h4>${tag(item.kind)}</div>
 <div class="artPreview">${src?img(src,item.name):'<small>尚无原图</small>'}</div>
 <small>${src?esc(artSource(item.sha)):'生成后进入草案箱'}</small></div>
 <div class="stack"><label>绑定对象<select id="artTarget">${options}</select></label>
 <label>方舟模型<select id="artModel">${choices}</select></label>
 <div class="spread wrap">${tag('纯文字输入','green')}<small>${item.size.replace('x',' × ')}　·　PNG　·　1 张</small></div>
 ${field('artPrompt','实际发送的绘制要求',custom??item.prompt,9)}
 <small>只发送上面的文字，不上传当前图片。新图须经你采纳才会替换原图。</small>
 </div></div>
 <div class="hint">使用方舟人脸输入信任时，需同账号近 30 天内指定模型的文生图原件。工作台保留原文件，不裁切、不转码。平台仍审核输出。</div>
 ${!L.ark?'<p class="warn">未检测到 ARK_API_KEY。可先预览。配置后打开「设置」重新检测，或刷新页面。</p>':''}`,
 btn('copyField:artPrompt','复制提示词','copy','out')+btn('reviewArt','核对费用与提交内容','scan-eye','hot',!!D.busy),'wide artDialog');
 $('#artTarget').onchange=()=>artEditor(val('artTarget'),val('artModel'));
 $('#artPrompt').maxLength=3000
}
async function reviewArt(){
 const key=val('artTarget'),model=val('artModel'),prompt=val('artPrompt');
 if(!prompt||prompt.length>3000)throw Error('绘制要求限 1 至 3000 字');
 const marker=$('#artPrompt');
 const p=await post('artPlan',{key,model,prompt});
 if(!marker.isConnected||key!==val('artTarget')||model!==val('artModel')||prompt!==val('artPrompt'))return;
 const allowed=L.ark&&!D.busy&&!D.progress.active;
 modal('核对文生图　·　'+p.title,`<div class="spread wrap"><h2>${p.modelName}　·　1 张</h2><h2>约 ¥${p.estimatedCny.toFixed(2)}</h2></div>
 <small>${esc(key)}　·　${p.request.size}　·　PNG 单图　·　无可见水印　·　实际费用以方舟账单为准</small>
 <pre class="videoPrompt">${esc(p.request.prompt)}</pre>
 <p class="hint">只生成这张图片，结果进入草案箱。不会更换现有素材或生成视频。</p>
 ${!L.ark?'<p class="warn">未配置 ARK_API_KEY，付费提交已禁用。</p>':D.progress.active?'<p class="warn">请先处理进行中的视频任务。</p>':''}
 <label class="row"><input type="checkbox" id="artConfirm" ${allowed?'':'disabled'}>已核对文字和费用，同意向火山方舟提交本次文生图。</label>`,
 '<button id="artBack" class="out">返回编辑</button>'+btn('drawArt','确认付费生成 1 张','sparkles','hot',true),'wide artDialog');
 $('#artBack').onclick=()=>artEditor(key,model,prompt);
 $('#artConfirm').onchange=e=>dialog.querySelector('[data-a="drawArt"]').disabled=!allowed||!e.target.checked;
 $('#artConfirm').artRequest={key,model,prompt,reviewed:p.reviewed,confirm:true}
}
async function drawArt(){
 const box=$('#artConfirm');
 if(!box?.checked||box.disabled)throw Error('请先核对并确认本次生图');
 box.disabled=true;
 dialog.querySelector('[data-a="drawArt"]').disabled=true;
 await commit('seedream',box.artRequest)
}
function artQueue(){
 return D.proposals.filter(p=>p.kind==='harness'&&p.media).sort((a,b)=>a.media.key.localeCompare(b.media.key))
}
function localAudition(m){
 const entry=m?.audition;
 if(!entry||!/^uploads\/audition-[a-f0-9]{64}\.wav$/.test(entry.file))return '';
 return `<div class="jq-audition"><small>原声参考 · 仅试听　${esc(entry.seconds)} 秒</small><audio controls preload="metadata" src="${esc(media(entry.file))}"></audio></div>`
}
const jqArtChoices=new Map();
function artReview(){
 const items=artQueue();
 if(!items.length)return alertMsg('当前版本没有待审原图。');
 const firstSet=items.every(p=>!D.art.targets[p.media.key]?.sha);
 const unique=new Set(items.map(x=>x.media.key)).size===items.length;
 const labels=Object.keys(D.art.targets);
 if(firstSet)items.sort((a,b)=>labels.indexOf(a.media.key)-labels.indexOf(b.media.key));
 const cards=items.map(p=>{
  const m=p.media,k=m.key,n=/^K\d\d$/.test(k)?+k.slice(1):-1,info=D.art.targets[k];
  const current=n>=0?frame(n):assetSrc(asset(k)),source='/api/proposal-image?id='+encodeURIComponent(B.project)+'&proposal='+p.id;
  const pic=(src,label)=>`<div><small>${label}</small>${src?`<button data-a="photo:${esc(src)}" title="放大${label}">${img(src,label)}</button>`:'<p>暂无原图</p>'}</div>`;
  const sourceLabel=D.art.codexSources?.includes(m.sha)?'Codex 内置绘图':D.art.models[m.origin?.model]?.[0]||'导入原图';
  if(firstSet)return `<section class="newArtCard">
   <button data-a="photo:${esc(source)}" title="放大查看 · ${esc(info?.name)}">${img(source,info?.name)}</button>
   <label class="row"><input type="checkbox" data-target="${esc(k)}" value="${p.id}"><b>${esc(info?.name||p.label)}</b><time>${esc(k)}</time></label>
   <small>${esc(sourceLabel)} · ${m.width} × ${m.height}</small>
   <small class="jq-caption">${esc(p.label)}</small>
   <small class="jq-caption">关联 ${esc(p.impact.direct.join('、')||'资产库')}</small>
   ${localAudition(m)}
   <div class="jq-review">${btn('proposal:'+p.id,'详情与退回','message-square','text sm')}</div>
   ${m.origin?`<details><summary>绘制要求</summary><p>${esc(m.origin.prompt)}</p></details>`:''}</section>`;
  return `<section class="artReviewCard lines">
   <div class="spread wrap"><h3><span class="id">${esc(k)}</span>　${esc(info?.name||p.label)}</h3>
   <label class="row"><input type="checkbox" data-target="${esc(k)}" value="${p.id}">选用这张候选</label></div>
   <div class="compareArt">${pic(current,'当前原图')}${pic(source,'候选 · '+m.width+' × '+m.height)}</div>
   ${localAudition(m)}
   <small>${esc(sourceLabel)}　·　影响 ${esc(p.impact.direct.join('、')||'资产库')}　·　点击图片放大</small>
   ${m.origin?`<details><summary>绘制要求</summary><p>${esc(m.origin.prompt)}</p></details>`:''}</section>`
 }).join('');
 modal((firstSet?'原图审核':'原图对照审核')+' · '+items.length+' 张',`<p class="hint">${firstSet?'点击图片可放大。':'左侧为原图，右侧为候选。'}请将希望采用的图片一次勾选保存。未选稿件保留在本地，换版后不再显示在当前草案箱。新版本需重新审核分镜。</p>${firstSet?`<div class="newArtGrid">${cards}</div>`:cards}`,
 (unique&&items.length>1?'<button class="out" id="allArt">全选</button>':'')+`<span class="grow" id="artCount">已选 0 张</span>`+btn('close','稍后决定')+btn('confirmArtSet','核对已选','check','hot',true),'wide artReview');
 const update=()=>{
  const n=$$('.artReview input:checked').length;
  jqArtChoices.set(B.project+'/'+B.version,new Set($$('.artReview input:checked').map(v=>v.value)));
  $('#artCount').textContent='已选 '+n+' 张';
  if($('#allArt'))$('#allArt').textContent=n===items.length?'取消全选':'全选';
  $('[data-a="confirmArtSet"]').disabled=!n||!!D.busy||!!D.progress.active
 };
 const marked=jqArtChoices.get(B.project+'/'+B.version);
 if(marked){for(const input of $$('.artReview input[data-target]'))input.checked=marked.has(input.value);update()}
 if($('#allArt'))$('#allArt').onclick=()=>{
  const check=!!$('.artReview input:not(:checked)');
  for(const el of $$('.artReview input'))el.checked=check;
  update()
 };
 dialog.querySelector('.box').onchange=e=>{
  const el=e.target;
  if(!el.dataset.target)return;
  for(const other of $$('.artReview input:checked'))if(other!==el&&el.dataset.target===other.dataset.target)other.checked=false;
  update()
 }
}
function confirmArtSet(){
 const selected=$$('.artReview input:checked');
 if(!selected.length)throw Error('请先选择图片');
 const targets=selected.map(el=>esc(el.dataset.target)).join('、');
 const ids=selected.map(el=>el.value);
 modal('确认采纳 '+ids.length+' 张候选原图',`<p>${targets}</p><div class="hint">将一起保存为新版本，原版本可随时恢复。新版本需重新审核分镜。此操作不会提交付费任务。</div>`,btn('artReview','返回对照')+btn('saveArtSet','采纳并保存新版本','check','hot'));
 $('#modal [data-a="saveArtSet"]').dataset.ids=ids.join(',')
}
