"""Studio domain: episode revisions, shared reference impact, budget, exports, director proposals."""
import csv,io,re,json,shutil,zipfile
from pathlib import Path
from datetime import datetime
from PIL import Image
import ark,director,media,performance
import routing,speech
from board import (ROOT,PROJECTS,DEFAULT,SETTINGS,KLING,board,build,now,project,put,read,brief,record,
                   stamp,pending,review_for,is_approved,digest,require,fingerprint)
from pipeline import Pipeline

ARCHIVE=ROOT.parent/"选题中心"/"archive"
# Source snapshot 2026-12-17, per million video tokens, without a reference video.
SEED=[
 ("Seedance 2.0 Mini","doubao-seedance-2-0-mini-260615",23),
 ("Seedance 2.0 Fast","doubao-seedance-2-0-fast-260128",37),
 ("Seedance 2.0","doubao-seedance-2-0-260128",46),
 ("Seedance 2.5 Flash","doubao-seedance-2-5-flash-261115",46),
 ("Seedance 2.5","doubao-seedance-2-5-260628",70)]
def pricing(resolution="720p"):
    require(resolution in ("480p","720p","1080p"),"请选择 480p、720p 或 1080p")
    hd=resolution=="1080p"
    rates={"Seedance 2.0":51,"Seedance 2.5":77} if hd else {n:r for n,m,r in SEED}
    rows=[]
    for name,model,_ in SEED:
        if name not in rates:continue
        width,height=media.output_size(model,resolution)
        tokens=width*height*24/1024
        rows.append(dict(name=name,model=model,rate=round(rates[name]*tokens/1_000_000,10),provider="方舟"))
    if resolution=="480p":
        rows.append(dict(name="可灵 4.5 Preview 样片",model=routing.KLING45,manual=True,rate=.11,provider="国内会员优惠低至 · 手动"))
        return sorted(rows,key=lambda x:x["rate"])
    rows+=[dict(name="可灵 3.0 无声",model=KLING,manual=True,rate=.8 if hd else .6,provider="百炼"),
           dict(name="可灵 3.0 有声",rate=1.2 if hd else .9,provider="百炼"),
           dict(name="可灵 4.0 有声",rate=1.5 if hd else 1,provider="百炼")]
    return sorted(rows,key=lambda x:x["rate"])

def batch_plan(flow,shots):
    b=flow.b
    flow.verify()
    require(not flow.d["active"],"请先处理已有片段或任务")
    require(isinstance(shots,list) and shots and shots==[s["id"] for s in b["shots"][flow.i:flow.i+len(shots)]],
            "请从待制作的第一镜开始连续选择，不能跳过接点")
    cfg=b["settings"]
    rate=next((x for x in pricing(cfg["resolution"]) if x.get("model")==cfg["model"]),None)
    require(rate and not rate.get("manual"),"批量生成仅支持已标价的方舟视频模型")
    first=flow.inputs()
    require(first["ready"],"请核对第一镜的实际输入")
    review=review_for(flow.root,b)
    seconds=0
    manifests=[]
    for i,sid in enumerate(shots,flow.i):
        info=routing.describe(flow.root,b,flow.d,i,review)
        require(not info["issues"] and all(x["sha"] and x["file"] for x in info["images"][1:]),sid+" 输入材料不完整或超出限制")
        manifests.append(fingerprint(info))
        seconds+=b["shots"][i]["seconds"]
    return dict(shots=shots,manifests=manifests,version=b["version"],first=first["inputHash"],seconds=seconds,
                estimate=f'{seconds*rate["rate"]:.2f}',rate=rate["rate"],review=fingerprint(review))

def ready(b):
    return bool(b["shots"] and all(b["frames"][k]["sha"] for k in routing.required_frames(b)))

def create(p,day=None,number=None,title="",idea=""):
    require(not p.exists(),"同名项目已存在")
    if day:
        brief(p,day,int(number))
        card=read(p/"brief.json")["card"]
        title=title or card["title"]
        idea=card["hook"]+" "+card["how"]
    else:
        require(title.strip() and idea.strip(),"请输入片名和创意")
        require(len(title)<=120 and len(idea)<=10000,"片名限 120 字，创意限 10000 字")
        (p/"frames").mkdir(parents=True)
        put(p/"brief.json",dict(card=dict(title=title,hook=idea)))
    put(p/"story.json",dict(title=title,idea=idea,routing=routing.POLICY,settings=dict(SETTINGS,generate_audio=True),shots=[],assets=[],look="竖屏 9:16。原创人物，现实光影，构图简练，镜头运动符合物理规律。"))
    (p/"inbox").mkdir(exist_ok=True)
    snapshot(p,"创建项目")

