"""Mirror Studio, Windows local web application. Loopback only, user-initiated actions only."""
import argparse
import os
import harness_http
import hashlib
import json
import mimetypes
import re
import secrets
import shutil
import subprocess
import threading
import time
import urllib.parse as url
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import zipfile
from board import ROOT,DEFAULT,project,read,put,board,stamp,now,require,lock,review_for,record,build,digest,fingerprint
import workspace as w
import animatic
import director
import workflow
import binding
import seedream
import kling
import kling_edit
from pipeline import Pipeline

PORT=18736
WEB=ROOT/"web"
BG={"speech","batch","seedream","submit","resume","ingest","assemble","director","recover","preview"}
BG.update({"klingGenerate","klingResume","klingEdit"})
GATE=threading.Lock()
BUSY={}
BATCH_STOPS={}

def link(root,file):
    return "/media/"+root.name+"/"+url.quote(file.relative_to(root).as_posix())

def animatic_media(root,rel):
    if len(rel.parts)!=2 or rel.parts[0]!="animatic":return False
    if rel.name in animatic.FILES.values():return True
    return animatic.allow_thumbnail(root,rel.name)

def scenes(root):
    with GATE:busy=BUSY.get(root.name)
    current=w.index(root)
    current["kling"]=kling.status(root,current["b"])
    current["animatic"]=animatic.describe(root,current["b"],lambda file:link(root,file))
    current["art"]=seedream.catalog(root,current["b"],current["inputs"],current["proposals"])
    current["harnessConfig"]=workflow.client_config()
    current["bindingGuide"]=dict(modes=binding.MODES,headings=binding.HEADINGS,fields=binding.FIELDS,
                          prompts={a["key"]:binding.draw_prompt(a,current["b"]["look"]) for a in current["b"].get("assets",[])})
    current["jobs"]=[read(f) for f in sorted((root/"jobs").glob("*.json"),reverse=True)[:25]]
    with GATE:
        current["busy"]=BUSY.get(root.name) or busy
        for j in current["jobs"]:
            if j["id"] in BATCH_STOPS:j["stopping"]=BATCH_STOPS[j["id"]].is_set()
    for job in current["jobs"]:
        if job["status"]=="running" and job["id"]!=current["busy"]:
            job.update(status="failed",error="任务记录未正常结束。请先核实已有进度，勿重复付费。")
    return current

