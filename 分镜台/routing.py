"""One source of truth for planning, human inspection and Ark input ordering."""
from PIL import Image
from pathlib import Path
import json
import binding
import voicebank

KLING45="kling/manual-4.5-preview"  # local handoff label, never a provider API ID
POLICY="seedance-auto-v1"
NAMES={"relay":"尾帧接力","frames":"首尾帧","reference":"全能参考"}
def capacity(model):
    if model.startswith("doubao-seedance-2-0-"):return 9
    if model.startswith("doubao-seedance-2-5-flash-"):return 10
    if model.startswith("doubao-seedance-2-5-"):return 30
    return 0

def recommend(rows):
    visible=[x for x in rows if x["mode"] in ("出镜","屏中")]
    transition=[x for x in rows if x["mode"] in ("匹配","遮幅")]
    if any(x["end"]==x["duration"] for x in transition):
        return "frames","结尾有遮幅或匹配转场，优先固定落幅和下一镜的接点。"
    if transition and not visible:
        return "frames","从遮挡或匹配画面接入，没有需要保持清晰正脸的角色，优先对齐首尾构图。"
    if visible and all(x["end"]<x["duration"] for x in visible):
        return "frames","可辨认的角色在结束前消失，优先保证退出画面和落幅，避免人物留在画面里。"
    if visible:
        return "reference","需要保持"+"、".join(x["name"] for x in visible)+"的外形和服装，同时核对场景与道具。"
    if any(x["default"] for x in rows):
        return "reference","本镜以场景或道具为主，按绑定参考空间布局和物件外形。"
    return "frames","没有适合直接参考的独立图，使用两张接点图。"

def compile_plan(root,shot,assets,settings,prompt):
    from board import require
    limit=capacity(settings["model"])
    pref=shot.get("generation",{})
    require(isinstance(pref,dict) and set(pref)<={"mode","keys"},"生成方案只接受 mode 与 keys")
    mode=pref.get("mode","auto")
    require(mode in ("auto","frames","reference","relay"),"未知生成模式")
    candidates=[]
    for x,a,st in binding.assignments(shot,assets):
        if a["kind"]=="转场" or x["mode"] in binding.HIDDEN:continue
        use=x["mode"] not in ("背身","局部","倒影")
        candidates.append(dict(key=a["key"],name=a["name"],kind=a["kind"],mode=x["mode"],
            state=st["name"],duration=shot["seconds"],end=x["end"],default=use,
            file="frames/"+a["ref"] if a.get("ref") else None,sha=a["sha"]))
    auto,why=recommend(candidates+[dict(mode=x["mode"],end=x["end"],duration=shot["seconds"])
                                  for x in shot["bindings"] if x["mode"] in ("匹配","遮幅")])
    if settings["model"]==KLING45:
        require(mode in ("auto","relay","frames") and not pref.get("keys"),"可灵样片仅支持本地起幅或首尾构图交接，请清空其他参考图")
        role="frames" if mode=="frames" else "relay"
        return dict(mode=role,label=NAMES[role],policy=mode,auto="relay",reason="可灵手动样片，起幅和落幅仅作审片构图指南。",custom=False,limit=0,count=2 if role=="frames" else 1,issues=[],candidates=[]),prompt
    if not limit:
        auto="frames";why="当前模型未启用 Seedance 多图参考，沿用首尾帧。"
    require(mode!="relay" or limit,"尾帧接力请使用 Seedance 2.0 或 2.5 系列")
    choice=auto if mode=="auto" or not limit else mode
    keys=pref.get("keys")
    if keys is not None:
        require(isinstance(keys,list) and all(isinstance(k,str) for k in keys)
                and len(keys)==len(set(keys)) and set(keys)<={c["key"] for c in candidates},
                "参考图须来自本镜可见资产，变更绑定后请重选")
    if choice=="relay":
        why="仅需起幅。上一镜原始尾帧承接动作，按文字结束；可另绑需要保持一致的资产。"
        if keys is None:keys=[]
    pins=1 if choice=="relay" else 2
    selected=[]
    for c in candidates:
        c["selected"]=choice in ("reference","relay") and (c["default"] if keys is None else c["key"] in keys)
        if c["selected"]:
            c["number"]=len(selected)+pins+1
            selected.append(c)
        else:
            c["excluded"]="首尾帧模式只发两图" if choice=="frames" else "手动排除" if keys is not None else "避免局部、背身或倒影误露正脸"
    issues=[]
    if choice in ("reference","relay"):
        if choice=="reference" and not selected:issues.append("请至少选择一项参考资产，或切换首尾帧")
        if len(selected)+pins>limit:issues.append(f"共 {len(selected)+pins} 张，模型上限 {limit} 张，请减少参考图")
        for c in selected:
            if not c["sha"]:issues.append(c["name"]+" 缺少参考图");continue
            try:
                p=root/c["file"]
                with Image.open(p) as im:
                    w,h=im.size
                    if (im.format!="PNG" or not 300<=min(w,h)<=max(w,h)<=6000 or not .4<=w/h<=2.5 or
                        not 0<p.stat().st_size<22_000_000):raise ValueError()
                    im.verify()
            except (OSError,ValueError,SyntaxError):issues.append(c["name"]+" 需符合尺寸要求的有效 PNG")
        refs="，".join("图片"+str(c["number"])+"参考"+c["name"]+"（"+c["mode"]+"）" for c in selected)
        opening="以图片1为起始画面，延续动作，按文字落幅。" if choice=="relay" else "以图片1为起始画面，图片2为结束画面。"
        prompt="【图片分工】"+opening+(refs+"。只取对应外观与布局，不复刻设定图排版或增加人物。" if refs else "")+"\n"+prompt
        if len(prompt)>=1500:issues.append("加入图片指引后生成词达到 1500 字，请精简说明")
    return dict(mode=choice,label=NAMES[choice],policy=mode,auto=auto,reason=why,custom=keys is not None,
                limit=limit,count=len(selected)+pins,issues=issues,candidates=candidates),prompt

