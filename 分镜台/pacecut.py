"""Non-destructive 24 fps review cut. Each row ends at a source frame (exclusive).
Keep N video frames across the span; offset selects N frames of unretimed sound.
Only use this on local, trusted edit lists after checking the spoken ranges.
"""
import argparse, json, subprocess, tempfile, re, wave
from pathlib import Path
import numpy as np
from media import probe,run,ass_time,srt_time
from board import require

def timeline(rows,count):
    prev=cursor=0
    mapping=[]
    for end,n,offset in rows:
        require(all(type(k)==int for k in (end,n,offset)) and 0<n<=end-prev and 0<=offset<=end-prev-n,"剪辑帧范围无效")
        mapping.append((prev,end,n,prev+offset,cursor))
        cursor+=n
        prev=end
    require(prev==count,"剪辑表与源片帧数不符")
    return mapping

def remap(mapping,t,visual=False):
    frame=t*24
    for begin,end,n,at,start in mapping:
        if frame<=end:
            return (start+((frame-begin)*n/(end-begin) if visual else min(n,max(0,frame-at))))/24
    raise ValueError("字幕时间超出源片")

def subs(src,dest,mapping):
    def secs(s):
        h,m,s=s.split(':')
        return int(h)*3600+int(m)*60+float(s)
    lines=[];srt=[]
    for line in src.read_text(encoding='utf-8-sig').splitlines():
        if line.startswith("Dialogue:"):
            fields=line.split(',',9)
            is_text=fields[3]=='Sub'
            a,z=[remap(mapping,secs(x),not is_text) for x in fields[1:3]]
            require(z>a,"有字幕被剪掉，请检查原声入点")
            fields[1:3]=[ass_time(a),ass_time(z)]
            line=','.join(fields)
            if is_text:
                txt=re.sub(r"\{[^}]*\}","",fields[-1])
                srt.append(f"{len(srt)+1}\n{srt_time(a)} --> {srt_time(z)}\n{txt}\n")
        lines.append(line)
    text='\n'.join(lines)+'\n'
    dest.write_text(text,encoding='utf8')
    dest.with_suffix('.srt').write_text('\n'.join(srt),encoding='utf-8-sig')

def soundtrack(src,dest,mapping):
    audio=np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-nostdin','-protocol_whitelist','file,pipe','-i',src,
                         '-vn','-ar','48000','-ac','2','-f','f32le','-']),dtype='<f4').reshape(-1,2)
    clips=[];prev=0
    for _,_,n,at,_ in mapping:
        part=audio[at*2000:(at+n)*2000].copy()
        require(len(part)==n*2000,"源音频长度不足")
        if clips and prev!=at:
            ramp=np.linspace(0,1,600)[:,None]
            clips[-1][-600:]*=1-ramp
            part[:600]*=ramp
        clips.append(part);prev=at+n
    with wave.open(str(dest),'wb') as wav:
        wav.setparams((2,2,48000,0,'NONE','NONE'))
        for x in clips:wav.writeframes((np.clip(x,-1,1)*32767).round().astype('<i2').tobytes())

def render(video,audio,titles,plan,out):
    info=probe(video)
    require(abs(info['rate']-24)<.001,"仅支持 24 fps 源片")
    mapping=timeline(json.loads(plan.read_text(encoding='utf8')),info['count'])
    total=sum(x[2] for x in mapping)
    require(not out.exists(),"请选择新的输出目录，避免覆盖原片")
    out.mkdir(parents=True)
    subs(titles,out/'titles.ass',mapping)
    (out/'timeline.json').write_text(json.dumps(mapping),encoding='utf8')
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        sound=Path(tmp)/'cut.wav'
        soundtrack(audio,sound,mapping)
        # One decode. The select expression drops frames only inside designated spans.
        rules=[]
        for a,z,n,_,_ in mapping:
            if z-a==n:continue
            # Nearest output location on a line that includes both source endpoints.
            pos=f"round(round((n-{a})*{n-1}/{z-a-1})*{z-a-1}/{max(n-1,1)})"
            rules.append(f"between(n\\,{a}\\,{z-1})*not(eq(n-{a}\\,{pos}))")
        def add(terms):
            if len(terms)==1:return terms[0]
            m=len(terms)//2
            return "("+add(terms[:m])+"+"+add(terms[m:])+")"
        select="select=not("+add(rules)+")" if rules else ""
        select=(select+',' if select else '')+'setpts=N/(24*TB)'
        for captioned,name in [(False,'clean.mp4'),(True,'review.mp4')]:
            filt=select+(',ass=titles.ass' if captioned else '')
            run(['ffmpeg','-nostdin','-v','error','-i',video,'-i',sound,'-vf',filt,'-map','0:v:0','-map','1:a:0',
                 '-c:v','libx264','-preset','fast','-crf','15','-pix_fmt','yuv420p','-c:a','aac','-b:a','192k',
                 '-metadata','comment=AI 生成画面及原声 · 剪辑审看','-movflags','+faststart',name],out)
            require(probe(out/name)['count']==total,"输出帧数错误")
    return total/24

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    for arg in ('video','audio','titles','plan','out'):ap.add_argument(arg,type=Path)
    print(render(**{k:v.resolve() for k,v in vars(ap.parse_args()).items()}))
