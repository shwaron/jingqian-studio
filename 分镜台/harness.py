"""Run 'python -X utf8 harness.py list', '... call studio_list' or '... mcp'."""
from __future__ import annotations
import json, os, sys, inspect, site, re, argparse, hashlib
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
import animatic
import routing
import kling
import kling_edit
from board import board,require,read,put,review_for,lock
import workspace as w, workflow as flow, binding, director, speech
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
    info["screeners"]=d["screeners"]
    info["speech"]=d["speech"]
    info["requiredFrames"]=[f"K{i:02}" for i in d["requiredFrames"]]
    info["files"]=paths(p)
    info["generation"]=[dict(shot=s["id"],mode=d["mode"],images=len(d["images"]),issues=d["issues"],
                     voiceReferences=d["audio"],extracts=d["extracts"],
                     reason="复用角色声线，使用全能参考" if d["audio"] else s.get("inputPlan",{}).get("reason","旧版首尾帧"),
                     reviewUrl=info["ui"]+"&inputs="+s["id"]) for s,d in zip(b["shots"],d["inputs"],strict=True)]
    info["shots"]=[dict(id=s["id"],name=s["name"],seconds=s["seconds"],start=s["start"],scene=s.get("scene"),assets=s.get("refs",[]),
                        decision=dec["decision"],note=dec["note"]) for s,dec in zip(b["shots"],d["form"]["decisions"],strict=True)]
    info["active"]=({k:d["progress"]["active"].get(k) for k in ("shot","stage")} if d["progress"]["active"] else None)
    info["queued"]=[dict(shot=t["shot"],stage=t["stage"]) for t in d["progress"].get("queued",[])]
    info["proposals"]=[{k:x.get(k) for k in ("id","time","kind","label")} for x in d["proposals"]]
    info["outputs"]=d["outputs"]
    info["kling"]=kling.status(p,b)
    if info["kling"]["enabled"]:
        grant=info["kling"]["status"]=="approved"
        info["policy"].update(remoteGeneration=grant,requiresSingleUseGrant=True)
        if info["next"]["step"]=="shoot" and not d["progress"]["active"]:
            info["next"].update(owner="harness",action="用 studio_kling_run 单次执行已授权批次" if grant
                                else "用 studio_kling_plan 核对批次，交由用户打开 humanReview 审核")
        if info["next"]["step"]=="edit":
            info["next"].update(owner="harness",action="先查 studio_kling_edit_plan，按审片意见剪辑")
        for item in info["generation"]:
            item["reason"]="可灵 4.5 使用首帧接力或首尾帧，其他绑定通过提示词传达。"
    info["preview"]=d["preview"]
    info["animatic"]=animatic.describe(p,b)
    return info

@expose
def studio_list()->dict[str,Any]:
    """列出可用项目、选题日期及接入协议。没有项目时可调用 studio_create。"""
    cat=w.catalog()
    return dict(protocol="jingqian/1",projects=cat["episodes"],topicDays=cat["dates"],guide=str(HERE/"HARNESS.md"),
                commands=["studio_status","studio_assets","studio_shot","studio_graph","studio_preview","studio_propose","studio_write","studio_director_sheet"],
                authority="可预览、提案或按用户要求直接保存本地工作稿。稿件写入与分镜审核、实片验收、付费和发布分开。")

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
    """先读这里。返回版本、分镜索引、阻塞点、审核意见、草案、下一步、责任方、本机项目路径和代码样片。"""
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
                entry["ui"]=f"{flow.web_origin()}/?id={project}&view=flow&compare="+a["key"]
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
        endpoints["first"]["role"]=inputs["images"][0]["role"]
        if endpoints["last"]:endpoints["last"]["role"]=inputs["images"][1]["role"]
        info=dict(project=project,version=b["version"],root=str(p),shot=s,
                  cast=flow.bound_rows(b,s),review=review_for(p,b)["decisions"][i],
                  inputs={**{k:v for k,v in endpoints.items() if k!="text"},**inputs},
                  inputReview=f"{flow.web_origin()}/?id={project}&view=flow&inputs={shot}",
                  nextShot=b["shots"][i+1]["id"] if i+1<len(b["shots"]) else None,
                  readyForHumanProduction=bool(base.is_approved(b,review_for(p,b)) and w.ready(b) and not prod["active"]
                      and inputs["ready"] and len(prod["accepted"])==i and endpoints["first"]["file"]),
                  ui=f"{flow.web_origin()}/?id={project}&view=flow&focus={shot}")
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
                               directorSchema=director.SCRIPT,directorGuide=director.CRAFT,
                               storage="story.shots[].lines 为 [start,end,text]，direction.voices 逐行填 speaker,actor,kind,read。refs 与 bindings 的 key 同序。也可用导演格式的 dialogue，由工具换算。旧稿先读取 story。",
                               example=[dict(target="beat",shot="S01",number=1,values=dict(expression="视线先落在碗沿。"))])}
        return dict(version=b["version"],section=section,data=payload[section])

