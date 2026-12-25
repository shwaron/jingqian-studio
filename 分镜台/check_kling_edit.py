"""Offline regression with real FFmpeg, temporary 121-frame native-audio takes."""
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

import board
import media
import routing
from kling_edit import edit, edit_plan
from pipeline import Pipeline


def blocked(fn, part):
    try:
        fn()
    except ValueError as exc:
        assert part in str(exc), exc
    else:
        raise AssertionError("Expected refusal: " + part)


def fixture(root, rates=(24, 24), duration="5.04166"):
    (root / "frames").mkdir(parents=True)
    shot = dict(name="进站", seconds=5, action="进站", motion="固定", entry="蓝色", exit="蓝色",
                check="颜色稳定", lines=[[.3, 2, "车到了。"]], sound="风声", refs=[],
                direction=dict(arc="听见", subtext="等车", blocking="空镜", light="蓝光", continuity="画面不动",
                               beats=[dict(end=5, label="静止", expression="无人", action="风吹", camera="机位固定")],
                               voices=[dict(speaker="站长", kind="画外", read="轻声")]))
    settings = dict(model=routing.KLING45, resolution="480p", generate_audio=True)
    story = dict(title="测试", idea="等待", look="蓝色", assets=[], settings=settings,
                 shots=[shot, dict(shot, name="离站", lines=[[3, 4.2, "车走了。"]])])
    board.put(root / "story.json", story)
    for i in range(3):
        Image.new("RGB", (480, 848), "blue").save(root / f"frames/K{i:02}.png")
    assert not edit_plan(root)["ready"] and not (root / "production").exists()
    blocked(lambda: edit(root), "审核")
    b = board.board(root)
    form = board.pending(b)
    for row in form["decisions"]:
        row.update(decision="approve", note="temporary offline fixture")
    board.record(root, b, form, "offline")
    for i, fps in enumerate(rates, 1):
        source = root / f"{i}.mp4"
        rate = 44100 if i == 1 else 48000
        media.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                   f"color=blue:s=480x848:r={fps}:d={duration},drawbox=x=446:y=816:w=34:h=32:c=white:t=fill",
                   "-f", "lavfi", "-i", f"sine=frequency={i * 440}:sample_rate={rate}:duration={duration}",
                   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ac", "2", source])
        sid = f"S{i:02}"
        qc = Pipeline(root).ingest(sid, source)["qc"]
        assert qc["media"]["count"] == round(fps * float(duration)) and qc["audio"]["ok"]
        assert not edit_plan(root)["ready"]
        blocked(lambda: edit(root), "验收")
        Pipeline(root).accept(sid, "offline tone", True)


def check_audio(file):
    pcm = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(file), "-map", "0:a:0",
                                   "-ar", "48000", "-ac", "1", "-f", "s16le", "pipe:1"])
    data = np.frombuffer(pcm, dtype="<i2")
    for t, freq in ((1, 440), (6, 880)):
        assert np.argmax(abs(np.fft.rfft(data[t * 48000:(t + 1) * 48000]))) == freq


def main():
    with tempfile.TemporaryDirectory(dir=board.ROOT) as folder, patch("ark.Ark", side_effect=AssertionError("offline only")):
        root = Path(folder) / "edit-test"
        fixture(root)
        plan = edit_plan(root)
        assert plan["ready"] and plan["total"] == plan["accepted"] == 2, plan
        assert [s["outMs"] for s in plan["shots"]] == [5000, 5000]
        blocked(lambda: edit(root, cuts=[dict(shot="S01")] * 2), "重复")
        blocked(lambda: edit(root, cuts=[dict(shot="S01", path="../")]), "只接受")
        for bad in (True, -1, 1.5, "0", 5001):
            blocked(lambda: edit(root, cuts=[dict(shot="S01", inMs=bad)]), "入出点")
        film = edit(root)
        assert not film["cached"] and film["frames"] == 240 and film["seconds"] == 10
        assert film["cuts"][0]["removedFrame"] == 1 and film["cuts"][1]["duplicate"]
        assert film["width"] == 480 and film["height"] == 848 and film["audio"] == "native"
        assert (root / film["file"]).relative_to(Pipeline(root).base / "edits").as_posix() == film["id"] + "/film.mp4"
        assert board.read(root / film["timeline"])["cuts"] == film["cuts"]
        check_audio(root / film["file"])
        media.run(["ffmpeg", "-nostdin", "-v", "error", "-i", root / film["file"], "-frames:v", "1", root / "still.png"])
        with Image.open(root / "still.png") as still:
            assert min(still.getpixel((478, 846))) > 230, "corner mark was cropped"
        assert edit(root) == dict(film, cached=True)
        tail = edit(root, cuts=[dict(shot="S02", inMs=1000)])
        assert tail["frames"] == 216 and tail["cuts"][1]["inFrame"] == 24 and tail["cuts"][1]["removedFrame"] == 119
        assert edit(root)["cached"]
        assert (root / film["file"]).stat().st_mtime_ns >= (root / tail["file"]).stat().st_mtime_ns
        cuts = [dict(shot="S02", inMs=500, outMs=4000), dict(shot="S01", inMs=1000, outMs=4500)]
        short = edit(root, cuts=cuts, subtitles=True)
        assert short["frames"] == 168 and short["seconds"] == 7 and short["file"] != film["file"]
        assert [r["id"] for r in short["cuts"]] == ["S01", "S02"]
        cues = (root / short["srt"]).read_text(encoding="utf8")
        assert "00:00:00,000 --> 00:00:01,000" in cues and "00:00:06,000 --> 00:00:07,000" in cues, cues
        (root / short["csv"]).write_text("corrupted")
        blocked(lambda: edit(root, cuts=cuts, subtitles=True), "被修改")
        flow = Pipeline(root)
        clip = flow.base / flow.d["accepted"][0]["take"] / "clip.mp4"
        original = clip.read_bytes()
        clip.write_bytes(b"corrupted")
        assert not edit_plan(root)["ready"]
        blocked(lambda: edit(root), "有变")
        clip.write_bytes(original)
        story = board.read(root / "story.json")
        board.put(root / "story.json", dict(story, title="不同版本"))
        assert not edit_plan(root)["ready"]
        blocked(lambda: edit(root), "审核")
        board.put(root / "story.json", story)
        flow.rewind("S02", "offline check")
        assert not edit_plan(root)["ready"]
        blocked(lambda: edit(root), "验收")
        normal = Path(folder) / "normal"
        fixture(normal, (30, 30), "5")
        rendered = edit(normal)
        assert rendered["fps"] == 30 and rendered["frames"] == 299
        mixed = Path(folder) / "mixed"
        fixture(mixed, (24, 30), "5")
        assert not edit_plan(mixed)["ready"]
        blocked(lambda: edit(mixed), "帧率不同")
        print("OK Kling local edit: gated, 2x121→240, 2x150→299, stereo 440/880 Hz, trims, subtitles, cache, corner mark, integrity")


if __name__ == "__main__":
    main()