def dispatch(p,a,file=None,stop=None):
    op=a["op"]
    # This read-only account check can take a while. Do not block timeline work.
    if op=="klingCheck":
        require(a.get("version")==board(p,True)["version"],"项目版本已变化。刷新页面后重试。")
        return kling.check()
    with lock(p):
        b=board(p,True)
        require(a.get("version")==b["version"],"项目版本已变化。刷新页面后重试。")
        s=a.get("shot")
        if op=="klingPlan":return kling.plan(p,a.get("shots"))
        if op=="klingRevoke":return kling.revoke(p,a.get("confirmation"))
        if op=="klingGenerate" and a.get("useGrant") is True:
            grant=kling.authorized_plan(p,a.get("confirmation"))
            require(grant["shots"]==a.get("shots"),"镜头范围与单次授权不符")
            return kling.run(p,grant["confirmation"],stop)
        if op in ("klingApprove","klingGenerate"):
            grant=kling.approve(p,a.get("shots"),a.get("confirmation"),a.get("authorized"))
            if op=="klingApprove":return grant
            return kling.run(p,grant["confirmation"],stop)
        if op=="klingResume":return kling.resume(p,s)
        if op=="klingEditPlan":return kling_edit.edit_plan(p)
        if op=="klingEdit":return kling_edit.edit(p,cuts=a.get("cuts"),subtitles=a.get("subtitles",False))
        if op=="artPlan":return seedream.plan(p,b,a.get("key"),a.get("model",""),a.get("prompt",""))
        if op=="seedream":return seedream.generate(p,b,a)
        if op=="review":
            require(w.ready(b),"补齐关键帧后才可审核")
            require(a.get("base")==review_for(p,b).get("time"),"审核已被更新，请刷新后重试")
            record(p,b,a["form"],"studio")
            build(p,b)
        elif op=="diff":
            from harness import revision_key
            draft=board(p,True,a["story"])
            changes=w.impact(b,draft)
            changes["previewId"]=revision_key(p,b,a["story"])
            changes["prompts"]=[dict(id=s["id"],prompt=s["prompt"]) for i,s in enumerate(draft["shots"])
                                if i>=len(b["shots"]) or s["prompt"]!=b["shots"][i]["prompt"]]
            changes["plans"]=[s.get("inputPlan") for s in draft["shots"]]
            return changes
        elif op=="edit":
            from harness import write_revision,revision_key
            # Older local UI clients already send a versioned full document.
            return write_revision(p,b,a["story"],str(a["label"])[:100],a.get("previewId",revision_key(p,b,a["story"])))
        elif op=="restore":return w.restore(p,b,a["target"])
        elif op=="recover":w.recover(p,a["target"])
        elif op=="frame":return w.set_frame(p,b,a["key"],file)
        elif op=="mix":
            from media import run
            probe=json.loads(run(["ffprobe","-v","error","-protocol_whitelist","file,pipe","-of","json",
                "-show_entries","stream=codec_type:format=duration",file]))
            require(any(x.get("codec_type")=="audio" for x in probe["streams"]),"未检测到音频轨道")
            put(p/"mix.json",dict(name=file.name,seconds=float(probe["format"]["duration"])))
        elif op=="export":return dict(url=link(p,w.export(p,b)))
        elif op=="speech":w.speech.scan(p,b,w.progress(p,b))
        elif op=="preview":w.media.preview(p,b)
        elif op=="director":
            proposal=director.propose(b,read(p/"story.json"),review_for(p,b),a["kind"],a["direction"])
            key=stamp()
            if a["kind"]!="audit":board(p,True,proposal)
            put(p/"proposals"/(key+".json"),dict(id=key,version=b["version"],time=now(),kind=a["kind"],data=proposal))
        elif op=="applyArtSet":
            ids=a.get("proposals")
            require(isinstance(ids,list) and 0<len(ids)<=100 and a.get("confirmed") is True,"请先确认本组候选图")
            items=[]
            pictures={}
            for key in ids:
                require(isinstance(key,str) and re.fullmatch("[0-9a-f]{28}",key),"无效候选图")
                item=read(p/"proposals"/(key+".json"))
                require(item["id"]==key and item["kind"]=="harness" and item.get("media") and workflow.applicable(p,b,item),"候选图已失效，请重新核对")
                target=item["media"]["key"]
                require(target not in pictures,"每项只能选择一个版本")
                pictures[target]=workflow.proposal_png(p,item)
                items.append(item)
            result=w.set_artwork(p,b,pictures,f"采纳 {len(items)} 张候选图")
            version=board(p,True)["version"]
            for item in items:
                item.update(decision="applied",appliedVersion=version,reviewed=now())
                put(p/"proposals"/(item["id"]+".json"),item)
            return result
        elif op in ("apply","decline"):
            k=a["proposal"]
            require(re.fullmatch("[0-9a-f-]+",k),"无效草案")
            item=read(p/"proposals"/(k+".json"))
            require(item["kind"]!="audit" and workflow.applicable(p,b,item),"草案版本或审核已改变，请基于当前版本重新提交")
            if op=="decline":
                require(item["kind"]=="harness" and isinstance(a.get("note"),str) and 0<len(a["note"].strip())<=2000,"请填写退回原因")
                item.update(decision="returned",feedback=a["note"].strip(),reviewed=now())
                put(p/"proposals"/(k+".json"),item)
                return {}
            if item.get("media"):
                result=w.set_frame(p,b,item["media"]["key"],workflow.proposal_png(p,item))
            else:
                result=w.replace(p,b,item["data"],item.get("label","采纳导演草稿"))
            if item["kind"]=="harness":
                item.update(decision="applied",appliedVersion=board(p,True)["version"],reviewed=now())
                put(p/"proposals"/(k+".json"),item)
            return result
        elif op=="pack":
            folder,_=Pipeline(p).package(s)
            bundle=folder/("kling.zip" if b["settings"]["model"] in (w.KLING,w.routing.KLING45) else "seedance.zip")
            with zipfile.ZipFile(bundle,"w") as z:
                order=read(folder/"输入清单.json")["order"]
                for name in (*order,"输入清单.json","prompt.txt","导演表演单.md","request.json","交接说明.txt"):
                    z.write(folder/name,name)
                if (folder/"kling-bailian.template.json").is_file():z.write(folder/"kling-bailian.template.json","kling-bailian.template.json")
            return dict(url=link(p,bundle))
        elif op=="batchPlan":
            plan=w.batch_plan(Pipeline(p),a.get("shots"))
            return dict(plan,confirmation=fingerprint(plan))
        elif op=="batch":
            require(stop is not None and a.get("authorized") is True,"请先核对批量生成费用并授权")
            return dict(reason=Pipeline(p).run_batch(a.get("shots"),a.get("confirmation"),600,stop))
        elif op=="submit":Pipeline(p).submit(s,a.get("charge"),600,reviewed=a.get("reviewed"))
        elif op=="resume":Pipeline(p).resume(s,600,a.get("tid") or None)
        elif op=="ingest":Pipeline(p).ingest(s,file)
        elif op=="accept":Pipeline(p).accept(s,a["note"],a.get("allow") is True)
        elif op=="reject":Pipeline(p).reject(s,a["note"],a.get("settled") is True)
        elif op=="rewind":Pipeline(p).rewind(s,a["note"])
        elif op=="assemble":
            mix=p/"uploads"/read(p/"mix.json")["name"] if a.get("mix") else None
            Pipeline(p).join(mix)
        else:raise ValueError("未知操作")
    return {}