@expose
def studio_check(project:str)->dict[str,Any]:
    """验证本版绑定、素材、首尾接点和审核状态。只执行可确定的本地检查，返回问题清单。"""
    with current(project) as (p,b):
        state=summary(p,b)
        return dict(version=b["version"],counts=state["counts"],issues=state["issues"],next=state["next"],
                    deliveryNotes={r["shot"]:r["deliveryNotes"] for r in state["speech"]["rows"] if r.get("deliveryNotes")},
                    advisory="外观是否相似、表演效果、口型同步和实片连续性仍需人工核对。")

class Change(BaseModel):
    model_config=ConfigDict(extra="forbid")
    target:Literal["brief","asset","profile","shot","direction","binding","beat","voice","line","unbind","generation","audio","format","dialogue"]
    shot:str=Field(default="",description="镜号，例如 S01")
    key:str=Field(default="",description="资产编号，例如 keeper")
    number:int=Field(default=0,description="动作或台词序号，从 1 开始")
    values:dict[str,Any]=Field(default_factory=dict,description="audio 用 generate_audio 布尔值切换整集 Seedance 原声。generation 用 mode=auto/frames/reference/relay（只接上镜尾帧，省略预设尾图），可选 keys 为直接发送的本镜资产编号列表。line 用 start,end,text。解绑无需 values。")

def updated(d,values,allow):
    require(values and set(values)<=set(allow),"修改字段超出范围。当前可改 "+", ".join(sorted(allow)))
    d.update(values)

def patch_story(b,doc,changes):
    for patch in changes:
        r=patch if isinstance(patch,Change) else Change.model_validate(patch)
        t=r.target;k=r.key;v=r.values
        if t in ("audio","format"):
            settings=doc.setdefault("settings",dict(b["settings"]))
            updated(settings,v,["generate_audio"] if t=="audio" else ["resolution","ratio","generate_audio"])
            continue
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
        elif t=="direction":updated(s.setdefault("direction",{}),v,[*director.performance.SETUP_FIELDS,"beats","voices","multiShot"])
        elif t=="dialogue":
            require(set(v)=={"lines","voices"} and isinstance(v["lines"],list) and isinstance(v["voices"],list)
                    and len(v["lines"])==len(v["voices"]),"dialogue 要同时提供等长的 lines 和 voices")
            s["lines"]=v["lines"]
            s.setdefault("direction",{})["voices"]=v["voices"]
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
        manual45=not original["shots"] and doc.get("settings",{}).get("model")==routing.KLING45
        if any("dialogue" in s for s in doc.get("shots",[])):
            doc=director.normalize(b,original,"rewrite" if b["shots"] else "script",doc)
        require(isinstance(doc.get("shots"),list) and doc["shots"],"完整剧本须包含分镜")
        if original["shots"]:require(len(original["shots"])==len(doc["shots"]),"完整修订稿请沿用原镜头数，避免误配关键帧")
        refs={a["key"]:a.get("ref","") for a in original.get("assets",[])}
        for a in doc.get("assets",[]):
            require(a.get("ref","") in ("",refs.get(a["key"],"")),"参考图请通过素材草案交接")
            a["ref"]=refs.get(a["key"],"")
        doc["settings"]=dict(original.get("settings",b["settings"]))
        if not original["shots"] and not manual45:
            settings=story.get("settings",{})
            require(isinstance(settings,dict) and set(settings)<=set(base.SETTINGS),"首稿制作参数无效")
            for field in ("resolution","ratio","generate_audio"):
                if field in settings:doc["settings"][field]=settings[field]
        if manual45:doc["settings"]=dict(doc["settings"],model=routing.KLING45,resolution="480p",generate_audio=True)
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
    report["previewId"]=revision_key(p,b,doc)
    report["deliveryNotes"]={s["id"]:notes for s in draft["shots"] if draft["settings"]["generate_audio"] and (notes:=speech.delivery_notes(s))}
    report["generation"]=[dict(shot=s["id"],plan=s["inputPlan"]) for s in draft["shots"]
                          if s.get("inputPlan") and s["id"] in report["direct"]]
    return doc,report

