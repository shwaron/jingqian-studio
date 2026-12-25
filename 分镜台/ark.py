"""Only the explicit submit path performs a paid POST. No CLI arguments for secrets."""
import os
import re
import time
import base64
import json
from urllib.parse import urlsplit
import requests
import routing
import hashlib
import io
from board import require

ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks"

def _user_key():
    """Windows launchers may predate the user's saved environment variable."""
    if os.name!="nt":return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,"Environment") as env:
            value,kind=winreg.QueryValueEx(env,"ARK_API_KEY")
    except OSError:
        return ""
    return value if kind in (winreg.REG_SZ,winreg.REG_EXPAND_SZ) else ""

def _api_key():
    # Explicit process overrides, including an empty value for offline sessions, take priority.
    key=os.environ.get("ARK_API_KEY")
    return (_user_key() if key is None else key).strip()

def configured():
    return bool(_api_key())

def body(b,i,entry,target,*,references=(),expected=None,manifest=None,audio=()):
    require(not b["settings"]["model"].startswith("kling/"),"可灵项目不得向方舟提交")
    s=b["shots"][i]
    roles=routing.roles(s)
    refs=routing.files_for(s)
    require(not s.get("inputPlan",{}).get("issues"),"请先处理本镜参考图或提示词问题")
    require(len(references)==len(refs),"参考图数量与审核的清单不符")
    if refs:require(len(roles)<=routing.capacity(b["settings"]["model"]),"超出模型图片数量上限")
    require((target is None)==routing.relay(s),"尾图与生成方案不符")
    hashes=expected or [None,*([b["frames"][i+1]["sha"]] if target else []),*[x["sha"] for x in refs]]
    cfg=routing.settings_for(b,s)
    prompt=s["prompt"]
    clips=manifest.get("audio",[]) if manifest else []
    if clips:
        require(cfg["generate_audio"] and manifest["mode"]=="reference","参考音频仅适用于全能参考原声模式")
        roles=["reference_image"]*len(roles)
        if cfg["ratio"]=="adaptive":cfg=dict(cfg,ratio="9:16")
        prompt=manifest["prompt"]
    content=[dict(type="text",text=prompt)]
    for path,role,sha in zip([entry,*([target] if target else []),*references],roles,hashes,strict=True):
        require(0<path.stat().st_size<22_000_000,"图片体积不适合 Base64 提交")
        raw=path.read_bytes()
        require(not sha or hashlib.sha256(raw).hexdigest()==sha,"待发送图片与审核内容不一致，请刷新复核")
        mime="image/jpeg" if raw.startswith(b"\xff\xd8\xff") else "image/png"
        url=f"data:{mime};base64,"+base64.b64encode(raw).decode("ascii")
        content.append(dict(type="image_url",role=role,image_url={"url":url}))
    for path,item in zip(audio,clips,strict=True):
        raw=path.read_bytes()
        require(0<len(raw)<=15_000_000 and hashlib.sha256(raw).hexdigest()==item["sha"],"角色音频已变化，请重新核对")
        content.append(dict(type="audio_url",role="reference_audio",
                            audio_url=dict(url="data:audio/wav;base64,"+base64.b64encode(raw).decode("ascii"))))
    req=dict(**cfg,duration=s["seconds"],content=content)
    require(len(json.dumps(req).encode())<64_000_000,"请求超过 64 MB")
    return req

def report_body(req):
    return {**req,"content":[req["content"][0],*[
        {"type":x["type"],"role":x["role"],x["type"]:{"url":"[内联 WAV，已省略]" if x["type"]=="audio_url" else ("[内联 JPEG，已省略]" if x["image_url"]["url"].startswith("data:image/jpeg") else "[内联 PNG，已省略]")}}
        for x in req["content"][1:]]]}

def task_id(value):
    require(isinstance(value,str) and re.fullmatch("[A-Za-z0-9_-]{4,180}",value),"任务 ID 无效")
    return value

class TaskDeclined(ValueError):
    """The provider explicitly rejected the request before issuing a task ID."""