def catalog():
    PROJECTS.mkdir(parents=True,exist_ok=True)
    episodes=[]
    for p in sorted(PROJECTS.iterdir(),key=lambda x:x.stat().st_mtime,reverse=True):
        if not (p/"story.json").is_file():continue
        story=read(p/"story.json")
        meta=read(p/"brief.json") if (p/"brief.json").exists() else {}
        episodes.append(dict(id=p.name,title=story["title"],shots=len(story["shots"]),
                             seconds=sum(s["seconds"] for s in story["shots"]),
                             day=meta.get("day"),number=meta.get("number"),
                             cover="frames/K00.png" if (p/"frames"/"K00.png").is_file() else ""))
    dates=[x.stem for x in sorted(ARCHIVE.glob("????-??-??.json"),reverse=True)[:90]]
    return dict(episodes=episodes,dates=dates,price=pricing(),price480=pricing("480p"),price1080=pricing("1080p"),codex=bool(director.codex_binary()),
                ark=ark.configured())

def topics(day):
    require(re.fullmatch(r"\d{4}-\d\d-\d\d",day),"日期格式无效")
    return read(ARCHIVE/(day+".json"))["cards"]

def audit(b):
    checks=[]
    for i,s in enumerate(b["shots"]):
        def item(label):checks.append(dict(id=s["id"],message=label))
        if i and b["shots"][i-1]["exit"]!=s["entry"]:item("上镜落幅与本镜起幅文字有差异，核对接点")
        if not s.get("refs"):item("未关联资产")
        if not s.get("direction"):item("未分段设计神态、动作与摄影")
        if (not i and not b["frames"][0]["sha"]) or (not routing.relay(s) and not b["frames"][i+1]["sha"]):item("待补齐关键帧")
        end=0
        for a,z,t in s.get("lines",[]):
            if end>a:item("台词重叠")
            if len(re.sub(r"\W","",t))>6.5*(z-a):item("对白语速偏快")
            end=z
    return checks

def usage(b,key):
    return [i for i,s in enumerate(b["shots"]) if key in s.get("refs",[])]

def signature(b,i):
    s=b["shots"][i]
    import voicebank
    pinned=voicebank.seeds(b)
    refs={k:pinned[k]["sha"] for k in voicebank.speakers(b,i) if k in pinned}
    return fingerprint(dict(settings=routing.settings_for(b,s),images=[x["sha"] for x in routing.files_for(s)],prompt=s["prompt"],seconds=s["seconds"],
                            a=b["frames"][i]["sha"],z=b["frames"][i+1]["sha"],voices=refs))

def impact(a,b):
    end=max(len(a["shots"]),len(b["shots"]))
    direct=[];video=[]
    for i in range(end):
        if i>=min(len(a["shots"]),len(b["shots"])):
            direct.append(i);video.append(i);continue
        if signature(a,i)!=signature(b,i):
            video.append(i)
        if (i in video or a["shots"][i]!=b["shots"][i] or
                [x for x in a.get("assets",[]) if i in usage(a,x["key"])]!=
                [x for x in b.get("assets",[]) if i in usage(b,x["key"])]):
            direct.append(i)
    return dict(direct=direct,relay=list(range(min(video),end)) if video else [])

def revisions(root):
    return root/"revisions"
def pack_frame(root,file):
    target=root/"library"/(digest(file)+".png")
    if not target.exists():
        target.parent.mkdir(exist_ok=True)
        shutil.copyfile(file,target)
    return target.stem

def snapshot(root,label):
    b=board(root,True)
    path=revisions(root)/f'{b["version"]}.json'
    if not path.exists():
        files={x.name:pack_frame(root,x) for x in (root/"frames").glob("*.png")}
        put(path,dict(time=now(),label=label,version=b["version"],files=files,story=read(root/"story.json"),board=b))
    return b

