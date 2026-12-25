"""Shared, on-demand production state for the canvas and external harnesses."""
from pathlib import Path
from collections import Counter
import json
import sys
import re
import binding
import routing
from board import (ROOT,project,board,read,put,digest,require,now,stamp,review_for,
                   is_approved,fingerprint)
import workspace as w

def web_port():
    try:
        n=int((ROOT/".workbench-port").read_text(encoding="ascii").strip())
        if 1024<=n<=65535:return n
    except (ValueError,OSError):pass
    return 18736

def web_origin():
    return f"http://127.0.0.1:{web_port()}"

def client_config():
    engine=Path(sys.executable)
    if engine.name.lower()=="pythonw.exe":
        engine=engine.with_name("python.exe")
    return {"mcpServers":{"jingqian":{"command":str(engine),"args":["-X","utf8",str(ROOT/"harness.py"),"mcp"]}}}

def entity_map(b):
    return {a["key"]:a for a in b.get("assets",[])}

def index_of(b,shot):
    for i,s in enumerate(b["shots"]):
        if s["id"]==shot:return i
    raise ValueError("找不到镜头 "+str(shot))

def find_issues(b):
    issues=[dict(severity="warning",**i) for i in w.audit(b)]
    assets=entity_map(b)
    for s in b["shots"]:
        def flag(msg):issues.append(dict(severity="missing",id=s["id"],message=msg))
        for problem in s.get("inputPlan",{}).get("issues",[]):flag(problem)
        if "bindings" not in s:flag("需补充出镜身份、场景及动作绑定")
        if not s.get("direction"):flag("需要表演分段与台词归属")
        for key in s.get("refs",[]):
            a=assets[key]
            if not a.get("profile"):flag(a["name"]+" 还没有完整设定")
            if not a.get("sha") and (not routing.relay(s) or any(c["key"]==key for c in routing.files_for(s))):flag(a["name"]+" 待补参考图")
    for key,a in assets.items():
        if not w.usage(b,key):issues.append(dict(id=key,severity="info",message=a["name"]+" 尚未用于任何镜头"))
    return issues

def endpoint(b,prod,i):
    s=b["shots"][i];frames=b["frames"]
    first=frames[i];last=frames[i+1]
    chain=prod["accepted"]+prod.get("relay",[])
    previous=chain[i-1] if i and i<=len(chain) else None
    source="approved_tail" if i<=len(prod["accepted"]) else "candidate_tail"
    actual=("production/"+b["version"]+"/"+previous["take"]+"/"+w.media.relay_name(previous["qc"])) if previous else ""
    return dict(first=dict(role=routing.roles(s)[0],guide=f"K{i:02}",guideFile=first["file"],
                file=actual or (first["file"] if not i and first["sha"] else None),
                source=source if previous else ("waiting_for_tail" if i else "opening_frame"),
                sha=previous["qc"]["tail_sha"] if previous else (None if i else first["sha"]),
                previous=f"S{i:02}" if i else None),
                last=None if routing.relay(s) else dict(role=routing.roles(s)[1],guide=f"K{i+1:02}",file=last["file"] if last["sha"] else None,sha=last["sha"]),
                text=s["prompt"],duration=s["seconds"],settings=routing.settings_for(b,s),references=routing.files_for(s))