def revision_key(p,b,doc):
    """A stale-preview check, not a credential or an approval."""
    return base.fingerprint(dict(project=p.name,version=b["version"],review=review_for(p,b),payload=doc))

def write_revision(p,b,doc,label,preview_id):
    """Caller holds the project lock. Used by both browser and Harness saves."""
    require(isinstance(label,str) and 0<len(label.strip())<=160,"请填写 1 到 160 字的版本说明")
    require(preview_id==revision_key(p,b,doc),"STALE_PREVIEW 内容或审核意见已变，请重新预览")
    require(not w.progress(p,b).get("queued"),"本版还有排队任务，请稍后再保存")
    fresh=board(p,True,doc)
    require(fresh["version"]!=b["version"],"没有内容变化")
    delta=w.replace(p,b,doc,label.strip())
    return dict(**delta,project=p.name,previousVersion=b["version"],version=fresh["version"],
                saved=True,generated=False,ui=f"{flow.web_origin()}/?id={p.name}&view=director")

@expose
def studio_codex_art(project:str,key:str)->dict[str,Any]:
    """准备 Codex 内置绘图任务。返回画稿要求、关联镜头、已采纳与待审 PNG 的本机路径。不会运行模型或写入项目。"""
    import seedream
    with current(project) as (p,b):
        targets=seedream.targets(b)
        require(key in targets,"请选择资产编号或关键帧")
        n=int(key[1:]) if targets[key]["kind"]=="关键帧" else None
        indices=w.usage(b,key) if n is None else [i for i in (n-1,n) if 0<=i<len(b["shots"])]
        shots=[b["shots"][i] for i in indices]
        keys=list(dict.fromkeys([key]+[k for s in shots for k in s.get("refs",[])]))
        assets=flow.entity_map(b)
        pending={}
        for item in w.index(p)["proposals"]:
            m=item.get("media")
            if not m or m["key"] not in keys:continue
            pending.setdefault(m["key"],[]).append(dict(id=item["id"],path=str(flow.proposal_png(p,item)),sha=m["sha"]))
        refs=[]
        for k in keys:
            t=targets[k]
            file=p/"frames"/(assets[k]["ref"] if k in assets else k+".png") if t["sha"] else None
            refs.append(dict(key=k,name=t["name"],kind=t["kind"],current=str(file) if file else None,
                             pending=pending.get(k,[])))
        return dict(project=project,version=b["version"],key=key,**targets[key],shots=[s["id"] for s in shots],
                    references=refs,inbox=str(p/"inbox"),reviewTool="studio_stage_png",source="codex-imagegen",
                    humanReview=f"{flow.web_origin()}/?id={project}&view=assets&artReview=1",
                    instruction="按构图需要取用参考原图。pending 仅供对照，不能替代已验收尾帧。新 PNG 须送审。")

@expose
def studio_seedream(project:str,key:str,model:str="",prompt:str="")->dict[str,Any]:
    """只读预览 Seedream 文生图参数、费用估算、原图来源及用户审核链接。key 为角色、场景、道具编号或 K00 等。自定义词仅预览，需在工作台核对填入。不会扣费或提交。"""
    import seedream
    with current(project) as (p,b):
        return seedream.plan(p,b,key,model,prompt)