def queue(app,p,a,file):
    with GATE:
        require(p.name not in BUSY,"本集还有任务正在处理。")
        jid=stamp()
        job=dict(id=jid,op=a["op"],shot=a.get("shot"),time=now(),status="running",version=a["version"])
        stop=threading.Event() if a["op"] in ("batch","klingGenerate") else None
        if stop is not None:
            ids=a.get("shots")
            require(isinstance(ids,list) and ids and all(isinstance(x,str) and re.fullmatch("S[0-9]{2,4}",x) for x in ids),"请选择镜头")
            job.update(shots=ids,shot=ids[0]+" – "+ids[-1])
        path=p/"jobs"/(jid+".json")
        put(path,job)
        BUSY[p.name]=jid
        if stop is not None:BATCH_STOPS[jid]=stop
    def execute():
        try:
            result=dispatch(p,a,file,stop)
            if job["op"]=="seedream":job.update(proposal=result["id"],shot=a["key"])
            if job["op"]=="klingEdit":job["file"]=result["file"]
            if (stop is not None or job["op"]=="klingResume") and result.get("reason"):job.update(status="paused",error=result["reason"])
            else:job.update(status="done")
        except Exception as e:
            message=str(e)[:260] if isinstance(e,(ValueError,FileNotFoundError)) else "未完成，请检查项目或模型配置"
            if isinstance(e,subprocess.TimeoutExpired):message="执行超时，请保留任务编号并检查进度"
            job.update(status="failed",error=message)
        finally:
            try:
                job["end"]=now()
                put(path,job)
            finally:
                with GATE:
                    BUSY.pop(p.name,None)
                    BATCH_STOPS.pop(jid,None)
    try:app.workers.submit(execute)
    except RuntimeError:
        with GATE:
            BUSY.pop(p.name,None)
            BATCH_STOPS.pop(jid,None)
        raise ValueError("任务未入队，工作台正在退出") from None
    return dict(job=jid)

