"""Decode the actual endpoints. Keep a visual QC record and derive the edit from accepted sources."""
from pathlib import Path
from fractions import Fraction
import json
import csv
import subprocess
import numpy as np
from PIL import Image
from board import require, put, digest

def run(args,cwd=None):
    r=subprocess.run(list(map(str,args)),cwd=cwd,capture_output=True,encoding="utf8",errors="replace",timeout=900)
    if r.returncode:
        raise ValueError("媒体处理失败\n"+r.stderr[-720:])
    return r.stdout

def probe(video,ratio="adaptive"):
    d=json.loads(run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-count_frames",
                      "-select_streams","v:0","-show_entries","stream=width,height,nb_read_frames,duration,avg_frame_rate",
                      "-of","json",video]))["streams"][0]
    w,h=d["width"],d["height"]
    frames=int(d["nb_read_frames"])
    rate=float(Fraction(d["avg_frame_rate"]))
    narrow,long=(h,w) if ratio=="16:9" else (w,h)
    require(frames>=8 and narrow>=270 and long>=480 and abs(narrow/long-9/16)<.015 and 15<=rate<=60,
            "需要 "+("16∶9 横屏" if ratio=="16:9" else "9∶16 竖屏")+"、15–60 fps 的有效片段")
    return dict(width=w,height=h,count=frames,rate=rate,duration=float(d.get("duration",frames/rate)))

def relay_name(qc):
    name=qc.get("relay_file","last.png")
    require(name in ("last.png","platform-tail.jpg","platform-tail.png"),"传递帧文件名异常")
    return name

def valid_tail(folder,qc):
    return (digest(folder/relay_name(qc))==qc["tail_sha"] and
            digest(folder/"last.png")==qc.get("decoded_sha",qc["tail_sha"]))

def compare(a,b):
    def small(path):
        with Image.open(path) as im:
            return np.asarray(im.convert("RGB").resize((144,256),Image.Resampling.LANCZOS),np.float32)
    x,y=small(a),small(b)
    diff=np.abs(x-y)
    return dict(mae=round(float(diff.mean()),3),changed=round(float((diff.mean(axis=2)>30).mean()),4))

def audio_check(video):
    tracks=json.loads(run(["ffprobe","-v","error","-protocol_whitelist","file,pipe",
        "-select_streams","a:0","-show_entries","stream=channels,sample_rate,duration","-of","json",video]))["streams"]
    if not tracks:return dict(ok=False,error="缺少原声音轨")
    info=tracks[0]
    # Bounded decode of one take. A valid stream header alone can still describe pure silence.
    proc=subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-protocol_whitelist","file,pipe","-i",str(video),
        "-map","0:a:0","-t","16","-ar","16000","-ac","2","-f","s16le","pipe:1"],capture_output=True,timeout=90)
    if proc.returncode or not proc.stdout:return dict(ok=False,error="原声音轨无法解码")
    samples=np.frombuffer(proc.stdout,dtype="<i2")
    peak=max(int(samples.max()),-int(samples.min()))
    if not peak:return dict(ok=False,error="原声音轨全静音")
    return dict(ok=True,channels=info["channels"],rate=int(info["sample_rate"]),seconds=len(samples)/32000,peak=peak)

