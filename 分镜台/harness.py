"""Run 'python -X utf8 harness.py list', '... call studio_list' or '... mcp'."""
from __future__ import annotations
import json, os, sys, inspect, site, re, argparse
from copy import deepcopy
from pathlib import Path
from typing import Any, Literal, get_type_hints
from contextlib import contextmanager

HERE=Path(__file__).resolve().parent
LIBS=HERE/".harness-libs"
if LIBS.is_dir():
    sys.path.insert(0,str(LIBS))
    site.addsitedir(str(LIBS))   # pywin32's .pth registers its own DLLs on Windows.
import board as base
import routing
from board import board,require,read,put,review_for,lock,fingerprint
import workspace as w, workflow as flow, binding, director
from pydantic import BaseModel, Field, ConfigDict, create_model

TOOLS={}
def expose(fn=None,*,write=False):
    def register(f):
        hints=get_type_hints(f)
        args={k:(hints[k],... if v.default is inspect.Parameter.empty else v.default)
              for k,v in inspect.signature(f).parameters.items()}
        model=create_model(f.__name__+"_args",__config__=ConfigDict(extra="forbid",strict=True),**args)
        TOOLS[f.__name__]=(f,model,write)
        return f
    return register(fn) if fn else register

@contextmanager
def current(project:str,version:str|None=None):
    p=base.project(project)
    require((p/"story.json").is_file(),"项目不存在，请先通过 studio_list 查询")
    with lock(p):
        b=board(p,True)
        if version is not None:
            require(version==b["version"],"STALE_VERSION 项目已修改，请重新读取 studio_status 并基于新版本修订")
        yield p,b

def paths(p):
    return dict(root=str(p),story=str(p/"story.json"),frames=str(p/"frames"),inbox=str(p/"inbox"))

def summary(p,b):
    d=w.index(p)
    info=flow.status(b,d["form"],d["progress"],d["outputs"],d["proposals"])
    info["files"]=paths(p)
    info["generation"]=[dict(shot=s["id"],mode=d["mode"],images=len(d["images"]),issues=d["issues"],
                     reason=s.get("inputPlan",{}).get("reason","旧版首尾帧"),
                     reviewUrl=info["ui"]+"&inputs="+s["id"]) for s,d in zip(b["shots"],d["inputs"],strict=True)]
    info["shots"]=[dict(id=s["id"],name=s["name"],seconds=s["seconds"],start=s["start"],scene=s.get("scene"),assets=s.get("refs",[]),
                        decision=dec["decision"],note=dec["note"]) for s,dec in zip(b["shots"],d["form"]["decisions"],strict=True)]
    info["active"]=({k:d["progress"]["active"].get(k) for k in ("shot","stage")} if d["progress"]["active"] else None)
    info["proposals"]=[{k:x.get(k) for k in ("id","time","kind","label")} for x in d["proposals"]]
    info["outputs"]=d["outputs"]
    info["preview"]=d["preview"]
    return info

@expose
def studio_list()->dict[str,Any]:
    """列出可用项目、选题日期及接入协议。没有项目时可调用 studio_create。"""
    cat=w.catalog()
    return dict(protocol="jingqian/1",projects=cat["episodes"],topicDays=cat["dates"],guide=str(HERE/"HARNESS.md"),
                commands=["studio_status","studio_assets","studio_shot","studio_graph","studio_preview","studio_propose"],
                authority="本地读取、建空项目、提交草案和导出。审核、采纳、生成、付费与发布由用户控制。")

@expose
def studio_topics(day:str)->dict[str,Any]:
    """读取指定日期的本地选题卡。day 取自 studio_list 的 topicDays，卡片从 1 编号。"""
    return dict(day=day,cards=[dict(number=i,card=x) for i,x in enumerate(w.topics(day),1)])

@expose(write=True)
def studio_create(project:str,title:str="",idea:str="",day:str="",number:int=0)->dict[str,Any]:
    """从片名和创意或选题日期及序号创建空项目。项目编号为字母数字、短横线或下划线，绝不覆盖已有项目。"""
    p=base.project(project)
    require(not p.exists(),"项目已存在，请读取 studio_status")
    if day:require(1<=number<=len(w.topics(day)),"选题序号超出范围")
    else:require(not number and title.strip() and idea.strip(),"自拟项目需片名和创意")
    w.create(p,day=day or None,number=number if day else None,title=title,idea=idea)
    return studio_status(project)