def serve_file(req,path):
    size=path.stat().st_size
    start=0;end=size-1
    byte_range=req.headers.get("Range","")
    if byte_range:
        m=re.fullmatch(r"bytes=(\d+)-(\d*)",byte_range)
        if not m:return req.out(416,b"")
        start=int(m[1]);end=min(int(m[2] or end),end)
        if start>end:return req.out(416,b"")
    req.send_response(206 if byte_range else 200)
    if byte_range:req.send_header("Content-Range",f"bytes {start}-{end}/{size}")
    kind={".js":"text/javascript",".css":"text/css",".wav":"audio/wav",".mp4":"video/mp4",".png":"image/png",".zip":"application/zip"}.get(path.suffix,mimetypes.guess_type(str(path))[0] or "application/octet-stream")
    req.send_header("Content-Type",kind)
    req.send_header("X-Content-Type-Options","nosniff")
    req.send_header("Accept-Ranges","bytes")
    req.send_header("Content-Length",str(end-start+1))
    req.send_header("Cache-Control","private, max-age=86400" if "?v=" in req.path else "no-cache")
    req.end_headers()
    with path.open("rb") as f:
        f.seek(start)
        n=end-start+1
        while n>0:
            block=f.read(min(131072,n))
            if not block:break
            req.wfile.write(block);n-=len(block)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def out(self,code,data,kind="application/json; charset=utf-8"):
        if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; object-src 'none'; frame-ancestors 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; media-src 'self' blob:; base-uri 'none'")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)
    def allowed(self):
        return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
    def do_GET(self):
        if not self.allowed():return self.out(403,{})
        path=url.urlsplit(self.path)
        route=url.unquote(path.path)
        args=dict(url.parse_qsl(path.query))
        try:
            if route=="/":return self.out(200,(WEB/"index.html").read_text(encoding="utf-8").replace("__SESSION__",self.server.token).encode(),"text/html; charset=utf-8")
            if route=="/health":return self.out(200,{"app":"jingqian-studio","root":self.server.instance,"harness":"v1"})
            if route==harness_http.PREFIX+"schema":return self.out(200,harness_http.schema())
            if route in ("/director-sheet.js","/director-sheet.css"):return serve_file(self,WEB/route[1:])
            if route in ("/style.css","/studio.js","/acting.js","/flow.js","/flow.css","/seedream.js","/kling.js","/lucide.min.js"):return serve_file(self,WEB/route[1:])
            if route=="/api/proposal-image":
                p=project(args["id"]);k=args["proposal"]
                require(re.fullmatch("[0-9a-f]{28}",k),"无效草案")
                item=read(p/"proposals"/(k+".json"))
                require(item.get("media") and workflow.applicable(p,board(p,True),item),"草案已过期")
                return serve_file(self,workflow.proposal_png(p,item))
            if route=="/api/library":return self.out(200,w.catalog())
            if route=="/api/topics":return self.out(200,w.topics(args["day"]))
            if route=="/api/project":return self.out(200,scenes(project(args["id"])))
            if route.startswith("/media/"):
                _,_,key,name=route.split("/",3)
                base=project(key)
                file=(base/name).resolve()
                require(file.is_relative_to(base) and file.is_file(),"素材不存在")
                rel=file.relative_to(base)
                require((name==rel.as_posix() and animatic_media(base,rel)) or
                        (rel.parts[0]=="frames" and file.suffix==".png") or
                        (rel.parts[0]=="uploads" and file.suffix in (".wav",".mp3",".m4a")) or
                        (rel.parts[0] in ("exports","production") and file.suffix in (".png",".mp4",".zip",".srt",".ass",".csv")) or
                        (rel.parts[0]=="production" and file.name=="platform-tail.jpg") or
                        (rel.parts[0]=="production" and file.name.startswith("voice-") and file.suffix==".wav"),"未发布该文件")
                return serve_file(self,file)
            self.out(404,{})
        except (ConnectionResetError,ConnectionAbortedError,BrokenPipeError):pass
        except Exception as e:self.out(404,dict(error=str(e)[:180]))
    def do_POST(self):
        path=url.urlsplit(self.path).path
        if path.startswith(harness_http.PREFIX):
            def busy(key):
                with GATE:return isinstance(key,str) and key in BUSY
            return harness_http.post(self,path[len(harness_http.PREFIX):],busy)
        if not self.allowed() or self.headers.get("Origin")!="http://"+self.headers["Host"]:
            return self.out(403,dict(error="请从本机工作台操作"))
        if self.headers.get("X-Studio")!=self.server.token:
            return self.out(403,dict(code="session_expired",error="工作台会话已更新，本次操作未执行。请刷新页面后重试。"))
        try:
            parsed=url.urlsplit(self.path)
            length=int(self.headers.get("Content-Length","0"))
            file=None
            if parsed.path=="/api/upload":
                a=dict(url.parse_qsl(parsed.query))
                op=a["op"];ext=a["ext"].lower()
                require(ext in {"frame":[".png"],"ingest":[".mp4",".mov"],"mix":[".wav",".m4a",".mp3"]}[op],"素材格式不符")
                p=project(a["id"])
                require(p.is_dir() and p.name not in BUSY and 0<length<=(22_000_000 if op=="frame" else 800_000_000),"文件过大或项目忙")
                file=p/"uploads"/(stamp()+ext)
                file.parent.mkdir(exist_ok=True)
                with file.open("xb") as target:
                    while length:
                        chunk=self.rfile.read(min(length,131072))
                        require(chunk,"文件不完整")
                        length-=len(chunk)
                        target.write(chunk)
            elif parsed.path=="/api/action":
                require(0<length<2000000,"请求数据过大")
                a=json.loads(self.rfile.read(length))
                op=a["op"]
                if op=="create":
                    p=project("film-"+stamp())
                    w.create(p,a.get("day"),a.get("number"),a.get("title",""),a.get("idea",""))
                    return self.out(200,dict(id=p.name))
                if op=="stop":
                    require(not BUSY,"请先等待任务完成")
                    self.out(200,{"ok":True})
                    threading.Thread(target=self.server.shutdown,daemon=True).start()
                    return
                p=project(a["id"])
                if op=="stopBatch":
                    with GATE:
                        jid=BUSY.get(p.name)
                        require(jid and jid==a.get("job") and jid in BATCH_STOPS,"批次已结束或发生变化")
                        BATCH_STOPS[jid].set()
                    return self.out(200,dict(ok=True))
                require(op not in ("frame","ingest","mix"),"需要上传文件")
            else:return self.out(404,{})
            require(p.name not in BUSY,"本项目正在处理，请完成后继续")
            if op in BG:return self.out(200,queue(self.server,p,a,file))
            self.out(200,dispatch(p,a,file))
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OSError,subprocess.SubprocessError) as e:
            self.out(409,dict(error=str(e)[:250]))
