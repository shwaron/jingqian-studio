"""Single-image Ark text-to-image plans. Never transcode the provider's PNG."""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
from io import BytesIO
import re
import requests
from PIL import Image
import ark
import binding
import workflow
import workspace
from board import require, read, put, now, fingerprint, review_for, digest

ENDPOINT="https://ark.cn-beijing.volces.com/api/v3/images/generations"
# CNY per output at <=2.61 MP, Ark list price on 2026-12-18.
MODELS={
    "doubao-seedream-5-5-261028":("Seedream 5.5",.13),
    "doubao-seedream-5-0-pro-260628":("Seedream 5.0 Pro",.30),
    "doubao-seedream-5-0-flash-260915":("Seedream 5.0 Flash",.12),
}
DEFAULT=next(iter(MODELS))

def frame_prompt(b,i):
    assets=workflow.entity_map(b)
    aspect="横屏 16:9" if b.get("settings",{}).get("ratio")=="16:9" else "竖屏 9:16"
    lines=[b["look"],"仅画单幅"+aspect+" 电影关键帧，人物均为原创虚构角色。不画分格、标注或字幕。"]
    for j,side in ((i-1,"exit"),(i,"entry")):
        if not 0<=j<len(b["shots"]):continue
        s=b["shots"][j]
        lines.append(("落幅" if side=="exit" else "起幅")+"要求　"+s[side])
        lines.append((s.get("direction") or {}).get("light",""))
        t=s["seconds"] if side=="exit" else 0
        for x,a,st in binding.assignments(s,assets):
            mode=x["mode"]
            if mode in binding.HIDDEN or not x["start"]<=t<=x["end"]:continue
            detail=st["note"]
            if mode not in ("局部","倒影","背身"):
                detail+="。"+a["note"]
                if a["kind"]=="角色":
                    detail+="。"+a["profile"]["appearance"]+"。"+a["profile"]["design"]
            owner="，由"+assets[x["link"]]["name"]+"持握" if mode=="手持" else ""
            lines.append(f'{a["name"]}（{mode}）{x["place"]}{owner}。{detail}')
    return re.sub("。{2,}", "。", "\n".join(dict.fromkeys(v for v in lines if v)))

def targets(b):
    items={}
    frame_size="2048x1152" if b.get("settings",{}).get("ratio")=="16:9" else "1152x2048"
    for a in b.get("assets",[]):
        style=re.sub(r"(?:竖屏\s*9[∶:：]16|横屏\s*16[∶:：]9)[。 ，、]*","",b["look"]) if a["kind"] in ("角色","道具") else b["look"]
        prompt=binding.draw_prompt(a,style)
        if a["kind"]=="角色":
            prompt="原创虚构角色，参照以下文字设定，避免复刻现实人物。\n"+prompt
        items[a["key"]]=dict(name=a["name"],kind=a["kind"],sha=a.get("sha"),prompt=prompt,
                             size="1536x1536" if a["kind"] in ("角色","道具") else frame_size)
    for i,x in enumerate(b["frames"]):
        items[f"K{i:02}"]=dict(name="起始画面" if not i else f"S{i:02} 目标尾图",kind="关键帧",
                               sha=x["sha"],prompt=frame_prompt(b,i),size=frame_size)
    return items

def source(root,sha):
    if not sha or not re.fullmatch("[0-9a-f]{64}",sha):return None
    meta=root/"seedream"/"originals"/(sha+".json")
    if not meta.is_file():return None
    item=read(meta)
    if item.get("sha")!=sha or item.get("model") not in MODELS:return None
    created=datetime.fromisoformat(item["created"])
    until=created+timedelta(days=30)
    return dict(model=item["model"],name=MODELS[item["model"]][0],created=item["created"],
                until=until.isoformat(),inWindow=created<=datetime.now(timezone.utc)<until)