@expose
def studio_status(project:str)->dict[str,Any]:
    """先读这里。返回版本、分镜索引、阻塞点、审核意见、草案、下一步、责任方及本机项目路径。"""
    with current(project) as (p,b):return summary(p,b)

@expose
def studio_assets(project:str,key:str="",kind:str="",offset:int=0,limit:int=30,continuity:bool=False)->dict[str,Any]:
    """按编号或别名查询完整设定、状态、画稿位置与使用镜头。不传 key 返回分页简表。指定 key 及 continuity=true 对照各镜动作、台词、持握者和首尾图。"""
    with current(project) as (p,b):
        require(0<=offset and 1<=limit<=60,"分页范围无效")
        require(not continuity or key,"跨镜对照需要指定资产编号或别名")
        items=[]
        exact=key in flow.entity_map(b)
        for a in b.get("assets",[]):
            if kind and a["kind"]!=kind:continue
            prof=a.get("profile",{})
            if key and (a["key"]!=key if exact else key not in (a["name"],*prof.get("aliases",[]))):continue
            uses=[b["shots"][j]["id"] for j in w.usage(b,a["key"])]
            entry={k:a.get(k) for k in ("key","kind","name","note","sha")}
            entry.update(aliases=prof.get("aliases",[]),states=prof.get("states",[]),shots=uses,
                         image=str(p/"frames"/a["ref"]) if a.get("sha") else None)
            if key:entry.update(profile=prof,artPrompt=binding.draw_prompt(a,b["look"]),
                        bindings=[dict(shot=s["id"],**x) for s in b["shots"] for x in s.get("bindings",[]) if x["key"]==a["key"]])
            if key:
                entry["ui"]=f"http://127.0.0.1:18736/?id={project}&view=flow&compare="+a["key"]
                if continuity:entry["continuity"]=flow.continuity(b,w.progress(p,b),a["key"])
            items.append(entry)
        if key:require(len(items)==1,"资产未找到或别名不唯一，请用 key 精确读取")
        return dict(version=b["version"],total=len(items),items=items[offset:offset+limit],
                    nextOffset=offset+limit if len(items)>offset+limit else None)

@expose
def studio_shot(project:str,shot:str,profiles:bool=False)->dict[str,Any]:
    """按 S01 等镜号读取镜头包。shot.inputPlan 给出逐镜自动选模和排除原因，inputs.images 是编号图片，file 为空代表等待验收，preview 仅供预览。profiles=true 同时读取完整设定。"""
    with current(project) as (p,b):
        i=flow.index_of(b,shot);s=b["shots"][i];prod=w.progress(p,b)
        endpoints=flow.endpoint(b,prod,i)
        inputs=routing.describe(p,b,prod,i,review_for(p,b))
        info=dict(project=project,version=b["version"],root=str(p),shot=s,
                  cast=flow.bound_rows(b,s),review=review_for(p,b)["decisions"][i],
                  inputs={**{k:v for k,v in endpoints.items() if k!="text"},**inputs},
                  inputReview=f"http://127.0.0.1:18736/?id={project}&view=flow&inputs={shot}",
                  nextShot=b["shots"][i+1]["id"] if i+1<len(b["shots"]) else None,
                  readyForHumanProduction=bool(base.is_approved(b,review_for(p,b)) and w.ready(b) and not prod["active"]
                      and inputs["ready"] and len(prod["accepted"])==i and endpoints["first"]["file"]),
                  ui=f"http://127.0.0.1:18736/?id={project}&view=flow&focus={shot}")
        if profiles:info["assets"]=[a for a in b.get("assets",[]) if a["key"] in s.get("refs",[])]
        return info

@expose
def studio_graph(project:str,shot:str="")->dict[str,Any]:
    """列出稳定节点和边。可按单镜过滤。binding、contact、voice、action、approved_tail 均有独立语义。"""
    with current(project) as (p,b):return flow.graph(b,review_for(p,b),w.progress(p,b),shot or None)

