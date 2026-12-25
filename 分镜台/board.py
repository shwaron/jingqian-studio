"""Project files, immutable review snapshots and local render of the storyboard."""
import hashlib
import json
import os
import re
import time
from threading import RLock
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
from PIL import Image
import performance
import binding
import routing

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"
DEFAULT = "demo"
KLING = "kling/kling-v3-video-generation"
SETTINGS = dict(model="doubao-seedance-2-0-260128", resolution="720p", ratio="adaptive",
                return_last_frame=True, generate_audio=False)
def require(ok, reason):
    if not ok:
        raise ValueError(reason)

def check_shape(settings,w,h,name):
    landscape=settings.get("ratio")=="16:9"
    ratio=16/9 if landscape else 9/16
    require(abs(w/h-ratio)<.012 and min(w,h)>=300 and max(w,h)<=4096,
            f"{name} 应是"+("横屏 16:9" if landscape else "竖屏 9:16")+" PNG")

_json_io=RLock()
def read(file):
    for attempt in range(9):
        try:
            with _json_io:
                payload=file.read_text(encoding="utf-8-sig")
            return json.loads(payload)
        except PermissionError:
            if attempt==8:raise
            time.sleep(.02*(attempt+1))

def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

def fingerprint(value):
    return hashlib.sha256(encode(value)).hexdigest()

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()

def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    data = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    tmp.write_text(data, encoding="utf-8")
    # Windows may briefly hold the destination open while the UI reads a job.
    for attempt in range(9):
        try:
            with _json_io:tmp.replace(path)
            return
        except PermissionError:
            if attempt==8:raise
            time.sleep(.02*(attempt+1))

def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")

def stamp():
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f") + "-" + uuid4().hex[:7]

def project(name=DEFAULT):
    require(re.fullmatch(r"[A-Za-z0-9_-]{1,60}",name), "项目名只使用字母、数字、横线或下划线")
    p=(PROJECTS/name).resolve()
    require(p.parent == PROJECTS.resolve(), "项目路径无效")
    return p

