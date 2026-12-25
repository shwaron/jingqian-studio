"""Reviewed Kling 4.5 shots. All mutations run inside the studio project lock."""
import hashlib
import http.client
import json
import re
from threading import Event
from time import monotonic
from urllib.parse import urlencode
from uuid import uuid4

from board import ROOT, board, fingerprint, now, put, read, require, review_for
from pipeline import Pipeline
import routing
import kling_api as api

RATE=4  # historical desktop list price for the 480p draft, not a plugin quote
GATE="kling-approval.json"


def check():
    trace=api.trace_id()
    with api.session() as host:
        model=api.capabilities(host,trace)
        choices=next((a["allowedValues"] for a in model["arguments"] if a["name"]=="resolution"),[])
        require("480p" in choices,"此账号暂不能使用可灵 4.5 的 480p 样片")
        return dict(connected=True,model=api.MODEL,resolutions=choices,**api.balance(host,trace))


def _gate(p):
    return read(p/GATE) if (p/GATE).is_file() else {}


def _signature(p,b,d):
    return fingerprint(dict(version=b["version"],review=review_for(p,b),progress=d,
                            storyTime=(p/"story.json").stat().st_mtime_ns))


def status(p,b):
    """Safe to call while a queue holds the write lock. No network calls."""
    from workspace import progress
    g=_gate(p)
    d=progress(p,b)
    state=g.get("status","idle")
    if state=="approved" and g.get("signature")!=_signature(p,b,d):state="stale"
    tasks=[{k:t[k] for k in ("shot","stage","task","creditsConsumed","sample","reason") if k in t}
           for t in [*d["accepted"],d["active"],*d.get("queued",[])] if t and t.get("kind")=="kling"]
    return dict(model=api.MODEL,enabled=b["settings"]["model"]==routing.KLING45,
                version=b["version"],status=state,shots=g.get("shots",[]),tasks=tasks,
                confirmation=g.get("confirmation"),time=g.get("time"),accepted=len(d["accepted"]))


def _validate(b):
    cfg=b["settings"]
    require(cfg["model"]==routing.KLING45 and cfg["resolution"]=="480p" and cfg["generate_audio"],
            "请先选择可灵 4.5 Preview，480p 原声")


def plan(p,shots):
    """Review future tail dependencies as rules. Never substitute their guide images."""
    f=Pipeline(p)
    _validate(f.b)
    require(isinstance(shots,list) and shots and
            shots==[s["id"] for s in f.b["shots"][f.i:f.i+len(shots)]],
            "请从下一镜开始连续选择，不能跳镜或重复选择")
    require(not f.d["active"] and not f.d.get("queued"),"请先验收或处理已有片段与任务")
    f.verify()
    review=review_for(p,f.b)
    items=[]
    for i in range(f.i,f.i+len(shots)):
        s=f.b["shots"][i]
        inp=routing.describe(p,f.b,f.d,i,review)
        images=inp["images"]
        roles=["first_frame"]+(["last_frame"] if inp["mode"]=="frames" else [])
        require(inp["mode"] in ("relay","frames") and not inp.get("audio") and
                [x["role"] for x in images]==roles,"4.5 样片仅支持首帧或首尾帧，不支持额外参考输入")
        require(not inp["issues"],s["id"]+" 输入异常 "+"、".join(inp["issues"]))
        require(3<=s["seconds"]<=45 and str(s["seconds"]).isdigit(),"请按整秒选择 3 到 45 秒")
        for n,image in enumerate(images):
            if i>f.i and n==0:
                require(image["source"]=="waiting_for_tail" and not image["file"],
                        "后续起幅必须使用上镜的实片尾帧")
            else:require(image["sha"] and image["file"],s["id"]+" 需先补齐输入图片")
        items.append(dict(shot=s["id"],name=s["name"],seconds=s["seconds"],mode=inp["mode"],
                          prompt=inp["prompt"],images=images))
    seconds=sum(item["seconds"] for item in items)
    data=dict(project=p.name,version=f.b["version"],model=api.MODEL,resolution="480p",
              aspectRatio="9:16",audio=True,shots=shots,seconds=seconds,items=items,
              estimatedCredits=RATE*seconds,signature=_signature(p,f.b,f.d),
              pricing="按客户端历史原价每秒 4 点估算，插件按实际扣点，赠送额度未必可用。")
    token=fingerprint([data,_gate(p).get("epoch")])
    from workflow import web_origin
    url=web_origin()+"/?"+urlencode(dict(id=p.name,view="shoot",kling=",".join(shots),plan=token))
    return dict(**data,confirmation=token,humanReview=url)


def approve(p,shots,confirmation,authorized):
    """Only the workbench's local confirmation action calls this. Not a Harness tool."""
    require(authorized is True,"请在镜前生成页明确确认本批上传与扣点")
    data=plan(p,shots)
    require(confirmation==data["confirmation"],"审核内容已变化，请重新核对本批镜头和费用")
    g=_gate(p)
    if g.get("status")=="approved" and g.get("signature")==data["signature"]:
        require(g.get("confirmation")==confirmation,"已有另一批授权，请先撤销")
    put(p/GATE,dict(status="approved",time=now(),epoch=g.get("epoch"),shots=shots,
                    confirmation=confirmation,signature=data["signature"],version=data["version"]))
    return status(p,board(p))


