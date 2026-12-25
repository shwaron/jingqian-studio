"""Real HTTP action handlers, Harness tools and FFmpeg. A fake host keeps every call offline."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic, sleep
from unittest.mock import patch
import shutil
from PIL import Image

import app
import board as b
import director
import harness
import kling
import kling_api as api
import media
import routing
import workspace as w
from pipeline import Pipeline


class MockHost:
    def __init__(self):
        self.tools=dict.fromkeys(api._TOOLS,{})
        self.calls=[]
        self.paid=[]
        self.images=[]
        self.balance=200
        self.pending=0
        self.unknown=False
        self.failed=False
        self.stop=None

    def __enter__(self):return self
    def __exit__(self,*a):pass

    def call(self,name,args):
        prev=self.calls[-1] if self.calls else None
        self.calls.append(name)
        assert args["taskTraceId"]
        if name=="who_am_i":
            model=dict(model=api.MODEL,
                       arguments=[dict(name="prompt",required=True),
                                  *[dict(name=k,allowedValues=[v]) for k,v in
                                    dict(resolution="480p",aspect_ratio="9:16",imageCount="1",duration="6").items()]],
                       inputs=[dict(name=k,required=(k=="first_image"),allowedInputTypes=["URL"])
                               for k in ("first_image","tail_image")])
            return dict(availableModels=dict(image_to_video=dict(models=[model])))
        if name=="query_membership_and_credits":
            return dict(membershipTypeDescription="测试",availableRemainCredits=self.balance)
        if name=="image_to_video":
            assert prev=="query_membership_and_credits"
            self.paid.append(args)
            if self.unknown:return {}
            return dict(generationId=str(len(self.paid)),creditsConsumed=12)
        assert name=="query_tasks" and args["generationId"]==str(len(self.paid))
        if self.failed:return dict(status="failed")
        if self.pending==len(self.paid):return dict(status="processing")
        return dict(status="SUCCEEDED",works=[dict(url="https://example.org/clip?sig=private",
                    status="SUCCESS",sampleInfo={"isSample":True,"ttlDays":7})])

    def upload(self,host,trace,path,sha):
        assert b.digest(path)==sha
        self.images.append(path)
        return "https://example.org/"+path.name+"?sig=private"

    def download(self,url,path):
        assert url.endswith("sig=private")
        shutil.copyfile(self.source,path)
        if self.stop:self.stop.set()


def blocked(fn,expected):
    try:fn()
    except ValueError as exc:
        assert expected in str(exc),str(exc)
    else:raise AssertionError(expected)


def test(temp,case,host):
    p=temp/case
    w.create(p,title="离线验证",idea="接力")
    doc=director.normalize(b.board(p,True),b.read(p/"story.json"),"script",b.read(b.ROOT/"examples/首稿一镜.json"))
    doc["settings"].update(model=routing.KLING45,resolution="480p",generate_audio=True)
    doc["shots"][0]["seconds"]=6
    doc["shots"][0]["direction"]["beats"][-1]["end"]=6
    for binding in doc["shots"][0]["bindings"]:binding["end"]=6
    doc["shots"][0]["generation"]={"mode":"auto"}
    doc["shots"].append(dict(deepcopy(doc["shots"][0]),generation={"mode":"frames"}))
    b.put(p/"story.json",doc)
    for n in [0,2]:Image.new("RGB",(480,848),"blue").save(p/f"frames/K{n:02}.png")
    bd=w.snapshot(p,"可灵")
    version=bd["version"]
    params=dict(project=p.name,version=version)
    def tool(name,**kwargs):return harness.run_tool("studio_kling_"+name,{**params,**kwargs})
    def ui(op,**kwargs):return app.dispatch(p,dict(op="kling"+op,id=p.name,version=version,**kwargs))
    shots=["S01","S02"]
    blocked(lambda:tool("plan",shots=shots),"人工审核")
    form=b.pending(bd)
    for d in form["decisions"]:d["decision"]="approve"
    b.record(p,bd,form,"offline fixture")
    blocked(lambda:tool("plan",shots=["S02"]),"连续")
    data=tool("plan",shots=shots)
    token=data["confirmation"]
    auth=dict(confirmation=token,authorized=True,shots=shots)
    run=lambda:tool("run",confirmation=token)
    assert data==ui("Plan",shots=shots)
    assert data["estimatedCredits"]==48 and "kling=S01%2CS02" in data["humanReview"]
    assert data["items"][1]["images"][0]["source"]=="waiting_for_tail"
    blocked(run,"授权")
    blocked(lambda:ui("Approve",**dict(auth,authorized=False)),"明确")
    blocked(lambda:ui("Approve",**dict(auth,shots=["S01"])),"变化")
    assert not host.calls
    with b.lock(p):
        assert ui("Check")["connected"] and not host.paid and not host.images
    host.calls.clear()
    if case=="direct":
        result=ui("Generate",**auth)
        assert not result["reason"] and len(host.paid)==2
        blocked(lambda:ui("Generate",**auth),"验收")
        return
    assert ui("Approve",**auth)["status"]=="approved"
    assert not host.calls
    if case=="background":
        with app.LocalApp(0) as server:
            thread=Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with patch("workflow.web_port",return_value=server.server_port):
                    assert tool("plan",shots=shots)["humanReview"].startswith(f"http://127.0.0.1:{server.server_port}/?")
                    response=tool("run",confirmation=token,background=True)
                job=p/"jobs"/(response["job"]+".json")
                deadline=monotonic()+30
                while b.read(job)["status"]=="running" and monotonic()<deadline:sleep(.1)
                assert b.read(job)["status"]=="done",b.read(job)
                assert len(host.paid)==2
                assert not Pipeline(p).d["accepted"]
            finally:
                server.shutdown()
                thread.join()
        return
    if case=="revoke":
        assert ui("Revoke",confirmation=token)["status"]=="idle"
        blocked(run,"授权")
        blocked(lambda:ui("Approve",**auth),"变化")
        assert not host.calls
        return
    if case=="changed":
        b.record(p,bd,form,"updated")
        blocked(run,"重新审核")
        assert not host.calls and kling.status(p,bd)["status"]=="stale"
        return
    if case=="poor":
        host.balance=1
        blocked(run,"余额")
        assert not host.images and not host.paid
        return
    if case=="uncertain":
        host.unknown=True
        blocked(run,"任务编号")
        blocked(run,"授权")
        blocked(lambda:tool("resume",shot="S01"),"编号")
        assert len(host.paid)==1 and Pipeline(p).d["active"]["stage"]=="unconfirmed"
        return
    if case=="stopped":
        host.stop=Event()
        assert kling.run(p,token,stop=host.stop)["reason"] and len(host.paid)==1
        return
    if case=="failed":
        host.failed=True
        assert run()["reason"] and len(host.paid)==1 and Pipeline(p).d["active"]["stage"]=="stopped"
        return
    if case=="resume":
        host.pending=2
        assert kling.run(p,token,wait=0)["reason"]
        assert Pipeline(p).d["queued"][-1]["stage"]=="processing"
        blocked(lambda:tool("resume",shot="S01"),"待处理")
        host.pending=0
        Pipeline(p).accept("S01","模拟验收")
        assert not tool("resume",shot="S02")["reason"]
        assert len(host.paid)==2 and Pipeline(p).d["active"]["stage"]=="review"
        return
    assert not run()["reason"]
    assert len(host.paid)==2 and [p.name for p in host.images]==["K00.png","last.png","K02.png"]
    assert all(call["model"]==api.MODEL for call in host.paid)
    assert [x["name"] for x in host.paid[1]["inputs"]]==["first_image","tail_image"]
    assert len(set(x["taskTraceId"] for x in host.paid))==1
    assert all("sig=private" not in f.read_text(encoding="utf8") for f in p.rglob("*.json"))
    assert not tool("edit_plan")["ready"] and not Pipeline(p).d["accepted"]
    blocked(run,"授权")
    blocked(lambda:tool("edit"),"验收")
    for sid in shots:Pipeline(p).accept(sid,"离线验收")
    assert ui("EditPlan")["ready"]
    out=tool("edit",cuts=[dict(shot="S02",inMs=250,outMs=5750)],subtitles=True)
    assert (p/out["file"]).is_file() and w.index(p)["outputs"][0]==out["file"]
    assert len(host.paid)==2


def main():
    with TemporaryDirectory(dir=b.ROOT) as temp,patch.object(b,"PROJECTS",Path(temp)),patch.object(w,"PROJECTS",Path(temp)):
        temp=Path(temp)
        media.run(["ffmpeg","-nostdin","-v","error","-f","lavfi","-i","color=blue:s=480x848:r=24:d=6",
                   "-f","lavfi","-i","sine=frequency=440:sample_rate=48000:duration=6",
                   "-c:v","libx264","-preset","ultrafast","-pix_fmt","yuv420p","-c:a","aac",temp/"clip.mp4"])
        for case in ("background","revoke","changed","poor","uncertain","failed","stopped","resume","direct","complete"):
            host=MockHost()
            host.source=temp/"clip.mp4"
            with patch.object(api,"KlingHost",return_value=host),patch.object(api,"upload",host.upload),\
                    patch.object(api,"download",host.download),patch("ark.Ark",side_effect=AssertionError("offline")):
                test(temp,case,host)
                print("OK",case,flush=True)


if __name__=="__main__":main()