def status(b,form,prod,outputs=(),proposals=()):
    shots=b["shots"];n=len(shots);assets=entity_map(b)
    first=next((x["id"] for x in form["decisions"] if x["decision"]!="approve"),None)
    review=Counter(x["decision"] for x in form["decisions"])
    needed=routing.required_frames(b)
    frame_count=sum(bool(b["frames"][k]["sha"]) for k in needed)
    mapped=sum("bindings" in s for s in shots)
    complete=sum(bool(a.get("profile")) for a in assets.values())
    images=sum(bool(a.get("sha")) for a in assets.values())
    required={k for s in shots if not routing.relay(s) for k in s.get("refs",[])}
    required.update(x["key"] for s in shots for x in routing.files_for(s))
    rich=sum(bool(s.get("direction")) for s in shots)
    accepted=len(prod["accepted"])
    issues=find_issues(b)
    steps=[]
    def step(key,name,num,total,action):
        steps.append(dict(key=key,name=name,num=num,total=total,complete=bool(total and num==total),action=action))
    step("script","剧本",rich,n,"script")
    step("assets","设定",complete,len(assets),"assets")
    if any(routing.relay(s) for s in shots):
        step("reference","参考图",sum(bool(assets[k].get("sha")) for k in required),len(required),"assets")
        if not required:steps[-1]["complete"]=True
    else:step("reference","参考图",images,len(assets),"assets")
    step("bindings","绑定",mapped,n,"flow")
    step("frames","关键帧",frame_count,len(needed),"assets")
    step("review","分镜审核",review["approve"],n,"board")
    step("shoot","实片验收",accepted,n,"shoot")
    step("edit","剪辑交付",int(bool(outputs)),1,"edit")
    current=next((s["key"] for s in steps if not s["complete"]),"done")
    next_shot=None
    who="harness"
    if proposals:current="proposal";task="在工作台审阅现有草案，决定是否采纳";who="human"
    elif not n:current="script";task="从简报拆镜，建立项目设定和分镜草案"
    elif review["change"]:current="revise";task="按已退回意见修改分镜，先预览影响范围";next_shot=next(x["id"] for x in form["decisions"] if x["decision"]=="change")
    elif current=="script":task="补充分镜表演设计"
    elif current=="assets":task="建立角色、场景与道具设定"
    elif current=="reference":task="按设定准备独立参考图"
    elif current=="bindings":task="补齐镜头绑定和台词归属"
    elif current=="frames":task="按首尾接点补齐关键帧"
    elif current=="review":task="等待人工审核分镜";who="human";next_shot=first
    elif current=="shoot":
        next_shot=shots[accepted]["id"];who="human"
        task="处理现有实片任务，勿重复提交" if prod["active"] else "核对输入与费用，人工选择生成或导入"
    elif current=="edit":task="核对成片与声音交付";who="human"
    else:task="已交付";who="done"
    return dict(project=b["project"],title=b["title"],version=b["version"],steps=steps,
                next=dict(step=current,owner=who,shot=next_shot,action=task),
                counts=dict(assets=len(assets),profiled=complete,referenceImages=images,
                    shots=n,bindings=sum(len(s.get("bindings",[])) for s in shots),
                    voices=sum(len(s.get("lines",[])) for s in shots),
                    beats=sum(len(s.get("direction",{}).get("beats",[])) for s in shots),
                    review=dict(review),accepted=accepted,frames=frame_count),
                issues=issues,proposalIds=[x["id"] for x in proposals],
                policy=dict(remoteGeneration=False,humanReview=True,imageInputs=sorted({r for s in shots for r in routing.roles(s)}),mutuallyExclusive=True),
                ui=web_origin()+"/?id="+b["project"]+"&view=flow")

def graph(b,form,prod,shot=None):
    nodes={};edges=[]
    def node(id,kind,name,**data):
        nodes[id]=dict(id=id,kind=kind,name=name,**data)
        return id
    def edge(src,dst,rel,**data):
        edges.append(dict(source=src,target=dst,relation=rel,**data))
    assets=entity_map(b)
    if shot:index_of(b,shot)
    else:
        for k,a in assets.items():
            node("asset:"+k,"asset",a["name"],category=a["kind"],file=a.get("ref"),sha=a.get("sha"))
    for i,s in enumerate(b["shots"]):
        sid=s["id"]
        if shot and shot!=sid:continue
        target=node("shot:"+sid,"shot",s["name"],seconds=s["seconds"],scene=s.get("scene",""))
        for x in s.get("bindings",[{"key":k} for k in s.get("refs",[])]):
            a=assets[x["key"]]
            src=node("asset:"+x["key"],"asset",a["name"],category=a["kind"],file=a.get("ref"),sha=a.get("sha"))
            edge(src,target,"binding",**x)
            if x.get("link"):edge(src,"asset:"+x["link"],"contact",shot=sid)
        for j,c in enumerate(s.get("direction",{}).get("beats",[]),1):
            for k in c.get("subjects",[]):edge("asset:"+k,target,"action",beat=j)
        for j,v in enumerate(s.get("direction",{}).get("voices",[]),1):
            if "actor" in v:edge("asset:"+v["actor"],target,"voice",line=j,mode=v["kind"])
        text=node("prompt:"+sid,"prompt",sid+" 生成词",size=len(s["prompt"]))
        edge(target,text,"compiles")
        for c in routing.files_for(s):
            edge("asset:"+c["key"],text,"reference_image",number=c["number"])
        review=node("review:"+sid,"review",sid+" 审核",decision=form["decisions"][i]["decision"])
        edge(text,review,"requires_review")
        gen=node("take:"+sid,"take",sid+" 实片",accepted=i<len(prod["accepted"]))
        edge(review,gen,"human_gate")
        for n in ([i] if routing.relay(s) else [i,i+1]):
            f=b["frames"][n];key=f"K{n:02}"
            src=node("frame:"+key,"frame",key,file=f["file"],sha=f["sha"])
            edge(src,gen,"guide_first" if i and n==i else routing.roles(s)[n-i],number=n-i+1)
        if i:
            prev=f"S{i:02}"
            if "take:"+prev not in nodes:node("take:"+prev,"take",prev+" 实片",accepted=i<=len(prod["accepted"]))
            edge("take:"+prev,gen,"approved_tail",ready=i<=len(prod["accepted"]))
    return dict(project=b["project"],version=b["version"],nodes=list(nodes.values()),edges=edges)