@expose
def studio_story(project:str,section:Literal["brief","story","schema"]="brief")->dict[str,Any]:
    """brief 读取立项简报，story 返回完整可编辑 JSON，schema 返回导演输出约定、状态枚举和最小补丁示例。"""
    with current(project) as (p,b):
        payload={"brief":dict(brief=b["brief"],title=b["title"],look=b["look"],idea=b["idea"]),
                 "story":read(p/"story.json"),
                 "schema":dict(profileFields=binding.HEADINGS,modes=binding.MODES,voiceKinds=list(director.performance.VOICE_TYPES),
                               directorSchema=director.SCRIPT,
                               storage="story.shots[].lines 为 [start,end,text]，direction.voices 逐行填 speaker,actor,kind,read。refs 与 bindings 的 key 同序。也可用导演格式的 dialogue，由工具换算。旧稿先读取 story。",
                               example=[dict(target="beat",shot="S01",number=1,values=dict(expression="视线先落在碗沿。"))])}
        return dict(version=b["version"],section=section,data=payload[section])

@expose
def studio_check(project:str)->dict[str,Any]:
    """验证本版绑定、素材、首尾接点和审核状态。只执行可确定的本地检查，返回问题清单。"""
    with current(project) as (p,b):
        state=summary(p,b)
        return dict(version=b["version"],counts=state["counts"],issues=state["issues"],next=state["next"],
                    advisory="外观是否相似、表演效果、口型同步和实片连续性仍需人工核对。")

class Change(BaseModel):
    model_config=ConfigDict(extra="forbid")
    target:Literal["brief","asset","profile","shot","direction","binding","beat","voice","line","unbind","generation"]
    shot:str=Field(default="",description="镜号，例如 S01")
    key:str=Field(default="",description="资产编号，例如 mother")
    number:int=Field(default=0,description="动作或台词序号，从 1 开始")
    values:dict[str,Any]=Field(default_factory=dict,description="generation 用 mode=auto/frames/reference，可选 keys 为直接发送的本镜资产编号列表。line 用 start,end,text。解绑无需 values。")

def updated(d,values,allow):
    require(values and set(values)<=set(allow),"修改字段超出范围。当前可改 "+", ".join(sorted(allow)))
    d.update(values)

def patch_story(b,doc,changes):
    for patch in changes:
        r=patch if isinstance(patch,Change) else Change.model_validate(patch)
        t=r.target;k=r.key;v=r.values
        if t=="brief":updated(doc,v,["title","idea","look"]);continue
        if t in ("asset","profile"):
            assets=doc.setdefault("assets",[])
            a=next((a for a in assets if a["key"]==k),None)
            if a is None:
                require(t=="asset" and k and {"kind","name","note","profile"}<=v.keys(),"新资产须填写唯一 key、分类、名称、简述和完整设定")
                a={"key":k,"ref":""};assets.append(a)
            if t=="profile":updated(a.setdefault("profile",{}),v,[*binding.FIELDS,"states","aliases"])
            else:updated(a,v,["name","kind","note","profile"])
            continue
        s=doc["shots"][flow.index_of(b,r.shot)]
        if t=="generation":
            require("bindings" in s,"请先建立镜内绑定")
            doc["routing"]=routing.POLICY
            s["generation"]=dict(v)
        elif t=="shot":
            updated(s,v,"scene name action intent entry exit motion seconds scale lens movement cut sound beat check lines marks switch direction bindings".split())
            if "bindings" in v:s["refs"]=[a["key"] for a in s["bindings"]]
        elif t=="direction":updated(s.setdefault("direction",{}),v,[*director.performance.SETUP_FIELDS,"beats","voices"])
        elif t in ("binding","unbind"):
            rows=s.setdefault("bindings",[])
            x=next((x for x in rows if x["key"]==k),None)
            if t=="unbind":
                require(x is not None,"镜头中没有该绑定");rows.remove(x)
            else:
                if x is None:
                    x=dict(key=k,start=0,end=s["seconds"],link="");rows.append(x)
                updated(x,v,["state","mode","place","action","link","start","end"])
            s["refs"]=[x["key"] for x in rows]
        else:
            rows=s.get("lines",[]) if t=="line" else s.get("direction",{}).get(t+"s",[])
            require(1<=r.number<=len(rows),"未找到对应动作或台词，请使用从 1 开始的序号")
            row=rows[r.number-1]
            if t=="beat":updated(row,v,["end","label","expression","action","camera","subjects"])
            elif t=="voice":updated(row,v,["speaker","kind","read","actor"])
            else:
                fields=["start","end","text"];record=dict(zip(fields,row,strict=True))
                updated(record,v,fields)
                rows[r.number-1]=[record[f] for f in fields]
    return doc

