"""Run one dependency-checked shot at a time. Rejected takes never enter the chain."""
import os
import shutil
from pathlib import Path
from PIL import Image
import ark
import media
import performance
import binding
import routing
from board import (KLING, board, digest, fingerprint, is_approved, now, put, read, require, require_approved,
                   review_for, stamp)

class Pipeline:
    def __init__(self,root):
        self.root=root
        self.b=board(root)
        self.base=root/"production"/self.b["version"]
        self.file=self.base/"progress.json"
        self.d=read(self.file) if self.file.exists() else dict(accepted=[],active=None,history=[])
        self.i=len(self.d["accepted"])

    def save(self):
        put(self.file,self.d)

    @property
    def current(self):
        require(self.i<len(self.b["shots"]),"本版所有镜头已验收。")
        return self.b["shots"][self.i]

    def status(self):
        form=review_for(self.root,self.b)
        return dict(project=self.root.name,version=self.b["version"][:12],seconds=self.b["seconds"],
                    approved=is_approved(self.b,form),decisions=form["decisions"],
                    api_configured=bool(os.getenv("ARK_API_KEY")),accepted=self.i,
                    active=self.d["active"],next=self.current["id"] if self.i<len(self.b["shots"]) else "合成")

    def verify(self):
        require_approved(self.root,self.b)
        expected=self.b["frames"][0]["sha"]
        for i,t in enumerate(self.d["accepted"]):
            f=self.base/t["take"]
            q=t["qc"]
            require(t["shot"]==self.b["shots"][i]["id"] and q["input_sha"]==expected
                    and q["target_sha"]==self.b["frames"][i+1]["sha"] and q["tail_sha"]==digest(f/"last.png")
                    and q["clip_sha"]==digest(f/"clip.mp4"),"验收片或传递帧有变，停止接力")
            expected=q["tail_sha"]

    def endpoints(self):
        self.verify()
        first=(self.base/self.d["accepted"][-1]["take"]/"last.png" if self.i else self.root/self.b["frames"][0]["file"])
        last=self.root/self.b["frames"][self.i+1]["file"]
        return first,last

    def package(self,shot_id,*,submitting=False,reviewed=None):
        require(shot_id==self.current["id"],"只允许按分镜顺序处理下一镜")
        require(not self.d["active"],"上一任务未处理完，请先检查进度或恢复")
        first,last=self.endpoints()
        inputs=routing.describe(self.root,self.b,self.d,self.i,review_for(self.root,self.b))
        require(inputs["ready"],"生成输入尚未就绪 "+"、".join(inputs["issues"]))
        if submitting and self.current.get("inputPlan"):
            require(reviewed==inputs["inputHash"],"请先在生成页审核本镜实际输入，图片、接点或审核状态可能已变化")
        target=self.base/"packages"/(shot_id+"-"+inputs["inputHash"][:16])
        target.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(first,target/"first.png")
        shutil.copyfile(last,target/"target.png")
        references=[]
        for image in inputs["images"][2:]:
            dest=target/f'ref-{image["number"]:02}-{image["key"]}.png'
            shutil.copyfile(self.root/image["file"],dest)
            references.append(dest)
        put(target/"输入清单.json",dict(**inputs,order=["first.png","target.png",*[x.name for x in references]]))
        put(target/"prompt.txt",self.current["prompt"])
        sheet=["# "+shot_id+"　"+self.current["name"],*binding.shot_md(self.b,self.current),*performance.direction_md(self.current),
               "声音设计　"+self.current["sound"],"验收要点　"+self.current["check"]]
        put(target/"导演表演单.md","\n\n".join(sheet)+"\n")
        # A local handoff only. Bailian's Kling endpoint requires HTTP(S) media URLs.
        warnings=[]
        for f in (first,last):
            with Image.open(f) as im:
                if f.stat().st_size>10_000_000 or "A" in im.getbands() or "transparency" in im.info or min(im.size)<300:
                    warnings.append(f.name+" 请复核尺寸、透明通道与体积")
        hd=self.b["settings"]["resolution"]=="1080p"
        k=dict(model=KLING,
               input=dict(prompt=self.current["prompt"],media=[
                   dict(type="first_frame",url="<HTTPS_URL_FOR_first.png>"),
                   dict(type="last_frame",url="<HTTPS_URL_FOR_target.png>")]),
               parameters=dict(mode="pro" if hd else "std",duration=self.current["seconds"],audio=False))
        if not references:put(target/"kling-bailian.template.json",k)
        manual=self.b["settings"]["model"]==KLING
        req=k if manual else ark.body(self.b,self.i,target/"first.png",target/"target.png",
                              references=references,expected=[x["sha"] for x in inputs["images"]])
        put(target/"request.json",dict(version=self.b["version"],shot=shot_id,source=first.relative_to(self.root).as_posix(),
                                      first=digest(first),last=digest(last),request=k if manual else ark.report_body(req)))
        put(target/"交接说明.txt","\n".join([
            f'{shot_id} · {self.current["name"]} · {self.current["seconds"]} 秒',
            "first.png 用作首帧，target.png 用作目标尾帧。粘贴 prompt.txt 中的画面要求，生成单镜无声竖屏视频。",
            "拍完将原始 MP4 或 MOV 导回工作台，核对首尾和中间画面。不可把目标图直接当作下段真实首帧。",
            ("request.json 为可灵 3.0 手动交接记录。" if manual else "request.json 为方舟参数记录，省略了图片数据。")+
            "可灵百炼模板使用 HTTPS 占位符，尚未联网或传图。",
            f'可灵 3.0 无声 · {"1080p" if hd else "720p"} · 单次估算 ¥{(.8 if hd else .6)*self.current["seconds"]:.2f}。',
            "模板若用于百炼，需自行填写获授权的有效图片链接。可灵 3.0 单图不超过 10 MB、长宽各至少 300 像素、无透明通道。",
            "https://help.aliyun.com/zh/model-studio/kling-video-generation-api-reference/",*warnings]))
        if references:
            put(target/"交接说明.txt","\n".join([shot_id+" · 全能参考 · 9:16",
                "按顺序把下列文件全部作为参考图，再粘贴 prompt.txt。图片1和2为构图引导，实际首尾画面需复核。",
                "不要混用专用首尾帧字段。验收后才可传递实片尾帧。",
                *[f"图片{j}　{p.name}" for j,p in enumerate([target/"first.png",target/"target.png",*references],1)]]))
        return target,req

    def begin(self,sid,kind):
        job=dict(shot=sid,kind=kind,time=now(),take=sid+"-"+stamp(),stage="pending")
        self.d["active"]=job
        (self.base/job["take"]).mkdir(parents=True)
        self.save()
        return job

    def active(self,sid):
        job=self.d["active"]
        require(job and job["shot"]==sid==self.current["id"],"当前无此镜头待处理")
        return job

    def submit(self,sid,confirmation,wait,client=None,*,reviewed=None):
        require(self.b["settings"]["model"]!=KLING,"可灵项目只支持素材交接和手工导入，不能提交至方舟")
        require(sid==self.current["id"],"不能跳过前镜")
        code=f'{self.b["version"][:12]}/{sid}/{self.current["seconds"]}s'
        require(confirmation==code, "需用户明确授权本镜费用后使用 --charge "+code)
        folder,req=self.package(sid,submitting=True,reviewed=reviewed)
        client=client or ark.Ark()
        job=self.begin(sid,"ark")
        for f in ("输入清单.json","prompt.txt","request.json"):
            shutil.copyfile(folder/f,self.base/job["take"]/f)
        job.update(stage="unconfirmed",payload_hash=fingerprint(req),inputHash=reviewed,
                   mode=self.current.get("inputPlan",{}).get("mode","frames"))
        self.save()
        # If the process is interrupted here, the saved unconfirmed state blocks another POST.
        job["task"]=ark.task_id(client.create(req))
        job["stage"]="processing"
        self.save()
        return self.resume(sid,wait,client=client)

    def resume(self,sid,wait,tid=None,client=None):
        self.verify()
        job=self.active(sid)
        require(job["kind"]=="ark" and job["stage"] in ("processing","unconfirmed","download","inspect"),
                "不在可恢复阶段")
        if tid:
            require(not job.get("task") or job["task"]==tid,"不得替换已记录的任务 ID")
            job.update(task=ark.task_id(tid),stage="processing")
            self.save()
        require(job.get("task"),"请先在平台核对任务 ID 并用 --task 绑定，不能直接重发。")
        if job["stage"]!="inspect":
            client=client or ark.Ark()
            obj=client.poll(job["task"],wait)
            if obj is None:return dict(status="等待平台",task=job["task"])
            require(obj.get("id")==job["task"],"任务 ID 不符")
            status=obj.get("status")
            if status in ("failed","expired","cancelled"):
                job.update(stage="stopped",reason=status)
                self.save()
                raise ValueError("方舟任务已停止，请核对原因，不会自动重拍。")
            require(status=="succeeded" and obj.get("content",{}).get("video_url"),"任务结果格式异常")
            job.update(stage="download",platform_tail=bool(obj["content"].get("last_frame_url")))
            self.save()
            client.download(obj["content"]["video_url"],self.base/job["take"]/"clip.mp4")
            job["stage"]="inspect"
            self.save()
        return self.inspect(sid)

    def ingest(self,sid,path):
        require(path.is_file() and path.suffix.lower() in (".mp4",".mov"),"请选择实际的 MP4 或 MOV 片段")
        self.package(sid)
        job=self.begin(sid,"manual")
        shutil.copyfile(path,self.base/job["take"]/"clip.mp4")
        job["stage"]="inspect"
        self.save()
        return self.inspect(sid)

    def inspect(self,sid):
        job=self.active(sid)
        folder=self.base/job["take"]
        entry,target=self.endpoints()
        job["qc"]=media.inspect_clip(folder,entry,target,self.current)
        job["stage"]="review"
        self.save()
        return dict(status="等待片段验收",qc=job["qc"],review=str(folder/"抽帧检查.html"))

    def accept(self,sid,note,allow=False):
        job=self.active(sid)
        self.verify()
        require(job["stage"]=="review" and note.strip(),"请先查看实片和抽帧，记录验收结论")
        q=job["qc"]
        require("严重断帧" not in q["warnings"],"首帧严重断开，请退回重做")
        require(not q["warnings"] or allow,"检测到差异，需人工确认后方可放行")
        folder=self.base/job["take"]
        require(digest(folder/"clip.mp4")==q["clip_sha"] and digest(folder/"last.png")==q["tail_sha"]
                and digest(folder/"first.png")==q["first_sha"],"验收材料有变化")
        require(digest(self.endpoints()[0])==q["input_sha"],"上游实际尾帧有变化")
        job.update(stage="accepted",note=note,accepted_at=now())
        self.d["accepted"].append(job)
        self.d["active"]=None
        self.i+=1
        self.save()
        return self.status()

    def reject(self,sid,note,settled=False):
        job=self.active(sid)
        require(note.strip(),"请填写原因")
        require(job["stage"] not in ("unconfirmed","processing","download") or settled,
                "任务可能仍在计费，先在平台核实，不能直接重发")
        job.update(disposition="rejected",note=note)
        self.d["history"].append(job)
        self.d["active"]=None
        self.save()

    def rewind(self,sid,note):
        require(not self.d["active"] and note.strip(),"先处理当前片段，再说明回退原因")
        pos=next((i for i,t in enumerate(self.d["accepted"]) if t["shot"]==sid),None)
        require(pos is not None,"镜头尚未验收")
        for j in self.d["accepted"][pos:]:
            self.d["history"].append({**j,"disposition":"rewound","note":note})
        del self.d["accepted"][pos:]
        self.i=pos
        self.save()

    def join(self,mix=None):
        self.verify()
        require(self.i==len(self.b["shots"]) and not self.d["active"],"全部实片验收后方可合成")
        clips=[(self.base/j["take"]/"clip.mp4",j["qc"]) for j in self.d["accepted"]]
        out,stats=media.assemble(self.base/"edits"/stamp(),self.b,clips,mix)
        return dict(path=str(out),stats=stats)