def relay(s):
    return s.get("inputPlan",{}).get("mode")=="relay"

def required_frames(b):
    return [0]+[i+1 for i,s in enumerate(b["shots"]) if not relay(s)] if b["shots"] else []

def settings_for(b,s):
    cfg=dict(b["settings"])
    if cfg["ratio"]=="adaptive" and (s.get("inputPlan",{}).get("mode")=="reference" or (relay(s) and files_for(s))):cfg["ratio"]="9:16"
    return cfg

def files_for(s):
    return [x for x in s.get("inputPlan",{}).get("candidates",[]) if x["selected"]]

def roles(s):
    if relay(s):return ["reference_image"]*(1+len(files_for(s))) if files_for(s) else ["first_frame"]
    return ["reference_image"]*(len(files_for(s))+2) if s.get("inputPlan",{}).get("mode")=="reference" else ["first_frame","last_frame"]

def describe(root,b,prod,i,review):
    """Guide frames are previews only. Use a provisional tail only within an explicitly authorized batch."""
    from board import fingerprint,digest
    from workflow import endpoint
    s=b["shots"][i];plan=s.get("inputPlan",{})
    info=endpoint(b,prod,i)
    images=[]
    for j,(r,x) in enumerate(zip(roles(s),[info["first"],*([info["last"]] if info["last"] else []),*files_for(s)],strict=True),1):
        src=x.get("source")
        name=("等待上镜验收" if src=="waiting_for_tail" else "上镜实片尾帧" if src=="approved_tail" else "上镜候选实片尾帧" if src=="candidate_tail" else "起始画面") if j==1 else "目标尾图" if j==2 and not relay(s) else x["name"]
        images.append(dict(number=j,role=r,name=name,key=x.get("key",x.get("guide")),sha=x["sha"],file=x["file"],
                           preview=x["file"] or x.get("guideFile"),source=src or ("asset" if j>2 or relay(s) else "target")))
    issues=list(plan.get("issues",[]));size=0
    for x in images:
        if not x["file"] or not x["sha"]:
            if x["source"]!="waiting_for_tail" and x["number"]<=2:issues.append("缺少"+x["name"])
            continue
        p=root/x["file"]
        if not p.is_file() or (x["source"] in ("approved_tail","candidate_tail") and digest(p)!=x["sha"]):
            issues.append(x["name"]+" 已变更或缺失");continue
        size+=4*((p.stat().st_size+2)//3)
    cfg=settings_for(b,s)
    prompt,audio,extracts=voicebank.apply(b,i,prod,root,images,cfg,issues)
    content=[dict(type="text",text=prompt)]+[dict(type="image_url",role=x["role"],image_url=dict(url="data:image/png;base64,")) for x in images]
    for x in audio:
        if x.get("file") and (root/x["file"]).is_file():size+=4*(((root/x["file"]).stat().st_size+2)//3)
        content.append(dict(type="audio_url",role="reference_audio",audio_url=dict(url="data:audio/wav;base64,")))
    size+=len(json.dumps(dict(**cfg,duration=s["seconds"],content=content)).encode())
    if size>=64_000_000:issues.append("请求体达到 64 MB，请减少或压缩图片")
    ready=not issues and all(x["file"] and x["sha"] for x in images) and all(x.get("file") and x.get("sha") for x in audio)
    payload=dict(version=b["version"],shot=s["id"],settings=cfg,duration=s["seconds"],prompt=prompt,
                 images=images,review=review,attempt=len(prod.get("history",[])))
    if audio:payload["audio"]=audio
    if extracts:payload["extracts"]=extracts
    mode="reference" if audio else plan.get("mode","frames")
    return dict(mode=mode,label=NAMES[mode],images=images,prompt=prompt,audio=audio,extracts=extracts,
                issues=issues,ready=ready,settings=cfg,bytes=size if ready else None,
                inputHash=fingerprint(payload) if ready else None)

def plan_text(s):
    p=s.get("inputPlan")
    if not p:return ""
    return (p["label"]+" · "+str(p["count"])+" 张　"+("自动选择" if p["policy"]=="auto" else "手动指定")+
            "　自动建议"+NAMES[p["auto"]] +"。"+p["reason"]+"\n\n"+
            ("图片1、2是起止构图参考，模型可能偏离指定画面。" if p["mode"]=="reference" else "只传起幅和选中的参考图，文字指定落幅。" if relay(s) else "首尾帧分别使用 first_frame 和 last_frame。")+
            "".join("\n\n图片"+str(c["number"])+"　["+c["name"]+"]("+str(c["file"])+") · "+c["state"] for c in files_for(s)))