@contextmanager
def lock(root):
    # Kernel releases this on process exit, even when the network request was interrupted.
    with (root / ".lock").open("a+b") as token:
        token.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(token.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(token.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ValueError("本项目正在更新，稍后再试。")
        yield

def brief(root,day,pick):
    require(re.fullmatch(r"\d\d\d\d-\d\d-\d\d", day), "日期格式示例 2026-12-17")
    require(not root.exists() or not any((root/name).exists() for name in ("brief.json","story.json")), "请用新项目名，避免改写已有项目")
    archive=ROOT.parent/"选题中心"/"archive"/f"{day}.json"
    issue=read(archive)
    require(1<=pick<=len(issue["cards"]), "无此选题")
    (root/"frames").mkdir(parents=True, exist_ok=True)
    put(root/"brief.json",dict(day=day, number=pick, card=issue["cards"][pick-1]))

def board(root,partial=False,data=None):
    if data is None:data=read(root/"story.json")
    require(isinstance(data,dict) and isinstance(data.get("settings",{}),dict),"剧本须为工作台 JSON 对象")
    require(isinstance(data.get("shots"),list) and isinstance(data.get("assets",[]),list),"镜头与资产须为列表")
    require(all(isinstance(data.get(x),str) and data[x].strip() for x in ("title","idea","look")),
            "请补齐片名、故事与视觉设定")
    require(len(data["title"])<=120 and len(data["idea"])<=10000 and len(data["look"])<=1200,"片名、故事或风格设定太长")
    cfg={**SETTINGS,**data.get("settings",{})}
    require(set(cfg)==set(SETTINGS) and cfg["ratio"] in ("adaptive","9:16","16:9") and cfg["return_last_frame"] is True
            and type(cfg["generate_audio"]) is bool and cfg["resolution"] in ("480p","720p","1080p"), "请核对模型参数")
    require(cfg["model"] in (KLING,routing.KLING45) or re.fullmatch(r"(doubao-seedance-2-[05](-fast|-flash|-mini)?-\d{6}|ep-[\w-]+)",cfg["model"]),"请核对生成模型 ID")
    require(cfg["model"]!=routing.KLING45 or (cfg["resolution"]=="480p" and cfg["generate_audio"]),"可灵 4.5 样片使用 480p 原声")
    require(cfg["model"]!=KLING or not cfg["generate_audio"],"可灵手动模式请使用无声设置")
    require(cfg["ratio"]!="16:9" or not cfg["model"].startswith("kling/"),"此可灵工作流仅适用于竖屏项目")
    require(cfg["model"]!=KLING or cfg["resolution"] in ("720p","1080p"),"可灵 3.0 请选择 720p 或 1080p")
    require(cfg["resolution"]!="1080p" or not any(x in cfg["model"] for x in ("mini","fast","flash")), "此模型不支持 1080p")
    require(data.get("title") and data.get("look") and (data.get("shots") or partial),"分镜缺少片名、画风或镜头")
    require(len(data["shots"])<=60,"单集最多 60 镜")
    frames=[]
    for i in range(len(data["shots"])+1 if data["shots"] else 0):
        file=root/"frames"/f"K{i:02}.png"
        prior=data["shots"][i-1] if i else None
        optional=(isinstance(prior,dict) and data.get("routing") and "bindings" in prior
                  and isinstance(prior.get("generation",{}),dict) and
                  (prior.get("generation",{}).get("mode")=="relay" or
                   cfg["model"]==routing.KLING45 and prior.get("generation",{}).get("mode","auto")=="auto"))
        if not file.exists() and (partial or optional):
            frames.append(dict(file="frames/"+file.name,sha=None))
            continue
        require(file.is_file() and file.stat().st_size<22_000_000, f"缺少有效的 {file.name} 或图片过大")
        with Image.open(file) as im:
            w,h=im.size
            require(im.format=="PNG",f"{file.name} 应是 PNG")
            check_shape(cfg,w,h,file.name)
            im.verify()
        frames.append(dict(file="frames/"+file.name,sha=digest(file),width=w,height=h))
    start=0
    plans=[]
    require(data.get("routing",routing.POLICY)==routing.POLICY,"未知工作流版本")
    assets={}
    for asset in data.get("assets",[]):
        require(isinstance(asset,dict) and all(isinstance(asset.get(x),str) and asset[x].strip()
                for x in ("key","kind","name","note")),"资产需要编号、分类、名称与说明")
        key=asset["key"]
        require(re.fullmatch("[A-Za-z0-9_-]{1,36}",key) and key not in assets and not re.fullmatch("K[0-9]{2}",key),
                "无效或重复的素材编号，K 加两位数字预留给关键帧")
        ref=asset.get("ref","")
        require(not ref or re.fullmatch(r"[A-Za-z0-9_-]+\.png",ref),"素材必须在 frames 内")
        f=root/"frames"/ref
        assets[key]=dict(asset,sha=digest(f) if f.is_file() else None)
    binding.profiles(assets)
    for i,shot in enumerate(data["shots"]):
        require(isinstance(shot,dict) and not {"id","prompt","start","inputPlan"}.intersection(shot),
                "请导入 story.json，镜号、开始时间和生成词由工作台计算")
        require(all(isinstance(shot.get(k,""),str) for k in ("scene","intent","scale","lens","movement","cut","beat")),
                f"镜头 {i+1} 的运镜与场景描述须是文字")
        require(all(isinstance(shot.get(k,[]),list) for k in ("refs","lines","marks")),f"镜头 {i+1} 的资产、对白和数字层格式有误")
        require(isinstance(shot["seconds"],int) and 4<=shot["seconds"]<=15, "单镜时长需在 4 至 15 秒之间")
        require("switch" not in shot or (isinstance(shot["switch"],(int,float)) and 0<shot["switch"]<shot["seconds"]),
                f"镜头 {i+1} 的预演切点需要在镜头内")
        require(all(isinstance(shot.get(k),str) and shot[k].strip() for k in
                ("name","action","entry","exit","sound","motion","check")),f"镜头 {i+1} 信息不完整")
        require(all(isinstance(k,str) and k in assets for k in shot.get("refs",[])),"分镜引用了未知资产")
        for line in shot.get("lines",[]):
            require(isinstance(line,list) and len(line)==3 and isinstance(line[2],str)
                    and all(type(t) in (int,float) for t in line[:2])
                    and 0<=line[0]<line[1]<=shot["seconds"] and line[2].strip(), "台词格式有误或时间超出单镜范围")
        for mark in shot.get("marks",[]):
            require(isinstance(mark,list) and len(mark)==5 and all(type(mark[i]) in (int,float) for i in (0,1,3,4))
                    and 0<=mark[0]<mark[1]<=shot["seconds"] and str(mark[2]).isdigit()
                    and 0<=mark[3]<=720 and 0<=mark[4]<=1280,"数字图层参数错误")
        performance.validate(shot,f"S{i+1:02}")
        if "multiShot" in (shot.get("direction") or {}):
            require(type(shot["direction"]["multiShot"]) is bool and
                    (not shot["direction"]["multiShot"] or not cfg["model"].startswith("kling/")),
                    "multiShot 只在 Seedance 多镜段启用，取布尔值")
        binding.validate(shot,assets,f"S{i+1:02}")
        if shot.get("direction"):
            prompt=performance.to_prompt(shot,data["look"],cfg["model"],cfg["generate_audio"])
        else:
            # Keep older revisions byte-identical so existing approvals and take history remain addressable.
            cast="；".join(assets[k]["note"].rstrip("。") for k in shot.get("refs",[]) if assets[k].get("kind")=="角色")
            camera="，".join(shot.get(k,"") for k in ("scale","lens","movement") if shot.get(k))
            prompt=(data["look"]+"\n"+(camera+"。 " if camera else "")+(cast+"。 " if cast else "")+shot["entry"]+" "+shot["motion"]+" "+shot["exit"]
                    +"\n保持首尾图中人物与空间关系，按正常速度自然运动。画面中不添加数字、字幕、水印图案或操作界面。")
        if cfg["generate_audio"]:
            prompt+="\n"+performance.native_sound(shot,assets)
        plain=prompt
        prompt=binding.render(shot,assets,plain)
        if cfg["generate_audio"] and len(prompt)>=1500:
            prompt=binding.render(shot,assets,plain,compact=True)
        require(len(prompt)<1500 and "--" not in prompt,f"S{i+1:02} 生成词需小于 1500 字且不含双横线参数，当前 {len(prompt)} 字")
        extra={}
        if isinstance(shot.get("generation"),dict) and shot["generation"].get("mode")=="relay":
            require(data.get("routing") and "bindings" in shot,"尾帧接力需要启用工作流并设置绑定")
        if data.get("routing") and "bindings" in shot:
            plan,prompt=routing.compile_plan(root,shot,assets,cfg,prompt)
            if cfg["generate_audio"] and len(prompt)>=1500:
                plan,prompt=routing.compile_plan(root,shot,assets,cfg,binding.render(shot,assets,plain,compact=True))
            extra["inputPlan"]=plan
        plans.append(dict(**shot,id=f"S{i+1:02}",start=start,prompt=prompt,**extra))
        start+=shot["seconds"]
    out=dict(project=root.name,title=data["title"],idea=data["idea"],look=data["look"],settings=cfg,
             shots=plans,frames=frames,seconds=start,brief=read(root/"brief.json") if (root/"brief.json").exists() else {})
    if data.get("routing"):out["routing"]=routing.POLICY
    if assets:out["assets"]=list(assets.values())
    out["version"]=fingerprint(out)
    return out

def pending(b):
    return dict(project=b["project"],version=b["version"],
                decisions=[dict(id=s["id"],decision="pending",note="") for s in b["shots"]])

def review_for(root,b):
    path=root/"reviews"/(b["version"]+".json")
    return read(path) if path.is_file() else pending(b)

def is_approved(b,review):
    return bool(b["shots"]) and review.get("version")==b["version"] and review.get("project")==b["project"] and \
        [(d["id"],d["decision"]) for d in review["decisions"]]==[(s["id"],"approve") for s in b["shots"]]

def record(root,b,form,via):
    require(form.get("version")==b["version"] and form.get("project")==root.name, "分镜已改变或项目不符，不能沿用旧审核")
    require(board(root)["version"]==b["version"], "分镜刚被更新，请刷新")
    clean=pending(b)
    require(len(clean["decisions"])==len(form["decisions"]), "审核项数不符")
    for dest,src in zip(clean["decisions"],form["decisions"]):
        require(dest["id"]==src["id"] and src["decision"] in ("pending","approve","change"),"镜号或审核状态有误")
        note=str(src.get("note","")).strip()
        require(len(note)<=2000 and (src["decision"]!="change" or note), f"{src['id']} 请填写修改意见")
        if src["decision"]=="approve":
            issues=next(s for s in b["shots"] if s["id"]==src["id"]).get("inputPlan",{})
            require(not issues.get("issues"),src["id"]+" 请先解决输入问题 "+"、".join(issues.get("issues",[])))
        dest.update(decision=src["decision"],note=note)
    clean.update(time=now(),via=via)
    put(root/"reviews"/"history"/(stamp()+".json"),clean)
    put(root/"reviews"/(b["version"]+".json"),clean)
    return clean

def require_approved(root,b):
    require(board(root)["version"]==b["version"] and is_approved(b,review_for(root,b)),
            "本版分镜尚未全部通过人工审核，禁止提交或合成。")

def clock(t):
    return "%02d:%02d"%divmod(int(t),60)

def page(root,b,nonce=""):
    text=(ROOT/"review.html").read_text(encoding="utf-8")
    if b["settings"]["ratio"]=="16:9":
        text=text.replace("aspect-ratio:9/16","aspect-ratio:16/9").replace("9∶16","16∶9")
    payload=dict(board=b,saved=review_for(root,b),nonce=nonce)
    return text.replace("__BOARD__",json.dumps(payload,ensure_ascii=False).replace("<",r"\u003c"))

def build(root,b):
    put(root/"分镜审核.html",page(root,b))
    put(root/"versions"/(b["version"]+".json"),b)
    ratio="16∶9" if b["settings"]["ratio"]=="16:9" else "9∶16"
    md=[f'# 《{b["title"]}》分镜提案',b["idea"],f'{len(b["shots"])} 镜 · {b["seconds"]} 秒 · {ratio} · {b["version"][:12]}',
        '每段目标尾帧用于引导。下一镜实际输入取自上一段验收通过的视频，不用计划图替代。']
    for i,s in enumerate(b["shots"]):
        md.extend([f'## {s["id"]}　{clock(s["start"])}–{clock(s["start"]+s["seconds"])}　{s["name"]}',
                   ("上镜实际尾帧" if i else "[起始画面](frames/K00.png)")+" → "+("文字落幅" if routing.relay(s) else f'[目标尾帧]({b["frames"][i+1]["file"]})'),
                   s["action"],*binding.shot_md(b,s),*performance.direction_md(s)])
        if not s.get("direction"):md.append('　'.join(line[2] for line in s.get("lines",[])))
        md.extend([s["sound"],"复核　"+s["check"],"### 实际视频提示词","\x60\x60\x60text\n"+s["prompt"]+"\n\x60\x60\x60"])
    put(root/"分镜脚本.md","\n\n".join(md)+"\n")
    put(root/"视频生成提示词.md",performance.prompt_book(b))
    put(root/"设定与绑定手册.md",binding.book(b))