@expose
def studio_preview(project:str,version:str,changes:list[Change]|None=None,story:dict[str,Any]|None=None,include_prompts:bool=False)->dict[str,Any]:
    """只在内存中试改。填版本和 changes 或完整 story。返回 previewId、影响镜号、接力及问题，按需附新提示词。"""
    with current(project,version) as (p,b):
        doc,report=prepare(p,b,changes,story)
        if include_prompts:report["prompts"]={s["id"]:s["prompt"] for s in board(p,True,doc)["shots"] if s["id"] in report["changedPrompts"]}
        return report

@expose(write=True)
def studio_write(project:str,version:str,preview_id:str,label:str,changes:list[Change]|None=None,story:dict[str,Any]|None=None)->dict[str,Any]:
    """直接写本地工作稿。仅用于用户委托的编辑，原样提交 studio_preview 的 changes 或 story 与 previewId。保留旧版本，不采纳待审提案、不审批、不生成。"""
    with current(project,version) as (p,b):
        doc,report=prepare(p,b,changes,story)
        result=write_revision(p,b,doc,label,preview_id)
        result.update(direct=report["direct"],relay=report["relay"],issues=report["issues"])
        return result

@expose
def studio_director_sheet(project:str,shot:str="")->dict[str,Any]:
    """读取导演工作稿。返回单镜或全剧的表演、声音、预览和实际接点、图片顺序、提示词及待处理问题。"""
    with current(project) as (p,b):
        ids=[flow.index_of(b,shot)] if shot else range(len(b["shots"]))
        prod=w.progress(p,b);form=review_for(p,b);rows=[]
        for i in ids:
            s=b["shots"][i]
            inputs=routing.describe(p,b,prod,i,form)
            rows.append(dict(shot=s["id"],name=s["name"],scene=s.get("scene",""),seconds=s["seconds"],
                             entry=s["entry"],exit=s["exit"],sound=s["sound"],check=s["check"],
                             direction=s.get("direction"),lines=s.get("lines",[]),bindings=s.get("bindings",[]),
                             prevExit=b["shots"][i-1]["exit"] if i else None,
                             nextEntry=b["shots"][i+1]["entry"] if i+1<len(b["shots"]) else None,
                             review=form["decisions"][i],inputs=inputs))
        return dict(version=b["version"],project=project,title=b["title"],idea=b["idea"],look=b["look"],
                    settings=b["settings"],shots=rows,issues=flow.find_issues(b),
                    ui=f"{flow.web_origin()}/?id={project}&view=director"+("&focus="+shot if shot else ""))

def artwork_plan(p,b,files,auditions=None):
    from PIL import Image
    require(0<len(files)<=100,"每批需要 1 到 100 个目标")
    inbox=p/"inbox"
    require(inbox.is_dir() and inbox.resolve()==inbox,"项目缺少可用 inbox")
    assets=flow.entity_map(b)
    pics={};rows=[]
    for key,filename in files.items():
        require(re.fullmatch(r"[\w.-]{1,120}\.png",filename,re.I),"只接受项目 inbox 内的 PNG 文件名")
        src=inbox/filename
        require(src.resolve()==src and src.is_file() and 0<src.stat().st_size<22_000_000,"图片缺失、无效或超过 22 MB")
        frame=bool(re.fullmatch(r"K[0-9]{2}",key))
        require((frame and int(key[1:])<len(b["frames"])) or key in assets,"未知资产或关键帧 "+key)
        with Image.open(src) as im:
            require(im.format=="PNG" and 0<min(im.size)<=max(im.size)<=4096,"请使用长边不超过 4096 的 PNG")
            if frame:base.check_shape(b["settings"],*im.size,filename)
            wh=list(im.size);im.verify()
        old=b["frames"][int(key[1:])]["sha"] if frame else assets[key].get("sha")
        new=base.digest(src)
        if old==new:continue
        pics[key]=src
        use=[i for i in (int(key[1:])-1,int(key[1:])) if 0<=i<len(b["shots"])] if frame else w.usage(b,key)
        rows.append(dict(key=key,file=filename,previous=old,sha=new,size=wh,shots=[b["shots"][i]["id"] for i in use]))
    require(pics,"所选图片均未变化")
    samples={}
    if auditions:
        import wave
        require(auditions.keys()<=pics.keys(),"试听音频须对应本次送审的人物图")
        for key,name in auditions.items():
            require(assets.get(key,{}).get("kind")=="角色" and re.fullmatch(r"[\w.-]{1,120}\.wav",name,re.I),"仅可给角色附上 inbox 中的 WAV")
            f=inbox/name
            require(f.is_file() and f.resolve()==f and 0<f.stat().st_size<=4_000_000,"试听音频无效，文件限 4 MB")
            try:
                with wave.open(str(f),"rb") as wav:
                    frames=wav.getnframes()
                    seconds=frames/wav.getframerate()
                    require(.2<=seconds<=20 and wav.getnchannels() in (1,2) and wav.getsampwidth()==2,"请用 0.2 至 20 秒的 16 位 PCM WAV")
                    require(len(wav.readframes(frames))==frames*wav.getnchannels()*2,"试听文件不完整")
            except (wave.Error,EOFError,ZeroDivisionError):
                raise ValueError("试听文件无法解析") from None
            samples[key]=dict(name=name,seconds=round(seconds,3),sha=base.digest(f))
    identity=dict(images=sorted(rows,key=lambda r:r["key"]))
    if samples:identity["auditions"]=samples
    return pics,dict(project=p.name,version=b["version"],pictures=rows,auditions=samples,
                     previewId=revision_key(p,b,identity))

