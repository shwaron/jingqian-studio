'use strict';
// Timed acting notes stay separate from the exact text sent to the video model.
const sec=n=>n.toFixed(2);
const cueStart=(s,j)=>j?s.direction.beats[j-1].end:0;
const activeCue=(s,t)=>{
 const beats=s.direction?.beats||[];
 const i=beats.findIndex(c=>t<c.end-1e-6);
 return i<0?beats.length-1:i
};
function lines(s){
 return (s.lines||[]).map(([a,b,t],i)=>{
  const v=s.direction?.voices?.[i];
  return `<div class="dialogue"><small>${sec(a)}–${sec(b)}s${v?'　'+esc(v.speaker)+' · '+esc(v.kind):''}</small><p>${esc(t)}</p>${v?'<div class="reading">'+esc(v.read)+'</div>':''}</div>`
 }).join('')
}
function cueList(s,interactive=false,resolveName=nameOf){
 if(!s.direction)return '';
 return `<div class="cueList">${s.direction.beats.map((c,j)=>{
  const range=sec(cueStart(s,j))+'–'+sec(c.end)+'s';
  const contents=`<span class="cueHead"><b>${esc(c.label)}</b><time>${range}</time></span>${c.subjects?.length?'<span class="cueSubject">'+esc(c.subjects.map(resolveName).join(' · '))+'</span>':''}${[['神态',c.expression],['动作',c.action],['摄影',c.camera]].map(([k,v])=>`<span class="cueLine"><span>${k}</span><span>${esc(v)}</span></span>`).join('')}`;
  if(!interactive)return `<div class="cue">${contents}</div>`;
  return `<button class="cue" data-beat="${j}" data-a="cue:${j}" title="在静帧预演中定位到 ${range}">${contents}</button>`
 }).join('')}</div>`
}
function shotPlan(s){
 const d=s.direction;
 if(!d)return `<div class="hint">本版未细分表演。编辑镜头可补写神态、动作和摄影。</div>`;
 return `<div class="actingArc"><div class="spread"><small>表演变化</small>${btn('sheet','导演详单','notebook-pen','text')}</div><p>${esc(d.arc)}</p></div>
 <div class="lines"><div class="spread"><h4>神态与动作</h4><small>点选定位 · 本镜 ${s.seconds} 秒</small></div>
 <div class="cueRail">${d.beats.map((b,j)=>`<button data-a="cue:${j}" data-beat="${j}" title="${esc(b.label)} · ${sec(cueStart(s,j))} 秒" aria-label="${esc(b.label)}，跳至第 ${sec(cueStart(s,j))} 秒">${z(j+1)}</button>`).join('')}</div>
 ${cueList(s,true)}</div>`
}
function cueTime(s,t,reveal=false){
 const j=activeCue(s,t);
 if(j<0)return;
 const el=$('.inspector .cue[data-beat="'+j+'"]');
 const live=$('.attach [data-live]');
 if(live&&live.dataset.index!==String(j)){live.dataset.index=String(j);live.textContent=z(j+1)+' · '+s.direction.beats[j].label}
 if(!el||(!reveal&&el.getAttribute('aria-current')==='true'))return;
 $$('.inspector [data-beat]').forEach(b=>b.setAttribute('aria-current',String(+b.dataset.beat===j)));
 if((reveal||playing)&&innerWidth>700){
  const box=$('.inspector .scroll'),br=box.getBoundingClientRect(),r=el.getBoundingClientRect();
  if(r.top<br.top||r.bottom>br.bottom||reveal)box.scrollTop+=r.top-br.top-54
 }
}
function locateCue(j){
 pause();const s=B.shots[sel];cursor=s.start+cueStart(s,j);
 const box=$('.inspector .scroll'),pos=box.scrollTop;
 if(mode!=='preview'&&D.complete){mode='preview';paintShot();$('.inspector .scroll').scrollTop=pos}
 else paintTime();
 cueTime(s,cursor-s.start,true);
 if(innerWidth<=700)$('.cue[aria-current="true"]')?.scrollIntoView({block:'nearest'})
}
function promptView(s,i){
 const d=s.direction;
 const timing=B.settings.model.startsWith('doubao-seedance-2-5-')?'整秒时间段':'动作先后顺序';
 return `<div class="lines">
 <div class="spread"><h4>视频提示词 <small>${D.inputs[i].prompt.length} 字符</small></h4>${btn('copy:prompt','复制全文','copy','text')}</div>
 <small>${esc(model().name)} · ${s.seconds} 秒 · ${D.inputs[i].label} · ${soundLabel()}</small>
 <pre class="videoPrompt">${esc(D.inputs[i].prompt)}</pre></div>
 <div class="hint">${B.settings.generate_audio?(usingKling()?'可灵':'Seedance')+' 同步生成角色原声和环境音。试听时逐句核对台词、声线和口型。':d?'按'+timing+'描述动作。只把需要对口型的台词放入生成词，旁白、对白录音和数字由后期添加。':'旧版分镜使用原始提示词。'}${i?'图片 1 使用上一镜实际尾帧，批量生成时先接力再人工验收。':'从 K00 起拍。'}</div>`
}
function staging(s){
 const d=s.direction;
 const kv=(k,v)=>v?`<div><small>${k}</small><p>${esc(v)}</p></div>`:'';
 return `<div class="lines">${kv('导演意图',s.intent)}${kv('潜台词',d?.subtext)}${kv('机位与调度',[s.scale,s.lens,s.movement].filter(Boolean).join(' · ')+'　'+s.motion)}${kv('构图与站位',d?.blocking)}${kv('光线与环境',d?.light)}${kv('起幅',s.entry)}${kv('落幅',s.exit)}${kv('接戏',d?.continuity)}${kv('验收要点',s.check)}</div>`
}
function sheet(i){
 const s=B.shots[i],d=s.direction;
 if(i!==sel||page!=='board')select(i);
 const visual=`<div class="sheetFrames">${[linkFrame(i),frame(i+1)].map((src,n)=>`<figure>${img(src,key(i+n))}<figcaption>${n?'目标尾帧 '+key(i+1):i&&i<=done()?'实际首帧 '+sid(i-1):'计划首帧 '+key(i)}</figcaption></figure>`).join('')}</div>`;
 modal('导演详单　'+s.id+' · '+s.name+'　'+s.seconds+' 秒',
 `<div class="cueSheet"><div class="stack">${visual}${planSummary(i,true)}<div class="lines"><div class="spread"><h4>镜内角色、场景与道具</h4>${btn('focus:'+i,'工作流','workflow','text')}</div>${shotBoundList(s,i)}</div>${staging(s)}</div>
 <div class="stack"><div class="lines"><small>${esc(s.scene)}　·　全片 ${tc(s.start)} – ${tc(s.start+s.seconds)}</small><h3>${esc(d?.arc||s.action)}</h3></div>
 ${d?'<div class="lines"><div class="spread"><h4>神态、动作与摄影</h4><small>本镜相对时间</small></div>'+cueList(s)+'</div>':''}
 <div class="lines"><h4>台词与声音</h4>${lines(s)||'<small>本镜无对白</small>'}<p>${esc(s.sound)}</p>${s.beat?'<small>'+esc(s.beat)+'</small>':''}</div>
 <details class="sheetPrompt"><summary>查看实际视频提示词 · ${D.inputs[i].prompt.length} 字符</summary>${promptView(s,i)}</details></div></div>`,
 btn('sheet:'+(i-1),'上一镜','chevron-left','sm',!i)+btn('sheet:'+(i+1),'下一镜','chevron-right','sm',i===B.shots.length-1)+
 btn('shotEdit:'+i,'编辑镜头','pencil','out right')+btn('copy:prompt','复制提示词','copy','hot'),'wide sheetDialog')
}