def revoke(p,confirmation):
    g=_gate(p)
    require(g.get("status")=="approved" and g.get("confirmation")==confirmation,"当前无此待执行授权")
    put(p/GATE,dict(status="idle",time=now(),epoch=uuid4().hex))
    return status(p,board(p,True))


def _actual(f,item):
    f.verify()
    inp=f.inputs()
    require(f.current["id"]==item["shot"] and inp["ready"] and inp["mode"]==item["mode"] and
            inp["prompt"]==item["prompt"] and not inp.get("audio") and
            len(inp["images"])==len(item["images"]),"实拍参数与审核内容不一致")
    for image,expected in zip(inp["images"],item["images"],strict=True):
        if expected["source"]=="waiting_for_tail":
            require(f.relay and image["source"]=="candidate_tail" and
                    image["sha"]==f.relay[-1]["qc"]["tail_sha"],"上镜实片尾帧不符")
        else:require(image==expected,"输入图片已变化，请重新审核")
    return inp


def _identity(inp):
    return fingerprint([inp["prompt"],inp["mode"],inp["settings"],
                        [(x["role"],x["sha"]) for x in inp["images"]]])


def _submit(f,item,trace,host,model,stop,review,confirmation):
    inp=_actual(f,item)
    paths=[]
    for image in inp["images"]:
        path=(f.root/image["file"]).resolve()
        require(path.is_relative_to(f.root.resolve()) and path.is_file(),"仅可使用本项目内经审核的图片")
        paths.append(path)
    urls=[]
    for path,image in zip(paths,inp["images"],strict=True):
        if stop.is_set():return None
        urls.append(api.upload(host,trace,path,image["sha"]))
    params=api.request(model,trace,item,urls)
    require(_actual(f,item)==inp and review_for(f.root,f.b)==review,"审核或实际输入已变化，停止提交")
    if stop.is_set():return None
    balance=api.balance(host,trace)
    require(balance["credits"]>=RATE*item["seconds"],"可用灵感值低于单镜预估，已停止提交")
    if stop.is_set():return None
    job=f.begin(item["shot"],"kling")
    job.update(stage="unconfirmed",trace=trace,mode=item["mode"],model=api.MODEL,confirmation=confirmation,
               inputHash=inp["inputHash"],identity=_identity(inp),reviewHash=fingerprint(review))
    f.save()
    # Single attempt. A timeout or malformed reply leaves a durable unconfirmed take.
    answer=host.call("image_to_video",params)
    task=answer.get("generationId")
    require(type(task) in (str,int) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}",str(task)),
            "未收到有效可灵任务编号，请核对平台记录，禁止直接重发")
    job.update(task=str(task),stage="processing")
    cost=answer.get("creditsConsumed")
    if type(cost) in (int,float) and cost>=0:job["creditsConsumed"]=cost
    f.save()
    return job


_DONE={"success","succeed","succeeded","completed","finished","done"}
_FAILED={"failure","failed","fail","cancelled","canceled","expired","rejected","error","deleted"}


def _sync(f,job,host,stop,wait):
    sid=job["shot"]
    if job["stage"]!="inspect":
        end=monotonic()+wait
        while True:
            if stop.is_set():return "已停止等待，提交过的镜头需同步原任务，不会重新提交"
            result=host.call("query_tasks",dict(generationId=job["task"],taskTraceId=job["trace"]))
            require(str(result.get("generationId",job["task"]))==job["task"],"可灵返回的任务编号不符")
            state=str(result.get("status","")).lower()
            if state in _FAILED:
                job.update(stage="stopped",reason=state)
                f.save()
                return sid+" 可灵任务失败，请核对后退回，不会自动重拍"
            if state in _DONE:break
            if state not in ("pending","submitted","processing","generating","running","queued","waiting",
                             "queueing","queuing","in_progress","created") or monotonic()+30>end:
                return sid+" 尚未取得结果，请稍后同步已有任务"
            stop.wait(30)
        works=result.get("works")
        require(isinstance(works,list) and len(works)==1 and isinstance(works[0],dict)
                and str(works[0].get("status","success")).lower() in _DONE and works[0].get("url"),
                "可灵未返回唯一的可用视频，请核对已有任务")
        work=works[0]
        sample=work.get("sampleInfo") or result.get("sampleInfo") or {}
        job["sample"]={k:sample[k] for k in ("isSample","ttlDays","expireTime") if k in sample
                       and isinstance(sample[k],(int,float,bool,str)) and re.fullmatch(r"[0-9a-zA-Z .:+-]{1,64}",str(sample[k]))}
        upgrade=work.get("canUpscaleFinal",result.get("canUpscaleFinal"))
        if type(upgrade) is bool:job["sample"]["canUpscaleFinal"]=upgrade
        cost=result.get("creditsConsumed")
        if type(cost) in (int,float) and 0<=cost<float("inf"):job["creditsConsumed"]=cost
        job["stage"]="download"
        f.save()
        api.download(work["url"],f.base/job["take"]/"clip.mp4")
        job["stage"]="inspect"
        f.save()
    q=f.inspect(sid)["qc"]
    if q["warnings"] or not q.get("audio",{}).get("ok"):
        return sid+" 画面或原声检查异常，已暂停接力，请验收"
    return ""