def catalog(root,b,inputs,proposals=()):
    entries=targets(b)
    hashes={x["sha"] for x in entries.values()} | {x["sha"] for shot in inputs for x in shot["images"]}
    candidates={p["media"]["sha"] for p in proposals if p.get("media")}
    # Local attribution is separate from provider provenance and reuse eligibility.
    declared=[]
    for sha in sorted(x for x in hashes | candidates if x and re.fullmatch("[0-9a-f]{64}",x)):
        meta=root/"codex-art"/(sha+".json")
        if not meta.is_file():continue
        try:
            if read(meta)==dict(source="codex-imagegen",sha=sha):declared.append(sha)
        except (ValueError,OSError):
            continue
    return dict(targets=entries,models=MODELS,default=DEFAULT,
                codexSources=declared,
                sources={sha:info for sha in hashes if (info:=source(root,sha))})

def plan(root,b,key,model="",prompt=""):
    items=targets(b)
    require(isinstance(key,str) and key in items,"请指定本项目的资产编号或关键帧")
    require(isinstance(model,str) and isinstance(prompt,str),"请检查生图参数")
    model=model or DEFAULT
    require(model in MODELS,"请选择支持文生图原图复用的 Seedream 版本")
    item=items[key]
    prompt=prompt.strip() or item["prompt"]
    require(0<len(prompt)<=3000,"请将绘制要求精简至 3000 字以内")
    body=dict(model=model,prompt=prompt,size=item["size"],output_format="png",response_format="b64_json",
              background="opaque",watermark=False)
    name,price=MODELS[model]
    previous=root/"seedream"/"last-attempt.json"
    token=fingerprint(dict(project=b["project"],key=key,version=b["version"],request=body,price=price,
                           review=review_for(root,b),previous=read(previous) if previous.exists() else None))
    return dict(version=b["version"],key=key,title=item["name"],request=body,modelName=name,estimatedCny=price,
                current=source(root,item["sha"]),reviewed=token,
                humanReview=f'{workflow.web_origin()}/?id={b["project"]}&view=assets&seedream={key}&model={model}')

def generate(root,b,a):
    """Caller holds the project lock. Consume confirmation before the only billable request."""
    info=plan(root,b,a.get("key"),a.get("model"),a.get("prompt"))
    require(a.get("confirm") is True and a.get("reviewed")==info["reviewed"],
            "请重新核对本张图片的提示词、模型与费用。上一次确认不能重复使用。")
    workspace.require_idle(root,b)
    client=ark.Ark()
    body=info["request"]
    folder=root/"seedream"
    started=now()
    put(folder/"last-attempt.json",dict(reviewed=info["reviewed"],time=started))
    try:
        resp=requests.post(ENDPOINT,headers=client.headers,json=body,timeout=(12,240),allow_redirects=False)
    except requests.RequestException:
        raise ValueError("方舟返回状态不明，请先查控制台账单。未自动重发。") from None
    if resp.status_code!=200:
        raise ValueError(f"Seedream 返回 HTTP {resp.status_code}"+ark.failure_detail(resp)+"，请在方舟核对模型权限、额度或审核结果。未重发。")
    try:
        data=resp.json()
        rows=data["data"]
        if len(rows)!=1 or rows[0].get("error"):raise ValueError()
        raw=base64.b64decode(rows[0]["b64_json"],validate=True)
        if not 0<len(raw)<22_000_000:raise ValueError()
        with Image.open(BytesIO(raw)) as im:
            if im.format!="PNG" or im.size!=tuple(map(int,body["size"].split("x"))):raise ValueError()
            im.verify()
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,SyntaxError,OSError,Image.DecompressionBombError):
        raise ValueError("方舟未返回预期的单张原始 PNG，请核对审核结果及账单。未重发。") from None
    require(data.get("model",body["model"])==body["model"],"实际模型与已核对的版本不符，请核对方舟记录")
    sha=hashlib.sha256(raw).hexdigest()
    original=root/"library"/(sha+".png")
    original.parent.mkdir(exist_ok=True)
    if not original.exists():
        with original.open("xb") as f:f.write(raw)
    require(digest(original)==sha,"本地原件校验失败，未覆盖现有文件")
    origin=dict(sha=sha,created=started,model=body["model"],method="text_to_image",prompt=body["prompt"])
    put(folder/"originals"/(sha+".json"),origin)
    return workflow.stage_art(root,b,info["key"],original,info["modelName"]+" · "+info["title"][:100],origin)
