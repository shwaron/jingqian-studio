"""One source of truth for planning, human inspection and Ark input ordering."""
from PIL import Image
from pathlib import Path
import json
import binding

POLICY="seedance-auto-v1"
NAMES={"frames":"首尾帧","reference":"全能参考"}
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
    require(mode in ("auto","frames","reference"),"未知生成模式")
    candidates=[]
    for x,a,st in binding.assignments(shot,assets):
        if a["kind"]=="转场" or x["mode"] in binding.HIDDEN:continue
        use=x["mode"] not in ("背身","局部","倒影")
        candidates.append(dict(key=a["key"],name=a["name"],kind=a["kind"],mode=x["mode"],
            state=st["name"],duration=shot["seconds"],end=x["end"],default=use,
            file="frames/"+a["ref"] if a.get("ref") else None,sha=a["sha"]))
    auto,why=recommend(candidates+[dict(mode=x["mode"],end=x["end"],duration=shot["seconds"])
                                  for x in shot["bindings"] if x["mode"] in ("匹配","遮幅")])
    if not limit:
        auto="frames";why="当前模型未启用 Seedance 多图参考，沿用首尾帧。"
    choice=auto if mode=="auto" or not limit else mode
    keys=pref.get("keys")
    if keys is not None:
        require(isinstance(keys,list) and all(isinstance(k,str) for k in keys)
                and len(keys)==len(set(keys)) and set(keys)<={c["key"] for c in candidates},
                "参考图须来自本镜可见资产，变更绑定后请重选")
    selected=[]
    for c in candidates:
        c["selected"]=choice=="reference" and (c["default"] if keys is None else c["key"] in keys)
        if c["selected"]:
            c["number"]=len(selected)+3
            selected.append(c)
        else:
            c["excluded"]="首尾帧模式只发两图" if choice=="frames" else "手动排除" if keys is not None else "避免局部、背身或倒影误露正脸"
    issues=[]
    if choice=="reference":
        if not selected:issues.append("请至少选择一项参考资产，或切换首尾帧")
        if len(selected)+2>limit:issues.append(f"共 {len(selected)+2} 张，模型上限 {limit} 张，请减少参考图")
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
        prompt="【图片分工】以图片1为起始画面，图片2为结束画面。"+refs+"。只取对应外观与布局，不复刻设定图排版或增加人物。\n"+prompt
        if len(prompt)>=1500:issues.append("加入图片指引后生成词达到 1500 字，请精简说明")
    return dict(mode=choice,label=NAMES[choice],policy=mode,auto=auto,reason=why,custom=keys is not None,
                limit=limit,count=len(selected)+2,issues=issues,candidates=candidates),prompt

def settings_for(b,s):
    cfg=dict(b["settings"])
    if s.get("inputPlan",{}).get("mode")=="reference":cfg["ratio"]="9:16"
    return cfg

def files_for(s):
    return [x for x in s.get("inputPlan",{}).get("candidates",[]) if x["selected"]]

def roles(s):
    return ["reference_image"]*(len(files_for(s))+2) if s.get("inputPlan",{}).get("mode")=="reference" else ["first_frame","last_frame"]

def describe(root,b,prod,i,review):
    """Guide frames are previews only. Pin the actual input to the last accepted take."""
    from board import fingerprint,digest
    from workflow import endpoint
    s=b["shots"][i];plan=s.get("inputPlan",{})
    info=endpoint(b,prod,i)
    images=[]
    for j,(r,x) in enumerate(zip(roles(s),[info["first"],info["last"],*files_for(s)],strict=True),1):
        src=x.get("source")
        name=("等待上镜验收" if src=="waiting_for_tail" else "上镜实片尾帧" if src=="approved_tail" else "起始画面") if j==1 else "目标尾图" if j==2 else x["name"]
        images.append(dict(number=j,role=r,name=name,key=x.get("key",x.get("guide")),sha=x["sha"],file=x["file"],
                           preview=x["file"] or x.get("guideFile"),source=src or ("asset" if j>2 else "target")))
    issues=list(plan.get("issues",[]));size=0
    for x in images:
        if not x["file"] or not x["sha"]:
            if x["source"]!="waiting_for_tail" and x["number"]<=2:issues.append("缺少"+x["name"])
            continue
        p=root/x["file"]
        if not p.is_file() or (x["source"]=="approved_tail" and digest(p)!=x["sha"]):
            issues.append(x["name"]+" 已变更或缺失");continue
        size+=4*((p.stat().st_size+2)//3)
    cfg=settings_for(b,s)
    content=[dict(type="text",text=s["prompt"])]+[dict(type="image_url",role=x["role"],image_url=dict(url="data:image/png;base64,")) for x in images]
    size+=len(json.dumps(dict(**cfg,duration=s["seconds"],content=content)).encode())
    if size>=64_000_000:issues.append("请求体达到 64 MB，请减少或压缩图片")
    ready=not issues and all(x["file"] and x["sha"] for x in images)
    payload=dict(version=b["version"],shot=s["id"],settings=cfg,duration=s["seconds"],prompt=s["prompt"],
                 images=images,review=review,attempt=len(prod.get("history",[])))
    return dict(mode=plan.get("mode","frames"),label=plan.get("label","首尾帧"),images=images,
                issues=issues,ready=ready,settings=cfg,bytes=size if ready else None,
                inputHash=fingerprint(payload) if ready else None)

def plan_text(s):
    p=s.get("inputPlan")
    if not p:return ""
    return (p["label"]+" · "+str(p["count"])+" 张　"+("自动选择" if p["policy"]=="auto" else "手动指定")+
            "　自动建议"+NAMES[p["auto"]] +"。"+p["reason"]+"\n\n"+
            ("图片1、2是起止构图参考，模型可能偏离指定画面。" if p["mode"]=="reference" else "首尾帧分别使用 first_frame 和 last_frame。")+
            "".join("\n\n图片"+str(c["number"])+"　["+c["name"]+"]("+str(c["file"])+") · "+c["state"] for c in files_for(s)))
