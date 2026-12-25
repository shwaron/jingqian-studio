"""Local media and a fake Ark transport. Never submits a remote task."""
import base64,shutil,tempfile,threading
from pathlib import Path
from unittest.mock import patch
import board,media,workspace,ark
from pipeline import Pipeline

class Local:
    def __init__(self,root):
        self.root=root
        self.calls=[]
        self.stop=None
        self.fail=0
    def create(self,payload):
        self.calls.append(payload)
        if self.fail==len(self.calls):raise ValueError("模拟提交结果不明")
        return "test-task"
    def poll(self,tid,wait):
        return dict(id=tid,status="succeeded",content=dict(video_url="local"))
    def download(self,url,path):
        shutil.copyfile(self.root/"source.mp4",path)
        if self.stop:self.stop.set()

def setup(root):
    (root/'frames').mkdir(parents=True)
    shot=dict(name="测试",seconds=4,action="等待",motion="固定",entry="蓝色",exit="蓝色",check="颜色稳定",
        lines=[[.1,1.5,"车到了。"],[2,3.8,"走吧。"]],sound="风声",refs=[],
        direction=dict(arc="听见",subtext="等车",blocking="空镜",light="蓝光",continuity="画面不动",
          beats=[dict(end=4,label="静止",expression="无人",action="风吹",camera="机位固定")],
          voices=[dict(speaker="站长",actor="a",kind="画外",read="轻声"),dict(speaker="乘客",actor="b",kind="画外",read="轻声")]))
    assets=[dict(key=k,name=n,kind="角色",note=n) for k,n in (("a","站长"),("b","乘客"))]
    story=dict(title="批量测试",idea="等待",look="蓝色",assets=assets,settings=dict(
        model="doubao-seedance-2-0-mini-260615",resolution="480p",generate_audio=True),shots=[shot]*3)
    board.put(root/'story.json',story)
    def ff(*args):media.run(['ffmpeg','-nostdin','-v','error',*args])
    ff('-f','lavfi','-i','color=blue:s=496x864:r=24:d=4','-f','lavfi','-i',
       'aevalsrc=0.1*sin(2*PI*(440+440*gte(t\\,2))*t):s=24000:d=4','-c:v','libx264','-c:a','aac',root/'source.mp4')
    ff('-i',root/'source.mp4','-frames:v','1',root/'frames/K00.png')
    for i in range(1,4):shutil.copyfile(root/'frames/K00.png',root/'frames'/f'K{i:02}.png')
    b=board.board(root)
    form=board.pending(b)
    for d in form['decisions']:d['decision']='approve'
    board.record(root,b,form,"fixture")
    return Local(root)

def main():
    with tempfile.TemporaryDirectory(dir=board.ROOT) as tmp,patch("ark.Ark",side_effect=AssertionError("offline only")):
        root=Path(tmp)/'chart'
        fake=setup(root)
        ids=['S01','S02','S03']
        def flow():return Pipeline(root)
        def quote():return board.fingerprint(workspace.batch_plan(flow(),ids))
        def run(code):return flow().run_batch(ids,code,10,fake.stop or threading.Event(),fake)
        def bad(fn,err):
            try:fn()
            except ValueError as e:assert err in str(e),e
            else:raise AssertionError(err)
        bad(lambda:workspace.batch_plan(flow(),['S01','S03']),'连续')
        bad(lambda:run("wrong"),"核对")
        start=quote()
        assert not fake.calls and run(start)==''
        p=flow()
        assert not p.d['accepted'] and len(p.d["queued"])==2
        assert len(fake.calls)==3
        head=p.d["active"]
        first=p.base/head["take"]
        voices=head["voices"]
        assert len(voices)==2 and voices[0]['sha']!=voices[1]['sha']
        assert not any(x["type"]=="audio_url" for x in fake.calls[0]["content"])
        for n,req in enumerate(fake.calls[1:]):
            text,a,b,v1,v2=req["content"]
            assert a["role"]==b["role"]=="reference_image" and req["ratio"]=="9:16"
            assert "音频1对应站长" in text["text"] and "音频2对应乘客" in text["text"]
            assert v1["role"]==v2["role"]=="reference_audio"
            assert "base64" not in str(ark.report_body(req))
            for ref,item in zip((v1,v2),voices):
                assert base64.b64decode(ref["audio_url"]["url"].split(",")[1])==(root/item["file"]).read_bytes()
            prior=[head,*p.d["queued"]][n]
            assert base64.b64decode(a["image_url"]["url"].split(",")[1])==(p.base/prior["take"]/"last.png").read_bytes()
        bad(lambda:run(start),"已有")
        bad(lambda:flow().join(),"验收")
        flow().reject("S01","test")
        assert len(flow().d["history"])==3 and not flow().d["active"]
        bad(lambda:run(start),"核对")
        fake.stop=threading.Event()
        assert run(quote()) and len(fake.calls)==4
        flow().reject("S01","stopped")
        fake.stop=None
        fake.fail=6
        bad(lambda:run(quote()),"结果不明")
        assert len(fake.calls)==6 and flow().d['queued'][0]['stage']=='unconfirmed'
        bad(lambda:flow().reject('S01','test'),'计费')
        flow().reject('S01','test',True)
        assert not run(quote())
        for sid in ids:
            assert flow().d["active"]["shot"]==sid
            flow().accept(sid,"fixture")
        assert flow().i==3 and not flow().d["active"]
        print("OK voice WAV reuse, real tails, three pending takes, sequential approval, reject, stop, stale quote and ambiguous POST")

if __name__=="__main__":main()
