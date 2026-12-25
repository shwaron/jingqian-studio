"""Local, repeatable cut of the current version's human-accepted Kling takes.

Call edit() inside the same project lock as the caller's version check. Cuts use
source milliseconds, rounded to frame boundaries. An out point is exclusive.
"""
import csv
import json
import re
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory

import media
import routing
from board import board, digest, fingerprint, is_approved, put, read, require, review_for
from pipeline import Pipeline
from workspace import progress


RATE = 48000
SIDECARS = ("对白.srt", "titles.ass", "剪辑表.csv")


def _local(path):
    require(path.resolve() == path, "剪辑素材和成片须保存在本项目内，不可使用重定向路径")
    return path


def _ready(root, b, state):
    require(b["settings"]["model"] == routing.KLING45, "请在可灵 4.5 原声项目中剪辑")
    require(is_approved(b, review_for(root, b)), "本版分镜尚未全部通过人工审核")
    jobs = state["accepted"]
    require(not state.get("active") and not state.get("queued") and len(jobs) == len(b["shots"]),
            "本版全部实片逐镜验收后才能剪辑")
    for shot, job in zip(b["shots"], jobs):
        require(job.get("shot") == shot["id"] and job.get("stage") == "accepted"
                and job.get("accepted_at") and job.get("note", "").strip(),
                shot["id"] + " 缺少本版实片验收记录")
        require(re.fullmatch(r"[\w-]+", job.get("take", "")), "无效的实片目录")
        folder = root / "production" / b["version"] / job["take"]
        qc = job["qc"]
        for name in ("clip.mp4", "first.png", "last.png", media.relay_name(qc)):
            src = _local(folder / name)
            require(src.is_file(), shot["id"] + " 缺少 " + name)
        require(qc.get("audio", {}).get("ok"), shot["id"] + " 原声音轨未通过检查")
        require(digest(folder / "first.png") == qc["first_sha"], shot["id"] + " 首帧已改变")
    flow = Pipeline(root)
    require(flow.b["version"] == b["version"] and flow.d == state, "验收记录已变化，请重新核对")
    flow.verify()
    return flow


def _duration(shot, info):
    # 121 frames at 24fps represent a five-second take with an inclusive endpoint.
    count = info["count"]
    if count == round(shot["seconds"] * info["rate"]) + 1:
        count -= 1
    return round(count * 1000 / info["rate"])


def edit_plan(p):
    """Read-only defaults, including incomplete projects. No directories created."""
    root = Path(p).resolve()
    b = board(root, partial=True)
    _local(root / "production" / b["version"] / "progress.json")
    state = progress(root, b)
    jobs = state["accepted"]
    rows = []
    for i, shot in enumerate(b["shots"]):
        info = jobs[i]["qc"]["media"] if i < len(jobs) else None
        rows.append(dict(id=shot["id"], name=shot["name"], seconds=shot["seconds"],
                         inMs=0, outMs=_duration(shot, info) if info else 1000 * shot["seconds"],
                         sourceFrames=info and info["count"], fps=info and info["rate"]))
    reason = ""
    try:
        _format(_ready(root, b, state).d["accepted"])
    except (OSError, ValueError) as exc:
        reason = str(exc)
    return dict(version=b["version"], ready=not reason, reason=reason,
                accepted=len(jobs), total=len(rows), shots=rows)


def _format(jobs):
    fps = Fraction(jobs[0]["qc"]["media"]["rate"]).limit_denominator(1001)
    size = tuple(max(t["qc"]["media"][k] for t in jobs) for k in ("width", "height"))
    require(all(dim % 2 == 0 for dim in size), "原片宽高需为偶数")
    for job in jobs:
        require(abs(job["qc"]["media"]["rate"] - fps) < .0001, job["shot"] + " 帧率不同，无法原速逐帧拼接")
    return fps, size


