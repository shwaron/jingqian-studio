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
from board import require

ENDPOINT = "https://ark.cn-beijing.volces.com/api/v3/contents/generations/tasks"

def body(b,i,entry,target,*,references=(),expected=None):
    s=b["shots"][i]
    roles=routing.roles(s)
    refs=routing.files_for(s)
    require(not s.get("inputPlan",{}).get("issues"),"请先处理本镜参考图或提示词问题")
    require(len(references)==len(refs),"参考图数量与审核的清单不符")
    if refs:require(len(roles)<=routing.capacity(b["settings"]["model"]),"超出模型图片数量上限")
    hashes=expected or [None,b["frames"][i+1]["sha"],*[x["sha"] for x in refs]]
    content=[dict(type="text",text=s["prompt"])]
    for path,role,sha in zip([entry,target,*references],roles,hashes,strict=True):
        require(0<path.stat().st_size<22_000_000,"图片体积不适合 Base64 提交")
        raw=path.read_bytes()
        require(not sha or hashlib.sha256(raw).hexdigest()==sha,"待发送图片与审核内容不一致，请刷新复核")
        url="data:image/png;base64,"+base64.b64encode(raw).decode("ascii")
        content.append(dict(type="image_url",role=role,image_url={"url":url}))
    req=dict(**routing.settings_for(b,s),duration=s["seconds"],content=content)
    require(len(json.dumps(req).encode())<64_000_000,"请求超过 64 MB")
    return req

def report_body(req):
    return {**req,"content":[req["content"][0],*[
        dict(type="image_url",role=x["role"],image_url={"url":"[内联 PNG，已省略]"})
        for x in req["content"][1:]]]}

def task_id(value):
    require(isinstance(value,str) and re.fullmatch("[A-Za-z0-9_-]{4,180}",value),"任务 ID 无效")
    return value

class Ark:
    def __init__(self):
        key=os.environ.get("ARK_API_KEY","").strip()
        require(key,"请在本机配置 ARK_API_KEY。不要通过聊天发送密钥。也可在外部工具手工生成并导入。")
        self.headers={"Authorization":"Bearer "+key,"Content-Type":"application/json"}

    def create(self,payload):
        # Do not retry a POST, including after a read timeout or redirect.
        try:
            r=requests.post(ENDPOINT,headers=self.headers,json=payload,timeout=(12,120),allow_redirects=False)
        except requests.RequestException:
            raise ValueError("提交结果不明。核对方舟控制台，禁止直接重发。") from None
        require(r.status_code in (200,201,202),f"方舟提交返回 HTTP {r.status_code}，请在控制台核对，未重发。")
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