def prepare(p,b,changes,story):
    require(bool(changes)!=(story is not None),"请提供 changes 或 story 二选一")
    original=read(p/"story.json")
    if story is not None:
        doc=deepcopy(story)
        if any("dialogue" in s for s in doc.get("shots",[])):
            doc=director.normalize(b,original,"rewrite" if b["shots"] else "script",doc)
        require(isinstance(doc.get("shots"),list) and doc["shots"],"完整剧本须包含分镜")
        if original["shots"]:require(len(original["shots"])==len(doc["shots"]),"完整修订稿请沿用原镜头数，避免误配关键帧")
        refs={a["key"]:a.get("ref","") for a in original.get("assets",[])}
        for a in doc.get("assets",[]):
            require(a.get("ref","") in ("",refs.get(a["key"],"")),"参考图请通过素材草案交接")
            a["ref"]=refs.get(a["key"],"")
        doc["settings"]=original.get("settings",b["settings"])
        if original.get("routing") or not original["shots"]:doc["routing"]=routing.POLICY
    else:doc=patch_story(b,original,changes)
    require(len(base.encode(doc))<1_500_000,"剧本体积超出编辑范围")
    draft=board(p,True,doc)
    for i,s in enumerate(draft["shots"]):
        if i>=len(b["shots"]) or "bindings" in b["shots"][i]:
            require("bindings" in s and s.get("direction"),"不能移除整套绑定或表演设计")
    require(draft["version"]!=b["version"],"没有内容变化")
    impact=w.impact(b,draft)
    report=dict(version=b["version"],proposedVersion=draft["version"],
                direct=[f"S{i+1:02}" for i in impact["direct"]],relay=[f"S{i+1:02}" for i in impact["relay"]],
                changedPrompts=[s["id"] for i,s in enumerate(draft["shots"]) if i>=len(b["shots"]) or s["prompt"]!=b["shots"][i]["prompt"]],
                issues=flow.find_issues(draft))
    report["generation"]=[dict(shot=s["id"],plan=s["inputPlan"]) for s in draft["shots"]
                          if s.get("inputPlan") and s["id"] in report["direct"]]
    return doc,report

def stage(p,b,doc,label,report,extra=None):
    require(isinstance(label,str) and 0<len(label.strip())<=160,"草案说明限 1 到 160 字")
    base_review=fingerprint(review_for(p,b))
    key=fingerprint(dict(version=b["version"],draft=doc,review=base_review,label=label,media=extra))[:28]
    target=p/"proposals"/(key+".json")
    if not target.exists():
        put(target,dict(id=key,kind="harness",time=base.now(),version=b["version"],reviewBase=base_review,
                        data=doc,label=label,impact=report,media=extra))
    result=read(target)
    return dict(**report,id=key,status=result.get("decision","pending"),
                humanReview=f"http://127.0.0.1:18736/?id={b['project']}&view=flow&proposal={key}",
                message="此前已退回，请读取意见并修订后另交。" if result.get("decision")=="returned" else "已保存到本机草案箱，等待用户在工作台决定。当前项目、审核与视频任务未改变。")

@expose
def studio_preview(project:str,version:str,changes:list[Change]|None=None,story:dict[str,Any]|None=None,include_prompts:bool=False)->dict[str,Any]:
    """只在内存中试改。填写版本和 changes 或完整 story。预览影响镜号、接力及问题，按需附新提示词。"""
    with current(project,version) as (p,b):
        doc,report=prepare(p,b,changes,story)
        if include_prompts:report["prompts"]={s["id"]:s["prompt"] for s in board(p,True,doc)["shots"] if s["id"] in report["changedPrompts"]}
        return report

@expose(write=True)
def studio_propose(project:str,version:str,label:str,changes:list[Change]|None=None,story:dict[str,Any]|None=None)->dict[str,Any]:
    """提交修订草案，返回审核链接。相同版本和内容可幂等重试。不会改动当前稿或触发生成。"""
    with current(project,version) as (p,b):
        doc,report=prepare(p,b,changes,story)
        return stage(p,b,doc,label,report)