def inspect_clip(folder,entry,target,shot,native=False,ratio="adaptive"):
    video=folder/"clip.mp4"
    p=probe(video,ratio)
    require(abs(p["duration"]-shot["seconds"])<1.0,"片长偏离分镜达 1 秒或以上，请检查源片或修订时长")
    last=p["count"]-1
    indices=sorted({0,1,last-1,last,*range(last-5,last),*[round(last*j/6) for j in range(1,6)]})
    labels=["first" if v==0 else "last" if v==last else f"f{v:04d}" for v in indices]
    expr="+".join("eq(n\\,%d)"%v for v in indices)
    run(["ffmpeg","-v","error","-y","-xerror","-protocol_whitelist","file,pipe","-i","clip.mp4",
         "-map","0:v:0","-vf","select="+expr,"-fps_mode","passthrough","-pix_fmt","rgb24","qc-%02d.png"],folder)
    for j,name in enumerate(labels,1):
        (folder/f"qc-{j:02}.png").replace(folder/(name+".png"))
    start=compare(entry,folder/"first.png")
    end=compare(target,folder/"last.png") if target else None
    after=compare(folder/"first.png",folder/(labels[1]+".png"))
    before=compare(folder/(labels[-2]+".png"),folder/"last.png")
    warnings=[]
    if start["mae"]>10 or start["changed"]>.08:warnings.append("首帧与输入不匹配")
    if end and (end["mae"]>18 or end["changed"]>.17):warnings.append("实际尾帧偏离目标构图")
    if max(after["mae"],before["mae"])>24:warnings.append("边界两帧跳变")
    if start["mae"]>32 or start["changed"]>.4:
        warnings.append("严重断帧")
    # Review the sampled PNGs in their actual temporal order, never just the requested targets.
    put(folder/"抽帧检查.html","""<!doctype html><meta charset=utf-8><title>实片检查</title>
    <style>body{background:#14181a;color:#fff;font:16px system-ui}div{display:flex;flex-wrap:wrap}figure{width:200px;margin:8px}img{width:100%}pre{white-space:pre-wrap}</style>
    <video src="clip.mp4" controls playsinline height="390"></video><pre>"""+
    f'{shot["id"]}　首帧平均差 {start["mae"]}　尾帧平均差 {end["mae"] if end else "未指定"}　'+"、".join(warnings)+
    "</pre><div>"+"".join(f'<figure><a href="{name}.png"><img src="{name}.png"></a><figcaption>帧 {index}</figcaption></figure>' for name,index in zip(labels,indices))+"</div>")
    qc=dict(media=p,first=start,last=end,after=after,before=before,warnings=warnings,
            clip_sha=digest(video),tail_sha=digest(folder/"last.png"),first_sha=digest(folder/"first.png"),
            input_sha=digest(entry),target_sha=digest(target) if target else None,samples=labels,
            tail_samples=labels[-6:],tail_motion=[compare(folder/(a+".png"),folder/(z+".png"))["mae"] for a,z in zip(labels[-6:-1],labels[-5:])])
    if native:
        sound=qc["audio"]=audio_check(video)
        if not sound["ok"]:warnings.append(sound["error"])
        elif abs(sound["seconds"]-p["duration"])>.15:warnings.append("声音和画面时长不同，请试听首尾")
    put(folder/"qc.json",qc)
    return qc

