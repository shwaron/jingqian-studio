"""Local read-only edit suggestions; transcript files are keyed to the exact take."""
from pathlib import Path
from difflib import SequenceMatcher
import os, sys, subprocess, re
import numpy as np
from board import ROOT,read,put,require,digest

MODEL=Path(os.getenv("JINGQIAN_ASR_DIR") or ROOT.parent/".studio-asr")

def available():
    return all((MODEL/name).is_file() for name in ("model.int8.onnx","tokens.txt"))

def cadence(shot):
    duration=shot["seconds"]
    end=spoken=0
    gaps=[]
    for a,z,_ in sorted(shot.get("lines",[])):
        if a>end:gaps.append([end,a])
        spoken+=max(0,z-max(a,end))
        end=max(end,z)
    if end<duration:gaps.append([end,duration])
    spare=round(duration-spoken,2)
    return dict(shot=shot["id"],seconds=duration,spoken=round(spoken,2),space=spare,
                trim=round(max(0,spare-1.5),2) if spoken and spare>2 else 0,
                gaps=gaps,kind="动作" if not spoken else "留白偏长" if spare>2 else "留白不足" if spare<1 else "合适")

def clean(text):
    return "".join(c for c in text.lower() if c.isalnum()).translate(str.maketrans("她它","他他"))

def delivery_notes(shot):
    """Script hints only. Never rewrite a performance or diagnose audio from text."""
    voices=(shot.get("direction") or {}).get("voices") or []
    notes=[]
    for i,((a,z,line),voice) in enumerate(zip(shot.get("lines",[]),voices)):
        words=clean(line)
        read=voice.get("read","")
        quoted=re.findall(r'[「“『"‘]([^」”』"’]+)[」”』"’]',read)
        if any(clean(q) and clean(q) in words for q in quoted) or (len(words)>=3 and words in clean(read)):
            notes.append(f"第 {i+1} 句的语气说明复述了台词，建议只标停顿、轻重和语气。")
        if i and a-shot["lines"][i-1][1]<0.1:
            last=voices[i-1]
            if (last.get("actor") or last.get("speaker"))!=(voice.get("actor") or voice.get("speaker")):
                notes.append(f"第 {i+1} 句换人间隔不足 0.1 秒，试读确认是否需要抢话。")
    return notes

def compare(shot,text,times):
    expected=clean("".join(x[2] for x in shot.get("lines",[])))
    heard=clean(text)
    out=[]
    for op,i,j,k,l in SequenceMatcher(None,expected,heard,autojunk=False).get_opcodes():
        if op=="equal":continue
        a=times[min(k,len(times)-1)] if times else 0
        diff=heard[k:l]
        repeated=op=="insert" and (heard[l:l+len(diff)]==diff or diff[-1:]==heard[l:l+1] or (k>=len(diff) and heard[k-len(diff):k]==diff))
        if repeated and len(diff)>1 and diff[-1:]==heard[l:l+1]:
            diff=diff[-1]
            if times:a=times[min(l-1,len(times)-1)]
        label="疑似重复" if repeated else {"insert":"多读","delete":"漏读","replace":"读音或识别差异"}[op]
        out.append(dict(at=round(max(0,a-.36),2),label=label,want=expected[i:j],heard=diff))
    return out

def takes(prod):
    return {t["shot"]:t for t in prod["accepted"]+([prod["active"]] if prod["active"] else [])+prod.get("queued",[])
            if t.get("stage") in ("accepted","review") and t.get("qc",{}).get("audio",{}).get("ok")}

def results(root,b,prod):
    folder=root/"production"/b["version"]
    recorded=takes(prod)
    rows=[]
    for s in b["shots"]:
        row=cadence(s)
        if b["settings"].get("generate_audio"):
            row["deliveryNotes"]=delivery_notes(s)
        t=recorded.get(s["id"])
        if t:
            path=folder/t["take"]/"speech.json"
            row["take"]=t["take"]
            if path.is_file():
                doc=read(path)
                if doc["sha"]==t["qc"]["clip_sha"]:
                    row.update(text=doc["text"],diff=compare(s,doc["text"],doc["times"]))
        rows.append(row)
    return dict(available=available(),clips=len(recorded),rows=rows)

def scan(root,b,prod):
    require(available(),"缺少本地转写模型，请按使用说明配置 JINGQIAN_ASR_DIR")
    if (MODEL/"python").is_dir() and str(MODEL/"python") not in sys.path:sys.path.insert(0,str(MODEL/"python"))
    try:
        import sherpa_onnx
    except ImportError:raise ValueError("请先安装 sherpa-onnx 和 sherpa-onnx-core") from None
    recorded=takes(prod)
    require(recorded,"尚无可转写的原声实片")
    rec=sherpa_onnx.OfflineRecognizer.from_zipformer_ctc(model=str(MODEL/"model.int8.onnx"),tokens=str(MODEL/"tokens.txt"),num_threads=3)
    for t in recorded.values():
        path=root/"production"/b["version"]/t["take"]
        src=path/"clip.mp4"
        sha=digest(src)
        require(sha==t["qc"]["clip_sha"],"实片已变更，请重新核对")
        dest=path/"speech.json"
        if dest.is_file() and read(dest).get("sha")==sha:continue
        pcm=subprocess.check_output(["ffmpeg","-v","error","-nostdin","-protocol_whitelist","file,pipe","-i",src,
                                      "-t","17","-ac","1","-ar","16000","-f","f32le","-"],timeout=45)
        st=rec.create_stream()
        st.accept_waveform(16000,np.frombuffer(pcm,np.float32))
        rec.decode_stream(st)
        res=st.result
        put(dest,dict(sha=sha,text=res.text,times=[round(t,2) for t in res.timestamps]))