class LocalApp(ThreadingHTTPServer):
    # Windows permits two SO_REUSEADDR listeners on a single port. Use the
    # existing workbench or switch to the upgrade port instead.
    allow_reuse_address = os.name!="nt"
    def __init__(self,port):
        super().__init__(("127.0.0.1",port),Handler)
        self.token=secrets.token_hex(32)
        client_key=os.environ.get("JINGQIAN_HARNESS_TOKEN","")
        self.harness_token=client_key if re.fullmatch(r"[!-~]{32,256}",client_key) else ""
        self.instance=hashlib.sha256(str(ROOT).encode()).hexdigest()[:16]
        self.workers=ThreadPoolExecutor(max_workers=3)
    def server_close(self):
        super().server_close()
        if hasattr(self,"workers"):self.workers.shutdown(wait=True)
def main():
    args=argparse.ArgumentParser()
    args.add_argument("--open",action="store_true")
    args.add_argument("--port",type=int,default=None)
    opts=args.parse_args()
    companion=opts.port is not None and opts.port!=PORT
    ports=[opts.port] if opts.port is not None else list(dict.fromkeys([workflow.web_port(),PORT,PORT+1]))
    for port in ports:
        origin=f"http://127.0.0.1:{port}/"
        try:
            service=LocalApp(port)
            break
        except OSError:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(origin+"health",timeout=2) as check:
                info=json.load(check)
                require(info.get("root")==hashlib.sha256(str(ROOT).encode()).hexdigest()[:16],"端口冲突")
            if not info.get("harness") and opts.port is None:
                companion=True
                continue
            if opts.open:webbrowser.open(origin)
            return
    else:raise RuntimeError("请通过 --port 指定可用的本机端口。")
    with service:
        put(ROOT/".workbench-port",str(service.server_port))
        for f in (() if companion or service.server_port!=PORT else PROJECTS_JOBS()):
            d=read(f)
            if d["status"]=="running":
                put(f,dict(d,status="failed",error="上次程序中断，请检查已有任务号，不要重复提交。"))
        if opts.open:webbrowser.open(origin)
        try:service.serve_forever()
        except KeyboardInterrupt:pass
def PROJECTS_JOBS():return w.PROJECTS.glob("*/jobs/*.json")
if __name__=="__main__":main()
