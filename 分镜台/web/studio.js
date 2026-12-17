"use strict";
const $=q=>document.querySelector(q), $$=q=>Array.from(document.querySelectorAll(q));
const esc=s=>String(s??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const I=n=>n?`<i data-lucide="${n}"></i>`:'';
const btn=(a,t,ic='',cls='',disabled=false,title='')=>`<button data-a="${esc(a)}" class="${cls}" ${disabled?'disabled':''} ${title?'title="'+esc(title)+'" aria-label="'+esc(title)+'"':''}>${I(ic)}${esc(t)}</button>`;
const icon=(act,n,title,cls='')=>btn(act,'',n,'circle '+cls,false,title);
const $n=v=>Math.max(0,v), z=v=>String(v).padStart(2,'0'), key=i=>'K'+z(i), sid=i=>'S'+z(i+1);
const tc=t=>z(Math.floor(t/60))+':'+z(Math.floor(t%60)), money=v=>Number.isFinite(v)?'¥'+v.toFixed(2):'待核价';
const time=t=>new Date(t).toLocaleString('zh-CN',{month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit'});
const tag=(label,cls='')=>`<span class="tag ${cls}">${esc(label)}</span>`;
const empty=(title,sub,actions='',ic='clapperboard')=>`<div class="empty panel">${I(ic)}<h2>${title}</h2><p class="dim">${sub}</p><div class="row wrap">${actions}</div></div>`;
const nav=[['home','项目','folders'],['flow','工作流','workflow'],['script','剧本','scroll-text'],['assets','资产','images'],['board','分镜','panels-top-left'],['shoot','生成','clapperboard'],['edit','剪辑','film'],['cost','预算','wallet']];
const decisions={approve:['已通过','green','circle-check'],change:['待修改','red','message-square-more'],pending:['待审核','warn','circle-dashed']};
const ops={seedream:'Seedream 生图',ingest:'导入实片',assemble:'合成影片',recover:'复用已验收片',submit:'提交生成',resume:'同步平台任务',director:'导演助理',preview:'生成分镜预演'};
const taskNames={script:'编剧拆镜',rewrite:'按意见改稿',audit:'分镜审读'};
const dialog=$('#modal'), toast=$('#toast'), csrf=$('meta[name=studio]').content;
const params=new URLSearchParams(location.search);
let L,D,B,seq=0,page='board',sel=0,mode='pair',pane='shot',category='全部',cursor=0,playing=false,raf,startAt=0,toastTimer,refreshTimer,staged=null;
let retries={},drafts={},uploadArgs=null,budgetRes='720p';
const rev=()=>B.version.slice(0,10), clone=()=>structuredClone(D.story), done=()=>D.progress.accepted.length;
const count=()=>D.form.decisions.filter(x=>x.decision=='approve').length;
const ok=()=>D.complete&&count()===B.shots.length;
const next=()=>D.form.decisions.findIndex(x=>x.decision!='approve');
const prices=res=>res==='1080p'?L.price1080:res==='720p'?L.price:[];const model=()=>prices(B.settings.resolution).find(x=>x.model===B.settings.model)||{name:B.settings.model};
const cost=secs=>money(model().rate*secs);
const media=(rel,id=B.project)=>'/media/'+encodeURIComponent(id)+'/'+rel.split('/').map(encodeURIComponent).join('/');
const take=(task,file)=>media('production/'+B.version+'/'+task.take+'/'+file);
const frame=i=>B.frames[i]?.sha?media(B.frames[i].file)+'?v='+B.frames[i].sha:'';
const img=(url,alt='',cls='')=>url?`<img class="${cls}" src="${esc(url)}" alt="${esc(alt)}" decoding="async">`:`<span class="blank ${cls}">${I('image-plus')}</span>`;
const assetSrc=a=>a?.sha?media('frames/'+a.ref)+'?v='+a.sha:'';
const displayStatus=i=>tag(...decisions[D.form.decisions[i].decision]);
const assigned=i=>D.form.decisions[i].decision;
const idList=ids=>ids.length?ids.map(sid).join('、'):'无';
const icons=()=>lucide.createIcons();
function alertMsg(t,fail=false){
 clearTimeout(toastTimer);
 (dialog.open?dialog:document.body).append(toast);toast.textContent=t;toast.hidden=false;
 toast.style.background=fail?'#ffd6cd':'#d4efe6';toastTimer=setTimeout(()=>toast.hidden=true,fail?7000:3100);
}
function hide(){toast.hidden=true;document.body.append(toast);if(dialog.open)dialog.close();dialog.replaceChildren()}
function modal(title,body,bar='',cls=''){
 pause();document.body.append(toast);toast.hidden=true;
 dialog.className=cls;
 dialog.innerHTML=`<div class="toolbar"><h3>${esc(title)}</h3>${icon('close','x','关闭')}</div><div class="box">${body}</div>${bar?'<div class="bar">'+bar+'</div>':''}`;
 if(!dialog.open)dialog.showModal();dialog.scrollTop=0;icons()
}
const actions=(act,label,ic='check',disabled=false)=>btn('close','取消')+btn(act,label,ic,'hot',disabled);
dialog.addEventListener('cancel',()=>{document.body.append(toast);toast.hidden=true});
const guard=fn=>async(...args)=>{try{await fn(...args)}catch(e){alertMsg(e.message||'操作失败',true)}};
async function req(route,body,raw=false){
 const opt=body?{method:'POST',headers:{'X-Studio':csrf,'Content-Type':raw?'application/octet-stream':'application/json'},body:raw?body:JSON.stringify(body)}:{};
 const r=await fetch(route,opt), data=await r.json();
 if(!r.ok)throw Error(data.error||'请求失败，请刷新页面');return data
}
const post=(op,detail={})=>req('/api/action',{op,id:B?.project,version:B?.version,...detail});
function download(url,label=''){const a=document.createElement('a');a.href=url;a.download=label;a.click()}
async function pull(id,reset=false){
 const n=++seq;clearTimeout(refreshTimer);
 const [lib,project]=await Promise.all([req('/api/library'),req('/api/project?id='+encodeURIComponent(id))]);if(seq!==n)return;
 if(B?.version!==project.b.version||reset){drafts={};retries={};category='全部'}
 L=lib;D=project;B=D.b;B.assets??=[];if(reset||page!=='cost')budgetRes=B.settings.resolution==='1080p'?'1080p':'720p';
 if(reset){flowChoice='shot';flowView='nodes';sel=$n(next());mode='pair';pane='shot';cursor=B.shots[sel]?.start||0;page=B.shots.length?'board':'script'}
 sel=Math.min(sel,$n(B.shots.length-1));cursor=Math.min(cursor,B.seconds);
 draw();if(D.busy)poll(id,D.busy);
}
function poll(id,jid,retriesLeft=3){
 clearTimeout(refreshTimer);
 refreshTimer=setTimeout(guard(async()=>{
   if(B.project!==id)return;
   let fresh;
   try{fresh=await req('/api/project?id='+encodeURIComponent(id))}
   catch(err){
     if(B.project!==id)return;
     if(retriesLeft>0){poll(id,jid,retriesLeft-1);return}
     throw Error('进度读取失败，请刷新任务记录。不会重新提交。')
   }
   if(B.project!==id)return;
   if(fresh.busy){poll(id,jid);return}
   const j=fresh.jobs.find(x=>x.id===jid);
   if(dialog.open&&$('#job-list'))hide();
   await pull(id);
   showJob(j)
 }),1600)
}
function showJob(j){
 if(j?.status==='failed')alertMsg(j.error,true);
 else if(j?.op==='seedream'&&!dialog.open&&D.proposals.some(p=>p.id===j.proposal))proposal(j.proposal);
 else if(j?.op==='director'&&D.proposals.length&&!dialog.open)proposal(D.proposals[0].id);
 else alertMsg((ops[j?.op]||'任务')+'已完成')
}
async function commit(op,detail={},msg='更新已保存'){
 const r=await post(op,detail);
 hide();
 if(r?.url){download(r.url);alertMsg('已整理好下载包');return}
 await pull(B.project);
 if(r?.job&&!D.busy)return showJob(D.jobs.find(x=>x.id===r.job));
 alertMsg(r?.job?'任务已开始，可在任务列表查看进度':msg)
}
function go(p){
 hide();pause();page=p;draw();$('#main').scrollTop=0;if(innerWidth<=700)window.scrollTo(0,0)
}
function header(){
 const total=B.shots.length;
 document.title=B.title+' · 镜前工作台';
 $('#top').innerHTML=`<div class="brand"><span class="symbol"><i></i><i></i><i></i></span>镜前</div><span class="sep"></span>
 <button class="title" data-a="switch"><span>${esc(B.title)}</span>${I('chevron-down')}</button>
 <span class="dim hide-md">${total} 镜　·　${tc(B.seconds)}　·　9∶16</span>
 <div class="right group">${btn('versions','版本','history','hide-mobile') }${btn('jobs',D.busy?'执行中':'任务','list-checks',D.busy?'active':'hide-mobile')}
 <span class="sep"></span>${btn('nav:cost',cost(B.seconds),'wallet','hide-md',false,'视频预算，按全片生成一次估算') }
 ${btn('director','导演助理','sparkles','hot')}</div>`;
 $('#nav').innerHTML=nav.map(([id,title,ic])=>btn('nav:'+id,title,ic,id===page?'active':'')).join('')+btn('settings','设置','settings-2','last')
}
function draw(){
 pause();header();
 const views={home:homePage,flow:workflowPage,script:scriptPage,assets:assetsPage,board:boardPage,shoot:shootPage,edit:editPage,cost:costPage};
 $('#main').innerHTML=views[page]();wireMap();
 if(page==='board'&&B.shots.length)paintShot();
 icons();
}
function section(title,secondary,buttons,content){
 return `<section class="section"><div class="toolbar"><div class="lines"><h1>${esc(title)}</h1><div class="heading">${esc(secondary)}</div></div><div class="group wrap">${buttons}</div></div>${content}</section>`
}
function noShots(){
 if(D.proposals?.length)return empty('已有待审首稿','确认内容后再创建正式镜头。',proposalLinks(),'inbox');
 return empty('从故事拆到镜头','交给导演助理起草，或手动添加第一个镜头。',btn('director','编剧拆镜','sparkles','hot')+btn('shotEdit:new','添加镜头','plus','out'))
}
function boardPage(){
 if(!B.shots.length)return section('分镜','还没有镜头','',noShots());
 const list=B.shots.map((s,i)=>`${!i||s.scene!==B.shots[i-1].scene?'<div class="scenetitle">'+esc(s.scene||'场景')+'</div>':''}
 <button class="shot" data-a="shot:${i}">${img(frame(i),s.name)}<div class="grow"><div class="dim"><time>${s.id}</time><span>${s.seconds}s</span></div><span class="trim">${esc(s.name)}</span></div><span title="${decisions[assigned(i)][0]}" class="${assigned(i)==='pending'?'dim':decisions[assigned(i)][1]}">${I(decisions[assigned(i)][2])}</span></button>`).join('');
 return `<div class="direct"><section class="shotlist col"><div class="toolbar"><h4>镜头列表 <small>${B.shots.length}</small></h4>${icon('overview','layout-grid','全片总览')}</div><div class="scroll">${list}</div></section>
 <section class="stage col"><div class="toolbar"><div class="segment">${btn('mode:pair','首尾帧','columns-2')}${btn('mode:preview','预演','play')}</div>
 <span class="dim">9∶16　·　${B.settings.resolution}　·　24 fps</span><div class="group">${btn('sheet','导演详单','notebook-pen','out sm')} ${icon('zoom','maximize','放大预览')}</div></div><div class="stageImages"></div><div class="attach"></div></section>
 <aside class="inspector col"></aside>${timeline()}</div>`
}
function linkFrame(i){return i&&i<=done()?take(D.progress.accepted[i-1],'last.png'):frame(i)}
function sideBySide(i){
 return [i,i+1].map((x,j)=>{
 const real=!j&&i&&i<=done(), src=real?linkFrame(i):frame(x);
 return `<figure><figcaption><span class="row"><span class="dot" style="color:${j?'#88d3bd':'#f2ad6d'}"></span>${j?'目标尾帧':(real?'实际首帧':'计划首帧')}</span><time>${real?sid(i-1):key(x)}</time></figcaption>
 <div class="still" role="button" tabindex="0" data-a="${src?'photo:'+src:'frame:'+x}">${img(src,key(x))}<span class="inside tag">${I('maximize-2')}</span></div></figure>`}).join('')
}
const label=(title,html)=>`<div><div class="label">${title}</div>${html}</div>`;
function inspector(i){
 const s=B.shots[i],r=D.form.decisions[i];
 const p=(l,t)=>label(l,`<p>${esc(t)}</p>`);
 const view=pane==='shot'?`<div class="spread">${btn('focus:'+i,'工作流 · '+(s.bindings?.length||0)+' 条绑定','workflow','text')+btn('bindings:'+i,'编辑绑定','git-merge','text')}</div>${shotPlan(s)}<div class="shotParams">${[['景别',s.scale],['焦段',s.lens],['运镜',s.movement]].map(([l,t])=>`<div><small>${l}</small>${esc(t||'—')}</div>`).join('')}</div>
 ${p('剧情与画面',s.action)}${staging(s)}
 ${s.refs?.length?label('关联资产',`<div class="actors">${s.refs.map(k=>{const a=B.assets.find(x=>x.key==k);return `<button data-a="asset:${k}">${img(assetSrc(a),a.name)}${esc(a.name)}</button>`}).join('')}</div>`):''}
 ${s.cut?p('剪辑点',s.cut):''}`:
 pane==='camera'?promptView(s,i):
 `${label('本镜对白',`<div class="lines">${lines(s)||'无对白'}</div>`)}${p('声音设计',s.sound)}
 ${s.beat?p('声画节奏',s.beat):''}${s.marks?.length?p('后期数字',s.marks.map(x=>x[2]+'  ·  '+x[0]+'–'+x[1]+'s').join(' / ')):''}`;
 return `<div class="tabs">${[['shot','表演与动作'],['camera','视频提示词'],['audio','台词与声音']].map(([k,t])=>btn('pane:'+k,t,'',pane===k?'on':'')).join('')}</div>
 <div class="scroll stack"><div class="lines"><div class="spread"><span class="id">${s.id}　/　${tc(s.start)} – ${tc(s.start+s.seconds)}</span>${displayStatus(i)}</div><div class="spread"><h2>${esc(s.name)}</h2>${icon('shotEdit:'+i,'pencil','编辑这个镜头')}</div></div>
 ${planSummary(i,pane!=='camera')}${view}<span class="dim">${esc(model().name)}　·　${s.seconds} 秒　·　约 ${cost(s.seconds)}</span></div>
 <div class="sign"><div class="spread"><h4>分镜审核</h4>${s.direction&&D.complete?btn('noteCue','本段批注','message-square-plus','text'):''}<small>已通过 ${count()} / ${B.shots.length}</small></div>
 ${D.complete?`<textarea id="note" maxlength="2000" placeholder="写下修改意见，或直接通过本镜…" rows="2" style="margin-top:9px">${esc(drafts[i]??r.note)}</textarea>
 <div class="row">${r.decision!=='pending'?icon('review:pending','undo-2','撤回决定'):''}${btn('review:change','退回修改','message-square','out',D.busy)}${btn('review:approve',s.inputPlan?'核对并审核':r.decision==='approve'?'保存通过':'通过本镜','check','hot',D.busy)}</div>`:
 `<p class="padtop">还缺 ${B.frames.filter(x=>!x.sha).length} 张关键帧。</p>${btn('frames','补齐关键帧','image-plus','hot')}`}
 ${ok()?`<div class="row">${btn('nav:shoot','分镜已通过，进入生成','arrow-right','good')}</div>`:''}</div>`
}
function paintShot(){
 const i=sel;
 $$('.shot').forEach((x,j)=>x.setAttribute('aria-current',String(j===i)));
 if(innerWidth>700)$('.shot[aria-current=true]')?.scrollIntoView({block:'nearest',inline:'nearest'});
 $$('[data-a^="mode:"]').forEach(x=>x.classList.toggle('on',x.dataset.a==='mode:'+mode));
 $('.stageImages').innerHTML=mode==='pair'?sideBySide(i):'<div class="monitor"><img id="monitor" alt="分镜预演"><span class="sub"></span><span class="glyph"></span></div>';
 $('.attach').innerHTML=mode==='pair'?I('link-2')+(i?i<=done()?sid(i-1)+' 实片尾帧已接入 · 核对视线与动作方向':'制作时接入 '+sid(i-1)+' 验收片的真实尾帧':'片头从 K00 起拍 · 后续逐镜衔接'):'静帧预演 · '+(B.shots[i].direction?'<span data-live></span>':'对白与数字按时间线显示');
 $('.inspector').innerHTML=inspector(i);icons();paintTime()
}
function timeline(){
 const pc=t=>(t/B.seconds*100)+'%';
 const span=B.seconds<15?2:B.seconds<=65?5:B.seconds<=150?10:30;
 const ruler=Array.from({length:Math.ceil(B.seconds/span)},(_,i)=>`<i style="left:${pc(i*span)}">${tc(i*span)}</i>`).join('');
 const blocks=B.shots.map((s,i)=>`<div class="block" data-i="${i}" style="width:${pc(s.seconds)}" title="${s.id} · ${esc(s.name)}">${img(frame(i),s.id)}<b>${s.id}</b></div>`).join('');
 const speech=B.shots.map(s=>(s.lines||[]).map(([a,z,t])=>`<div class="speech" title="${esc(t)}" style="left:${pc(a+s.start)};width:${pc(z-a)}">${esc(t)}</div>`).join('')).join('');
 const audio=B.shots.map(s=>`<div class="audio" style="width:${pc(s.seconds)}" title="${esc(s.sound)}">${esc(s.sound)}</div>`).join('');
 return `<div class="strip"><div class="transport">${icon('prev','skip-back','上一镜')}${icon('play','play','播放或暂停','play')}${icon('next','skip-forward','下一镜')}
 <span class="mono"><span id="time" class="warn">${tc(cursor)}.${z(Math.floor(cursor*100+1e-5)%100)}</span> <span class="dim"> / ${tc(B.seconds)}</span></span>
 <span class="right dim hide-mobile">空格播放　← → 切镜</span>${btn('overview','总览','layout-grid','sm')}${btn('export','导出','download','sm')}</div>
 <div class="timegrid"><div class="trackLabels"><div></div><div>${I('film')}画面</div><div>${I('captions')}台词</div><div>${I('audio-lines')}声音</div></div>
 <div class="lanes"><div class="ruler">${ruler}</div><div class="lane">${blocks}</div><div class="lane">${speech}</div><div class="lane">${audio}</div><div class="head"></div></div></div></div>`
}
function paintTime(){
 if(!$('.head'))return;
 $('.head').style.left=cursor/B.seconds*100+'%';$('#time').textContent=tc(cursor)+'.'+z(Math.floor(cursor*100+1e-5)%100);
 $$('.block').forEach((b,i)=>b.classList.toggle('current',i===sel));
 const s=B.shots[sel],t=cursor-s.start;
 cueTime(s,t);
 const m=$('#monitor');if(!m)return;
 const src=frame(sel+(t>=(s.switch??s.seconds*.68)?1:0));
 if(m.getAttribute('src')!==src){if(src)m.src=src;else m.removeAttribute('src')}
 $('.sub').textContent=(s.lines||[]).find(x=>t>=x[0]&&t<x[1])?.[2]??'';
 const num=(s.marks||[]).find(x=>t>=x[0]&&t<x[1]);
 $('.glyph').textContent=num?.[2]??'';if(num){$('.glyph').style.left=num[3]/7.2+'%';$('.glyph').style.top=num[4]/12.8+'%'}
}
function seek(t){
 cursor=Math.min(B.seconds,$n(t));
 const i=B.shots.findLastIndex(s=>s.start<=cursor);
 if(i!==sel){sel=i;paintShot()}else paintTime()
}
function markPlayer(){
 const el=$('.play');if(el){el.innerHTML=I(playing?'pause':'play');icons()}
}
function pause(){if(!playing)return;playing=false;cancelAnimationFrame(raf);markPlayer()}
function play(){
 if(playing)return pause();if(!D.complete){alertMsg('请先补齐关键帧',true);return}
 if(cursor>=B.seconds)seek(0);
 if(mode!=='preview'){mode='preview';paintShot()}
 playing=true;markPlayer();startAt=performance.now()-cursor*1000;
 function tick(ts){seek((ts-startAt)/1000);if(cursor>=B.seconds)return pause();raf=requestAnimationFrame(tick)}
 raf=requestAnimationFrame(tick)
}
function select(i){
 pause();hide();sel=$n(Math.min(B.shots.length-1,i));cursor=B.shots[sel].start;
 if(page!=='board')go('board');else paintShot()
}
function overview(){
 modal('全片分镜　·　'+B.shots.length+' 镜 / '+B.seconds+' 秒',`<div class="gallery">${B.shots.map((s,i)=>`<button class="card" data-a="shot:${i}"><div class="two">${img(frame(i))}${img(frame(i+1))}</div><div class="lines p16"><div class="spread"><span class="id">${s.id}　${s.seconds}s</span>${displayStatus(i)}</div><h3>${esc(s.name)}</h3><p>${esc(s.action)}</p></div></button>`).join('')}</div>`,'','wide')
}


const jump=(p,title)=>btn('nav:'+p,title,'arrow-right','text');
function homePage(){
 const n=B.shots.length,k=B.frames.filter(x=>x.sha).length;
 const steps=[['剧本与分场',n?n+' 个镜头':'待拆镜','script',!!n],['资产与关键帧',k+' / '+B.frames.length+' 张','assets',D.complete],['分镜审核',count()+' / '+n+' 镜通过','board',ok()],['实片制作',done()+' / '+n+' 镜验收','shoot',!!n&&done()===n],['剪辑交付',D.outputs.length+' 个导出版本','edit',!!D.outputs.length]];
 const j=steps.findIndex(x=>!x[3]), step=steps[j<0?4:j];
 return section('项目库','从每日选题到成片',btn('nav:flow','工作流','workflow','out')+btn('create','新建项目','plus','hot'),
 `<div class="split"><div class="hero">${frame(n)?img(frame(n)):''}<div class="stack"><div class="row"><span class="tag warn">当前项目</span><small>${B.brief.day||'原创故事'}　·　${n} 镜　${B.seconds} 秒</small></div><h1>${esc(B.title)}</h1><p>${esc(B.idea)}</p><div class="row wrap">${btn('nav:'+step[2],step[0],'arrow-right','hot') }${btn('versions','历史版本','history','out')}</div></div></div>
 <div class="panel p20"><div class="spread"><h3>制作进度</h3><small>${rev()}</small></div>${steps.map(([t,x,p,yes],i)=>`<div class="item"><span class="badge ${yes?'done':i===j?'current':''}">${yes?I('check'):z(i+1)}</span><div class="grow"><h4>${t}</h4><small>${x}</small></div>${icon('nav:'+p,'chevron-right',t)}</div>`).join('')}</div></div>
 <div class="spread"><h2>全部项目 <small>${L.episodes.length}</small></h2>${btn('create','从选题中心立项','newspaper','out')}</div><div class="gallery">${L.episodes.map(x=>`<button class="card" data-a="open:${x.id}">${img(x.cover?media(x.cover,x.id):'',x.title)}<div class="stack p16"><h3>${esc(x.title)}</h3><div class="spread"><small>${x.shots} 镜 · ${x.seconds} 秒</small>${tag(x.id===B.project?'当前项目':x.day||'自拟',x.id===B.project?'warn':'')}</div></div></button>`).join('')}</div>`)
}
function switcher(){
 modal('切换项目',`<div>${L.episodes.map(x=>`<div class="item">${img(x.cover?media(x.cover,x.id):'')}<div class="grow"><h4>${esc(x.title)}</h4><small>${x.shots} 镜 · ${x.seconds} 秒</small></div>${btn('open:'+x.id,x.id===B.project?'当前项目':'打开','arrow-right','out',x.id===B.project)}</div>`).join('')}</div>`,btn('create','新建项目','plus','hot'))
}
async function newProject(day=L.dates[0],pick=1){
 const use=day&&day!=='manual',cards=use?await req('/api/topics?day='+encodeURIComponent(day)):[];
 modal('新建短剧项目',`<label>创意来源<select id="day">${L.dates.map(d=>`<option ${day===d?'selected':''} value="${d}">选题中心 · ${d}</option>`).join('')}<option value="manual" ${use?'':'selected'}>自拟故事</option></select></label>
 ${use?`<label>选题<select id="pick">${cards.map((x,i)=>`<option value="${i+1}" ${i+1==pick?'selected':''}>${z(i+1)}　${esc(x.title)}</option>`).join('')}</select></label><div id="brief" class="hint"></div>`:
 `<label>片名<input id="name" maxlength="120" placeholder="给这个故事起一个名字"></label><label>创意简报<textarea rows="5" id="idea" placeholder="谁遇到了什么难题，做了什么决定？结尾留下什么感受？"></textarea></label>`}
 <small>立项只在本地保存创意，下一步可让导演助理拆镜。</small>`,actions('createNow','创建项目','plus'));
 $('#day').onchange=guard(()=>newProject($('#day').value));
 if(use){
 const brief=()=>{const c=cards[+$('#pick').value-1];$('#brief').innerHTML=`<strong>${esc(c.tag)}　·　${c.seconds} 秒</strong><p>${esc(c.hook)}</p><p class="dim">${esc(c.how)}</p>`};$('#pick').onchange=brief;brief()
 }
}
function scriptPage(){
 const card=B.brief.card||{};
 const details=B.shots.map((s,i)=>`${i===0||s.scene!==B.shots[i-1].scene?`<h3 style="margin-top:18px">${esc(s.scene||'分场')}</h3>`:''}
 <div class="screenplay">${img(frame(i),s.id)}<div class="lines"><div class="row wrap"><span class="id">${s.id}　${tc(s.start)}　·　${s.seconds}s</span><h3>${esc(s.name)}</h3></div><p>${esc(s.action)}</p>${s.direction?`<div class="lines"><p class="warn">${esc(s.direction.arc)}</p><div>${btn('sheet:'+i,'查看 '+s.direction.beats.length+' 段表演','notebook-pen','text')}</div></div>`:''}${lines(s)}<small>${esc(s.sound)}</small></div><div class="group">${icon('shotEdit:'+i,'pencil','编辑镜头') }${icon('shot:'+i,'arrow-up-right','查看分镜')}</div></div>`).join('');
 const check=D.checks.map(c=>`<div class="item"><span class="id">${c.id}</span><p class="grow">${esc(c.message)}</p>${icon('shotEdit:'+(Number(c.id.slice(1))-1),'pencil','修改镜头')}</div>`).join('');
 return section('剧本与分场',B.shots.length+' 镜 · '+B.seconds+' 秒 · '+(B.brief.day?B.brief.day+' 选题 '+z(B.brief.number):'自拟故事'),btn('importStory','导入剧本','file-input','out')+btn('shotEdit:new','添加镜头','plus','out')+btn('director','导演助理','sparkles','hot'),
 `<div class="split"><div class="stack"><article class="panel pad"><div class="spread"><h1>${esc(B.title)}</h1>${icon('editStory','pencil','编辑简报与风格')}</div><p class="padtop">${esc(B.idea)}</p>${details}</article>${!B.shots.length?noShots():btn('shotEdit:new','添加镜头','plus','out')}</div>
 <div class="stack sticky"><div class="panel p20 stack"><div class="spread"><h3>创作简报</h3>${btn('editStory','编辑','pencil','text')}</div>
 ${card.hook?`<div class="lines"><small>原选题开场</small><p>${esc(card.hook)}</p></div>`:''}
 <div class="lines"><small>视觉风格</small><p>${esc(B.look)}</p></div>
 ${card.why?`<details><summary>选题依据与来源</summary><p>${esc(card.why)}</p>${(card.links||[]).filter(l=>/^https?:\/\//i.test(l.url)).map(l=>`<a rel="noreferrer" target="_blank" href="${esc(l.url)}">${esc(l.source)} ↗</a>`).join(' ')}</details>`:''}</div>
 <div class="panel p20 stack"><div class="spread"><h3>场记检查</h3>${tag(D.checks.length+' 项',D.checks.length?'warn':'green')}</div>${check||`<p class="dim">${B.shots.length?'入出画描述、资产、台词时长和关键帧未发现规则冲突。仍需人工核对画面。':'拆镜后自动核对。'}</p>`}</div>
 ${D.proposals.length?`<div class="panel p20 stack"><h3>导演草案</h3>${proposalLinks()}</div>`:''}
 <div class="group wrap">${btn('json','保存剧本 JSON','download','out') }${btn('export','制作资料','package','out',!B.shots.length)}</div></div></div>`)
}
function field(id,t,v='',rows=0){
 return `<label>${esc(t)}${rows?`<textarea id="${id}" rows="${rows}">${esc(v)}</textarea>`:`<input id="${id}" value="${esc(v)}">`}</label>`
}
const val=id=>$('#'+id).value.trim();
function editStory(){
 modal('编辑创作简报',field('name','片名',B.title)+field('idea','故事概述',B.idea,3)+field('look','全片视觉与运动规范',B.look,4),actions('saveStory','预览修改'))
}
function shotEdit(v){
 const i=v==='new'?B.shots.length:+v;
 const s=B.shots[i]||{name:'新镜头',scene:B.shots.at(-1)?.scene||'01　开场',seconds:6,entry:B.shots.at(-1)?.exit||'',refs:[]};
 const f=(k,t,r)=>field('edit-'+k,t,s[k],r);
 modal('编辑镜头　'+sid(i),`<div class="half">${f('name','镜头名')}${f('scene','场次与地点')}</div>
 <div class="half"><label>时长（4–15 秒）<input id="seconds" type="number" min="4" max="15" step="1" value="${s.seconds}"></label>${f('intent','导演意图')}</div>
 <div class="half">${f('action','剧情与画面',3)}${f('motion','整体运镜与对焦',3)}${f('entry','起幅',3)}${f('exit','落幅',3)}</div>
 <label class="row"><input type="checkbox" id="syncEnds" checked>将起幅和落幅描述同步到相邻镜头的同一接点</label>
 <div class="half">${f('scale','景别')}${f('lens','焦段')}${f('movement','运镜')}${f('cut','剪辑点')}${f('sound','声音设计',2)}${f('beat','声画节奏',2)}</div>
 ${planEdit(s)}
 ${f('check','验收要点',2)}${s.bindings?`<div class="hint">本镜已绑定 ${s.bindings.length} 项资产。调整时长会同步缩放绑定时间。变更出场关系请到工作流编辑绑定。</div>`:`<div class="lines"><small>关联资产</small><div class="row wrap">${B.assets.map(a=>`<label class="row"><input class="ref" type="checkbox" value="${a.key}" ${s.refs?.includes(a.key)?'checked':''}>${esc(a.name)}</label>`).join('')||'可先保存镜头，再到资产页添加'}</div></div>`}
 <div class="spread"><h4>台词　<small>本镜入点秒 / 出点秒 / 对白</small></h4>${btn('addLine','添加台词','plus','text')}</div>
 <div id="edit-lines" class="lines" data-shot="${i}">${(s.lines||[]).map((x,n)=>lineEditor(...x,s.direction?.voices?.[n],s)).join('')}</div>
 <small class="voiceHelp">每句填写说话者、发声方式和语气。只有选「口型」的对白会进入视频生成词。</small>
 <small>改变时长时，未手动调整的分段、台词时间、数字图层与预演切点按比例缩放。</small>`,actions('saveShot:'+i,'预览修改'),'wide')
}
function saveShot(i){
 const story=clone(),p=story.shots[i]||{seconds:6},s={...p};
 for(const k of 'name scene intent action motion entry exit scale lens movement cut sound beat check'.split(' '))s[k]=val('edit-'+k);
 s.seconds=Number(val('seconds'));if(!s.bindings)s.refs=$$('.ref:checked').map(x=>x.value);
 const scaled=v=>Math.round(v*s.seconds/p.seconds*100)/100;
 s.lines=$$('.dialogueEdit').map((row,n)=>{
  const [a,b,l]=Array.from(row.querySelectorAll('input'),x=>x.value.trim());
  if(!a||!b||!l)throw Error('请补齐或移除空白台词行');
  return [+a===p.lines?.[n]?.[0]?scaled(+a):+a,+b===p.lines?.[n]?.[1]?scaled(+b):+b,l]
 });
 if(p.bindings)s.bindings=p.bindings.map(x=>({...x,start:scaled(x.start),end:scaled(x.end)}));
 saveDirection(s,scaled);
 if(p.marks)s.marks=p.marks.map(([a,b,...rest])=>[scaled(a),scaled(b),...rest]);
 if(p.switch!=null)s.switch=scaled(p.switch);
 story.shots[i]=s;
 if($('#syncEnds').checked){if(i)story.shots[i-1].exit=s.entry;if(story.shots[i+1])story.shots[i+1].entry=s.exit}
 return diff(story,'修改 '+sid(i)+' · '+s.name)
}
async function diff(story,label,source=null){
 const d=await post('diff',{story});staged={story,label,source};
 modal('确认变更范围',`<h3>${esc(label)}</h3>
 <p>直接影响　${idList(d.direct)}</p><p>接帧需重检　${idList(d.relay)}</p>
 ${diffPlans(d)}${(d.prompts||[]).map(s=>`<details><summary>预览 ${esc(s.id)} 视频提示词 · ${s.prompt.length} 字符</summary><pre class="videoPrompt">${esc(s.prompt)}</pre></details>`).join('')}
 <p class="hint">当前版本会保留。新版本需要重新审核，未改变画面要求的连续已验收片段可在生成页复用。此操作不会提交视频任务。</p>`,actions('saveDiff','保存新版本','save'))
}
function assetsPage(){
 const kinds=['全部','角色','场景','道具','转场','关键帧'];
 const f=category==='关键帧';
 const list=f?B.frames:B.assets.filter(a=>category==='全部'||category===a.kind);
 const cards=list.map((a,i)=>{
  const used=f?[i-1,i].filter(j=>B.shots[j]):usage(a.key);
  return `<button class="card" data-a="${f?'frame:'+i:'asset:'+a.key}">${img(f?frame(i):assetSrc(a),a.name||key(i),f?'portrait':'assetSheet')}<div class="p16 lines"><div class="spread"><h3>${esc(f?key(i):a.name)}</h3>${tag(f?(a.sha?'已就绪':'待补图'):a.kind,f&&a.sha?'green':'')}</div><p>${f?idList(used):esc(a.note)}</p>${f?'':`<small>${esc(a.key)}　·　${a.profile?.states.length||0} 个状态　·　${used.length} 镜</small>`}</div></button>`
 }).join('');
 return section('资产库','角色、场景与道具统一维护，关键帧在相邻两镜间共用',artButton()+btn('inbox','草案 '+D.proposals.filter(p=>p.kind==='harness').length,'inbox','out')+btn('showMap:matrix','绑定表','table-2','out')+btn('assetEdit:new','新建资产','plus','out')+btn('frames','关键帧 '+B.frames.filter(x=>x.sha).length+' / '+B.frames.length,'images','hot'),
 `<div class="row wrap">${kinds.map(k=>btn('kind:'+k,k,'',k===category?'active':'')).join('')}</div>${cards?'<div class="gallery">'+cards+'</div>':empty('这里还没有素材','先补充分镜或建立设定。',btn('assetEdit:new','添加资产','plus','out'),'image-plus')}`)
}
const usage=k=>B.shots.flatMap((s,i)=>s.refs?.includes(k)?[i]:[]);
const usedBy=list=>`<div class="lines"><small>使用此资产的镜头</small><div class="row wrap">${list.map(i=>btn('shot:'+i,sid(i)+' '+B.shots[i].name,'','usage')).join('')||'尚未使用'}</div></div>`;
function assetDetail(k){return showDossier(k)}
function assetEdit(k){return editProfile(k)}
function saveAsset(k){return saveProfile(k)}
function frameDetail(i){
 const list=[i-1,i].filter(x=>B.shots[x]);
 const txt=[B.look,B.shots[i-1]?.exit,B.shots[i]?.entry].filter((x,j,l)=>x&&j===l.indexOf(x)).join('\n');
 modal('关键帧　'+key(i),`<div class="detail">${img(frame(i),key(i))}<div class="stack">${usedBy(list)}<h4>绘制要求</h4><pre id="framePrompt">${esc(txt)}</pre>${btn('copy:frame','复制绘制要求','copy','out')}<p class="hint">上传 9∶16 PNG，长边不超过 4096 像素，文件小于 22 MB。更换后从新版本重新审核，接点之后的实片需要重新核对。</p></div></div>`,artButton(key(i))+btn('upload:frame:'+key(i),frame(i)?'更换关键帧':'上传关键帧','upload','hot'),'wide')
}


function jobs(){
 modal('任务记录',`<div id="job-list">${D.jobs.map(j=>`<div class="item"><div class="grow"><h4>${esc(ops[j.op]||j.op)}　${esc(j.shot)}</h4><small>${time(j.time)}　·　${j.version.slice(0,10)}</small>${j.error?'<p class="red">'+esc(j.error)+'</p>':''}</div>${tag(({failed:'失败',done:'已完成',running:'进行中'})[j.status],({done:'green',failed:'red',running:'warn'})[j.status])}</div>`).join('')||'<p class="dim">暂无后台任务。</p>'}</div>`,btn('refresh','刷新','refresh-cw','out'))
}
function versions(){
 modal('版本管理',`<div class="row wrap">${btn("reviewExport","导出当前审核","download","out",!D.complete)}${btn("reviewImport","导入审核文件","file-input","out",!D.complete||D.busy)}</div><p class="hint">每份分镜保留当时的画面、审核和制作记录。恢复时会回到该内容对应的进度。</p><div>${D.revisions.map(x=>`<div class="item"><div class="grow"><h4>${esc(x.label)}</h4><small>${time(x.time)}　·　${x.version.slice(0,10)}　·　${x.shots} 镜</small><p class="dim">不同镜头　${idList(x.direct)}</p></div>${x.version===B.version?tag('当前','green'):btn('restore:'+x.version,'恢复','history','out',D.busy||!!D.progress.active)}</div>`).join('')}</div>`)
}
function proposalLinks(){return D.proposals.map(x=>btn('proposal:'+x.id,readableProposal(x)+'　'+time(x.time),'file-text','out')).join('')}
function director(){
 modal('导演助理',`<div class="spread"><h3>本集创作任务</h3>${tag(L.codex?'已检测本机 Codex':'手工交接',L.codex?'green':'')}</div>
 <label>执行角色<select id="role">${Object.entries(taskNames).filter(([k])=>B.shots.length?k!=='script':k==='script').map(([k,t])=>`<option value="${k}">${t}</option>`).join('')}</select></label>
 <label>创作要求<textarea id="direction" rows="4" maxlength="1600" placeholder="例如，S01 妈妈先听完，闭口、眼神先落，下巴晚半拍再低。核对运镜、口型和接戏。"></textarea></label>
 <div class="hint">运行会把文字简报、剧本与已保存的审核意见发送给本机 Codex 所用的模型，可能消耗额度。输出仅作草稿，需你确认采纳。不会提交视频或代你审批。</div>
 <small>退回修改 ${D.form.decisions.filter(x=>x.decision==='change').length} 镜　·　现有草案 ${D.proposals.length} 份</small>${proposalLinks()}`,btn('copy:task','复制任务给对话','copy','out')+btn('runDirector','生成草案','sparkles','hot',D.busy||!L.codex))
}
function proposal(id){
 const p=D.proposals.find(x=>x.id===id),a=p.data;
 if(p.kind==='harness')return harnessProposal(p);
 const read=p.kind==='audit';
 const body=read?`<p>${esc(a.summary)}</p>${a.notes.map(x=>`<article class="panel p16 lines"><div class="row">${tag(x.id)}${tag(x.priority,'warn')}</div><h4>${esc(x.problem)}</h4><p>${esc(x.fix)}</p></article>`).join('')}`:
 `<h2>${esc(a.title)}</h2><p>${esc(a.idea)}</p><p class="dim">${esc(a.look)}</p>
 ${a.assets.map(x=>`<div><b>${esc(x.name)}　</b>${esc(x.note)}</div>`).join('')}
 ${a.shots.map((x,i)=>`<article class="panel p16 lines"><div class="row"><span class="id">${sid(i)} · ${x.seconds}s</span><h3>${esc(x.name)}</h3></div><p>${esc(x.action)}</p><p class="dim">${esc(x.entry)} → ${esc(x.exit)}</p>${lines(x)}<details><summary>查看镜头设计与表演分段</summary><div class="stack padtop">${staging(x)}${cueList(x)}<p>${esc(x.sound)}</p></div></details></article>`).join('')}`;
 modal(taskNames[p.kind]+'　·　'+time(p.time),body,read?btn('close','关闭'):actions('apply:'+p.id,'查看采纳影响'),'wide')
}


function shootPage(){
 if(!B.shots.length)return section('逐镜生成','请先完成剧本','',noShots());
 const active=D.progress.active,k=done(),n=B.shots.length,s=B.shots[k];
 const title=`<div class="panel p20 stack"><div class="spread wrap"><h2>实片队列</h2><div class="group">${tag('分镜 '+count()+' / '+n,ok()?'green':'warn')}${tag('验收 '+k+' / '+n)}</div></div>
 <div class="progress"><i style="width:${100*k/n}%"></i></div>
 <div>${B.shots.map((x,i)=>`<div class="item">${img(linkFrame(i))}<div class="grow"><div class="row wrap"><span class="id">${x.id}</span><h4>${esc(x.name)}</h4><small>${x.seconds}s · ${cost(x.seconds)}</small></div><small>${i?i<=k?sid(i-1)+' 实片尾帧':'等待 '+sid(i-1):key(i)} → ${key(i+1)}</small></div>
 ${i<k?tag('已验收','green'):!ok()?displayStatus(i):i===k?tag(D.busy?'执行中':active?active.stage==='review'?'待验收':'待处理':'可制作','warn'):tag('等前镜')}
 ${x.inputPlan?btn('inputs:'+i,x.inputPlan.label+' · '+x.inputPlan.count+' 图','','sm out'):''}${i<k?btn('take:'+i,'看片','play','sm out'):icon('shot:'+i,'arrow-up-right','检查分镜')}</div>`).join('')}</div></div>`;
 const reuse=D.reuse.length&&!active&&ok()?`<div class="panel stack p20"><h3>可复用的已验收镜头</h3><p class="dim">核对源片与接帧文件，只复用从片头开始一致的部分。</p>${D.reuse.map(x=>btn('recover:'+x.version,x.version.slice(0,10)+' · 前 '+x.count+' 镜','history','out',D.busy)).join('')}</div>`:'';
 let action;
 if(D.busy)action=`<h3>本集任务进行中</h3><p>请勿重复提交。完成后会更新页面。</p>${btn('jobs','查看进度','list-checks','out')}`;
 else if(active)action=activePanel(active);
 else if(!ok())action=`<div class="spread"><h3>待人工审核</h3>${I('lock-keyhole')}</div><p>全部分镜通过后解锁逐镜制作。每次只提交当前镜头，验收后才会传递真实尾帧。</p>
 ${D.complete?btn('shot:'+$n(next()),'审核 '+sid($n(next())),'arrow-right','hot'):btn('frames','补齐关键帧','images','hot')}`;
 else if(!s)action=`<h3>全部镜头已验收</h3>${btn('nav:edit','进入剪辑交付','film','hot')}`;
 else action=`<div class="spread"><h3>${s.id}　${esc(s.name)}</h3>${tag(s.seconds+'s','warn')}</div>
 <div class="quality"><div class="two">${img(linkFrame(k))}${img(frame(k+1))}</div><div class="spread"><small>${k?'验收实片尾帧':'首帧'}</small><small>目标尾帧</small></div></div>
 <div class="spread"><span>${esc(model().name)}</span><b class="warn">约 ${cost(s.seconds)}</b></div>
 ${planSummary(k)}${model().manual?'<p class="hint">可灵 3.0 无声模式。下载本镜素材包，按交接说明制作，再导回原始片段。工作台不会向方舟提交此任务。</p>':btn('charge','提交方舟生成','clapperboard','hot',!L.ark||!model().rate||D.inputs?.[k]?.ready===false)}
 ${!L.ark&&!model().manual?'<small>未配置 ARK_API_KEY。可下载本镜素材包，外部制作后导回。</small>':''}
 ${btn('pack:'+s.id,'下载本镜输入图与提示词','download','out') }${btn('upload:ingest:'+s.id,'导入实片 MP4 / MOV','upload','out')}`;
 const past=D.progress.history.slice().reverse().map((t,j)=>`<div class="item"><div class="grow"><h4>${esc(t.shot)}　${t.disposition==='rewound'?'回退':'退回'}</h4><p>${esc(t.note)}</p><small>${time(t.time)}</small></div>${t.qc?btn('past:'+(D.progress.history.length-1-j),'查看','play','out'):''}</div>`).join('');
 return section('逐镜生成','按镜选模 · 验收后传递实片尾帧',btn('jobs','任务记录','list-checks','out')+btn('nav:cost','预算','wallet','out'),
 `<div class="split"><div class="stack">${title}${past?'<div class="panel p20"><h3>历次候选</h3>'+past+'</div>':''}</div><div class="stack sticky"><div class="panel stack p20">${action}</div>${reuse}</div></div>`)
}
function activePanel(t){
 if(t.stage==='review')return `<h3>${t.shot}　待验收</h3><video class="player" src="${take(t,'clip.mp4')}" controls playsinline preload="metadata"></video>
 <p class="dim">已解码实片并提取 ${t.qc.samples.length} 个检查帧。请核对人物、动作、边缘及声画节奏。</p>${btn('inspect','对照抽帧并验收','scan-eye','hot')}`;
 const resume=t.kind==='ark'&&['unconfirmed','processing','download','inspect'].includes(t.stage);
 return `<h3>${t.shot}　${esc(({unconfirmed:'需核实提交',processing:'等待平台',download:'待下载',inspect:'待检查',stopped:'已停止',pending:'处理中断'})[t.stage])}</h3>
 <p>请先核对任务记录，重试查询不会重新提交。</p>${t.task?`<p class="mono">${esc(t.task)}</p>`:resume?field('taskId','已在方舟查到的任务编号'):''}
 ${resume?btn('resume','同步已有任务','refresh-cw','hot'):''}${btn('reject','放弃本次候选','x','out')}${btn('jobs','查看任务详情','list','text')}`
}
function inspect(t,current=false,accepted=false){
 const q=t.qc,s=B.shots.find(x=>x.id===t.shot),i=B.shots.indexOf(s);
 const warnings=q.warnings,critical=warnings.includes('严重断帧');
 const pair=(a,b,l)=>`<div class="lines"><div class="two">${[a,b].map(src=>`<button data-a="photo:${src}" class="circle">${img(src)}</button>`).join('')}</div><small>${l}</small></div>`;
 modal(t.shot+'　·　实片验收',`<div class="quality stack"><div class="detail"><video class="player" src="${take(t,'clip.mp4')}" controls playsinline></video><div class="stack">
 <h3>${esc(s.name)}　·　${q.media.duration.toFixed(2)}s</h3><p>${esc(s.check)}</p>${takePlan(s,i,current)}
 ${pair(linkFrame(i),take(t,'first.png'),'当前接入图 / 实际首帧　平均像素差 '+q.first.mae)}
 ${pair(frame(i+1),take(t,'last.png'),'目标尾帧 / 实际尾帧　平均像素差 '+q.last.mae)}</div></div>
 <h4>实片抽帧　<small>${q.media.width} × ${q.media.height}　·　${q.media.count} 帧</small></h4><div class="samples">${q.samples.map(x=>`<button data-a="photo:${take(t,x+'.png')}">${img(take(t,x+'.png'),x)}</button>`).join('')}</div>
 <p class="${warnings.length?'red':'green'}">${warnings.map(esc).join(' · ')||'接点数值检查通过，仍需人工核对表演与连续性。'}</p>
 ${current?`${field('verdict','验收结论或退回原因','',2)}${warnings.length&&!critical?'<label class="row"><input type="checkbox" id="override">已核查警告，差异可接受</label>':''}`:`<p>记录　${esc(t.note)}</p>`}</div>`,current?btn('reject','退回','undo-2','out')+btn('accept','验收并锁定尾帧','check','hot',critical||!ok()):accepted?btn('rewind:'+t.shot,'从本镜回退','history','out',!!D.progress.active):'','wide');
 watchTake(s)
}
function discard(sid){
 const t=D.progress.active;
 const unsettled=t&&['unconfirmed','processing','download'].includes(t.stage);
 modal(sid?'从 '+sid+' 开始重新制作':'退回本镜候选',`<p>${sid?'本镜及后续镜头将转入历史候选，已保存的片段仍保留。':'该片段会保存在历史候选中，不再作为下一镜首帧。'}</p>${field('reason','原因',$('#verdict')?.value,3)}
 ${unsettled?'<label class="row"><input type="checkbox" id="settled">我已在平台核实任务与费用，确认放弃跟踪该任务。此操作不会取消平台任务。</label>':''}`,actions(sid?'rewindNow:'+sid:'rejectNow','确认','undo-2'))
}
function charge(){
 const i=done(),s=B.shots[i],r=D.inputs[i];
 if(!r?.ready||!ok()||D.progress.active)throw Error('请先完成审核并核对实际输入');
 modal('仅提交本镜　·　会产生费用',`<h2>${s.id}　${esc(s.name)}　约 ${cost(s.seconds)}</h2>
 ${orderedPlan(i)}<label class="row hint"><input type="checkbox" id="checkInput" value="${r.inputHash}">已核对本镜实际输入，允许把以上 ${r.images.length} 张图片与提示词发送至火山方舟。费用按实际用量结算，仅本次有效。</label>`,actions('submit:'+s.id,'确认付费生成','clapperboard',true),'wide inputDialog');
 $('#checkInput').onchange=e=>$('button[data-a="submit:'+s.id+'"]').disabled=!e.target.checked
}

function editPage(){
 if(!B.shots.length)return section('剪辑交付','先拆镜','',noShots());
 const ready=ok()&&done()===B.shots.length&&!D.progress.active;
 const output=D.outputs[0],mix=D.mix;
 return section('剪辑交付',done()+' / '+B.shots.length+' 镜已验收 · '+(B.settings.resolution==='1080p'?'1080 × 1920':'720 × 1280')+' · 24 fps',btn('export','下载制作资料','package','out')+btn('nav:shoot','生成队列','clapperboard','out'),
 `<div class="split"><div class="stack"><div class="panel p20 stack"><div class="spread"><h3>${output?'合成记录':'分镜预演'}</h3>${output?tag('历史导出','green'):tag('静帧 · 无声','warn')}</div>
 ${output||D.preview?`<video class="player" controls playsinline src="${media(output||D.preview)}"></video>`:
 `<div class="row" style="overflow:hidden;gap:4px">${B.shots.map((s,i)=>`<div class="grow">${img(frame(i),s.id,'reel')}</div>`).join('')}</div>`}
 <div class="group wrap">${btn('watch','播放分镜','play','out',!D.complete)}${btn('preview','渲染预演 MP4','film','out',!D.complete||D.busy)}${D.preview?btn('download:'+D.preview,'下载预演','download','text'):''}</div>
 <p class="dim">720p 预演用静帧核对对白和节奏，无需调用视频模型。成片只使用已验收实片。</p>
 ${D.outputs.map(out=>`<div class="item"><div class="grow"><h4>${esc(out.split("/").at(-1))}</h4><small>${esc(out.split("/").at(-2))}</small><div class="row wrap">${["对白.srt","titles.ass","剪辑表.csv"].map(n=>btn("download:"+out.slice(0,out.lastIndexOf("/")+1)+n,n,"","text")).join("")}</div></div>${btn("download:"+out,"下载","download","out")}</div>`).join('')}</div>
 <div class="panel p20"><h3>镜头与声画表</h3>${B.shots.map((s,i)=>`<div class="item">${img(frame(i))}<div class="grow"><span class="id">${s.id}　${tc(s.start)}</span>　${esc(s.name)}<p class="dim">${esc(s.sound)}</p></div>${icon('shotEdit:'+i,'pencil','编辑台词与时长')}</div>`).join('')}</div></div>
 <div class="stack sticky"><div class="panel p20 stack"><h3>全片混音</h3><p class="dim">导入已对齐的配音、音效与音乐合轨。原片声音会静音。短轨补静音，长轨裁至成片尾。</p>
 ${mix?`<audio controls style="width:100%" src="${media('uploads/'+mix.name)}"></audio><span class="dim">${mix.seconds.toFixed(2)} 秒　·　计划 ${B.seconds} 秒</span><label class="row"><input id="useMix" type="checkbox" checked>合成时使用此音轨</label>`:''}
 ${btn('upload:mix','导入音轨','upload','out',D.busy)}</div>
 <div class="panel p20 stack"><h3>合成设置</h3><p>H.264 · MP4 · 竖屏 9∶16</p><p class="dim">仅在接点近乎相同时删去重复首帧。按实际帧数校准字幕与数字图层。另存 SRT、ASS 与剪辑记录。</p>
 ${btn('assemble','合成影片','film','hot',!ready||D.busy)}${!ready?'<small>分镜通过且每镜实片验收后解锁。</small>':''}</div></div></div>`)
}


const extra=()=>B.shots.reduce((sum,s,i)=>sum+(retries[i]||0)*s.seconds,0);
function costs(){
 const t=B.seconds+extra(),rows=prices(budgetRes),trial=budgetRes!==B.settings.resolution||!model().rate,chosen=trial?rows[0]:model();
 return `<div class="spread wrap"><div><small>${trial?'最低试算':'本集估算'} · ${esc(chosen.name)}</small><div class="quote mono">${money(t*chosen.rate)}</div></div><div><small>仅生成一次</small><div class="quote mono">${money(B.seconds*chosen.rate)}</div></div>
 <div><small>计划生成时长</small><div class="quote mono">${t} s</div></div></div>
 <div class="scroll"><table><thead><tr><th>模型 / 渠道</th><th>元 / 秒</th><th>全片一次</th><th>含重拍</th><th>使用方式</th></tr></thead><tbody>
 ${rows.map(x=>`<tr class="${!trial&&x.model===B.settings.model?'selected':''}"><td><strong>${x.name}</strong><br><small>${x.provider}</small></td><td class="mono">${x.rate.toFixed(4)}</td><td class="mono">${money(x.rate*B.seconds)}</td><td class="mono">${money(x.rate*t)}</td><td>${!x.model?tag('仅比价'):!trial&&x.model===B.settings.model?tag('当前模型','warn'):btn('model:'+x.model,x.manual?'选用 · 手动':'选用','','out sm')}</td></tr>`).join('')}</tbody></table></div>`
}
function costPage(){
 const refRate=budgetRes===B.settings.resolution?model().rate:prices(budgetRes)[0].rate;const cards=B.shots.map((s,i)=>`<div class="item"><div class="grow"><h4>${s.id}　${esc(s.name)}</h4><small>${s.seconds} 秒　·　每次 ${money(refRate*s.seconds)}</small></div>
 <div class="row">${icon('less:'+i,'minus','减少 '+s.id+' 重拍次数','out')}<span id="r${i}" class="mono">${retries[i]||0}</span>${icon('more:'+i,'plus','增加 '+s.id+' 重拍次数','out')}</div></div>`).join('');
 return section('生成预算','国内 API 公开价 · '+budgetRes+' 竖屏 · 首尾两张图 · 无视频输入 · 2026-12-17',`<div class="segment">${['720p','1080p'].map(r=>btn('budget:'+r,r,'',budgetRes===r?'on':'')).join('')}</div>`+btn('settings','模型设置','settings-2','out'),
 `<div class="split"><div class="stack"><div id="prices" class="panel p20 stack">${costs()}</div>
 <div class="panel p20 stack"><h3>估算口径</h3><p>${budgetRes==='1080p'?'1080p 下 Mini、Fast 与 Flash 不可用。方舟每秒约 48,600 个视频 token。':'方舟按 720 × 1280 × 24 ÷ 1024 估算每秒 21,600 个视频 token。'}可灵采用百炼北京区挂牌秒价。可灵 3.0 无声适合后期单独配音。</p>
 <p class="dim">费用只含视频生成。未计图片、混音、会员、折扣与其他费用。实际金额以平台账单为准。选择模型需确认新版本，不会直接发起调用。可灵可从生成页导出首尾帧与提示词，制作后导回。</p>
 <div class="hint">集中手动试片可核对 <a target="_blank" rel="noreferrer" href="https://jimeng.jianying.com/tools/jimeng-mobile-membership-offer">即梦会员限时活动 ↗</a>。页面列出首月 33 元，次月续费 69 元，Mini 720p 畅用 14 天。请确认账号资格、首尾帧模式及排队规则。会员权益独立于 API 计费。</div><div class="row wrap">${[['火山方舟','https://console.volcengine.com/ark/region%3Acn-beijing/docs/model-pricing'],['可灵 3.0','https://help.aliyun.com/zh/model-studio/kling-v3-video-generation'],['可灵 4.0','https://help.aliyun.com/zh/model-studio/kling-v4-video-generation']].map(([t,url])=>`<a href="${url}" target="_blank" rel="noreferrer">${t} ↗</a>`).join('')}</div></div></div>
 <div class="panel p20"><div class="spread"><h3>额外重拍次数</h3>${btn('reset','重置','rotate-ccw','text')}</div><p class="dim padtop">每镜已计入一次。${budgetRes!==B.settings.resolution?'此页按最低价试算。切换分辨率不会改动项目。':'下列单价按当前模型计算。'}</p>${cards||'<p>拆镜后按时长估算。</p>'}</div></div>`)
}
function settings(){
 modal('工作台设置',`<div class="spread"><h3>本机服务</h3>${tag('只监听本机','green')}</div>
 <div class="spread"><span>Codex 导演助理</span>${tag(L.codex?'已检测 CLI':'不可用',L.codex?'green':'')}</div>
 <div class="spread"><span>方舟 API</span>${tag(L.ark?'检测到环境变量':'未配置',L.ark?'green':'warn')}</div>
 <div class="hint">密钥仅从本机环境变量 ARK_API_KEY 读取。更改后需退出服务并重新打开启动器。请勿在聊天、提示词或审片记录中粘贴密钥。</div>
 <div class="spread"><h3>视频参数</h3>${jump('cost','查看预算')}</div><p>${esc(model().name)}　·　${B.settings.resolution}　·　首尾帧　·　无声</p>
 <div class="row wrap">${btn('versions','历史版本','history','out') }${btn('jobs','任务记录','list','out') }${btn('refresh','重新加载','refresh-cw','out')}</div>`,btn('stop','退出本地服务','power','bad',D.busy)+btn('close','完成','check','hot'))
}


function exportReview(){
 const url=URL.createObjectURL(new Blob([JSON.stringify(D.form,null,2)],{type:'application/json'}));
 download(url,B.project+'-'+B.version.slice(0,12)+'-review.json');
 setTimeout(()=>URL.revokeObjectURL(url),10000)
}
function importReview(){
 const input=document.createElement('input');input.type='file';input.accept='.json';
 input.onchange=guard(async()=>{
   const file=input.files[0];if(!file)return;
   if(file.size>2_000_000)throw Error('审核文件过大');
   const form=JSON.parse((await file.text()).replace(/^\uFEFF/,''));
   if(form.version!==B.version||form.project!==B.project||!Array.isArray(form.decisions)||form.decisions.length!==B.shots.length)throw Error('文件与当前分镜版本不符');
   const rows=form.decisions.map((r,i)=>{
     if(sid(i)!==r.id||!Object.hasOwn(decisions,r.decision)||typeof r.note!=='string')throw Error('审核文件格式不正确');
     return '<div class="item"><span class="id">'+r.id+'</span>'+displayStatus(i)+I('arrow-right')+tag(...decisions[r.decision])+'<p class="grow">'+esc(r.note)+'</p></div>'
   });
   staged={base:D.form.time||null,form};
   modal('核对逐镜审核意见','<p class="hint">左侧为当前状态，右侧为导入状态。确认后覆盖整版审核，已保存的历史记录仍保留。不会提交视频。</p><div>'+rows.join('')+'</div>',actions('reviewMerge','确认导入'))
 });
 input.click()
}
async function review(decision){
 pause();const i=sel,form=structuredClone(D.form);
 const note=val('note');
 if(decision==='change'&&!note)throw Error('请先写下本镜需要修改的地方。');
 form.decisions[i]={id:sid(i),note,decision};
 await post('review',{base:form.time||null,form});
 delete drafts[i];await pull(B.project);
 if(decision!=='pending'){
   let j=D.form.decisions.findIndex((x,n)=>n>i&&x.decision==='pending');
   if(j<0)j=D.form.decisions.findIndex(x=>x.decision==='pending');
   if(j>=0)select(j)
 }
 alertMsg(ok()?'本版分镜已全部通过。没有发起生成。':sid(i)+' · '+decisions[decision][0])
}
function pickFile(op,k){
 const ext={frame:'.png',ingest:'.mp4,.mov',mix:'.wav,.mp3,.m4a'};
 uploadArgs={op,id:B.project,version:B.version};
 if(op==='frame')uploadArgs.key=k;if(op==='ingest')uploadArgs.shot=k;
 const el=$('#file');el.value='';el.accept=ext[op];el.click()
}
$('#file').onchange=guard(async()=>{
 const file=$('#file').files[0];if(!file)return;
 const meta=uploadArgs;
 meta.ext=file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
 if(meta.op==='frame'){
   const frame=/^K\d\d$/.test(meta.key),i=+meta.key.slice(1);
   const affected=frame?[i-1,i].filter(j=>B.shots[j]):usage(meta.key);
   const url=URL.createObjectURL(file);
   modal('确认更新素材',`<div class="quality"><img id="incoming" src="${url}"></div><p>${esc(file.name)}　·　${esc(meta.key)}</p><p>关联镜头　${idList(affected)}</p><p class="hint">保存新版本并保留旧素材。新版本需重新审核。</p>`,actions('doUpload','保存新版本','upload'));
   $('#incoming').onload=()=>URL.revokeObjectURL(url)
 }else await sendFile()
});
async function sendFile(){
 const file=$('#file').files[0];if(!file)throw Error('请重新选择文件');
 const result=await req('/api/upload?'+new URLSearchParams(uploadArgs),file,true);
 hide();await pull(B.project);
 if(result?.job&&!D.busy)return showJob(D.jobs.find(x=>x.id===result.job));
 alertMsg(result?.job?'已导入，正在检查实片':'素材已保存')
}
async function copy(kind){
 let text;
 if(kind==='task')text=`请作为本集导演进行${taskNames[val('role')]}。${val('direction')}\n项目目录为 分镜台/projects/${B.project}，按 分镜台/HARNESS.md 和 分镜台/导演工作流.md 返回草稿。每项资产有固定编号、别名、详细设定与状态。为每镜的角色、场景和道具绑定画内时间、位置、状态与接触对象，为动作段填 subjects，为声音填 actor。用 studio_preview 检查，studio_propose 送审。保持 9∶16、相邻首尾图连续。按每镜的相对时间拆分神态、身体动作、运镜与对焦，标出每句的说话者、口型方式和语气，待我审批。不要提交付费任务。\n${JSON.stringify({brief:B.brief,story:D.story,review:D.form})}`;
 else text=kind==='frame'?$('#framePrompt').textContent:B.shots[sel].prompt;
 try{await navigator.clipboard.writeText(text);alertMsg('已复制')}catch{modal('复制文字',field('copyData','按 Ctrl+C 复制以下内容',text,9));$('#copyData').select()}
}
async function openProject(id){
 hide();pause();await pull(id,true);history.replaceState(null,'','/?id='+encodeURIComponent(id));
 localStorage.setItem('recentFilm',id)
}
async function act(trigger){
 const [a,k,x]=trigger.dataset.a.split(':');
 const i=+k,active=D?.progress?.active;
 if(a==='art')return artEditor(k);
 if(a==='reviewArt')return reviewArt();
 if(a==='drawArt')return drawArt();
 if(flowActs.has(a))return routeFlow(a,k,x,trigger);
 switch(a){
 case 'close':return hide();
 case 'nav':return go(k);
 case 'refresh':hide();return B?pull(B.project):location.reload();
 case 'settings':return settings();
 case 'stop':return modal('退出本地服务','<p>关闭服务后，需通过「镜前工作台.cmd」重新启动。</p>',actions('stopNow','退出','power'));
 case 'stopNow':await post('stop');hide();pause();$('#app').innerHTML=empty('已退出镜前','下次双击「镜前工作台.cmd」即可打开。');return;
 case 'switch':return switcher();
 case 'open':return openProject(k);
 case 'create':return newProject();
 case 'createNow':{
   const r=await post('create',val('day')==='manual'?{title:val('name'),idea:val('idea')}:{day:val('day'),number:+val('pick')});return openProject(r.id)}
 case 'shot':return select(i);
 case 'prev':return select(sel-1);
 case 'next':return select(sel+1);
 case 'overview':return overview();
 case 'mode':pause();mode=k;return paintShot();
 case 'sheet':return sheet(k==null?sel:i);
 case 'cue':return locateCue(i);
 case 'noteCue':pause();return markCue($('#note'),B.shots[sel],cursor-B.shots[sel].start);
 case 'noteTake':{
  const player=$('#modal video');player.pause();return markCue($('#verdict'),B.shots[i],player.currentTime)}
 case 'takeBeat':{
  const player=$('#modal video');player.pause();player.currentTime=Math.min(cueStart(B.shots[i],+x),player.duration||Infinity);
  return player.scrollIntoView({block:'nearest'})}
 case 'splitCue':case 'delCue':return editBeats(trigger,a==='splitCue');
 case 'pane':pane=k;$('.inspector').innerHTML=inspector(sel);icons();return paintTime();
 case 'watch':sel=cursor=0;mode='preview';go('board');return play();
 case 'play':return play();
 case 'zoom':case 'photo':{
   const src=k||$('#monitor')?.getAttribute('src')||linkFrame(sel);
   if(!src)return frameDetail(sel);
   if(dialog.open&&dialog.querySelector('.inputPics')){
     const preview=document.createElement('dialog');
     preview.className='photo';
     preview.innerHTML='<div class="toolbar"><h3>画面检查</h3><button>返回核对</button></div><div class="box">'+img(src,'原图')+'</div>';
     preview.addEventListener('close',()=>preview.remove(),{once:true});
     preview.onclick=e=>{if(e.target===preview||e.target.closest('button'))preview.close()};
     document.body.append(preview);preview.showModal();return
   }
   if(dialog.open&&$('.quality')){window.open(src,'_blank','noopener');return}
   return modal('画面检查',img(src,'原图'),'','photo')}
 case 'review':return k==='approve'&&B.shots[sel].inputPlan?showInput(sel):review(k);
 case 'editStory':return editStory();
 case 'saveStory':return diff({...clone(),title:val('name'),idea:val('idea'),look:val('look')},'编辑简报与风格');
 case 'shotEdit':return shotEdit(k);
 case 'saveShot':return saveShot(i);
 case 'addLine':$('#edit-lines').insertAdjacentHTML('beforeend',lineEditor(0,1,'',{},B.shots[+$('#edit-lines').dataset.shot]));icons();return;
 case 'delLine':return trigger.closest('.dialogueEdit').remove();
 case 'saveDiff':return staged.source?commit('apply',{proposal:staged.source}):commit('edit',staged);
 case 'importStory':return modal('导入工作台剧本',field('storyData','粘贴 story.json 格式的完整剧本','',12)+'<small>关键帧按镜号对应。导入后请核对每张图。</small>',actions('importNow','预览修改'),'wide');
 case 'importNow':{
   const story=JSON.parse(val('storyData'));
   if(Array.isArray(story.shots)&&story.shots.some(s=>s.bindings))story.routing='seedance-auto-v1';
   return diff(story,'导入完整剧本')
 }
 case 'json':{
   const url=URL.createObjectURL(new Blob([JSON.stringify(D.story,null,2)],{type:'application/json'}));
   download(url,'story.json');setTimeout(()=>URL.revokeObjectURL(url),10000);return}
 case 'director':return director();
 case 'runDirector':return commit('director',{kind:val('role'),direction:val('direction')});
 case 'proposal':return proposal(k);
 case 'apply':{const p=D.proposals.find(x=>x.id===k);return diff(p.data,p.label||'采纳导演草稿',k)}
 case 'copy':return copy(k);
 case 'versions':return versions();case 'reviewExport':return exportReview();case 'reviewImport':return importReview();case 'reviewMerge':return commit('review',{base:staged.base,form:staged.form},'本版审核记录已更新');
 case 'restore':return modal('恢复历史版本','<p>切换到 '+esc(k.slice(0,10))+' 的内容与进度。当前版本仍保留。</p>',actions('restoreNow:'+k,'恢复','history'));
 case 'restoreNow':return commit('restore',{target:k});
 case 'kind':category=k;return draw();
 case 'frames':category='关键帧';return go('assets');
 case 'frame':return frameDetail(i);
 case 'asset':return assetDetail(k);
 case 'assetEdit':return assetEdit(k);
 case 'saveAsset':return saveAsset(k);
 case 'upload':return pickFile(k,x);
 case 'doUpload':return sendFile();
 case 'jobs':return jobs();
 case 'export':case 'preview':return commit(a);
 case 'pack':return commit('pack',{shot:k});
 case 'download':return download(media(k));
 case 'charge':return charge();
 case 'submit':{
   const s=B.shots[done()];if(s.id!==k)throw Error('镜号已变化，请刷新');
   if(!$('#checkInput')?.checked)throw Error('请确认实际输入');
   return commit('submit',{shot:k,reviewed:val('checkInput'),charge:B.version.slice(0,12)+'/'+k+'/'+s.seconds+'s'})}
 case 'resume':return commit('resume',{shot:active.shot,tid:$('#taskId')?.value.trim()});
 case 'recover':return commit('recover',{target:k});
 case 'take':return inspect(D.progress.accepted[i],false,true);
 case 'past':return inspect(D.progress.history[i]);
 case 'inspect':return inspect(active,true);
 case 'accept':return commit('accept',{shot:active.shot,note:val('verdict'),allow:!!$('#override')?.checked},'验收通过，已传递实片尾帧');
 case 'reject':return discard();
 case 'rejectNow':return commit('reject',{shot:active.shot,note:val('reason'),settled:!!$('#settled')?.checked});
 case 'rewind':return discard(k);
 case 'rewindNow':return commit('rewind',{shot:k,note:val('reason')});
 case 'assemble':return commit('assemble',{mix:!!$('#useMix')?.checked});
 case 'more':case 'less':
   retries[i]=Math.min(99,$n((retries[i]||0)+(a==='more'?1:-1)));
   $('#r'+i).textContent=retries[i];$('#prices').innerHTML=costs();return;
 case 'budget':budgetRes=k;return draw();case 'reset':retries={};return draw();
 case 'model':return diff({...clone(),settings:{...B.settings,model:k,resolution:budgetRes}},'选择 '+prices(budgetRes).find(x=>x.model===k).name+' · '+budgetRes)
 }
}
document.addEventListener('click',guard(async e=>{
 const target=e.target.closest('[data-a]');if(!target||target.disabled||target.dataset.running)return;
 target.dataset.running='1';
 try{await act(target)}finally{delete target.dataset.running}
}));
document.addEventListener('input',e=>{if(e.target.id==='note')drafts[sel]=e.target.value});
document.addEventListener('keydown',e=>{
 if(dialog.open||page!=='board'||!B?.shots.length||e.ctrlKey||e.metaKey||/INPUT|TEXTAREA|SELECT/.test(e.target.nodeName))return;
 if(e.key==='Enter'&&e.target.matches('[role=button]'))e.target.click();
 if(e.code==='Space'||e.key==='ArrowLeft'||e.key==='ArrowRight'){
  e.preventDefault();if(e.code==='Space')play();else select(sel+(e.key==='ArrowLeft'?-1:1))
 }
});
function scrub(e,l){const r=l.getBoundingClientRect();seek((e.clientX-r.x)*B.seconds/r.width)}
document.addEventListener('pointerdown',e=>{
 const l=e.target.closest('.lanes');if(!l)return;pause();
 if(mode!=='preview'&&D.complete){mode='preview';paintShot()}
 l.setPointerCapture(e.pointerId);scrub(e,l)
});
document.addEventListener('pointermove',e=>{const l=e.target.closest('.lanes');if(l?.hasPointerCapture(e.pointerId))scrub(e,l)});
async function init(){
 L=await req('/api/library');
 const day=params.get('day'),n=Number(params.get('pick')),byIssue=day&&L.episodes.find(x=>x.day===day&&x.number===n);
 const id=byIssue?.id||L.episodes.find(x=>x.id===params.get('id'))?.id||L.episodes.find(x=>x.id===localStorage.getItem('recentFilm'))?.id||L.episodes[0]?.id;
 if(!id){$('#main').innerHTML=empty('镜前工作台','从一个选题开始',btn('create','创建项目','plus','hot'));icons();return}
 await pull(id,true);
 if(day&&!byIssue&&L.dates.includes(day))await newProject(day,n);
 const focus=B.shots.findIndex(s=>s.id===params.get('focus')),linked=asset(params.get('asset'));
 if(focus>=0){sel=focus;cursor=B.shots[sel].start}
 if(linked&&params.get('view')==='flow'){
  flowChoice='asset-'+linked.key;
  if(focus<0&&usage(linked.key).length){sel=usage(linked.key)[0];cursor=B.shots[sel].start}
 }
 if(params.get('map')==='matrix')flowView='matrix';
 if(nav.some(x=>x[0]===params.get('view')))go(params.get('view'));
 if(params.get('seedream')){artEditor(params.get('seedream'),params.get('model'));return}
 if(linked&&params.get('view')==='assets')assetDetail(linked.key);
 const planIndex=B.shots.findIndex(s=>s.id===params.get('inputs'));
 if(planIndex>=0){setFocus(planIndex);showInput(planIndex);return}
 if(asset(params.get('compare')))compareAsset(params.get('compare'));
 if(params.get('proposal')){
  const p=D.proposals.find(x=>x.id===params.get('proposal'));
  if(p)proposal(p.id);else alertMsg('这份草案已处理或过期，请查看本版草案箱。',true)
 }
 const j=B.shots.findIndex(s=>s.id===(params.get('sheet')||params.get('prompt')||params.get('shot')));
 if(j>=0){if(params.has('prompt'))pane='camera';select(j);if(params.has('sheet'))sheet(j)}
}
init().catch(e=>{$('#main').innerHTML=empty('暂时无法打开工作台',esc(e.message),btn('refresh','重新加载','refresh-cw','out'));icons()});