@expose
def studio_preview_artwork(project:str,version:str,files:dict[str,str],auditions:dict[str,str]|None=None)->dict[str,Any]:
    """预检配图。files 将资产号或 K00 等映射到 inbox 下 PNG 文件名，auditions 可给角色附 WAV 试听名。返回变化与 previewId。"""
    with current(project,version) as (p,b):
        return artwork_plan(p,b,files,auditions)[1]

@expose(write=True)
def studio_stage_artset(project:str,version:str,files:dict[str,str],preview_id:str,labels:dict[str,str]|None=None,auditions:dict[str,str]|None=None)->dict[str,Any]:
    """批量送审。先用 studio_preview_artwork 核对文件。labels 按编号说明用途，auditions 可选，样音只用于本机试听，不训练或激活声线。"""
    with current(project,version) as (p,b):
        pics,report=artwork_plan(p,b,files,auditions)
        require(preview_id==report["previewId"],"STALE_PREVIEW 配图有变动，请重新核对。")
        labels=labels or {}
        require(labels.keys()<=files.keys() and all(0<len(v.strip())<=160 for v in labels.values()),"配图标题需与编号对应且不超过 160 字")
        expected={x["key"]:x["sha"] for x in report["pictures"]}
        copies={}
        for key,path in pics.items():
            sha=w.pack_frame(p,path)
            copy=p/"library"/(sha+".png")
            require(sha==expected[key] and base.digest(copy)==sha,"文件发生变化，请重新预检")
            copies[key]=copy
        sound={}
        for k,item in report["auditions"].items():
            wav=p/"inbox"/item["name"]
            path=p/"uploads"/("audition-"+item["sha"]+".wav")
            buf=wav.read_bytes()
            require(hashlib.sha256(buf).hexdigest()==item["sha"],"试听文件已变化")
            path.parent.mkdir(exist_ok=True)
            require(path.resolve()==path,"试听目录无效")
            if not path.exists():
                with path.open("xb") as f:f.write(buf)
            require(base.digest(path)==item["sha"],"试听副本校验未通过")
            sound[k]=dict(file=path.relative_to(p).as_posix(),sha=item["sha"],seconds=item["seconds"])
        result={}
        for k,src in copies.items():
            row=flow.stage_art(p,b,k,src,labels.get(k,"候选原画 · "+k),audition=sound.get(k))
            result[k]={x:row[x] for x in ("id","status","direct")}
        return dict(project=project,version=version,items=result,
                    humanReview=f"{flow.web_origin()}/?id={project}&view=assets&artReview=1")