def _timeline(flow, cuts):
    shots, jobs = flow.b["shots"], flow.d["accepted"]
    edits = {}
    if cuts is None:
        cuts = []
    require(isinstance(cuts, list) and len(cuts) <= len(shots), "剪辑表须为逐镜入出点数组")
    for row in cuts:
        require(isinstance(row, dict) and set(row) <= {"shot", "inMs", "outMs"}, "剪辑只接受 shot、inMs、outMs")
        sid = row.get("shot")
        require(isinstance(sid, str) and sid in {s["id"] for s in shots} and sid not in edits, "无此镜号或镜号重复")
        edits[sid] = row
    fps, size = _format(jobs)
    rows, pos, prev = [], 0, None
    for shot, job in zip(shots, jobs):
        sid, qc = shot["id"], job["qc"]
        info, folder = qc["media"], flow.base / job["take"]
        full = _duration(shot, info)
        row = edits.get(sid, {})
        a, z = row.get("inMs", 0), row.get("outMs", full)
        require(type(a) is int and type(z) is int and 0 <= a < z <= full,
                f"{sid} 入出点应是 0 至 {full} 毫秒内的整数，且入点早于出点")
        count = info["count"]
        start = round(a * fps / 1000)
        end = count if z == full else round(z * fps / 1000)
        joint = media.compare(prev, folder / "first.png") if prev and start == 0 else None
        duplicate = bool(joint and joint["mae"] <= 3 and joint["changed"] < .01)
        extra = count == round(shot["seconds"] * fps) + 1 and end == count
        # Keep both ends of an opening take. For a shared seam remove only
        # the incoming copy, never both sides. No frame interpolation or holds.
        drop = None
        if duplicate:
            start += 1
        elif extra:
            drop = 1 if start == 0 and qc["after"]["mae"] <= qc["before"]["mae"] else count - 2
        length = end - start - int(drop is not None)
        require(length >= 2, sid + " 裁切后至少需要两帧")
        samples = round((pos + length) * RATE / fps) - round(pos * RATE / fps)
        offset = round((start + int(drop == 1)) * RATE / fps)
        source_samples = round(qc["audio"]["seconds"] * RATE)
        require(source_samples + RATE // 20 >= offset + samples, sid + " 原声短于所选画面，请先检查音轨或缩短出点")
        rows.append(dict(id=sid, take=job["take"], sha=qc["clip_sha"], inMs=a, outMs=z,
                         inFrame=start, outFrame=end, removedFrame=drop, duplicate=duplicate,
                         start=pos, length=length, junction=joint, warnings=qc["warnings"],
                         audioStart=max(0, min(offset, source_samples - samples)), audioSamples=samples))
        pos += length
        prev = folder / "last.png" if end == count else None
    require(pos >= 8, "成片至少需要八帧")
    return rows, fps, pos, size


def _sidecars(dest, shots, rows, fps):
    # Rebase dialogue onto the retained interval instead of speeding it up.
    # media.captions uses 24-fps ticks internally, including fractional ticks.
    script, mapping = [], []
    with (dest / "剪辑表.csv").open("w", encoding="utf-8-sig", newline="") as out:
        writer = csv.writer(out)
        writer.writerow(["镜号", "源入帧", "源出帧（不含）", "另去帧", "成片入帧", "成片出帧（不含）",
                         "总帧数", "帧率", "源片 SHA256"])
        for s, r in zip(shots, rows):
            begin, length = r["start"], r["length"]
            writer.writerow([r["id"], r["inFrame"], r["outFrame"], r["removedFrame"], begin,
                             begin + length, length, str(fps), r["sha"]])
            t0, duration = r["audioStart"] / RATE, float(length / fps)
            lines = []
            for a, z, text in s.get("lines", []):
                a, z = max(0, a - t0), min(duration, z - t0)
                if z - a >= .01:
                    lines.append([a, z, text.replace("\r", " ")])
            script.append(dict(seconds=duration, lines=lines))
            mapping.append(dict(start=float(begin * 24 / fps), length=duration * 24))
    media.captions(dest, dict(shots=script), mapping)


def _render(dest, base, rows, fps, size, subtitles):
    args = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n"]
    filters = []
    tb = f"{fps.denominator}/{fps.numerator}"
    w, h = size
    for i, r in enumerate(rows):
        args.extend(["-protocol_whitelist", "file,pipe", "-threads", "2", "-f", "mov",
                     "-i", base / r["take"] / "clip.mp4"])
        cut = f'trim=start_frame={r["inFrame"]}:end_frame={r["outFrame"]}'
        if r["removedFrame"] is not None:
            cut += f",select='not(eq(n,{r['removedFrame'] - r['inFrame']}))'"
        filters.append(f"[{i}:v:0]{cut},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,"
                       f"setsar=1,format=yuv420p,settb={tb},setpts=N[v{i}]")
        first, samples = r["audioStart"], r["audioSamples"]
        sound = (f"[{i}:a:0]aresample={RATE}:first_pts=0,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                 f"atrim=start_sample={first}:end_sample={first + samples},asetpts=N/SR/TB,"
                 f"apad=whole_len={samples}")
        if i:
            sound += ",afade=t=in:ss=0:ns=240"
        if i < len(rows) - 1:
            sound += f",afade=t=out:ss={samples - 241}:ns=240"
        filters.append(sound + f"[a{i}]")
    n = len(rows)
    overlay = ",ass=titles.ass" if subtitles else ""
    filters.append("".join(f"[v{i}]" for i in range(n)) + f"concat=n={n}:v=1:a=0,settb={tb},setpts=N{overlay}[v]")
    filters.append("".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1,asetpts=N/SR/TB[a]")
    # Keep long timelines below Windows' command line limit.
    put(dest.parent / "filters.txt", ";".join(filters))
    media.run([*args, "-filter_complex_script", "../filters.txt", "-map", "[v]", "-map", "[a]",
               "-c:v", "libx264", "-crf", "15", "-preset", "fast", "-pix_fmt", "yuv420p",
               "-fps_mode", "passthrough", "-enc_time_base:v", tb, "-c:a", "aac", "-b:a", "224k",
               "-movflags", "+faststart", "film.mp4"], dest)


def _check(file, frames, fps, size):
    stats = media.probe(file)
    seconds = float(frames / fps)
    require((stats["width"], stats["height"]) == size and stats["count"] == frames
            and abs(stats["rate"] - fps) < .001 and abs(stats["duration"] - seconds) < .001,
            "成片画幅、帧率或长度与剪辑表不符")
    tracks = json.loads(media.run(["ffprobe", "-v", "error", "-select_streams", "a:0",
                                   "-show_entries", "stream=duration,channels,sample_rate", "-of", "json", file]))["streams"]
    require(tracks and tracks[0]["channels"] == 2 and int(tracks[0]["sample_rate"]) == RATE
            and abs(float(tracks[0]["duration"]) - seconds) < .005, "成片原声缺失或时长不符")
    media.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", file, "-map", "0:a:0", "-f", "null", "-"])


def edit(p, *, cuts=None, subtitles=False):
    """Render into a content-addressed destination, never overwrite accepted takes."""
    require(type(subtitles) is bool, "字幕开关须为布尔值")
    root = Path(p).resolve()
    b = board(root, partial=True)
    _local(root / "production" / b["version"] / "progress.json")
    state = progress(root, b)
    flow = _ready(root, b, state)
    rows, fps, frames, size = _timeline(flow, cuts)
    plan = dict(version=b["version"], cuts=rows, frames=frames, fps=float(fps), seconds=float(frames / fps),
                width=size[0], height=size[1], audio="native", subtitles=subtitles, schema=1)
    key = "kling-" + fingerprint(plan)[:24]
    parent = _local(flow.base / "edits")
    final = _local(parent / key)
    rel = final.relative_to(root).as_posix()
    cached = final.exists()
    if not cached:
        parent.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=parent) as folder:
            stage = Path(folder) / key
            stage.mkdir()
            _sidecars(stage, b["shots"], rows, fps)
            _render(stage, flow.base, rows, fps, size, subtitles)
            _check(stage / "film.mp4", frames, fps, size)
            flow.verify()
            require(state == progress(root, b), "成片导出期间验收记录已改变，未发布")
            hashes = {name: digest(stage / name) for name in ("film.mp4", *SIDECARS)}
            put(stage / "edit.json", dict(plan, hashes=hashes))
            stage.rename(final)
    else:
        saved = read(_local(final / "edit.json"))
        hashes = saved.pop("hashes", {})
        require(saved == plan and all(hashes.get(n) == digest(_local(final / n))
                                      for n in ("film.mp4", *SIDECARS)), "已有成片或剪辑表被修改，未覆盖")
        # The workbench previews the most recently requested output.
        (final / "film.mp4").touch()
    return dict(plan, id=key, file=rel + "/film.mp4", timeline=rel + "/edit.json",
                csv=rel + "/剪辑表.csv", srt=rel + "/对白.srt", ass=rel + "/titles.ass",
                sha=hashes["film.mp4"], cached=cached)