def failure_detail(response):
    try:
        data=response.json()
    except ValueError:
        return ""
    err=data.get("error") if isinstance(data,dict) else None
    if not isinstance(err,dict):return ""
    code=err.get("code","")
    if not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}",code):return ""
    field=err.get("param","")
    if not isinstance(field,str) or not re.fullmatch(r"[a-zA-Z0-9_.\[\]-]{1,64}",field):field=""
    return " · "+code+(" ("+field+")" if field else "")

class Ark:
    def __init__(self):
        key=_api_key()
        require(key,"请在本机配置 ARK_API_KEY。不要通过聊天发送密钥。也可在外部工具手工生成并导入。")
        self.headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"}

    def create(self,payload):
        # Do not retry a POST, including after a read timeout or redirect.
        # A seekable stream keeps Content-Length while urllib3 writes in smaller
        # blocks. A slow but progressing upload no longer has one sendall deadline.
        body=io.BytesIO(json.dumps(payload,allow_nan=False).encode("utf-8"))
        size=body.getbuffer().nbytes
        try:
            r=requests.post(ENDPOINT,headers=self.headers,data=body,timeout=(150,180),allow_redirects=False)
        except requests.RequestException as exc:
            raise ValueError(f"提交结果不明（{type(exc).__name__}，已读取请求体 {body.tell()}/{size} 字节）。核对方舟控制台，禁止直接重发。") from None
        if r.status_code not in (200,201,202):
            reason=f"方舟提交返回 HTTP {r.status_code}"+failure_detail(r)
            if r.status_code in (400,401,403,404,413,422):
                raise TaskDeclined(reason+"。请求被拒绝，未重发。")
            raise ValueError(reason+"，请在控制台核对，未重发。")
        return task_id(r.json().get("id"))

    def poll(self,tid,wait):
        until=time.monotonic()+wait
        retry=0
        while True:
            try:
                r=requests.get(ENDPOINT+"/"+task_id(tid),headers=self.headers,timeout=(10,35),allow_redirects=False)
                if r.status_code==429 or r.status_code>=500:
                    raise requests.RequestException()
                require(r.status_code==200,f"查询任务 HTTP {r.status_code}，任务号已保留。")
                obj=r.json()
                require(obj.get("id")==tid,"方舟返回了不同的任务 ID")
                if obj.get("status") not in ("queued","running"):
                    return obj
                retry=0
            except requests.RequestException:
                retry+=1
                if retry>=3:
                    raise ValueError("暂时查不到任务，保留任务号供 resume 继续。") from None
            if time.monotonic()>=until:
                return None
            time.sleep(min(max(0,until-time.monotonic()),6+retry*3))

    def download_tail(self,url,folder):
        from PIL import Image
        path=folder/"platform-tail.raw"
        self.download(url,path)
        require(0<path.stat().st_size<22_000_000,"平台尾帧文件大小异常")
        with Image.open(path) as im:
            require(im.format in ("JPEG","PNG") and max(im.size)<=8192,"平台尾帧格式异常")
            name="platform-tail.jpg" if im.format=="JPEG" else "platform-tail.png"
            im.verify()
        path.replace(folder/name)
        return name

    def download(self,url,dest):
        parsed=urlsplit(url)
        host=parsed.hostname or ""
        require(parsed.scheme=="https" and not parsed.username and
                any(host.endswith(s) for s in (".volces.com",".volcengine.com",".byteimg.com",".volccdn.com")),
                "未识别的媒体地址，请在方舟控制台核实后手工下载。")
        try:
            # A signed CDN URL does not need an API credential.
            with requests.get(url,stream=True,timeout=(12,90),allow_redirects=False) as r:
                require(r.status_code==200,f"下载 HTTP {r.status_code}，请尽快用任务 ID 恢复")
                tmp=dest.with_suffix(".part")
                with tmp.open("wb") as f:
                    for block in r.iter_content(256*1024):
                        f.write(block)
                        require(f.tell()<800_000_000,"视频文件过大")
                tmp.replace(dest)
        except requests.RequestException:
            raise ValueError("媒体下载失败，请用 resume 继续，勿重新提交。") from None