def edits(root,b):
    history=[]
    current=read(root/"story.json")
    known={Path(x["file"]).name:x["sha"] for x in b["frames"]}
    known.update({x["ref"]:x.get("sha") for x in b.get("assets",[]) if x.get("ref")})
    for file in sorted(revisions(root).glob("*.json"),key=lambda f:f.stat().st_mtime,reverse=True):
        val=read(file)
        identical=val["story"]==current and all(sha==val["files"].get(name) for name,sha in known.items())
        if identical and file.stem!=b["version"]:continue
        history.append(dict(time=val["time"],label=val["label"],version=file.stem,
                            shots=len(val["story"]["shots"]),**impact(b,val["board"])))
    return history

def progress(root,b):
    f=root/"production"/b["version"]/"progress.json"
    return read(f) if f.is_file() else dict(accepted=[],active=None,history=[])

def require_idle(p,b):
    require(not progress(p,b)["active"],"请先处理本版未完成的生成任务或候选片")

def replace(root,b,story,label,files=None):
    """Build a new immutable content revision. No review or charge authority is inherited."""
    require_idle(root,b)
    snapshot(root,"历史原稿")
    old=read(revisions(root)/(b["version"]+".json"))
    require(len(story.get("title",""))<=120,"片名过长")
    board(root,True,story)
    def sync(desired):
        for name,sha in desired.items():
            require(re.fullmatch(r"[\w-]+\.png",name) and re.fullmatch("[a-f0-9]{64}",sha),"版本图片路径无效")
            target=root/"frames"/name
            source=root/"library"/(sha+".png")
            require(digest(source)==sha,"素材已变更")
            if not target.is_file() or digest(target)!=sha:shutil.copyfile(source,target)
        # Move inactive images to a retained bin; the library also retains each revision by hash.
        for f in (root/"frames").glob("*.png"):
            if f.name not in desired:
                backup=root/"unused"/(stamp()+"-"+f.name)
                backup.parent.mkdir(exist_ok=True)
                f.replace(backup)
    try:
        if files is not None:sync(files)
        put(root/"story.json",story)
        new=snapshot(root,label)
        if ready(new):build(root,new)
        else:
            for name in ("分镜审核.html","分镜脚本.md","视频生成提示词.md","设定与绑定手册.md"):
                f=root/name
                if f.exists():
                    backup=root/"unused"/(stamp()+"-"+name)
                    backup.parent.mkdir(exist_ok=True)
                    f.replace(backup)
        return impact(b,new)
    except Exception:
        if files is not None:sync(old["files"])
        put(root/"story.json",old["story"])
        raise

def restore(root,b,version):
    require(re.fullmatch("[0-9a-f]{64}",version),"版本号有误")
    old=read(revisions(root)/(version+".json"))
    return replace(root,b,old["story"],"恢复历史版本",old["files"])

def set_frame(root,b,key,file):
    return set_artwork(root,b,{key:file},"替换 "+key)

def set_artwork(root,b,pictures,label,expected=None):
    """Apply all selected originals as one revision, without intermediate review changes."""
    require(pictures,"请选择待采纳的原图")
    story=read(root/"story.json")
    files={x.name:pack_frame(root,x) for x in (root/"frames").glob("*.png")}
    for key,file in pictures.items():
        with Image.open(file) as im:
            require(im.format=="PNG" and max(im.size)<=4096 and file.stat().st_size<22000000,"请使用 22 MB 以内 PNG，长边不超过 4096")
            im.verify()
        if re.fullmatch("K[0-9]{2}",key):
            require(int(key[1:])<len(b["frames"]),"无此关键帧")
            name=key+".png"
        else:
            asset=next((x for x in story["assets"] if x["key"]==key),None)
            require(asset and re.fullmatch("[A-Za-z0-9_-]{1,36}",key),"无此素材")
            name="ref-"+key+".png"
            asset["ref"]=name
        files[name]=pack_frame(root,file)
        if expected is not None:
            require(files[name]==expected[key] and digest(root/"library"/(files[name]+".png"))==expected[key],
                    "图片已变化，请重新预检")
    return replace(root,b,story,label,files)

