"""Run one dependency-checked shot at a time. Rejected takes never enter the chain."""
import shutil
from pathlib import Path
from PIL import Image
import ark
import media
import performance
import binding
import routing
import voicebank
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
        # In-memory only. Stored progress never treats unreviewed clips as accepted.
        self.relay=[]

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
                    api_configured=ark.configured(),accepted=self.i,
                    active=self.d["active"],next=self.current["id"] if self.i<len(self.b["shots"]) else "合成")

    def verify(self):
        require_approved(self.root,self.b)
        expected=self.b["frames"][0]["sha"]
        for i,t in enumerate(self.d["accepted"]+self.relay):
            f=self.base/t["take"]
            q=t["qc"]
            require(t["shot"]==self.b["shots"][i]["id"] and q["input_sha"]==expected
                    and q["target_sha"]==(None if routing.relay(self.b["shots"][i]) else self.b["frames"][i+1]["sha"]) and media.valid_tail(f,q)
                    and q["clip_sha"]==digest(f/"clip.mp4"),"验收片或传递帧有变，停止接力")
            expected=q["tail_sha"]

    def endpoints(self):
        self.verify()
        first=self.root/self.b["frames"][0]["file"]
        if self.i:
            previous=(self.relay or self.d["accepted"])[-1]
            first=self.base/previous["take"]/media.relay_name(previous["qc"])
        last=None if routing.relay(self.current) else self.root/self.b["frames"][self.i+1]["file"]
        return first,last

    def package(self,shot_id,*,submitting=False,reviewed=None):
        require(shot_id==self.current["id"],"只允许按分镜顺序处理下一镜")
        require(not self.d["active"] or self.relay,"上一任务未处理完，请先检查进度或恢复")
        first,last=self.endpoints()
        inputs=self.inputs()
        require(inputs["ready"],"生成输入尚未就绪 "+"、".join(inputs["issues"]))
        if submitting and self.current.get("inputPlan"):
            require(reviewed==inputs["inputHash"],"请先在生成页审核本镜实际输入，图片、接点或审核状态可能已变化")
        target=self.base/"packages"/(shot_id+"-"+inputs["inputHash"][:16])
        target.mkdir(parents=True,exist_ok=True)
        opening="first"+first.suffix
        shutil.copyfile(first,target/opening)
        if last:shutil.copyfile(last,target/"target.png")
        references=[]
        for image in inputs["images"][(2 if last else 1):]:
            dest=target/f'ref-{image["number"]:02}-{image["key"]}.png'
            shutil.copyfile(self.root/image["file"],dest)
            references.append(dest)
        audio=[]
        for item in inputs["audio"]:
            dest=target/f'voice-{item["number"]:02}-{item["actor"]}.wav'
            shutil.copyfile(self.root/item["file"],dest)
            audio.append(dest)
        put(target/"输入清单.json",dict(**inputs,order=[opening,*(["target.png"] if last else []),*[x.name for x in references+audio]]))
        put(target/"prompt.txt",inputs["prompt"])
        sheet=["# "+shot_id+"　"+self.current["name"],*binding.shot_md(self.b,self.current),*performance.direction_md(self.current),
               "声音设计　"+self.current["sound"],"验收要点　"+self.current["check"]]
        put(target/"导演表演单.md","\n\n".join(sheet)+"\n")
        if self.b["settings"]["model"]==routing.KLING45:
            require(not submitting,"可灵仅支持本机交接")
            req=dict(manual=True,model="Kling 4.5 Preview",resolution="480p",duration=self.current["seconds"],audio=True,prompt=inputs["prompt"])
            put(target/"request.json",dict(version=self.b["version"],shot=shot_id,request=req))
            put(target/"交接说明.txt","可灵 4.5 Preview · 480p 样片 · 竖屏 · 保留原声\n本地交接记录，不是 API 请求。请核对账号权限、时长与费用，按 prompt.txt 制作。起止图片仅作构图参考。单镜交接请导回单镜原片，整片需先按时间线拆分。")
            return target,req
        # A local handoff only. Bailian's Kling endpoint requires HTTP(S) media URLs.
        warnings=[]
        for f in (first,last):
            if not f:continue
            with Image.open(f) as im:
                if f.stat().st_size>10_000_000 or "A" in im.getbands() or "transparency" in im.info or min(im.size)<300:
                    warnings.append(f.name+" 请复核尺寸、透明通道与体积")
        hd=self.b["settings"]["resolution"]=="1080p"
        k=dict(model=KLING,
               input=dict(prompt=self.current["prompt"],media=[
                   dict(type="first_frame",url="<HTTPS_URL_FOR_first.png>"),
                   dict(type="last_frame",url="<HTTPS_URL_FOR_target.png>")]),
               parameters=dict(mode="pro" if hd else "std",duration=self.current["seconds"],audio=False))
        native=self.b["settings"]["generate_audio"]
        resolution=self.b["settings"]["resolution"]
        if last and not references and not native and resolution!="480p":put(target/"kling-bailian.template.json",k)
        manual=self.b["settings"]["model"]==KLING
        req=k if manual else ark.body(self.b,self.i,target/opening,target/"target.png" if last else None,
                              references=references,manifest=inputs,audio=audio,expected=[x["sha"] for x in inputs["images"]])
        put(target/"request.json",dict(version=self.b["version"],shot=shot_id,source=first.relative_to(self.root).as_posix(),
                                      first=digest(first),last=digest(last) if last else None,request=k if manual else ark.report_body(req)))
        put(target/"交接说明.txt","\n".join([
            f'{shot_id} · {self.current["name"]} · {self.current["seconds"]} 秒',
            "first.png 用作首帧，target.png 用作目标尾帧。粘贴 prompt.txt 中的画面要求，生成单镜无声竖屏视频。",
            "拍完将原始 MP4 或 MOV 导回工作台，核对首尾和中间画面。不可把目标图直接当作下段真实首帧。",
            ("request.json 为可灵 3.0 手动交接记录。" if manual else "request.json 为方舟参数记录，省略了图片数据。")+
            "可灵百炼模板使用 HTTPS 占位符，尚未联网或传图。",
            f'可灵 3.0 无声 · {"1080p" if hd else "720p"} · 单次估算 ¥{(.8 if hd else .6)*self.current["seconds"]:.2f}。',
            "模板若用于百炼，需自行填写获授权的有效图片链接。可灵 3.0 单图不超过 10 MB、长宽各至少 300 像素、无透明通道。",
            "https://help.aliyun.com/zh/model-studio/kling-video-generation-api-reference/",*warnings]))
        if references or audio:
            put(target/"交接说明.txt","\n".join([shot_id+" · 全能参考 · "+("16:9" if self.b["settings"]["ratio"]=="16:9" else "9:16"),
                "按顺序把下列文件全部作为参考图，再粘贴 prompt.txt。图片1和2为构图引导，实际首尾画面需复核。",
                "不要混用专用首尾帧字段。验收后才可传递实片尾帧。",
                *[f"图片{j}　{p.name}" for j,p in enumerate([target/opening,target/"target.png",*references],1)]]))
        if native or resolution=="480p":
            guide=(target/"交接说明.txt").read_text(encoding="utf-8") if references or audio else f"按 {opening}、target.png 指定首尾帧，使用 prompt.txt 制作同画幅视频。"
            for j,item in enumerate(inputs["audio"]):guide+=f'\n音频{j+1}　{item["name"]}　{audio[j].name}'
            sound="原生音频开启。保留原始音轨，逐句试听人物、语气、环境声与音画同步，不另叠配音。" if native else "无声视频，后期配音。"
            put(target/"交接说明.txt",guide+f"\nSeedance {resolution} · {sound}")
        if not last:
            guide=[shot_id+" · 尾帧接力","图1为实际起幅，落幅按提示词执行。仅使用清单图片和已核对的角色音频。"]
            guide.extend(f"图{n}　{x.name}" for n,x in enumerate([target/opening,*references],1))
            guide.extend(f"音频{n}　{x.name}" for n,x in enumerate(audio,1))
            put(target/"交接说明.txt","\n".join(guide))
        return target,req

    def begin(self,sid,kind):
        job=dict(shot=sid,kind=kind,time=now(),take=sid+"-"+stamp(),stage="pending")
        if self.relay:self.d.setdefault("queued",[]).append(job)
        else:self.d["active"]=job
        (self.base/job["take"]).mkdir(parents=True)
        self.save()
        return job

    def active(self,sid):
        job=self.d["queued"][-1] if self.relay else self.d["active"]
        require(job and job["shot"]==sid==self.current["id"],"当前无此镜头待处理")
        return job

    def inputs(self):
        state=dict(self.d,relay=self.relay)
        return routing.describe(self.root,self.b,state,self.i,review_for(self.root,self.b))

    def run_batch(self,shots,confirmation,wait,stop,client=None):
        """One authorized pass. Fail closed on restarts, ambiguous POSTs and QC warnings."""
        from workspace import batch_plan
        plan=batch_plan(self,shots)
        require(confirmation==fingerprint(plan),"请重新核对批次、输入和费用，确认后再生成")
        try:return self._run_batch(plan,wait,stop,client)
        finally:
            self.relay=[]
            self.i=len(self.d["accepted"])

    def _run_batch(self,plan,wait,stop,client):
        require(not self.d["active"] and plan["first"]==self.inputs()["inputHash"],"批次起点已变化")
        review=review_for(self.root,self.b)
        require(fingerprint(review)==plan["review"],"分镜审核记录已变化")
        client=client or ark.Ark()
        for sid in plan["shots"]:
            if stop.is_set():return "已停止后续提交，已生成的片段留待验收"
            self.verify()
            require(review_for(self.root,self.b)==review,"审核记录已变化，停止批次")
            inputs=self.inputs()
            require(inputs["ready"] and self.current["id"]==sid,"批次输入已变化，请重新核对")
            if stop.is_set():return "已停止后续提交，已生成的片段留待验收"
            self._generate(sid,wait,client,inputs["inputHash"])
            job=self.active(sid)
            if job["stage"]!="review":return sid+" 尚未完成，请同步已有任务。后续未提交"
            qc=job["qc"]
            if qc["warnings"] or (self.b["settings"]["generate_audio"] and not qc.get("audio",{}).get("ok")):
                return sid+" 检查发现异常，已停止接力。请人工核对"
            self.relay.append(job)
            self.i+=1
        return ""

    def submit(self,sid,confirmation,wait,client=None,*,reviewed=None):
        require(self.b["settings"]["model"] not in (KLING,routing.KLING45),"可灵项目只支持素材交接和手工导入，不能提交至方舟")
        require(sid==self.current["id"],"不能跳过前镜")
        code=f'{self.b["version"][:12]}/{sid}/{self.current["seconds"]}s'
        require(confirmation==code, "需用户明确授权本镜费用后使用 --charge "+code)
        return self._generate(sid,wait,client,reviewed)

    def _generate(self,sid,wait,client,reviewed):
        folder,req=self.package(sid,submitting=True,reviewed=reviewed)
        client=client or ark.Ark()
        job=self.begin(sid,"ark")
        for f in ("输入清单.json","prompt.txt","request.json"):
            shutil.copyfile(folder/f,self.base/job["take"]/f)
        job.update(stage="unconfirmed",payload_hash=fingerprint(req),inputHash=reviewed,
                   mode="reference" if req["content"][1]["role"]=="reference_image" else "frames",
                   voiceInputs=read(folder/"输入清单.json").get("audio",[]))
        self.save()
        # If the process is interrupted here, the saved unconfirmed state blocks another POST.
        try:
            job["task"]=ark.task_id(client.create(req))
        except ark.TaskDeclined as exc:
            job.update(stage="stopped",reason=str(exc))
            self.save()
            raise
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
            if job["platform_tail"] and hasattr(client,"download_tail"):
                folder=self.base/job["take"]
                job["relay_file"]=client.download_tail(obj["content"]["last_frame_url"],folder)
                job["relay_sha"]=digest(folder/job["relay_file"])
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
        job["qc"]=media.inspect_clip(folder,entry,target,self.current,self.b["settings"]["generate_audio"],self.b["settings"]["ratio"])
        if job.get("relay_file"):
            q=job["qc"]
            raw=folder/media.relay_name(job)
            require(digest(raw)==job["relay_sha"],"平台原始尾帧已变更")
            diff=media.compare(raw,folder/"last.png")
            q.update(decoded_sha=q["tail_sha"],tail_sha=job["relay_sha"],relay_file=raw.name,platform_diff=diff)
            if diff["mae"]>10 or diff["changed"]>.08:
                q["warnings"].append("平台尾帧与本地实片末帧不匹配")
            put(folder/"qc.json",q)
        if job["kind"]=="ark" and self.b["settings"]["generate_audio"] and job["qc"].get("audio",{}).get("ok"):
            try:job["voices"]=voicebank.extract(self.root,self.b,self.i,dict(self.d,relay=self.relay),folder)
            except (ValueError,OSError):
                job["qc"]["warnings"].append("无法提取角色声线，请检查台词时间和原声")
        job["stage"]="review"
        self.save()
        return dict(status="等待片段验收",qc=job["qc"],review=str(folder/"抽帧检查.html"))

    def accept(self,sid,note,allow=False):
        job=self.active(sid)
        self.verify()
        require(job["stage"]=="review" and note.strip(),"请先查看实片和抽帧，记录验收结论")
        q=job["qc"]
        if self.b["settings"]["generate_audio"]:
            require(q.get("audio",{}).get("ok"),"原声缺失、静音或无法解码，请退回重做")
        require("严重断帧" not in q["warnings"],"首帧严重断开，请退回重做")
        require(not q["warnings"] or allow,"检测到差异，需人工确认后方可放行")
        folder=self.base/job["take"]
        require(digest(folder/"clip.mp4")==q["clip_sha"] and media.valid_tail(folder,q)
                and digest(folder/"first.png")==q["first_sha"],"验收材料有变化")
        require(digest(self.endpoints()[0])==q["input_sha"],"上游实际尾帧有变化")
        job.update(stage="accepted",note=note,accepted_at=now())
        self.d["accepted"].append(job)
        self.d["active"]=self.d["queued"].pop(0) if self.d.get("queued") else None
        self.i+=1
        self.save()
        return self.status()

    def reject(self,sid,note,settled=False):
        job=self.active(sid)
        require(note.strip(),"请填写原因")
        downstream=self.d.get("queued",[])
        require(settled or all(t["stage"] not in ("unconfirmed","processing","download") for t in [job,*downstream]),
                "任务可能仍在计费，先在平台核实，不能直接重发")
        job.update(disposition="rejected",note=note)
        self.d["history"].append(job)
        for candidate in downstream:
            self.d["history"].append(dict(candidate,disposition="invalidated",note=sid+" 已退回，后续接点失效"))
        self.d.pop("queued",None)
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
