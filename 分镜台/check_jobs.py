"""No HTTP or external models. Exercise short-lived local tasks and concurrent UI reads."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch
import app,board,workspace

def fake(*args):
    return {"summary":"模拟审读","notes":[]}

def exercise(root):
    workspace.create(root,title="队列测试",idea="只读本机")
    b=board.board(root,True)
    req={"op":"director","kind":"audit","direction":"local mock","version":b["version"]}
    total=45
    with ThreadPoolExecutor(max_workers=2) as workers,patch("app.director.propose",fake):
        server=SimpleNamespace(workers=workers)
        count=0
        for idx in range(total):
            jid=app.queue(server,root,req,None)["job"]
            until=time.monotonic()+6
            while True:
                view=app.scenes(root)
                count+=1
                if not view["busy"]:break
                assert time.monotonic()<until,"stale busy project"
            found=next(x for x in view["jobs"] if x["id"]==jid)
            assert found["status"]=="done",found
            assert view["proposals"][0]["kind"]=="audit"
        assert len(list((root/"proposals").glob("*.json")))==total
        print("OK:",total,"mock tasks and",count,"concurrent UI reads")
        def fail_log(path,data):
            if data.get("status")=="done":raise PermissionError("artificial write failure")
            board.put(path,data)
        with patch("app.put",fail_log):
            jid=app.queue(server,root,req,None)["job"]
            until=time.monotonic()+6
            while app.BUSY.get(root.name):
                assert time.monotonic()<until,"write failure did not clear busy"
                time.sleep(.005)
        view=app.scenes(root)
        assert next(x for x in view["jobs"] if x["id"]==jid)["status"]=="failed"
        print("OK: interrupted task write releases project and surfaces a failure")

if __name__=="__main__":
    folder=board.ROOT/"checks";folder.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=folder) as temp:
        assert Path(temp).parent==folder
        exercise(Path(temp)/"jobs-test")