@expose(write=True)
def studio_write_artwork(project:str,version:str,files:dict[str,str],preview_id:str,label:str)->dict[str,Any]:
    """按用户明确的直接编辑要求，一次保存已预检的本地配图为新工作版本。不标记为通过，不触发生成。送审请用 studio_stage_png。"""
    with current(project,version) as (p,b):
        require(0<len(label.strip())<=160,"请填写版本说明")
        require(not w.progress(p,b).get("queued"),"本版还有排队任务")
        w.require_idle(p,b)
        pics,report=artwork_plan(p,b,files)
        require(preview_id==report["previewId"],"STALE_PREVIEW 图片或审核状态发生变化，请重新预检")
        expected={x["key"]:x["sha"] for x in report["pictures"]}
        result=w.set_artwork(p,b,pics,label.strip(),expected=expected)
        return dict(project=project,previousVersion=version,version=board(p,True)["version"],
                    pictures=list(pics),direct=[f"S{i+1:02}" for i in result["direct"]],
                    relay=[f"S{i+1:02}" for i in result["relay"]],saved=True,generated=False)

@expose(write=True)
def studio_propose(project:str,version:str,label:str,changes:list[Change]|None=None,story:dict[str,Any]|None=None)->dict[str,Any]:
    """提交修订草案，返回审核链接。相同版本和内容可幂等重试。不会改动当前稿或触发生成。"""
    with current(project,version) as (p,b):
        doc,report=prepare(p,b,changes,story)
        return flow.stage(p,b,doc,label,report)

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
def studio_stage_png(project:str,version:str,key:str,filename:str,label:str,source:Literal["local","codex-imagegen"]="local")->dict[str,Any]:
    """将项目 inbox 内一张 PNG 按资产编号或 K00 等送审，等待用户采纳。Codex 内置绘图原件可标记 source=codex-imagegen，仅用作本地来源说明。"""
    with current(project,version) as (p,b):
        require(re.fullmatch(r"[\w.-]{1,120}\.png",filename,re.IGNORECASE),"只允许 inbox 内的 PNG 文件名")
        inbox=p/"inbox";file=inbox/filename
        require(file.is_file() and inbox.resolve()==inbox and file.resolve().parent==inbox,"请先将 PNG 放入项目的 inbox 文件夹")
        require(source in ("local","codex-imagegen"),"未知图片来源")
        result=flow.stage_art(p,b,key,file,label)
        if source=="codex-imagegen":
            sha=read(p/"proposals"/(result["id"]+".json"))["media"]["sha"]
            put(p/"codex-art"/(sha+".json"),dict(source=source,sha=sha))
        return result

@expose(write=True)
def studio_export(project:str,version:str,preview:bool=False)->dict[str,Any]:
    """保存本地制作 ZIP。preview=true 先渲染静帧预演。无外部上传、无视频模型调用。"""
    with current(project,version) as (p,b):
        if preview:w.media.preview(p,b)
        bundle=w.export(p,b)
        return dict(version=version,zip=str(bundle),sha=base.digest(bundle),dir=str(bundle.parent))

@expose(write=True)
def studio_add_screener(project:str,version:str,filename:str,sha256:str)->dict[str,Any]:
    """将本项目 inbox 中已校验的本地 MP4 加入「剪辑审看」。同名只读复用，不改分镜、生产进度或验收状态。"""
    import shutil, tempfile, media
    with current(project,version) as (p,b):
        require(re.fullmatch(r"[\w·（） -]{1,96}\.mp4",filename) and re.fullmatch("[a-f0-9]{64}",sha256),"请提供原片文件名和完整校验值")
        source=p/"inbox"/filename
        require(source.resolve()==source and source.is_file() and 0<source.stat().st_size<=800_000_000,"文件缺失或超过 800 MB")
        require(base.digest(source)==sha256,"审看片已改变，请核对原片")
        folder=p/"production"/b["version"]/"screeners"
        dest=folder/filename
        require(dest.resolve()==dest,"审看片位置无效")
        folder.mkdir(parents=True,exist_ok=True)
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                staged=Path(tmp)/filename
                shutil.copyfile(source,staged)
                require(base.digest(staged)==sha256,"文件在导入时改变")
                with staged.open("rb") as data:require(data.read(12)[4:8]==b"ftyp","需要 MP4 文件")
                media.probe(staged,b["settings"]["ratio"])
                os.link(staged,dest)
        require(base.digest(dest)==sha256,"已有同名不同内容的审看片，请另取文件名")
        return dict(project=project,version=b["version"],path=dest.relative_to(p).as_posix(),sha256=sha256,
                    ui=flow.web_origin()+"/?id="+project+"&view=edit")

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
        return dict(version=version,shot=shot,prompt=inputs["prompt"],first=str(first),last=str(last) if last else None,
                    mode=inputs["mode"],images=[dict(**x,path=str(p/x["file"])) for x in inputs["images"]],
                    audio=[dict(**x,path=str(p/x["file"])) for x in inputs["audio"]],extracts=inputs["extracts"],
                    settings=inputs["settings"],
                    duration=b["shots"][i]["seconds"],paid=False)