def index(root):
    b=board(root,True)
    prod=progress(root,b)
    base=root/"production"/b["version"]
    mix=root/"mix.json"
    import workflow
    proposals=[]
    for f in sorted((root/"proposals").glob("*.json"),key=lambda f:f.stat().st_mtime_ns,reverse=True):
        x=read(f)
        if workflow.applicable(root,b,x):proposals.append(x)
    versions=edits(root,b)
    reuse=[]
    for v in versions:
        if v["version"]==b["version"]:continue
        old=read(revisions(root)/(v["version"]+".json"))["board"]
        chain=progress(root,old)["accepted"]
        k=0
        for i,t in enumerate(chain):
            if i>=len(b["shots"]) or signature(old,i)!=signature(b,i):break
            k+=1
        if k>len(prod["accepted"]):reuse.append(dict(version=v["version"],count=k))
    films=[x for x in (base/"edits").glob("*/*.mp4") if not x.parent.name.startswith(".") and not x.name.startswith(".")]
    outputs=[x.relative_to(root).as_posix() for x in sorted(films,key=lambda x:x.stat().st_mtime_ns,reverse=True)[:10]]
    screeners=[dict(name=x.stem,path=x.relative_to(root).as_posix()) for x in sorted((base/"screeners").glob("*.mp4")) if x.is_file() and x.resolve().is_relative_to(root)]
    reel=root/"exports"/b["version"]/"previz"/"静帧预演.mp4"
    form=review_for(root,b)
    return dict(b=b,form=form,screeners=screeners,speech=speech.results(root,b,prod),outputSize=media.edit_size(b["settings"]),
                inputs=[routing.describe(root,b,prod,i,form) for i in range(len(b["shots"]))],flow=workflow.status(b,form,prod,outputs,proposals),story=read(root/"story.json"),checks=audit(b),
                preview=reel.relative_to(root).as_posix() if reel.is_file() else None,
                complete=ready(b),requiredFrames=routing.required_frames(b),progress=prod,revisions=versions,proposals=proposals,
                mix=read(mix) if mix.is_file() else None,outputs=outputs,reuse=reuse)

def recover(root,version):
    f=Pipeline(root)
    f.verify()
    require(not f.d["active"],"先处理候选片")
    count=next((x["count"] for x in index(root)["reuse"] if x["version"]==version),0)
    require(count>f.i,"没有可复用的连续验收片")
    old=read(revisions(root)/(version+".json"))["board"]
    chain=progress(root,old)["accepted"]
    for i,t in enumerate(f.d["accepted"]):
        require(t["qc"]["clip_sha"]==chain[i]["qc"]["clip_sha"],"已有片与旧版不匹配")
    for t in chain[f.i:count]:
        old_folder=root/"production"/version/t["take"]
        require(digest(old_folder/"clip.mp4")==t["qc"]["clip_sha"] and media.valid_tail(old_folder,t["qc"]),"旧片已更改")
        name="reuse-"+stamp()
        shutil.copytree(old_folder,f.base/name)
        reused=dict(t,take=name,from_version=version)
        for ref in reused.get("voices",[]):
            sample=f.base/name/Path(ref["file"]).name
            require(digest(sample)==ref["sha"],"复用的声线文件有变化")
            ref["file"]=sample.relative_to(root).as_posix()
        for ref in reused.get("voiceInputs",[]):
            import voicebank
            sample=next((x for take in f.d["accepted"] for x in take.get("voices",[]) if x["actor"]==ref["actor"] and x["sha"]==ref["sha"]),None)
            pinned=voicebank.seeds(f.b).get(ref["actor"])
            if pinned and pinned["sha"]==ref["sha"] and digest(root/pinned["file"])==ref["sha"]:sample=pinned
            require(sample,"请先复用匹配的声线来源")
            ref["file"]=sample["file"]
        f.d["accepted"].append(reused)
    f.verify()
    f.save()