def authorized_plan(p,confirmation):
    g=_gate(p)
    require(g.get("status")=="approved" and confirmation and g.get("confirmation")==confirmation,
            "请先到镜前生成页审核并授权这批镜头，已使用或撤销的授权不能复用")
    data=plan(p,g["shots"])
    require(data["confirmation"]==confirmation,"版本、分镜审批或实拍输入已变化，请重新审核")
    return data


def enqueue(p,confirmation,port=None):
    """Send only an already granted plan to the local worker. No proxies, redirects or retries."""
    from workflow import web_port
    if port is None:port=web_port()
    data=authorized_plan(p,confirmation)
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=6)
    try:
        conn.request("GET","/health")
        health=json.loads(conn.getresponse().read(4096))
        require(health.get("app")=="jingqian-studio" and
                health.get("root")==hashlib.sha256(str(ROOT).encode()).hexdigest()[:16],
                "本机端口对应其他工作台，未提交")
        conn.request("GET","/")
        meta=re.search(rb'<meta name="studio" content="([0-9a-f]{64})"',conn.getresponse().read(500000))
        require(meta,"无法识别镜前本机会话，未提交")
        payload=dict(op="klingGenerate",useGrant=True,id=p.name,version=data["version"],
                     shots=data["shots"],confirmation=confirmation)
        conn.request("POST","/api/action",json.dumps(payload).encode(),{
            "Content-Type":"application/json","X-Studio":meta[1].decode(),"Origin":f"http://127.0.0.1:{port}"})
        response=conn.getresponse()
        result=json.loads(response.read(8192))
        require(response.status==200 and result.get("job"),"未确认入队，请先查看镜前已有任务，勿重复提交")
        return dict(job=result["job"],status="queued",shots=data["shots"],version=data["version"],
                    ui=f"http://127.0.0.1:{port}/?id={p.name}&view=shoot")
    except (OSError,http.client.HTTPException,json.JSONDecodeError):
        raise ValueError("未收到镜前工作台的入队确认，请检查本机服务和可灵进度，勿重复提交") from None
    finally:
        conn.close()


def run(p,confirmation,stop=None,wait=600):
    g=_gate(p)
    data=authorized_plan(p,confirmation)
    f=Pipeline(p)
    review=review_for(p,f.b)
    require(_signature(p,f.b,f.d)==data["signature"],"执行前项目有变化，请重新审核")
    stop=stop or Event()
    trace=api.trace_id()
    # Burn authorization before any external IO. Failure never grants an automatic retry.
    put(p/GATE,dict(g,status="consumed",time=now(),epoch=uuid4().hex))
    reason=""
    with api.session() as host:
        model=api.capabilities(host,trace)
        for item in data["items"]:api.validate(model,item)
        require(api.balance(host,trace)["credits"]>=data["estimatedCredits"],"当前余额低于整批估算，未上传素材或生成")
        for item in data["items"]:
            if stop.is_set():
                reason="已停止后续提交"
                break
            require(review_for(p,f.b)==review,"分镜审核记录已变化")
            job=_submit(f,item,trace,host,model,stop,review,confirmation)
            if job is None:
                reason="已停止后续提交"
                break
            reason=_sync(f,job,host,stop,wait)
            if reason:break
            f.relay.append(job)
            f.i+=1
            if job.get("creditsConsumed",0)>RATE*item["seconds"] and item!=data["items"][-1]:
                reason="本镜实际扣点高于估算，后续未提交，请重新核对费用"
                break
    return dict(**status(p,f.b),reason=reason)


def resume(p,shot):
    """Recover the last known generationId only. Never upload, generate or start another shot."""
    f=Pipeline(p)
    _validate(f.b)
    jobs=[f.d["active"],*f.d.get("queued",[])]
    require(jobs[0] and all(j["stage"]=="review" for j in jobs[:-1]),"没有可同步的接力任务")
    f.relay=jobs[:-1]
    f.i+=len(f.relay)
    job=f.active(shot)
    require(job["kind"]=="kling" and job["stage"] in ("processing","download","inspect") and
            job.get("task") and job.get("trace"),"只能同步已记录编号的可灵任务，请先核对平台记录")
    f.verify()
    require(job["identity"]==_identity(f.inputs()) and job["reviewHash"]==fingerprint(review_for(p,f.b)),
            "原任务输入或审批已变化，不能导入")
    if job["stage"]=="inspect":
        reason=_sync(f,job,None,Event(),0)
    else:
        with api.session() as host:
            api.capabilities(host,job["trace"])
            reason=_sync(f,job,host,Event(),0)
    return dict(**status(p,f.b),reason=reason)
