"""A director's cue sheet stays precise. The provider receives only filmable instructions."""
from math import isfinite

VOICE_TYPES = ("口型", "画外", "独白", "背身")
BEAT_FIELDS = ("label", "expression", "action", "camera")
SETUP_FIELDS = ("arc", "subtext", "blocking", "light", "continuity")

def check_text(info, keys, where):
    if not isinstance(info,dict) or any(not isinstance(info.get(k),str) or not info[k].strip() for k in keys):
        raise ValueError(where+" 信息不完整")

def validate(shot,name):
    d=shot.get("direction")
    if d is None:
        return
    check_text(d, SETUP_FIELDS, name+" 的表演设计")
    beats=d.get("beats")
    if not isinstance(beats,list) or not 1<=len(beats)<=12:
        raise ValueError(name+" 请设置 1 至 12 段动作")
    last=0
    for j,b in enumerate(beats,1):
        check_text(b, BEAT_FIELDS, f"{name} 第 {j} 段的名称、神态、动作与摄影")
        end=b.get("end")
        if type(end) not in (int,float) or not isfinite(end) or not last<end<=shot["seconds"]:
            raise ValueError(f"{name} 第 {j} 段结束时间须递增，且不超过本镜时长")
        last=end
    if last!=shot["seconds"]:
        raise ValueError(f'{name} 最后一段须结束于 {shot["seconds"]} 秒')
    voices=d.get("voices")
    if not isinstance(voices,list) or len(voices)!=len(shot.get("lines",[])):
        raise ValueError(name+" 每句台词须指定说话者与口型方式")
    for i,v in enumerate(voices):
        check_text(v,("speaker","kind","read"),f"{name} 第 {i+1} 句的说话者及语气")
        if v["kind"] not in VOICE_TYPES:
            raise ValueError(name+" 台词类型需选择口型、画外、独白或背身")
        if i and shot["lines"][i-1][1]>shot["lines"][i][0]:
            raise ValueError(f"{name} 第 {i+1} 句台词时间重叠，请核对")

def staged_beats(shot):
    start=0
    for cue in shot["direction"]["beats"]:
        yield start,cue["end"],cue
        start=cue["end"]

def voices(shot):
    return zip(shot.get("lines",[]),shot["direction"]["voices"],strict=True)

def window(a,b):
    return f"{a:g}–{b:g} 秒"

def tidy(text):
    txt=text.strip()
    return txt if txt.endswith(("。","！","？","…","!","?",".")) else txt+"。"

def cue_words(shot,a,b,c,with_lips=True):
    # Off-screen dialogue and narration stay out of the silent video prompt.
    words=[tidy(c["expression"]),tidy(c["action"]),tidy(c["camera"])]
    if with_lips:
        lip=[f'只有{v["speaker"]}的口型对应「{t}」。' for (l,r,t),v in voices(shot) if a<=l<b and v["kind"]=="口型"]
        words[0:0]=lip
    return "".join(words)

def native_sound(shot,assets):
    """Speech belongs to its actor even when the camera is pointed at someone else."""
    import re
    lines=shot.get("lines",[])
    if not lines:return "【原生音效】"+tidy(shot["sound"])+"无人声、不加旁白或配乐。"
    voice_rows=(shot.get("direction") or {}).get("voices")
    parts=["【原生声音】普通话，逐句只读引号内台词一次。人声优先，无配乐。"]
    if not voice_rows:
        parts.append("画外说话，画内人物不跟读。")
        parts.extend(f'{a:g}–{z:g}秒 “{t}”' for a,z,t in lines)
    else:
        roles={}
        modes={"口型":"口型同步","背身":"背身对白","画外":"画外对白","独白":"内心独白，不动嘴"}
        for (a,z,line),v in voices(shot):
            actor=assets.get(v.get("actor"),{})
            who=actor.get("name",v["speaker"])
            if who not in roles:
                sound=actor.get("profile",{}).get("sound","")
                # Keep the stable voice description. Shot-specific acoustics come from shot.sound.
                roles[who]=re.split(r"S\d{2}",sound)[0].strip()
        parts.extend(name+"声线　"+s for name,s in roles.items() if s)
        for (a,z,line),v in voices(shot):
            who=assets.get(v.get("actor"),{}).get("name",v["speaker"])
            parts.append(f'{a:g}–{z:g}秒 {who}（{modes[v["kind"]]}）“{line}” {v["read"]}')
    parts.append("声场　"+shot["sound"])
    return "\n".join(parts)

