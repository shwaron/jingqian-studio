"""Verify Harness writes and the workbench against temporary, offline projects."""
import copy
import tempfile
import threading
import wave
from contextlib import contextmanager
import os
import secrets
from pathlib import Path
from unittest.mock import patch
import requests
import harness as h
import app, media, workspace, board

@contextmanager
def isolated_server():
    with tempfile.TemporaryDirectory(dir=board.ROOT) as folder:
        root=Path(folder).resolve()
        with patch.object(board,"PROJECTS",root),patch.object(workspace,"PROJECTS",root),app.LocalApp(0) as server:
            worker=threading.Thread(target=server.serve_forever,daemon=True)
            worker.start()
            try:yield f"http://127.0.0.1:{server.server_port}",root
            finally:
                server.shutdown()
                worker.join()


def test():
    token=secrets.token_hex(32)
    with patch.dict(os.environ,JINGQIAN_HARNESS_TOKEN=token),isolated_server() as (origin,projects):
        api=origin+"/api/harness/v1/"
        local=requests.Session()
        local.trust_env=False
        local.headers["Authorization"]="Bearer "+token
        schema=local.get(api+"schema",timeout=15).json()
        names={x["name"] for x in schema["tools"]}
        assert "studio_write" in names and "studio_kling_run" not in names
        def call(name,status=200,**kwargs):
            r=local.post(api+"studio_"+name,json=kwargs,timeout=25)
            assert r.status_code==status,(name,r.status_code,r.text[:250])
            return r.json()
        assert call("list")["projects"]==[]
        for path in ["/", "/director-sheet.js", "/director-sheet.css", "/kling.js", "/studio.js"]:
            assert local.get(origin+path,timeout=5).status_code==200
        p="director-test"
        base=call("create",project=p,title="试拍",idea="雾散了，站长看见了车灯。")
        version=base["version"]
        root=projects/p
        draft=h.read(h.HERE/"examples/首稿一镜.json")
        doc=h.director.normalize(h.board(root,True),h.read(root/"story.json"),"script",draft)
        doc["settings"].update(model="doubao-seedance-2-0-260128",ratio="16:9",resolution="480p",generate_audio=True)
        doc["shots"][0]["direction"]["multiShot"]=True
        doc["shots"][0]["generation"]={"mode":"frames"}
        values=dict(project=p,version=version,story=doc)
        preview=call("preview",**values,include_prompts=True)
        assert "【分镜】" in preview["prompts"]["S01"]
        assert call("status",project=p)["version"]==version
        modified=copy.deepcopy(doc);modified["title"]="另一个版本"
        assert call("write",409,project=p,version=version,story=modified,preview_id=preview["previewId"],label="试稿")["code"]=="STALE_PREVIEW"
        s=call("write",**values,preview_id=preview["previewId"],label="导演初稿")
        assert s["version"]==preview["proposedVersion"] and not s["generated"]
        assert call("write",409,**values,preview_id=preview["previewId"],label="迟到的保存")["code"]=="STALE_VERSION"
        assert h.read(root/"revisions"/(version+".json"))["story"]["shots"]==[]
        assert call("director_sheet",project=p)["settings"]["ratio"]=="16:9"
        print("OK preview, direct write, version history and stale changes",flush=True)
        # Generate temporary color charts locally.
        import subprocess
        for name,clr in [("front","teal"),("back","orange")]:
            subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-f","lavfi","-i",f"color={clr}:s=864x486","-frames:v","1",str(root/"inbox"/(name+".png"))],check=True)
        pics=dict(project=p,version=s["version"],files={"K00":"front.png","K01":"back.png"})
        trial=call("preview_artwork",**pics)
        staged=call("stage_artset",**pics,preview_id=trial["previewId"])
        assert call("stage_artset",**pics,preview_id=trial["previewId"])==staged
        assert len(staged["items"])==2 and len(call("status",project=p)["proposals"])==2
        assert not list((root/"frames").glob("*.png"))
        saved=call("write_artwork",**pics,preview_id=trial["previewId"],label="两张测试图")
        current=h.board(root)
        assert current["version"]==saved["version"]
        assert not board.is_approved(current,h.review_for(root,current))
        with wave.open(str(root/"inbox"/"tone.wav"),"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE",""))
            wav.writeframes(bytes(16000))
        batch=dict(project=p,version=saved["version"],files={"keeper":"front.png"},auditions={"keeper":"tone.wav"})
        trial=call("preview_artwork",**batch)
        assert trial["auditions"]["keeper"]["seconds"]==.5
        sent=call("stage_artset",**batch,preview_id=trial["previewId"])
        assert len(sent["items"])==1 and h.board(root)["version"]==saved["version"]
        print("OK image review, new version and local WAV audition",flush=True)
        movie=media.preview(root,h.board(root))
        probe=media.probe(movie,"16:9")
        assert (probe["width"],probe["height"])==(1280,720)
        assert probe["count"]==doc["shots"][0]["seconds"]*24
        assert not list((root/"production").rglob("clip.mp4"))
        print("OK horizontal preview, no remote generation, no approvals")
if __name__=="__main__":test()