const actingFields=[['arc','表演变化',2],['subtext','潜台词 · 只供导演审核',2],['blocking','构图、人物站位与视线',3],['light','光线、颜色与环境运动',3],['continuity','接戏与连续性',3]];
function cueEdit(c,s){
 return `<div class="cueEdit lines">
 <div class="cueEditHead"><label>动作段落<input data-key="label" value="${esc(c.label)}" placeholder="如：等回答"></label><label>结束秒<input data-key="end" value="${c.end}" data-original="${c.end}" type="number" min=".01" step=".01"></label>
 ${icon('splitCue','list-plus','拆分此段，在后面插入一段')}${icon('delCue','minus','移除本段')}</div>
 ${s?.bindings?'<div class="row wrap"><small>动作主体</small>'+s.bindings.filter(x=>!['仅声音','仅提及'].includes(x.mode)).map(x=>btnSubject(x,c)).join('')+'</div>':''}
 ${[['expression','神态与视线','写眼神、嘴角、呼吸。背影可写颈肩变化。'],['action','动作与受力','谁先动、如何用力、在哪停住'],['camera','运镜与对焦','机位、焦点、跟随或停顿']].map(([k,label,hint])=>`<label>${label}<textarea data-key="${k}" rows="2" placeholder="${hint}">${esc(c[k])}</textarea></label>`).join('')}</div>`
}
function btnSubject(x,c){
 return `<label class="pickActor"><input type="checkbox" value="${x.key}" ${c.subjects?.includes(x.key)?'checked':''}>${esc(nameOf(x.key))}</label>`
}
function planEdit(s){
 const d=s.direction;
 return `<div class="planEdit lines">
 ${d?'<h4>表演设计</h4>':'<label class="row"><input id="enablePlan" type="checkbox">为本镜编写神态、动作与摄影</label>'}
 <details id="editActing" ${d?'open':''}><summary>分段表演、光影与接戏</summary>
 <div class="lines padtop"><div class="half">${actingFields.map(([k,t,r])=>field('dir-'+k,t,d?.[k]||'',r)).join('')}</div>
 <div class="spread wrap"><h4>表演分段</h4><small>从 0 秒连续到本镜结束。点击 ＋ 拆分该段。</small></div>
 <div class="lines" id="edit-cues">${(d?.beats||[{label:'起幅至落幅',end:s.seconds}]).map(c=>cueEdit(c,s)).join('')}</div>
 </div></details></div>`
}
function editBeats(trigger,split){
 const row=trigger.closest('.cueEdit'),prev=row.previousElementSibling,next=row.nextElementSibling;
 const endpoint=r=>r.querySelector('[data-key=end]');
 const rows=$$('.cueEdit'),end=endpoint(row),n=+end.value;
 if(!split){
  if(rows.length<2)throw Error('至少保留一段表演');
  if(!next){endpoint(prev).value=end.value;endpoint(prev).dataset.original=end.dataset.original}
  return row.remove()
 }
 if(rows.length>=12)throw Error('每镜至多 12 段');
 const a=prev?+endpoint(prev).value:0,mid=Math.round((a+n)*50)/100;
 if(!Number.isFinite(mid)||mid<=a||mid>=n)throw Error('请先调整本段结束秒数');
 row.insertAdjacentHTML('afterend',cueEdit({end:n,subjects:Array.from(row.querySelectorAll('.pickActor input:checked'),el=>el.value)},B.shots[+$('#edit-lines').dataset.shot]));
 endpoint(row.nextElementSibling).dataset.original=end.dataset.original;
 end.value=mid;end.dataset.original=mid;
 icons();row.nextElementSibling.querySelector('input').focus()
}
function lineEditor(a=0,z=1,t='',v={},s){
 const roles=s?.bindings?s.refs.map(asset).filter(a=>a.kind==='角色'):null;
 const actor=roles?'<select data-key="actor" aria-label="说话角色" data-name="'+esc(v.speaker)+'"><option value="">选择角色</option>'+chooseOptions(roles,v.actor,a=>a.name+(a.key===v.actor&&a.name!==v.speaker?' · '+v.speaker:''),a=>a.key)+'</select>':null;
 return `<div class="dialogueEdit">
 <input type="number" step=".01" min="0" value="${a}" aria-label="台词入点"><input type="number" step=".01" min="0" value="${z}" aria-label="台词出点"><input value="${esc(t)}" aria-label="台词内容" placeholder="输入台词">${icon('delLine','minus','删除对白')}
 <div class="voiceEdit">${actor||'<input data-key="speaker" value="'+esc(v.speaker)+'" aria-label="说话者" placeholder="角色">'}
 <select data-key="kind" aria-label="口型方式">${['画外','口型','独白','背身'].map(k=>`<option ${v.kind===k?'selected':''}>${k}</option>`).join('')}</select>
 <input data-key="read" value="${esc(v.read)}" aria-label="语气与停顿" placeholder="语气、重音与停顿"></div></div>`
}
function saveDirection(s,scaled){
 if($('#enablePlan')&&!$('#enablePlan').checked)return;
 const data=row=>Object.fromEntries(Array.from(row.querySelectorAll('[data-key]'),el=>[el.dataset.key,el.value.trim()]));
 const beats=$$('.cueEdit').map(row=>{
  const c=data(row),original=+row.querySelector('[data-key=end]').dataset.original;
  if(s.bindings)c.subjects=Array.from(row.querySelectorAll('.pickActor input:checked'),el=>el.value);
  c.end=+c.end===original?scaled(+c.end):+c.end;return c
 });
 s.direction={...s.direction,...Object.fromEntries(actingFields.map(([k])=>[k,val('dir-'+k)])),beats,voices:$$('.voiceEdit').map(row=>{
  const v=data(row);
  if(s.bindings){const a=asset(v.actor),label=row.querySelector('[data-key=actor]').dataset.name;if(!a)throw Error('请选择说话角色');v.speaker=[a.name,...a.profile.aliases].includes(label)?label:a.name}
  return v
 })}
}
document.addEventListener('change',e=>{
 if(e.target.id==='enablePlan')$('#editActing').open=e.target.checked
});