def export(root,b):
    require(b["shots"],"尚未拆镜")
    out=root/"exports"/b["version"]
    out.mkdir(exist_ok=True,parents=True)
    f=io.StringIO()
    w=csv.writer(f)
    def clean(row):
        return ["'"+x if isinstance(x,str) and x.lstrip().startswith(("=","+","-","@")) else x for x in row]
    timecode=io.StringIO()
    cue=csv.writer(timecode)
    cue.writerow(["镜号","段落","标题","本镜入点秒","本镜出点秒","全片入点秒","全片出点秒","神态与视线","动作与受力","运镜与对焦","同期台词及语气"])
    w.writerow(["镜号","场次","入点秒","时长","景别","焦段","运镜","动作","声音","对白","关联素材","首帧","尾帧","生成词","复核","表演变化","潜台词","构图与站位","灯光","接戏"])
    for i,s in enumerate(b["shots"]):
        row=[s["id"],s.get("scene",""),s["start"],s["seconds"],s.get("scale",""),s.get("lens",""),s.get("movement",""),s["action"],s["sound"],
             " / ".join(l[2] for l in s.get("lines",[]))," ".join(s.get("refs",[])),(f"S{i:02} 实片尾帧" if i else "K00"),("文字落幅" if routing.relay(s) else f"K{i+1:02}"),s["prompt"],s["check"]]
        d=s.get("direction") or {}
        w.writerow(clean(row+[d.get(k,"") for k in performance.SETUP_FIELDS]))
        if d:
            for j,(a,bound,c) in enumerate(performance.staged_beats(s),1):
                heard="\n".join(f'{l:g}–{r:g}s {v["speaker"]} · {v["kind"]}　「{line}」　{v["read"]}'
                              for (l,r,line),v in performance.voices(s) if l<bound and r>a)
                cue.writerow(clean([s["id"],j,c["label"],a,bound,round(s["start"]+a,3),round(s["start"]+bound,3),
                                    c["expression"],c["action"],c["camera"],heard]))
    import binding,workflow
    ledger=io.StringIO()
    writer=csv.writer(ledger)
    writer.writerow(["镜号","分类","资产ID","名称","出现方式","状态ID","状态","开始秒","结束秒","位置","动作或用途","接触对象","表演段","台词行","参考图","图像SHA256"])
    for s in b["shots"]:
        for x in workflow.bound_rows(b,s):
            writer.writerow(clean([s["id"],x["category"],x["key"],x["name"],x["mode"],x["state"],x["stateName"],x["start"],x["end"],
                                   x["place"],x["action"],x.get("link","")," ".join(map(str,x["beats"]))," ".join(map(str,x["lines"])),x["ref"],x["sha"]]))
    put(out/"逐镜绑定.csv","\ufeff"+ledger.getvalue())
    put(out/"逐镜生成方案.json",dict(version=b["version"],shots=[dict(id=s["id"],plan=s.get("inputPlan"),prompt=s["prompt"],
        inputs=routing.describe(root,b,progress(root,b),i,review_for(root,b))) for i,s in enumerate(b["shots"])]))
    put(out/"工作流.json",workflow.graph(b,review_for(root,b),progress(root,b)))
    put(out/"设定与绑定手册.md",binding.book(b))
    put(out/"表演分段.csv","\ufeff"+timecode.getvalue())
    put(out/"视频生成提示词.md",performance.prompt_book(b))
    put(out/"分镜表.csv","\ufeff"+f.getvalue())
    put(out/"导演台.json",b)
    put(out/"审核记录.json",review_for(root,b))
    media.captions(out,b,[dict(start=s["start"]*24,length=s["seconds"]*24) for s in b["shots"]])
    bundle=out/"制作资料.zip"
    temp=out/(stamp()+".part")
    with zipfile.ZipFile(temp,"w",compression=zipfile.ZIP_STORED) as z:
        for s in b["shots"]:z.writestr("视频提示词/"+s["id"]+".txt",s["prompt"])
        for file in [out/"逐镜生成方案.json",out/"逐镜绑定.csv",out/"工作流.json",out/"设定与绑定手册.md",root/"场景道具原画记录.md",out/"导演台.json",out/"分镜表.csv",out/"表演分段.csv",out/"视频生成提示词.md",out/"对白.srt",out/"titles.ass",out/"审核记录.json",
                     root/"story.json",root/"分镜脚本.md",root/"分镜审核.html",root/"图片提示词.md",out/"previz"/"静帧预演.mp4"]:
            if file.exists():z.write(file,file.name)
        refs={Path(f["file"]).name for f in b["frames"] if f["sha"]}
        refs.update(x["ref"] for x in b.get("assets",[]) if x.get("sha"))
        for name in sorted(refs):z.write(root/"frames"/name,"frames/"+name)
    temp.replace(bundle)
    return bundle
