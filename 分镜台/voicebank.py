"""Derive fixed per-character WAV references or use explicitly imported, project-local takes."""
import re
import wave
import numpy as np

def speakers(b,i):
    s=b["shots"][i]
    if not b["settings"]["generate_audio"] or not b["settings"]["model"].startswith("doubao-seedance-2-"):return {}
    names={x["key"]:x["name"] for x in b.get("assets",[]) if x["kind"]=="角色"}
    result={}
    for index,((a,z,_),v) in enumerate(zip(s.get("lines",[]),(s.get("direction") or {}).get("voices",[]))):
        key=v.get("actor")
        if key not in names:continue
        if any(j!=index and a<end and start<z for j,(start,end,_) in enumerate(s["lines"])):continue
        if key not in result or z-a>result[key]["end"]-result[key]["start"]:
            result[key]=dict(actor=key,name=names[key],shot=s["id"],start=a,end=z)
    for sample in result.values():sample["end"]=min(sample["end"],sample["start"]+4.5)
    return result

def bank(prod,i):
    refs={}
    for t in (prod["accepted"]+prod.get("relay",[]))[:i]:
        for item in t.get("voices",[]):refs.setdefault(item["actor"],item)
    return refs

def seeds(b):
    """Pinned voice metadata participates in the board version through the role asset."""
    if not b["settings"]["generate_audio"] or not b["settings"]["model"].startswith("doubao-seedance-2-"):
        return {}
    sources={}
    for a in b.get("assets",[]):
        if a.get("kind")!="角色" or "voiceSeed" not in a:continue
        key,item=a["key"],a["voiceSeed"]
        if (not isinstance(item,dict) or item.get("actor")!=key or not re.fullmatch(r"[A-Za-z0-9_-]{1,36}",key)
            or not re.fullmatch("[a-f0-9]{64}",str(item.get("sha","")))
            or item.get("file")!=f'production/voice-seeds/{item["sha"]}/voice-{key}.wav'
            or not isinstance(item.get("shot"),str) or not item["shot"]
            or not all(type(item.get(k)) in (int,float) for k in ("start","end","seconds"))
            or not 2<=item["seconds"]<=4.6 or not 0<=item["start"]<item["end"]):
            raise ValueError(a["name"]+" 的绑定声线清单无效")
        sources[key]=dict(item,name=a["name"])
    return sources

def plan(b,i,prod):
    sources=seeds(b)
    for key,item in bank(prod,i).items():sources.setdefault(key,item)
    for j in range(len(prod["accepted"])+len(prod.get("relay",[])),i):
        for key,item in speakers(b,j).items():sources.setdefault(key,item)
    current=speakers(b,i)
    return [dict(sources[k],number=j,role="reference_audio") for j,k in
            enumerate((k for k in sources if k in current),1)], [v for k,v in current.items() if k not in sources]

def extract(root,b,i,prod,folder):
    from board import require,digest
    import media
    _,missing=plan(b,i,prod)
    result=[]
    for item in missing:
        name=item["name"]
        a,z=item["start"],item["end"]
        length=min(z-a,4.5)
        require(length>=.45,name+" 的台词太短，无法自动提取稳定声线")
        out=folder/("voice-"+item["actor"]+".wav")
        # Only pad silence; never extend into the next speaker's dialogue.
        media.run(["ffmpeg","-v","error","-nostdin","-y","-protocol_whitelist","file,pipe",
                   "-i",folder/"clip.mp4","-map","0:a:0","-vn","-af",
                   f"atrim=start={a}:duration={length},asetpts=PTS-STARTPTS,aresample=24000,apad=whole_dur=2.1",
                   "-ac","1","-ar","24000","-c:a","pcm_s16le",out])
        with wave.open(str(out),"rb") as wav:
            seconds=wav.getnframes()/wav.getframerate()
            samples=np.frombuffer(wav.readframes(wav.getnframes()),dtype="<i2")
        require(2<=seconds<=4.6 and np.count_nonzero(np.abs(samples.astype(float))>100)>1200,
                name+" 的台词片段无有效声音，请核对实片")
        result.append(dict(item,end=a+length,seconds=seconds,sha=digest(out),file=out.relative_to(root).as_posix()))
    return result

def apply(b,i,prod,root,images,cfg,issues):
    from board import digest
    s=b["shots"][i]
    refs,extracts=plan(b,i,prod)
    text=s["prompt"]
    if not refs:return text,refs,extracts
    v2=b["settings"]["model"].startswith("doubao-seedance-2-0-")
    count=3 if v2 else 5 if "flash" in b["settings"]["model"] else 10
    if len(refs)>count or sum(x.get("seconds",max(2.1,min(x["end"]-x["start"],4.5))) for x in refs)>(15 if v2 else 30):
        issues.append("角色参考音频数量或总时长超出模型上限")
    if images[0]["role"]!="reference_image":
        for im in images:im["role"]="reference_image"
        if cfg["ratio"]=="adaptive":cfg["ratio"]="9:16"
        if s.get("inputPlan",{}).get("mode")!="relay":text="图片1起幅，图片2落幅。"+text
    text+="\n"+"，".join(f'音频{x["number"]}对应{x["name"]}' for x in refs)+"。只参考声线，不复述样本。"
    if any(x["actor"] in seeds(b) for x in refs):
        text+="保留原音色，按本镜说话方式和空间录音，不沿用样本的电话滤波、背景声或语气。"
    if len(text)>=1500:issues.append("加入声线指引后提示词过长，请精简")
    for ref in refs:
        if not ref.get("file"):continue
        path=root/ref["file"]
        if not path.is_file() or not path.resolve().is_relative_to(root.resolve()) or digest(path)!=ref["sha"]:
            issues.append(ref["name"]+" 的参考音频变更或缺失")
    return text,refs,extracts