@expose
def studio_kling_check()->dict[str,Any]:
    """只读查询已连接的中国区可灵账号、灵感值和 4.5 模型规格，不传图或生成。"""
    return kling.check()

@expose
def studio_kling_status(project:str)->dict[str,Any]:
    """即使队列正在运行也可读取本地授权状态、任务编号和进度，不会轮询可灵。"""
    p=base.project(project)
    require((p/"story.json").is_file(),"项目不存在")
    status=kling.status(p,board(p,True))
    for file in sorted((p/"jobs").glob("*.json"),reverse=True)[:25]:
        job=read(file)
        if job.get("op","").startswith("kling") and job.get("version")==status["version"]:
            status["lastJob"]={k:job[k] for k in ("id","status","op","shot","time","error","file") if k in job}
            break
    return status

@expose
def studio_kling_plan(project:str,version:str,shots:list[str])->dict[str,Any]:
    """本地预演连续镜头、起止帧、完整提示词和灵感值估算。把 humanReview 交给用户本人确认。"""
    with current(project,version) as (p,_):return kling.plan(p,shots)

@expose(write=True)
def studio_kling_run(project:str,version:str,confirmation:str,background:bool=False)->dict[str,Any]:
    """会上传图片并消耗可灵灵感值。仅执行用户在镜前已授权的单次批次。长任务用 background=true 交给运行中的工作台。中断后查状态，禁止重发。"""
    if background:
        # The receiving worker takes the project lock and rechecks the same grant.
        with current(project,version) as (p,_):kling.authorized_plan(p,confirmation)
        return kling.enqueue(p,confirmation)
    with current(project,version) as (p,_):return kling.run(p,confirmation)

@expose(write=True)
def studio_kling_resume(project:str,version:str,shot:str)->dict[str,Any]:
    """同步本地已登记的最后一个可灵任务，下载和检查实片。不会生成或继续扣点。"""
    with current(project,version) as (p,_):return kling.resume(p,shot)

@expose
def studio_kling_edit_plan(project:str,version:str)->dict[str,Any]:
    """读取当前版本逐镜验收进度和剪辑时间线，入出点均为原片内的毫秒数。"""
    with current(project,version) as (p,_):return kling_edit.edit_plan(p)

@expose(write=True)
def studio_kling_edit(project:str,version:str,cuts:list[dict[str,Any]]|None=None,subtitles:bool=False)->dict[str,Any]:
    """通过验收后本地剪辑，保留原声。可传 cuts=[{"shot":"S02","inMs":250,"outMs":4750}] 和字幕开关。"""
    with current(project,version) as (p,_):return kling_edit.edit(p,cuts=cuts,subtitles=subtitles)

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
    m=FastMCP("jingqian",instructions="先 studio_list、studio_status、studio_director_sheet。改稿先用 studio_preview。送审用 studio_propose，明确要求直接编辑才用 studio_write。配图先预检，写工作稿不代替用户审批。可灵先用 studio_kling_plan，把 humanReview 给用户。只有用户在镜前明确授权后才可调用 studio_kling_run 上传与付费。中断查 studio_kling_status，仅同步已有任务。验收后用 studio_kling_edit 本地剪辑。")
    for name,(f,_,write) in TOOLS.items():
        ann=ToolAnnotations(readOnlyHint=not write,destructiveHint=name=="studio_kling_run",
                            idempotentHint=name not in ("studio_create","studio_export","studio_kling_run","studio_write","studio_write_artwork"),
                            openWorldHint=name in ("studio_kling_check","studio_kling_run","studio_kling_resume"))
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