@expose
def studio_proposal(project:str,proposal_id:str,include_story:bool=False)->dict[str,Any]:
    """按草案 ID 查询待审、已采纳、已退回或过期状态，读取用户意见。"""
    with current(project) as (p,b):
        require(re.fullmatch("[0-9a-f-]{6,80}",proposal_id),"无效草案编号")
        path=p/"proposals"/(proposal_id+".json")
        require(path.is_file(),"未找到草案")
        record=read(path)
        if not include_story:record.pop("data",None)
        record["currentVersion"]=b["version"]
        record["status"]=record.get("decision") or ("pending" if flow.applicable(p,b,record) else "stale")
        return record

@expose(write=True)
def studio_stage_png(project:str,version:str,key:str,filename:str,label:str)->dict[str,Any]:
    """将项目 inbox 内一张本地 PNG 作为参考图或关键帧草案。key 为资产编号或 K00 等。只接收文件名，待用户看图采纳。"""
    with current(project,version) as (p,b):
        require(re.fullmatch(r"[\w.-]{1,120}\.png",filename,re.IGNORECASE),"只允许 inbox 内的 PNG 文件名")
        inbox=p/"inbox";file=inbox/filename
        require(file.is_file() and inbox.resolve()==inbox and file.resolve().parent==inbox,"请先将 PNG 放入项目的 inbox 文件夹")
        frame=re.fullmatch("K[0-9]{2}",key)
        require((frame and int(key[1:])<len(b["frames"])) or key in flow.entity_map(b),"镜号或资产不存在")
        from PIL import Image
        require(0<file.stat().st_size<22_000_000,"单张图片需小于 22 MB")
        with Image.open(file) as im:
            width,height=im.size
            require(im.format=="PNG" and max(im.size)<=4096 and min(im.size)>0,"PNG 长边须不超过 4096")
            if frame:require(abs(width/height-9/16)<.012 and width>=300,"关键帧须为竖屏 9:16，宽至少 300")
            im.verify()
        sha=w.pack_frame(p,file)
        previous=b["frames"][int(key[1:])]["sha"] if frame else flow.entity_map(b)[key].get("sha")
        require(previous!=sha,"素材与当前图片相同")
        affected=[i for i in (int(key[1:])-1,int(key[1:])) if 0<=i<len(b["shots"])] if frame else w.usage(b,key)
        report=dict(version=b["version"],direct=[f"S{i+1:02}" for i in affected],
                    relay=[f"S{i+1:02}" for i in range(min(affected),len(b["shots"]))] if frame and affected else [],issues=[])
        return stage(p,b,read(p/"story.json"),label,report,dict(key=key,sha=sha,width=width,height=height))

@expose(write=True)
def studio_export(project:str,version:str,preview:bool=False)->dict[str,Any]:
    """保存本地制作 ZIP。preview=true 先渲染静帧预演。无外部上传、无视频模型调用。"""
    with current(project,version) as (p,b):
        if preview:w.media.preview(p,b)
        bundle=w.export(p,b)
        return dict(version=version,zip=str(bundle),sha=base.digest(bundle),dir=str(bundle.parent))

@expose
def studio_packet(project:str,version:str,shot:str)->dict[str,Any]:
    """仅在人工审批后提供当前镜头有序图片、实际接点、模式、提示词和本地路径。仅供制片复核，不授权付费。"""
    with current(project,version) as (p,b):
        i=flow.index_of(b,shot);prod=w.progress(p,b)
        require(base.is_approved(b,review_for(p,b)) and w.ready(b),"先完成全片人工审核")
        require(not prod["active"] and i==len(prod["accepted"]),"只能准备当前待制作镜头")
        from pipeline import Pipeline
        pipeline=Pipeline(p);first,last=pipeline.endpoints()
        inputs=routing.describe(p,b,prod,i,review_for(p,b))
        require(inputs["ready"],"输入未就绪 "+"、".join(inputs["issues"]))
        return dict(version=version,shot=shot,prompt=b["shots"][i]["prompt"],first=str(first),last=str(last),
                    mode=inputs["mode"],images=[dict(**x,path=str(p/x["file"])) for x in inputs["images"]],
                    settings=inputs["settings"],
                    duration=b["shots"][i]["seconds"],paid=False)