def bound_rows(b,s):
    result=[]
    for row,a,v in binding.assignments(s,entity_map(b)):
        result.append({**row,"name":a["name"],"category":a["kind"],"stateName":v["name"],
                      "stateText":v["note"],"ref":a.get("ref"),"sha":a.get("sha"),
                      "linkedBy":[x["key"] for x in s.get("bindings",[]) if x.get("link")==row["key"]],
                      "beats":[n+1 for n,c in enumerate(s.get("direction",{}).get("beats",[])) if row["key"] in c.get("subjects",[])],
                      "lines":[n+1 for n,c in enumerate(s.get("direction",{}).get("voices",[])) if row["key"]==c.get("actor")]})
    return result
def continuity(b,prod,key):
    """Trace an identity through its shot appearances, dialogue and reference endpoints."""
    items=[]
    for i in w.usage(b,key):
        s=b["shots"][i];d=s.get("direction",{})
        endpoints=endpoint(b,prod,i)
        box=next((x for x in bound_rows(b,s) if x["key"]==key),None)
        lines=[dict(number=j+1,start=line[0],end=line[1],text=line[2],**v)
               for j,(line,v) in enumerate(zip(s.get("lines",[]),d.get("voices",[]))) if v.get("actor")==key]
        beats=[dict(number=j+1,label=c["label"],start=d["beats"][j-1]["end"] if j else 0,
                    end=c["end"],action=c["action"],expression=c["expression"])
               for j,c in enumerate(d.get("beats",[])) if key in c.get("subjects",[])]
        items.append(dict(shot=s["id"],name=s["name"],start=s["start"],seconds=s["seconds"],
                          binding=box,actions=beats,dialogue=lines,first=endpoints["first"],last=endpoints["last"]))
    return items

def applicable(p,b,item):
    return (item["version"]==b["version"] and not item.get("decision") and
            (not item.get("reviewBase") or item["reviewBase"]==fingerprint(review_for(p,b))))

def proposal_png(p,item):
    media=item["media"];sha=media["sha"]
    require(re.fullmatch("[0-9a-f]{64}",sha),"素材版本号错误")
    path=p/"library"/(sha+".png")
    require(path.is_file() and digest(path)==sha,"待审核素材已丢失")
    return path

def stage(p,b,doc,label,report,extra=None):
    require(isinstance(label,str) and 0<len(label.strip())<=160,"草案说明限 1 到 160 字")
    base_review=fingerprint(review_for(p,b))
    key=fingerprint(dict(version=b["version"],draft=doc,review=base_review,label=label,media=extra))[:28]
    target=p/"proposals"/(key+".json")
    if not target.exists():
        put(target,dict(id=key,kind="harness",time=now(),version=b["version"],reviewBase=base_review,
                        data=doc,label=label,impact=report,media=extra))
    result=read(target)
    return dict(**report,id=key,status=result.get("decision","pending"),
                  humanReview=f"{web_origin()}/?id={b['project']}&view=flow&proposal={key}",
                message="此前已退回，请读取意见并修订后另交。" if result.get("decision")=="returned" else "已保存到本机草案箱，等待用户在工作台决定。当前项目、审核与视频任务未改变。")

def stage_art(p,b,key,file,label,origin=None,audition=None):
    frame=re.fullmatch("K[0-9]{2}",key)
    require((frame and int(key[1:])<len(b["frames"])) or key in entity_map(b),"镜号或资产不存在")
    from PIL import Image
    require(0<file.stat().st_size<22_000_000,"单张图片需小于 22 MB")
    with Image.open(file) as im:
        width,height=im.size
        require(im.format=="PNG" and max(im.size)<=4096 and min(im.size)>0,"PNG 长边须不超过 4096")
        if frame:
            from board import check_shape
            check_shape(b["settings"],width,height,key)
        im.verify()
    sha=w.pack_frame(p,file)
    previous=b["frames"][int(key[1:])]["sha"] if frame else entity_map(b)[key].get("sha")
    require(previous!=sha,"素材与当前图片相同")
    affected=[i for i in (int(key[1:])-1,int(key[1:])) if 0<=i<len(b["shots"])] if frame else w.usage(b,key)
    if not frame:
        affected_video=[i for i in affected if any(c["key"]==key for c in routing.files_for(b["shots"][i]))]
    else:affected_video=affected
    report=dict(version=b["version"],direct=[f"S{i+1:02}" for i in affected],
                relay=[f"S{i+1:02}" for i in range(min(affected_video),len(b["shots"]))] if affected_video else [],issues=[])
    media=dict(key=key,sha=sha,width=width,height=height)
    if origin:media["origin"]=origin
    if audition:media["audition"]=audition
    return stage(p,b,read(p/"story.json"),label,report,media)
