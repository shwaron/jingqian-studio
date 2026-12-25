// An editable, versioned shot sheet. No generation, review or purchase operations.
const jqCall=(name,data)=>req('/api/harness/v1/studio_'+name,data);
let jqPending=null;
function jqTeam(){return B.settings.model.startsWith('kling/')?'可灵':'seednace导演'}
function directorSheetPage(){
 const shot=B.shots[sel],name=jqTeam();
 const tools=(artQueue().length?btn('artReview','待审原图 '+artQueue().length,'images','hot'):'')+btn('jqGuide','编辑接口','cable','out')+btn('jqTask','复制导演任务','copy','out')+btn('refresh','刷新','refresh-cw','out');
 const pageContent=body=>section('导演工作稿',name+'　/　'+ratioLabel()+'　/　'+B.shots.length+' 段　/　版本 '+rev(),tools,body);
 if(!shot)return pageContent(`<section class="panel p20 stack"><h2>${esc(B.title)}</h2><p>${esc(B.idea)}</p><small>${esc(B.look)}</small><div class="row wrap">${btn('editStory','编辑故事与风格','pencil','out')}${!B.settings.model.startsWith('kling/')?btn('jqFormat','修改画幅','ratio','out'):''}</div></section>`+noShots());
 const d=shot.direction,inputs=D.inputs[sel],previous=B.shots[sel-1],after=B.shots[sel+1];
 const choice=B.shots.map((s,i)=>`<button class="jq-item ${i===sel?'current':''}" aria-current="${i===sel?'true':'false'}" data-a="jqPick:${i}">${!frame(i)&&pendingSrc(key(i))?img(pendingSrc(key(i)),'待审 · '+s.name):shotThumb(i,s.name)}<span><small>${s.id}　${s.seconds}s</small><b>${esc(s.name)}</b></span></button>`).join('');
 const refs=inputs.images.map((p,i)=>{
   const href=p.file||(p.preview&&B.frames.find(f=>f.file===p.preview)?.sha?p.preview:'');
   const art=previewArt(p.key,href?media(href):'');
   return `<figure>${art.url?`<a href="${esc(art.url)}" target="_blank" rel="noopener">${img(art.url,p.name)}</a>`:'<div class="jq-missing">待补</div>'}<figcaption>图 ${i+1} · ${esc(p.name)}${art.pending?'（待审）':!p.file&&href?'（预览）':''}</figcaption></figure>`
 }).join('');
 const issues=(inputs.issues||[]).map(t=>{
  const candidate=inputs.images.some(p=>pendingArt(p.key)&&
   (t===p.name+' 缺少参考图'||t==='缺少'+p.name));
  return candidate?t.replace('缺少参考图','参考图待采纳').replace(/^缺少(.+)/,'$1待采纳'):t
 });
 const part=(key,title,v,rows=2)=>`<label>${esc(title)}<textarea class="jq-field" rows="${rows}" data-key="${esc(key)}">${esc(v)}</textarea></label>`;
 const cues=(d?.beats||[]).map((v,i)=>`<div class="jq-cue"><div><b>${esc(v.label)}</b><small>${i?d.beats[i-1].end:0}–${v.end} 秒</small></div><div>${part('beat.'+i+'.camera','机位与运动',v.camera)}${part('beat.'+i+'.action','动作',v.action)}${part('beat.'+i+'.expression','神态与反应',v.expression)}</div></div>`).join('');
 const dialogue=(shot.lines||[]).map(([a,b,t],i)=>`<div class="jq-cue"><div><b>${esc(d?.voices[i]?.speaker||'台词')}</b><small>${a}–${b} 秒</small><small>${esc(d?.voices[i]?.kind||'')}</small></div><div>${part('line.'+i+'.text','对白',t,1)}${d?part('voice.'+i+'.read','语气和停连',d.voices[i].read):''}</div></div>`).join('');
 return pageContent(`<div class="jq-grid">
 <aside class="jq-list panel"><div class="spread"><b>分段</b>${tag((sel+1)+' / '+B.shots.length)}</div>${choice}</aside>
 <article class="panel jq-page" id="jq-sheet">
 <div class="spread wrap"><div><small>${shot.id}　${esc(shot.scene||'')}　·　${shot.seconds} 秒</small><h2>${esc(shot.name)}</h2></div>${btn('shotEdit:'+sel,'完整编辑','pencil','out')}</div>
 <div class="jq-frames">${refs}</div>
 <div class="spread wrap"><span class="dim">${esc(inputs.label)}　·　图片 ${inputs.images.length}　·　样音 ${inputs.audio.length}</span>${btn('jqInputs','检查输入顺序','list-ordered','text')}</div>
 ${issues.length?`<small class="warn">${esc(issues.join(' · '))}</small>`:''}
 <div class="jq-section"><h3>这一段的变化</h3>
 ${part('shot.intent','观众应该看懂什么',shot.intent||shot.action)}
 ${d?part('direction.arc','情绪变化',d.arc)+part('direction.blocking','人物、视线和站位',d.blocking)+part('direction.light','光线与环境',d.light):part('shot.motion','动作与摄影',shot.motion)}</div>
 ${d?`<div class="jq-section"><div class="spread wrap"><h3>表演与摄影</h3>${!B.settings.model.startsWith('kling/')?`<label class="row"><input id="jq-multi" type="checkbox" ${d.multiShot?'checked':''}>按标注切镜</label>`:''}</div>${cues}</div>`:''}
 <div class="jq-section"><h3>对白与声音</h3>${dialogue}${part('shot.sound','现场声音',shot.sound)}</div>
 <div class="jq-section"><h3>接戏检查</h3>
 ${previous?`<small>上一段结束　${esc(previous.exit)}</small>`:''}${part('shot.entry','本段开始',shot.entry)}${part('shot.exit','本段结束',shot.exit)}
 ${after?`<small>下一段开始　${esc(after.entry)}</small>`:''}${d?part('direction.continuity','保持一致',d.continuity):''}${part('shot.check','验收要点',shot.check)}</div>
 <details><summary>当前版本的模型提示词</summary><pre class="videoPrompt">${esc(inputs.prompt)}</pre></details>
 <div class="jq-bar"><small id="jq-state">本地工作稿 · 保存不会生成视频</small>${btn('jqPreview','预览修改','scan-eye','hot',!!D.busy||!!D.progress.active)}</div>
 </article></div>`)
}
function jqChanges(){
 const s=B.shots[sel],changes=[];
 for(const t of $$('#jq-sheet .jq-field')){
  if(t.value===t.defaultValue)continue;
  const names=t.dataset.key.split('.'),target=names[0],key=names.at(-1);
  changes.push({target,shot:s.id,...(names.length===3?{number:+names[1]+1}:{}),values:{[key]:t.value.trim()}})
 }
 const m=$('#jq-multi');
 if(m&&m.checked!==m.defaultChecked)changes.push({target:'direction',shot:s.id,values:{multiShot:m.checked}});
 return changes
}
async function directorAction(a,k){
 if(a==='jqGuide'){
  const url='/api/harness/v1/schema';
  const schema=await req(url);
  return modal('Harness · 本机编辑接口',`<div class="spread"><span>仅本机　·　${schema.tools.length} 项操作</span><a href="${url}" target="_blank" rel="noopener">查看接口定义 ↗</a></div>
  <p>命令行与 MCP 直接运行 Harness。网页使用本机工作台会话，独立客户端可在启动前配置 JINGQIAN_HARNESS_TOKEN。</p>
  <pre class="videoPrompt">${esc('python -X utf8 harness.py studio_director_sheet --project '+B.project+'\n\nPOST /api/harness/v1/studio_preview\n'+JSON.stringify({project:B.project,version:B.version,changes:[{target:'brief',values:{idea:'替换为本集梗概'}}]},null,2))}</pre>
  <p>同一份参数加上 preview_id 和 label，用 studio_write 保存新版本。需要先审稿时用 studio_propose。编辑不会通过审核或触发付费。</p>
  ${schema.tools.map(t=>`<details><summary>${esc(t.name)}　${t.readOnly?'读取':'写入'}</summary><p>${esc(t.description)}</p></details>`).join('')}`,btn('close','完成','check','hot'))
 }
 if(a==='jqFormat'){
  const ratio=B.settings.ratio==='16:9'?'9:16':'16:9';
  const doc=clone();doc.settings={...B.settings,ratio};
  doc.look=doc.look.replace(/(竖屏|横屏)\s*(9[:：∶]16|16[:：∶]9)/g,(ratio==='16:9'?'横屏 ':'竖屏 ')+ratio);
  return diff(doc,'将工作稿画幅改为 '+ratio)
 }
 if(a==='jqInputs')return showInput(sel);
 if(a==='jqTask'){
  const skill=B.settings.model.startsWith('kling/')?'$kling-first-frame':'$seednace-director';
  const t=`请用 ${skill} 与镜前 Harness 协作，项目 ${B.project}，${B.title}，画幅 ${ratioLabel()}。${B.shots[sel]?'从 '+B.shots[sel].id+' 和相邻段开始。':'从项目简报开始。'}先用 studio_status 与 studio_director_sheet 读取实际版本、机位、素材顺序和接点。改稿先 studio_preview，明确委托直接编辑时再 studio_write，否则交草案。不要代审、付费或发布。\n本次要求：`;
  try{await navigator.clipboard.writeText(t);alertMsg('已复制导演任务')}catch{modal('复制导演任务',field('jq-copy','在对话中补充修改要求',t,8));$('#jq-copy').select()}return
 }
 if(a==='jqPick'){
  if(jqChanges().length&&!window.confirm('本镜有未保存的修改，放弃后切换吗？'))return;
  sel=Number(k);cursor=B.shots[sel].start;draw();$('#main').scrollTop=0;
  $('.jq-item.current')?.scrollIntoView({block:'nearest',inline:'nearest'});return
 }
 if(a==='jqPreview'){
  const changes=jqChanges();
  if(!changes.length)return alertMsg('当前没有改动');
  const params={project:B.project,version:B.version,changes};
  const result=await jqCall('preview',{...params,include_prompts:true});
  if(params.project!==B.project||params.version!==B.version||page!=='director')return;
  jqPending={...params,preview_id:result.previewId,label:B.shots[sel].id+' · 导演工作稿'};
  const which=arr=>arr.join('、')||'无';
  return modal('核对导演工作稿',`<p>直接影响　${esc(which(result.direct))}</p><p>接戏重查　${esc(which(result.relay))}</p>
  ${changes.map(c=>`<p class="jq-delta">${esc(c.shot)} · ${esc(Object.keys(c.values)[0])}　${esc(String(Object.values(c.values)[0]))}</p>`).join('')}
  ${(result.issues||[]).map(x=>`<p class="warn">${esc(x.message||String(x))}</p>`).join('')}
  ${Object.entries(result.prompts||{}).map(([k,t])=>`<details><summary>${esc(k)} 新提示词</summary><pre class="videoPrompt">${esc(t)}</pre></details>`).join('')}
  <p class="hint">保留当前版本。保存工作稿与提交草案均不会通过审核或调用模型。</p>`,
  btn('close','返回修改')+btn('jqPropose','送入草案箱','inbox','out')+btn('jqSave','保存新版本','save','hot'))
 }
 if(a==='jqSave'||a==='jqPropose'){
  if(!jqPending||jqPending.project!==B.project||jqPending.version!==B.version)throw Error('请重新预览本版修改。');
  const p={...jqPending};if(a==='jqPropose')delete p.preview_id;
  const result=await jqCall(a==='jqSave'?'write':'propose',p);
  jqPending=null;hide();await pull(B.project);
  if(a==='jqSave'&&result.version!==B.version)throw Error('保存后版本已更新，请刷新核对。');
  alertMsg(a==='jqSave'?'工作稿已保存 · '+rev():'已送入草案箱')
 }
}
document.addEventListener('input',e=>{
 if(e.target.closest('#jq-sheet'))$('#jq-state').textContent=jqChanges().length?'有未保存的改动':'本地工作稿 · 保存不会生成视频'
});
