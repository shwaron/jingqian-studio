"""Exercise only a disposable project and a private test server."""
import tempfile
import threading
from pathlib import Path
from unittest.mock import patch

import requests
from PIL import Image
import animatic, app, board, harness, workspace


def check(origin, project):
    def state():
        r = requests.get(origin + "/api/project?id=sample", timeout=5)
        r.raise_for_status()
        return r.json()

    workspace.create(project, title="样片测试", idea="只供核对")
    story = board.read(project / "story.json")
    story["assets"] = [dict(key="bird", kind="角色", name="白鸽", note="白色羽毛", ref="")]
    story["shots"] = [dict(name=f"镜头 {i+1}", seconds=5, action="看", entry="远", exit="近",
                           sound="雨", motion="推", check="落点", lines=[]) for i in range(9)]
    board.put(project / "story.json", story)
    baseline = state()
    assert baseline["animatic"] is None
    folder = project / "animatic"
    folder.mkdir()
    manifest = dict(version=baseline["b"]["version"], fps=24, seconds=45, label="代码样片")
    board.put(folder / "manifest.json", manifest)
    assert state()["animatic"] is None
    sample_bytes = bytes(range(128))
    (folder / "preview.mp4").write_bytes(sample_bytes)
    assert state()["animatic"]["source"] is None
    empty = state()["animatic"]
    assert empty["stills"] == empty["starts"] == empty["ends"] == [None] * 9
    for filename in ("master.mp4", "source.zip", "timing.csv", "other.mp4", "other.zip",
                     "S01-in.jpg", "S09-out.jpg", "S04-first.jpg", "S10-in.jpg", "S00-out.jpg",
                     "S01.jpg", "S09.jpg", "S00.jpg", "S10.jpg", "secret.jpg"):
        (folder / filename).write_bytes(sample_bytes)
    data = state()
    a = data["animatic"]
    assert a and not a["stale"] and a["fps"] == 24 and a["seconds"] == 45
    assert a["stills"] == ["/media/sample/animatic/S01.jpg", *([None]*7), "/media/sample/animatic/S09.jpg"]
    assert a["starts"] == ["/media/sample/animatic/S01-in.jpg"] + [None] * 8
    assert a["ends"] == [None] * 8 + ["/media/sample/animatic/S09-out.jpg"]
    urls = [a["starts"][0], a["stills"][-1], a["ends"][-1]]
    for url in urls:
        thumb = requests.get(origin + url, timeout=5)
        assert thumb.headers["Content-Type"] == "image/jpeg" and thumb.content == sample_bytes
    assert [s["start"] for s in data["b"]["shots"]] == list(range(0, 45, 5))
    assert all(data[k] == baseline[k] for k in ("b", "form", "inputs", "outputs", "progress", "preview", "screeners"))
    for key in ("master", "source", "timing"):
        assert requests.get(origin + a[key], timeout=5).content == sample_bytes
    r = requests.get(origin + a["url"], headers={"Range": "bytes=32-95"}, timeout=5)
    assert r.status_code == 206 and r.content == sample_bytes[32:96]
    assert r.headers["Content-Type"] == "video/mp4" and r.headers["Content-Range"] == "bytes 32-95/128"
    for name in ("other.mp4", "other.zip", "manifest.json", "S00.jpg", "S10.jpg", "secret.jpg",
                 "S04-first.jpg", "S10-in.jpg", "S00-out.jpg"):
        assert requests.get(origin + "/media/sample/animatic/" + name, timeout=5).status_code == 404
    local = harness.studio_status("sample")
    assert Path(local["animatic"]["url"]) == folder / "preview.mp4"
    assert local["animatic"]["stills"] == [str(folder / "S01.jpg"), *([None]*7), str(folder / "S09.jpg")]
    assert local["animatic"]["starts"] == [str(folder / "S01-in.jpg")] + [None] * 8
    assert local["animatic"]["ends"] == [None] * 8 + [str(folder / "S09-out.jpg")]
    assert not local["counts"]["accepted"] and not local["outputs"]
    key = animatic.story_key(story)
    assert story["assets"][0]["ref"] == ""
    assert key != animatic.story_key(dict(story, title="修改后的稿子"))
    assert key != animatic.story_key(dict(story, settings=dict(story["settings"], resolution="480p")))
    assert key != animatic.story_key(dict(story, assets=[dict(story["assets"][0], name="另一只鸡")]))
    # Old manifests remain locked to the exact revision.
    png = project / "inbox" / "new.png"
    Image.new("RGB", (360, 640), "blue").save(png)
    workspace.set_artwork(project, baseline["b"], {"bird": png, "K00": png}, "测试原图")
    revised = state()
    assert revised["b"]["version"] != manifest["version"] and revised["animatic"]["stale"]
    assert revised["story"]["assets"][0]["ref"] == "ref-bird.png"
    board.put(folder / "manifest.json", dict(manifest, storyKey=key))
    assert state()["animatic"] == a and harness.studio_status("sample")["animatic"] == local["animatic"]
    Image.new("RGB", (360, 640), "green").save(png)
    workspace.set_frame(project, revised["b"], "bird", png)
    assert state()["b"]["version"] != revised["b"]["version"]
    assert state()["animatic"] == a
    assert all(requests.get(origin + url, timeout=5).status_code == 200 for url in urls)
    script = board.read(project / "story.json")
    script["shots"][1]["action"] = "转身"
    board.put(project / "story.json", script)
    assert state()["animatic"]["stale"] and harness.studio_status("sample")["animatic"]["stale"]
    stale, cli = state()["animatic"], harness.studio_status("sample")["animatic"]
    for k in ("stills", "starts", "ends"):
        assert stale[k] == cli[k] == [None] * 9
    assert all(requests.get(origin + url, timeout=5).status_code == 404 for url in urls)
    for invalid in ({}, dict(manifest, seconds=-1), dict(manifest, fps=True), "{"):
        board.put(folder / "manifest.json", invalid)
        assert state()["animatic"] is None


def run():
    with tempfile.TemporaryDirectory(dir=board.ROOT) as tmp:
        base = Path(tmp).resolve()
        with patch.object(board, "PROJECTS", base), patch.object(workspace, "PROJECTS", base), app.LocalApp(0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                check(f"http://127.0.0.1:{server.server_port}", base / "sample")
            finally:
                server.shutdown()
                thread.join()
    print("OK 9-shot animatic, Range, whitelist, Harness, artwork revisions, stale shot and no production effects")


if __name__ == "__main__":
    run()