def run_tool(name,args):
    require(name in TOOLS,"未知工具，请运行 list")
    func,model,_=TOOLS[name]
    values=model.model_validate(args)
    return func(**{k:getattr(values,k) for k in model.model_fields})

def manifest():
    return [dict(name=key,description=f.__doc__,readOnly=not write,inputSchema=model.model_json_schema())
            for key,(f,model,write) in TOOLS.items()]

def config():
    return flow.client_config()

def serve():
    from mcp.server.fastmcp import FastMCP,Image
    from mcp.types import ToolAnnotations
    m=FastMCP("jingqian",instructions="本机短剧工作台。先 studio_list、studio_status，再按镜头读取。所有 write 工具仅操作本地项目，草案需人工采纳。不提供审核或付费接口。")
    for name,(f,_,write) in TOOLS.items():
        ann=ToolAnnotations(readOnlyHint=not write,destructiveHint=False,idempotentHint=name not in ("studio_create","studio_export"),openWorldHint=False)
        m.tool(name=name,annotations=ann,structured_output=True)(f)
    @m.tool(annotations=ToolAnnotations(readOnlyHint=True,openWorldHint=False))
    def studio_image(project:str,key:str):
        """读取一个已登记的角色、场景、道具或关键帧 PNG。只接受资产编号或 K00 等编号，默认不发送图片。"""
        with current(project) as (p,b):
            if re.fullmatch("K[0-9]{2}",key):
                require(int(key[1:])<len(b["frames"]),"未找到关键帧")
                path=p/"frames"/(key+".png")
            else:
                a=flow.entity_map(b).get(key)
                require(a and a.get("sha"),"未找到该资产图")
                path=p/"frames"/a["ref"]
            require(path.resolve().parent==p/"frames" and path.is_file() and path.stat().st_size<22_000_000,"图片不存在或过大")
            return Image(data=path.read_bytes(),format="png")
    m.run(transport="stdio")

def main():
    parser=argparse.ArgumentParser(description="镜前 · 本地 Harness 接口")
    parser.add_argument("action",nargs="?",default="list",help="list | schema | call | config | doctor | mcp | 工具名")
    parser.add_argument("name",nargs="?")
    parser.add_argument("--json",dest="data",help="JSON 参数，- 表示 stdin，@file.json 读取文件")
    for k in ("project","shot","key","version","kind","section","day","proposal-id"):
        parser.add_argument("--"+k)
    a=parser.parse_args()
    if a.action=="mcp":return serve()
    try:
        if a.action=="list":res=dict(tools=[dict(name=n,write=write,description=fn.__doc__) for n,(fn,_,write) in TOOLS.items()],mcpExtra=["studio_image"])
        elif a.action=="schema":
            res=[d for d in manifest() if not a.name or d["name"]==a.name]
            require(res,"未找到工具")
        elif a.action=="config":res=config()
        elif a.action=="doctor":
            import importlib.metadata as meta
            from mcp.server.fastmcp import FastMCP
            res=dict(ok=True,protocol="jingqian/1",mcpSDK=meta.version("mcp"),python=sys.executable,tools=len(TOOLS)+1,root=str(HERE),
                     projects=len(studio_list()["projects"]),transport="stdio",webRequired=False)
        else:
            data=a.data or "{}"
            if data=="-":data=sys.stdin.buffer.read(2_500_001).decode("utf-8-sig")
            elif data.startswith("@"):data=Path(data[1:]).read_text(encoding="utf-8-sig")
            params=json.loads(data);require(isinstance(params,dict),"工具输入需要 JSON 对象")
            params.update({k:v for k,v in vars(a).items() if k not in ("action","name","data") and v is not None})
            res=run_tool(a.name if a.action=="call" else a.action,params)
        print(json.dumps(res,ensure_ascii=False,allow_nan=False))
        return 0
    except (ValueError,KeyError,IndexError,TypeError,AttributeError,OSError,ImportError) as e:
        print(json.dumps(dict(ok=False,error=str(e)[:520],type=type(e).__name__),ensure_ascii=False))
        return 2
if __name__=="__main__":
    raise SystemExit(main())