function markCue(note,s,t){
 const j=activeCue(s,t);
 if(!note||j<0)return;
 const c=s.direction.beats[j],mark=`【${sec(cueStart(s,j))}–${sec(c.end)} 秒 · ${c.label}】`;
 const current=note.value.trimEnd();
 const text=current.endsWith(mark)?current:current+(current?'\n':'')+mark;
 if(note.maxLength>0&&text.length>note.maxLength)throw Error('请先精简当前意见');
 note.value=text;note.dispatchEvent(new Event('input',{bubbles:true}));
 note.focus();note.setSelectionRange(text.length,text.length)
}
// Compare the director's plan with a local candidate. This is a viewing aid, never an automatic verdict.
function takePlan(s,i,current){
 if(!s.direction)return '';
 return `<section class="lines takePlan"><div class="spread"><h4>对照表演计划</h4>${current?btn('noteTake:'+i,'本段批注','message-square-plus','text'):''}</div>
 <div class="row wrap">${s.direction.beats.map((c,j)=>btn('takeBeat:'+i+':'+j,z(j+1)+' '+c.label,'','sm out',false,sec(cueStart(s,j))+' 秒')).join('')}</div>
 <div class="takeCue"></div><small>时间按计划标记，表演与口型请以实片为准。</small></section>`
}
function watchTake(s){
 const player=$('#modal video'),output=$('.takeCue');if(!output||!player)return;
 const steps=$$('.takePlan button[data-a^="takeBeat:"]');
 const render=()=>{
  const j=activeCue(s,player.currentTime);
  if(j<0||output.dataset.index===String(j))return;
  output.dataset.index=String(j);
  steps.forEach((btn,k)=>btn.setAttribute('aria-current',String(j===k)));
  const c=s.direction.beats[j],a=cueStart(s,j);
  const voices=(s.lines||[]).flatMap(([l,r,t],k)=>{
   if(l>=c.end||r<=a)return [];
   const v=s.direction.voices[k];
   return [`<div class="reading">${esc(v.speaker)} · ${esc(v.kind)}　${esc(t)}</div>`]
  }).join('');
  output.innerHTML=`<div class="cue"><span class="cueHead"><b>${esc(c.label)}</b><time>${sec(a)}–${sec(c.end)}s</time></span>
  <span>${esc(c.expression)}${esc(c.action)}</span><span class="green">${esc(c.camera)}</span>${voices}</div>`
 };
 player.addEventListener('timeupdate',render);player.addEventListener('seeked',render);render()
}
