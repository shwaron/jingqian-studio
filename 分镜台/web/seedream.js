"use strict";
function artButton(k=''){
 if(!D.art||!Object.keys(D.art.targets).length)return '';
 return btn('art:'+k,'Seedream 生图','sparkles','out',!!D.busy)
}
function artSource(sha){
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
 ${!L.ark?'<p class="warn">未检测到 ARK_API_KEY。可以预览，配置后重启工作台才可付费生成。</p>':''}`,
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