def to_prompt(shot,look,model,native=False):
    d=shot["direction"]
    camera="，".join(shot[k] for k in ("scale","lens","movement") if shot.get(k))
    out=["【镜头】"+(tidy(camera) if camera else "")+tidy(shot["motion"]),
         "【起幅】"+tidy(shot["entry"])+tidy(d["blocking"]),
         "【光影】"+tidy(d["light"])]
    # Both first- and last-frame roles are sent as API inputs. These are beats within one take.
    timed=model.startswith("doubao-seedance-2-5-")
    # Opt in only on explicitly boarded action sequences. Legacy takes keep their exact prompts.
    from routing import KLING45
    action_cuts=(model==KLING45 and d.get("actionCuts") is True) or (not model.startswith("kling/") and d.get("multiShot") is True)
    if action_cuts:
        out.append("【实速动作分镜】下列为本段连续时间。只在标出切点时换机位，切后续动，不重复起招。" if model==KLING45 else
                   "【分镜】按段内时间演出，标出切镜处才换机位，切后从同一动作接续。")
    else:
        out.append("【一镜到底】" if native else "【连续动作】一镜到底，按以下顺序自然衔接。")
    segments=list(staged_beats(shot))
    if action_cuts:
        for a,b,cue in segments:
            out.append(f"[{a:g}–{b:g}秒] "+cue_words(shot,a,b,cue,not native))
    elif timed:
        # 2.5 takes whole seconds. Merge subsecond actions, never invent extra time or a zero-length interval.
        start=0
        group=""
        for j,(a,b,cue) in enumerate(segments):
            group+=cue_words(shot,a,b,cue,not native)
            end=int(b+0.5)
            if end<=start or end>=shot["seconds"] and j<len(segments)-1:
                continue
            out.append(f"[{start}–{end}秒] "+group)
            start=end
            group=""
    else:
        # Seedance 2.0 follows the order of events. Timestamps remain on the director sheet.
        for j,(a,b,cue) in enumerate(segments):
            marker="起初，" if not j else "最后，" if j==len(segments)-1 else ""
            out.append((marker if len(segments)>1 else "")+cue_words(shot,a,b,cue,not native))
    out.append("【落幅】"+tidy(shot["exit"]))
    has_lips=any(v["kind"]=="口型" for v in d["voices"])
    mute="只在指定台词处做对应口型，听者与画外音不跟读。" if has_lips else "画面无人对口型。"
    if native:mute="听者不跟读。" if has_lips else "画面无人对口型。"
    out.append("【连续性】"+tidy(d["continuity"])+mute+"画面保持干净，不叠加数字、字幕、标识或操作界面。")
    out.append("【风格】"+tidy(look))
    return "\n".join(out)

def direction_md(shot):
    if not shot.get("direction"):
        return ["动作与机位　"+shot["motion"]]
    d=shot["direction"]
    txt=[f'**表演变化**　{d["arc"]}',"**潜台词**　"+d["subtext"],
         "**机位与调度**　"+" · ".join(shot.get(k,"") for k in ("scale","lens","movement"))+"。"+shot["motion"],
         "**构图**　"+d["blocking"],"**灯光**　"+d["light"],"**入画**　"+shot["entry"],
         "### 表演分段（本镜相对时间）"]
    for a,b,c in staged_beats(shot):
        txt.append(f'**{window(a,b)}　{c["label"]}**  \n神态与视线　{c["expression"]}  \n动作与受力　{c["action"]}  \n摄影　{c["camera"]}')
    txt+=["**落幅**　"+shot["exit"],"**接戏**　"+d["continuity"],"### 对白与声音"]
    for (a,b,line),v in voices(shot):
        txt.append(f'{window(a,b)}　{v["speaker"]} · {v["kind"]}　「{line}」  \n{v["read"]}')
    if not d["voices"]:txt.append("本镜没有台词。")
    return txt

def prompt_book(b):
    import routing
    model=b["settings"]["model"]
    native=b["settings"]["generate_audio"]
    manual=model==routing.KLING45
    sound=("可灵原声 · 手动交接" if manual else "Seedance 原生音频") if native else "无声"
    items=[f'# 《{b["title"]}》逐镜视频生成词',f'模型 `{model}`　·　{b["settings"]["resolution"]}　·　{sound}　·　{len(b["shots"])} 镜　·　{b["seconds"]} 秒',
           "实际请求包含角色配音与环境音。试听时逐句检查说话者、口型、语气和跨镜音色。数字和字幕留给后期。" if native else "代码框内为工作台本版实际使用的提示词。时间表、潜台词和配音指示另见分镜脚本。时长由生成参数设置。人物对白只用于画内口型，对白、数字与字幕在后期完成。",
           "从第二镜开始，图片1取自上一镜验收实片的实际尾帧。全能参考用提示词引导起止画面，须人工核对接点。"]
    if manual:
        items[2]="手动制作时保留角色对白与环境音，核对说话者、口型、语气和音色。样片仅用于判断节奏和运镜。"
        items[3]="首镜以 K00 起幅，后续各镜依据上一镜验收实片的真实尾帧接戏。"
    for i,s in enumerate(b["shots"]):
        source="K00" if i==0 else f'S{i:02} 实片尾帧'
        if i and b.get("frames") and b["frames"][i]["sha"]:source+=f'（对照 K{i:02}）'
        target="文字落幅" if routing.relay(s) else f"目标尾帧　K{i+1:02}"
        items.extend([f'## {s["id"]}　{s["name"]}　·　{s["seconds"]} 秒',
                      f'起幅　{source}　→　{target}',routing.plan_text(s),
                      "\x60\x60\x60text\n"+s["prompt"]+"\n\x60\x60\x60",
                      "人工检查　"+s["check"]])
    return "\n\n".join(items)+"\n"