def srt_time(x):
    seconds,ms=divmod(round(x*1000),1000)
    hours,seconds=divmod(seconds,3600)
    minutes,seconds=divmod(seconds,60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"

def ass_time(x):
    t=round(x*100)
    return f"{t//360000}:{t//6000%60:02}:{t//100%60:02}.{t%100:02}"

def captions(dest,board,edits):
    ass=r"""[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,Microsoft YaHei,36,&H00FCF7F2,&H00FFFFFF,&H9F0C0C0C,&H9F141414,1,0,0,0,100,100,0,0,1,2,1,2,45,45,172,1
Style: Num,Georgia,105,&H00D1F6FF,&H00FFFFFF,&H80162B45,&H70344176,-1,0,0,0,100,100,0,0,1,1,3,5,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    landscape=board.get("settings",{}).get("ratio")=="16:9"
    if landscape:
        ass=ass.replace("PlayResX: 720\nPlayResY: 1280","PlayResX: 1280\nPlayResY: 720").replace("45,45,172,1","45,45,50,1")
    srt=[]
    for shot,e in zip(board["shots"],edits,strict=True):
        def t(seconds):
            return (e["start"]+e["length"]*seconds/shot["seconds"])/24
        for a,b,line in shot.get("lines",[]):
            clean=line.replace("{","（").replace("}","）").replace("\\","").replace("\n"," ")
            srt.append(f"{len(srt)+1}\n{srt_time(t(a))} --> {srt_time(t(b))}\n{clean}\n")
            ass+=f"Dialogue: 0,{ass_time(t(a))},{ass_time(t(b))},Sub,,0,0,0,,{clean}\n"
        for a,b,num,x,y in shot.get("marks",[]):
            if landscape:x,y=round(x*1280/720),round(y*720/1280)
            ass+=f"Dialogue: 1,{ass_time(t(a))},{ass_time(t(b))},Num,,0,0,0,,{{\\pos({x},{y})}}{num}\n"
    put(dest/"对白.srt","\n".join(srt))
    put(dest/"titles.ass",ass)

def preview(root,b):
    """Frame-accurate storyboard reel. Still holds only, independent from production media."""
    require(b["shots"] and all(x["sha"] for x in b["frames"]),"缺少关键帧")
    folder=root/"exports"/b["version"]/"previz"
    folder.mkdir(parents=True,exist_ok=True)
    lengths=[0]*len(b["frames"])
    cuts=[]
    for i,s in enumerate(b["shots"]):
        n=24*s["seconds"]
        cut=max(1,min(n-1,round(s.get("switch",s["seconds"]*.68)*24)))
        lengths[i]+=cut
        lengths[i+1]+=n-cut
        cuts.append(dict(start=s["start"]*24,length=n))
    captions(folder,b,cuts)
    args=["ffmpeg","-v","error","-y","-nostdin"]
    filters=[]
    ratio=b["settings"].get("ratio","adaptive")
    dim="1280:720" if ratio=="16:9" else "720:1280"
    for i,n in enumerate(lengths):
        args+=["-framerate","24","-i",root/b["frames"][i]["file"]]
        filters.append(f"[{i}:v]scale={dim}:flags=lanczos,setsar=1,format=yuv420p,"
                       f"tpad=stop_mode=clone:stop={n-1},setpts=N/(24*TB)[f{i}]")
    filters.append("".join(f"[f{i}]" for i in range(len(lengths)))+
                   f"concat=n={len(lengths)}:v=1:a=0,setpts=N/(24*TB),ass=titles.ass[v]")
    target=folder/"静帧预演.mp4"
    tmp=folder/"render.part.mp4"
    run([*args,"-filter_complex",";".join(filters),"-map","[v]","-an","-c:v","libx264",
         "-preset","veryfast","-crf","16","-r","24","-pix_fmt","yuv420p","-movflags","+faststart",tmp],folder)
    require(probe(tmp,ratio)["count"]==sum(lengths),"预演时长不符")
    tmp.replace(target)
    return target

def output_size(model,resolution):
    """Portrait sizes for Seedance generation, estimates and final delivery."""
    if resolution=="480p":
        return (496,864) if model.startswith("doubao-seedance-2-0-") else (480,854)
    return {"720p":(720,1280),"1080p":(1080,1920)}[resolution]

def edit_size(settings):
    w,h=output_size(settings["model"],settings["resolution"])
    return (h,round(h*9/32)*2) if settings.get("ratio")=="16:9" else (w,h)

def assemble(dest,b,clips,mix=None):
    dest.mkdir(parents=True,exist_ok=False)
    native=b["settings"].get("generate_audio",False) and not mix
    edits=[]
    end=0
    sources=[]
    filters=[]
    w,h=edit_size(b["settings"])
    ratio=b["settings"].get("ratio","adaptive")
    for i,(path,qc) in enumerate(clips):
        # Normalize only the edit, not the stored relay image. Preserve the last frame.
        p=qc["media"]
        duplicate=i>0 and qc["first"]["mae"]<=3.0 and qc["first"]["changed"]<.01
        skip=int(duplicate)
        length=max(2,round(p["duration"]*24)-skip)
        edits.append(dict(id=b["shots"][i]["id"],source=str(path),sha=qc["clip_sha"],start=end,
                          length=length,trim_first=skip,junction=qc["first"],warnings=qc["warnings"]))
        end+=length
        sources+=["-protocol_whitelist","file,pipe","-i",path]
        # Explicitly map first/last samples when retiming foreign frame rates.
        filters.append(f"[{i}:v:0]trim=start_frame={skip},settb=AVTB,"
                       f"setpts=N*({length}-1)/({p['count']-skip}-1)/24/TB,"
                       f"tpad=stop_mode=clone:stop_duration=0.1,fps=24,trim=end_frame={length},"
                       f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,crop={w}:{h},"
                       f"setsar=1,format=yuv420p,setpts=N/(24*TB)[v{i}]")
        if native:
            require(qc.get("audio",{}).get("ok"),"第 "+str(i+1)+" 镜未通过原声音轨检查")
            offset=round(skip*48000/p["rate"])
            edits[-1]["audio_trim_samples"]=offset
            # Remove the sound belonging to the discarded source frame and align every cut to 24 fps.
            filters.append(f"[{i}:a:0]aresample=48000:async=1:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                           f"atrim=start_sample={offset},asetpts=PTS-STARTPTS,apad,atrim=end_sample={length*2000},"
                           f"asetpts=N/SR/TB[a{i}]")
    if native:
        filters.append("".join(f"[a{i}]" for i in range(len(clips)))+f"concat=n={len(clips)}:v=0:a=1[sound]")
    filters.append("".join(f"[v{i}]" for i in range(len(clips)))+
                   f"concat=n={len(clips)}:v=1:a=0,setpts=N/(24*TB),ass=titles.ass[out]")
    put(dest/"edit.json",dict(version=b["version"],fps=24,frames=end,cuts=edits,audio="external" if mix else "native" if native else "silent"))
    with (dest/"剪辑表.csv").open("w",encoding="utf-8-sig",newline="") as csv_file:
        writer=csv.writer(csv_file)
        writer.writerow(["镜号","入点帧","出点帧（不含）","总帧数","去重帧","帧率","源片 SHA256","接点检查"])
        for e in edits:
            writer.writerow([e["id"],e["start"],e["start"]+e["length"],e["length"],e["trim_first"],24,
                             e["sha"],"、".join(e["warnings"])])
    captions(dest,b,edits)
    audio=["-map","[sound]","-ar","48000","-ac","2","-c:a","aac","-b:a","192k"] if native else ["-an"]
    if mix:
        sources+=["-protocol_whitelist","file,pipe","-i",Path(mix).resolve()]
        audio=["-map",f"{len(clips)}:a:0","-af",f"apad,atrim=end={end/24:.8f}","-ar","48000","-c:a","aac","-b:a","192k"]
    out=dest/("配音版.mp4" if mix else "Seedance原声版.mp4" if native else "画面版-无声.mp4")
    temp=dest/"result.part"
    run(["ffmpeg","-v","error","-nostdin","-y",*sources,"-filter_complex",";".join(filters),
         "-map","[out]",*audio,"-c:v","libx264","-preset","fast","-crf","16","-pix_fmt","yuv420p",
         "-movflags","+faststart","-f","mp4",temp],dest)
    result=probe(temp,ratio)
    require((result["width"],result["height"])==(w,h),"成片分辨率与项目设置不符")
    require(result["count"]==end, "成片总帧数不符，请检查编辑时间线")
    if native:
        track=json.loads(run(["ffprobe","-v","error","-select_streams","a:0","-show_entries",
                              "stream=duration,channels","-of","json",temp]))["streams"]
        require(track and track[0]["channels"]==2 and abs(float(track[0]["duration"])-end/24)<.05,
                "成片原声音轨缺失或时长不符")
        result["audio"]=track[0]
    temp.replace(out)
    return out,result
