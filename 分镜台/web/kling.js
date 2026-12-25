"use strict";
// A link can open a local manifest. Only this dialog's explicit consent grants a one-use authorization.
const usingKling=()=>B?.settings.model===kling45;
const klingAuthorized=()=>usingKling()&&D.kling?.status==='approved';
const klingCredits=seconds=>seconds*4+' 点';
const klingPriceNote='按历史样片每秒 4 点估算。赠送额度未必可用，插件实际扣点以可灵结算为准。';
let klingConnectionText='',klingChecking=false;
function klingConnection(){
 return `<div class="spread wrap"><h3>可灵插件</h3>${btn('klingCheck',klingChecking?'检测中…':'检测连接','plug','out sm',klingChecking)}</div>
 <small class="klingConnection" role="status">${esc(klingChecking?'正在查询账号和模型…':klingConnectionText||'只读查询账号、灵感值和模型权限，不上传素材。')}</small>`
}
async function checkKling(){
 if(klingChecking)return;
 const refresh=()=>{
  $$('[data-a="klingCheck"]').forEach(x=>{x.disabled=klingChecking;x.textContent=klingChecking?'检测中…':'重新检测'});
  $$('.klingConnection').forEach(x=>x.textContent=klingChecking?'正在查询账号和模型…':klingConnectionText);
 };
 klingChecking=true;refresh();
 try{
  const r=await post('klingCheck');
  if(!r.connected)throw Error('可灵尚未连接，请在 ChatGPT 中完成插件授权后重试。');
  klingConnectionText=['已连接',r.member,r.credits!=null?'灵感值 '+r.credits:'余额未知',r.resolutions?.includes('480p')?'4.5 Preview 支持 480p':'请核实 480p 权限',new Date().toLocaleTimeString('zh-CN')+' 查询'].filter(Boolean).join(' · ');
 }catch(e){klingConnectionText='检测失败 · '+e.message}
 finally{klingChecking=false;refresh()}
}
// The CLI can run a grant outside the studio's job queue. Observe local state only, never poll Kling directly.
let klingRefresh;
function watchKling(){
 clearTimeout(klingRefresh);
 if(page!=='shoot'||!usingKling()||D.busy||!D.kling)return;
 const pending=D.kling.tasks?.some(t=>['unconfirmed','processing','download','inspect'].includes(t.stage));
 const starting=D.kling.status==='consumed'&&Date.now()-Date.parse(D.kling.time)<120000;
 if(!klingAuthorized()&&!pending&&!starting)return;
 const current=D;
 klingRefresh=setTimeout(async()=>{
  if(page!=='shoot'||D!==current)return;
  if(document.hidden||dialog.open||$$('video').some(el=>!el.paused))return watchKling();
  try{
   const fresh=await req('/api/project?id='+encodeURIComponent(B.project));
   if(page!=='shoot'||D!==current)return;
   if(!dialog.open&&(fresh.busy||JSON.stringify(fresh.kling)!==JSON.stringify(D.kling))){
    await pull(B.project);return
   }
  }catch{ /* The explicit refresh action remains available after a transient failure. */ }
  watchKling()
 },10000)
}
function klingStatus(){
 const state=D.kling||{},latest=[D.progress.active,...(D.progress.queued||[])].filter(Boolean).at(-1);
 const pending=latest?.kind==='kling'&&latest.stage!=='review';
 const job=D.jobs.find(j=>j.id===D.busy);
 const billed=state.tasks?.filter(t=>t.creditsConsumed!=null)||[];
 const samples=state.tasks?.filter(t=>t.sample?.isSample)||[];
 return `<div class="panel stack p20">${klingConnection()}
 <div class="spread wrap"><small>4.5 Preview · 480p · 原声</small>${btn('refresh','刷新进度','refresh-cw','text sm')}</div>
 ${billed.length?`<small>可灵已回报扣点　${billed.map(t=>esc(t.shot)+' · '+esc(t.creditsConsumed)+' 点').join('　')}</small>`:''}
 ${samples.length?`<details><summary>可灵样片有效期 · ${samples.length} 镜</summary>${samples.map(({shot,sample:s})=>`<p>${esc(shot)} · ${s.ttlDays!=null?'有效期 '+esc(s.ttlDays)+' 天':s.expireTime?'到期 '+esc(s.expireTime):'有效期见可灵'}${s.canUpscaleFinal===true?' · 可另行升级 1080p':s.canUpscaleFinal===false?' · 不可升级':''}</p>`).join('')}</details>`:''}
 ${klingAuthorized()?`<div class="hint"><strong>已授权 Harness 单次执行</strong><p>${esc(state.shots.join('、'))} · 回到会话说「执行已审核批次」。</p>${btn('klingRevoke','撤销未用授权','undo-2','out sm',!!D.busy)}</div>`:state.status==='stale'?'<small class="warn">上次授权已失效，请重新核对本版输入。</small>':''}
 ${pending?`<div class="lines"><h4>${esc(latest.shot)} · ${esc(({processing:'等待可灵出片',unconfirmed:'需核实提交',download:'待下载',inspect:'待检查',stopped:'已停止'})[latest.stage]||'任务处理中')}</h4>
 ${latest.task?`<small class="klingTask">任务 ${esc(latest.task)}</small>`:''}
 ${!D.busy?(latest.task&&['processing','download','inspect'].includes(latest.stage)?`<small>仅查询和下载已有结果，不会重新提交。</small>${btn('klingResume:'+latest.shot,'同步已有任务','refresh-cw','out')}`:'<small>请在可灵核实结果后再处理，避免重复扣点。</small>'):''}</div>`:''}
 ${!job&&D.jobs[0]?.op?.startsWith('kling')&&D.jobs[0].error?`<small class="warn klingTask">上次任务 · ${esc(D.jobs[0].error)}</small>`:''}</div>`
}
function klingSelection(n,seconds){
 return `<div class="spread wrap"><h3>${sid(done())}${n>1?' – '+sid(done()+n-1):''}</h3>${tag('已选 '+n+' 镜','green')}</div>
 <div class="spread wrap"><span>${seconds} 秒 · 每镜一次</span><b class="warn">约 ${klingCredits(seconds)}</b></div>
 <p>依次生成，使用上镜实片尾帧接力。生成后逐镜验收。</p>
 <small>${klingPriceNote}</small>${btn('openBatch','核对输入和费用','layers-3','hot')}
 <small>审核前不上传。取消勾选可回到单镜。</small>`
}
function klingInput(item,i,first){
 const previous=sid(i-1);
 const mode=item.mode==='relay'?'首帧接力 · 文字落幅':'首尾帧';
 const inputs=item.images.map((x,j)=>{
  const auto=x.source==='waiting_for_tail';
  const label=j?'目标尾帧 '+key(i+1):auto?previous+' 本批次真实尾帧':i?previous+' 已验收尾帧':'起始画面 K00';
  const path=!auto&&x.file;
  return `<div class="klingSource">
   ${path?`<a target="_blank" rel="noreferrer" href="${esc(media(path))}" title="在新标签页查看原图">${img(media(path)+'?v='+encodeURIComponent(x.sha||''),label)}</a>`:I('link-2')}
   <div class="lines"><b>${j?'尾图':'首图'} · ${esc(label)}</b>
   <small>${path?esc(path):'前镜出片后自动提取，不发送预览图。'}</small></div></div>`
 }).join('');
 return `<details class="batchDetail" ${first?'open':''}><summary>${esc(item.shot)}　${esc(item.name)} · ${mode} · ${item.seconds} 秒 · 约 ${klingCredits(item.seconds)}</summary>
 <div class="stack padtop">${inputs}
 <h4>实际提示词</h4><pre class="videoPrompt">${esc(item.prompt)}</pre></div></details>`
}
async function klingLink(){
 const code=params.get('plan'),shots=params.get('kling').split(',');
 if(!code||params.get('id')!==B.project||!usingKling()||!shots.every(x=>/^S\d{2}$/.test(x)))
  throw Error('可灵审核链接已失效，请在当前项目重新选择镜头。');
 if(page!=='shoot')go('shoot');
 await klingReview(shots,code)
}
async function klingReview(shots,expected=null){
 if(!usingKling()||!ok()||D.busy||D.progress.active||klingAuthorized()||!shots.length)
  throw Error('请先核对分镜通过状态、候选片段和已有授权，当前无法提交新批次。');
 const b=B;
 const q=await post('klingPlan',{shots});
 if(b!==B||page!=='shoot'||dialog.open)return;
 if(!q.confirmation||(expected!==null&&q.confirmation!==expected)||q.audio===false||(q.project&&q.project!==b.project)||q.resolution!=='480p'||q.model!=='kling-video-v4_5_preview'
   ||(q.version&&q.version!==b.version)||q.shots.length!==shots.length||q.items.length!==shots.length
   ||shots.some((s,i)=>s!==q.shots[i]||s!==q.items[i].shot||s!==b.shots[done()+i]?.id))
  throw Error('可灵审核计划已失效或内容发生变化，请刷新后重新选择镜头。');
 modal('可灵 · 生成前审核',`<div class="stack">
 <div class="spread wrap"><h2>${shots.length} 镜 · ${q.seconds} 秒 · 约 ${esc(q.estimatedCredits)} 点灵感值</h2>${tag('4.5 Preview · 480p · 原声','warn')}</div>
 <small>${esc(b.title)} · 版本 ${rev()} · ${esc(q.pricing||klingPriceNote)}</small>
 ${klingConnection()}
 <p>仅发送下列图片和提示词。绑定的角色、场景与道具图供美术对照，不额外上传。${shots.length>1?'后续镜头使用前镜尚未人工验收的真实尾帧，按顺序自动接力。':''}每镜提交一次，异常时暂停。出片后逐镜验收，退回会使后续候选失效。</p>
 ${q.items.map((x,j)=>klingInput(x,done()+j,j===0)).join('')}
 <small>立即生成会启动后台队列，关闭页面不会停止。仅授权给 Harness 时，待智能体执行后才上传和扣点，执行前可撤销。</small>
 <label class="row hint"><input type="checkbox" id="allowKling" autocomplete="off">我已核对以上输入、接帧策略和估算费用，同意将本批次素材上传至可灵并付费生成。实际扣点以可灵账单为准。</label>
 </div>`,btn('close','取消')+btn('klingApprove','仅授权给 Harness','key-round','out',true)+btn('klingGenerate','确认付费生成 '+shots.length+' 镜','clapperboard','hot',true),'wide inputDialog klingReview');
 const agree=$('#allowKling'),buttons=$$('#modal [data-a="klingApprove"],#modal [data-a="klingGenerate"]');
 agree.checked=false;
 agree.onchange=()=>buttons.forEach(t=>t.disabled=!agree.checked);
 // Keep the one-use quote scoped to this dialog. Never reuse it on refresh, dismissal or a failed POST.
 for(const button of buttons)button.onclick=guard(async()=>{
  if(!agree.checked||agree.disabled||!dialog.open||b!==B||!agree.isConnected)throw Error('请重新核对可灵输入和费用。');
  agree.disabled=true;buttons.forEach(t=>t.disabled=true);
  await commit(button.dataset.a,{shots:q.shots,confirmation:q.confirmation,authorized:true},'已授权一次。请回到会话说「执行已审核批次」。')
 })
}
function klingEditorPanel(ready){
 return `<div class="panel p20 stack"><h3>可灵实片剪辑</h3>
 <p class="dim">按镜号拼接，保留可灵原声。可逐镜调整入点、出点，单独导出 MP4 和剪辑记录。</p>
 ${btn('klingEditPlan','设置剪辑点并导出','scissors','hot',!ready||!!D.busy)}
 ${ready?'':'<small>全部实片验收后解锁。</small>'}</div>`
}
async function klingEditor(){
 const b=B,plan=await post('klingEditPlan');
 if(b!==B||page!=='edit'||dialog.open)return;
 if(!plan.ready||plan.version!==b.version)throw Error(plan.reason||'剪辑源已变化，请刷新。');
 modal('可灵实片 · 本地剪辑',`<div class="stack">
 <p>选择镜头，在播放器里定位入点和出点，也可直接填写毫秒数。出点对应的画面不计入成片。</p>
 <div class="klingEditGrid"><div class="stack klingPreview">
 <div class="spread"><h4 id="klingClipTitle"></h4><small class="mono" id="klingTime"></small></div>
 <video class="player" id="klingPlayer" controls playsinline preload="metadata"></video>
 <div class="row wrap">${btn('klingIn','设入点','log-in','out sm')}${btn('klingOut','设出点','log-out','out sm')}${btn('klingReset','重置本镜','rotate-ccw','text sm')}</div>
 ${btn('klingPlay','预览本镜选段','play','out')}</div>
 <div>${plan.shots.map((s,i)=>`<div class="item wrap">
 <button type="button" class="klingClip" data-clip="${i}">${I('film')}${esc(s.id)}　${esc(s.name)}</button><small>${s.outMs} 毫秒</small>
 <div class="row klingCuts">${[['入点',s.inMs],['出点',s.outMs]].map(([label,n])=>`<label>${label}<input aria-label="${esc(s.id)} ${label}" type="number" min="0" step="1" value="${n}" required></label>`).join('')}</div></div>`).join('')}
 </div></div><label class="row"><input type="checkbox" id="klingSubtitles">将对白字幕压入画面</label>
 <small>在本机合成，不调用视频生成服务，不使用外部混音。</small></div>`,
 actions('klingEdit','导出剪辑版','film'),'wide');
 const button=$('[data-a="klingEdit"]'),player=$('#klingPlayer'),clips=$$('.klingClip'),rows=$$('.klingCuts');
 const timecode=$('#klingTime');
 let selected,stopAt,tick;
 dialog.addEventListener('close',()=>{player.pause();cancelAnimationFrame(tick)},{once:true});
 function inputs(i){return [...rows[i].querySelectorAll('input')]}
 function cut(i){
  const [start,end]=inputs(i),s=plan.shots[i];
  if(!start.checkValidity()||!end.checkValidity()||start.valueAsNumber>=end.valueAsNumber||end.valueAsNumber>s.outMs)
   throw Error(s.id+' 请检查剪辑点，入点须小于出点，出点不能超过 '+s.outMs+' 毫秒。');
  return {shot:s.id,inMs:start.valueAsNumber,outMs:end.valueAsNumber}
 }
 function show(i){
  if(i===selected)return;
  player.pause();stopAt=null;selected=i;
  const s=plan.shots[i],job=D.progress.accepted[i];
  clips.forEach((el,j)=>el.classList.toggle('active',i===j));
  $('#klingClipTitle').textContent=s.id+'　'+s.name;
  timecode.textContent='0 ms';
  if(job?.take)player.src=take(job,'clip.mp4')
 }
 clips.forEach((el,i)=>{
  el.onclick=()=>show(i);
  inputs(i).forEach(field=>field.onfocus=()=>show(i))
 });
 show(0);
 const update=()=>{
  const ms=Math.round(1000*player.currentTime);
  timecode.textContent=ms+' ms';
  if(stopAt!=null&&ms>=stopAt){player.pause();stopAt=null}
 };
 const monitor=()=>{
  update();
  if(!player.paused&&dialog.open&&player.isConnected)tick=requestAnimationFrame(monitor)
 };
 player.ontimeupdate=update;
 player.onplay=()=>{cancelAnimationFrame(tick);monitor()};
 function mark(k){
  player.pause();stopAt=null;
  inputs(selected)[k].value=Math.min(plan.shots[selected].outMs,Math.round(1000*player.currentTime))
 }
 $('[data-a="klingIn"]').onclick=()=>mark(0);
 $('[data-a="klingOut"]').onclick=()=>mark(1);
 $('[data-a="klingReset"]').onclick=()=>{
  player.pause();stopAt=null;
  const [start,end]=inputs(selected);
  start.value=plan.shots[selected].inMs;end.value=plan.shots[selected].outMs
 };
 $('[data-a="klingPlay"]').onclick=guard(async()=>{
  const c=cut(selected);
  player.currentTime=c.inMs/1000;stopAt=c.outMs;await player.play()
 });
 button.onclick=guard(async()=>{
  if(b!==B||button.disabled||!dialog.open)return;
  const cuts=plan.shots.map((s,i)=>cut(i));
  player.pause();
  button.disabled=true;
  try{await commit('klingEdit',{cuts,subtitles:$('#klingSubtitles').checked})}finally{button.disabled=false}
 })
}
function chooseKling(){
 const story=clone();
 story.settings={...B.settings,model:kling45,resolution:'480p',generate_audio:true};
 // Keep explicit end-frame choices. Seedance reference lists and voice samples cannot be sent to Kling.
 for(const shot of story.shots){
  const mode=shot.generation?.mode;
  if(mode==='reference'||mode==='frames')shot.generation={mode:'frames'};
  else if(mode==='relay')shot.generation={mode:'relay'};
  else delete shot.generation
 }
 return diff(story,'可灵插件 4.5 Preview · 480p 原声。全能参考改为首尾帧，自动模式采用首帧接力。保留角色绑定，不上传额外参考图或声线样本。')
}
function routeKling(a,k){
 switch(a){
 case 'klingSwitch':return chooseKling();
 case 'klingCheck':return checkKling();
 case 'klingSingle':return klingReview([k]);
 case 'klingResume':return commit('klingResume',{shot:k});
 case 'klingRevoke':return commit('klingRevoke',{confirmation:D.kling.confirmation},'已撤销本次授权');
 case 'klingEditPlan':return klingEditor()
 }
}
