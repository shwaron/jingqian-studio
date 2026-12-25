"""Stable asset identities, shot-local states, voice and action ownership."""
import re
from math import isfinite
from collections import Counter

MODES={"角色":("出镜","屏中","倒影","局部","背身","仅声音"),
       "场景":("主场景","屏内","纵深","接景"),
       "道具":("手持","陈设","互动","仅提及"),
       "转场":("匹配","遮幅")}
HIDDEN={"仅声音","仅提及"}
FIELDS=("identity","appearance","design","behavior","sound","limits")
HEADINGS={"角色":("身份与关系","外貌与辨识","服饰与材质","性格与表演","声线与语速","连续性禁忌"),
          "场景":("地点与用途","平面与纵深","光源与色调","固定陈设与调度","环境声","空间连续性"),
          "道具":("归属与用途","形状与尺寸","材质与工艺","操作与受力","接触声","道具连续性"),
          "转场":("叙事作用","构图锚点","光线与质感","运动路径","声音过渡","接帧禁忌")}
def need(ok,msg):
    if not ok:raise ValueError(msg)
def word(v,maximum=800):
    return isinstance(v,str) and bool(v.strip()) and len(v)<=maximum
def state(a,code):
    return next((x for x in a.get("profile",{}).get("states",[]) if x["id"]==code),None)
def profiles(assets):
    names={}
    for key,a in assets.items():
        if "profile" not in a:continue
        p=a["profile"];name=a["name"]
        need(a["kind"] in MODES and isinstance(p,dict) and all(word(p.get(k)) for k in FIELDS),name+" 的详细设定未填全")
        aliases=p.get("aliases")
        need(isinstance(aliases,list) and all(word(t,60) for t in aliases),name+" 别名格式有误")
        for label in [name,*aliases]:
            identity=(a["kind"],label.strip().casefold())
            need(identity not in names or names[identity]==key,"同类资产存在同名或同一别名，请区分 "+label)
            names[identity]=key
        states=p.get("states")
        need(isinstance(states,list) and 1<=len(states)<=32,name+" 需保留 1 至 32 个造型或状态")
        seen=set()
        for v in states:
            need(isinstance(v,dict) and isinstance(v.get("id"),str) and re.fullmatch("[A-Za-z0-9_-]{1,36}",v["id"]) and v["id"] not in seen
                 and word(v.get("name"),44) and word(v.get("note"),300),name+" 的状态须有唯一编号、名称及画面说明")
            seen.add(v["id"])
def overlap(x,start,end):
    return x["start"]<end and x["end"]>start
def validate(s,assets,where):
    if "bindings" not in s:return
    rows=s["bindings"];d=s.get("direction")
    def check(ok,reason):need(ok,where+" "+reason)
    check(isinstance(rows,list) and all(isinstance(x,dict) for x in rows),"镜头绑定须为列表")
    keys=[x.get("key") for x in rows]
    check(all(isinstance(k,str) and k in assets for k in keys) and len(set(keys))==len(keys),"绑定丢失或重复")
    check(keys==s.get("refs",[]),"引用清单须与本镜绑定按相同顺序一一对应")
    assigned={row["key"]:row for row in rows}
    for x in rows:
        a=assets[x["key"]];name=a["name"]
        check(a.get("profile") and state(a,x.get("state")),name+" 未找到对应的设定状态")
        check(x.get("mode") in MODES[a["kind"]],name+" 的出现方式不正确")
        check(word(x.get("place"),200) and word(x.get("action"),250),name+" 缺少位置或本镜动作")
        check(all(type(x.get(k)) in (int,float) and isfinite(x[k]) for k in ("start","end"))
              and 0<=x["start"]<x["end"]<=s["seconds"],name+" 的镜内时间范围错误")
        link=x.get("link","")
        check(isinstance(link,str) and (not link or (link in assigned and link!=x["key"])),name+" 的接触对象未绑定到本镜")
        if link:
            check(x["mode"] in HIDDEN or assigned[link]["mode"] not in HIDDEN and overlap(assigned[link],x["start"],x["end"]),
                  name+" 与接触对象没有共同的在画时间")
        if x["mode"]=="手持":
            check(link and assets[link]["kind"]=="角色",name+" 必须指明握持者")
            check(assigned[link]["start"]<=x["start"] and x["end"]<=assigned[link]["end"],name+" 的手持时间超出握持者在画时间")
    check(sum(x["mode"]=="主场景" for x in rows)==1,"需要指定一个主场景，其他地点可设为屏内、接景或纵深")
    if d:
        for i,(v,line) in enumerate(zip(d["voices"],s.get("lines",[]),strict=True),1):
            actor=v.get("actor")
            check(isinstance(actor,str) and actor in assigned and assets[actor]["kind"]=="角色",f"第 {i} 句的角色未绑定")
            a=assets[actor];x=assigned[actor]
            check(v["speaker"] in [a["name"],*a["profile"]["aliases"]],f"第 {i} 句称呼与角色 {a['name']} 不一致")
            if v["kind"] in ("口型","背身"):
                allowed=("出镜","屏中","倒影") if v["kind"]=="口型" else ("背身",)
                check(x["mode"] in allowed and x["start"]<=line[0] and x["end"]>=line[1],
                      f"第 {i} 句的{v['kind']}与 {a['name']} 的出现方式或时间冲突")
        start=0
        for j,c in enumerate(d["beats"],1):
            actors=c.get("subjects")
            check(isinstance(actors,list) and actors and all(isinstance(k,str) and k in assigned for k in actors)
                  and len(set(actors))==len(actors),f"第 {j} 段要指定本镜已绑定的动作主体")
            for key in actors:
                x=assigned[key]
                check(x["mode"] not in HIDDEN and overlap(x,start,c["end"]),f"第 {j} 段的 {assets[key]['name']} 没有在画面内出现")
            start=c["end"]
def assignments(s,assets):
    for x in s.get("bindings",[]):
        a=assets[x["key"]]
        yield x,a,state(a,x["state"])
def visual_lines(s,assets):
    """Scope descriptions to visible features. No IDs, asset filenames or invisible characters enter the prompt."""
    rows=[]
    for x,a,v in assignments(s,assets):
        mode=x["mode"]
        if mode in HIDDEN:continue
        # For a sleeve, a back or a reflected face, a shot-local visual state takes priority over the full model sheet.
        stable=a["note"].rstrip("。")+"，" if mode not in ("局部","背身","倒影") else ""
        label=a["name"]
        owner=assets[x["link"]]["name"] if x.get("link") else ""
        rel=("，由"+owner+"持握") if mode=="手持" else ""
        rows.append(f"{label}（{mode}）"+stable+v["note"].rstrip("。")+"，"+x["place"].rstrip("。")+"，"+x["action"].rstrip("。")+rel+"。")
    return rows
def render(s,assets,plain,compact=False):
    if "bindings" not in s:return plain
    rows=visual_lines(s,assets)
    if compact:
        rows=[a["name"]+"（"+x["mode"]+"）"+x["place"]+
              ("，由"+assets[x["link"]]["name"]+"持握" if x["mode"]=="手持" else "")
              for x,a,_ in assignments(s,assets) if x["mode"] not in HIDDEN]
    insert="\n【本镜设定】"+"\n".join(rows)+"\n"
    head,sep,tail=plain.partition("\n【光影】")
    if not sep:return plain+insert.rstrip()
    return head+insert+"【光影】"+tail
def draw_prompt(a,look):
    p=a.get("profile")
    if not p:return look+"\n"+a["name"]+"。"+a["note"]
    fmt={"角色":"同一人的面部特写和正面、侧面、背面设定。五官、身高比例、服装一致，干净中性底。",
         "场景":"单幅空景，交代纵深和进出路径。画面无人物、倒影或人影。",
         "道具":"单件独立静物，完整轮廓、接触阴影、结构可辨。无演员、手或其他道具。",
         "转场":"单幅转场构图，保留纹理和锚点，画外人物不入画。"}[a["kind"]]
    return "\n".join([a["kind"]+"设定图 · "+a["name"],a["note"],p["appearance"],p["design"],p["limits"],fmt,"画风参照　"+look,"无文字、水印或标识。"])

def shot_md(b,s):
    if not s.get("bindings"):return []
    assets={a["key"]:a for a in b.get("assets",[])}
    lines=["### 画面与资产绑定"]
    for row,a,st in assignments(s,assets):
        owner=f"　关联 {assets[row['link']]['name']}" if row.get("link") else ""
        lines.append(f"**{a['kind']} · {a['name']}**　`{a['key']}`　{row['mode']} / {st['name']}　{row['start']:g}–{row['end']:g} 秒{owner}  \n{row['place']}　{row['action']}")
    d=s.get("direction",{})
    if d.get("beats"):
        lines.append("动作主体　"+"　→　".join(c["label"]+"（"+"、".join(assets[k]["name"] for k in c.get("subjects",[]))+"）" for c in d["beats"]))
    if d.get("voices"):
        lines.append("台词归属　"+"　·　".join(v["speaker"]+" / "+v["kind"]+" → "+v.get("actor","待定") for v in d["voices"]))
    return lines

def book(b):
    import routing
    txt=[f"# 《{b['title']}》设定与绑定手册",f"版本 {b['version'][:12]}　·　{len(b.get('assets',[]))} 项资产　·　{len(b['shots'])} 镜",b["look"],
         "Seedance 按角色声线、逐句台词及声音设计生成原声。首尾帧只输入两张图，全能参考按清单输入原图。数字及字幕留给后期。" if b["settings"]["generate_audio"] else "声线与造型是供选角和制片参考的设计。首尾帧模式使用两张镜头图。全能参考模式按逐镜生成方案发送起止参考图和选中的资产图，画外音、数字及配音留给后期。"]
    if b["settings"]["model"]==routing.KLING45:
        txt[-1]="可灵手动交接。逐镜检查角色、场景、道具和原声。绑定图供美术对照，实际镜头图片以逐镜生成方案为准。"
    for a in b.get("assets",[]):
        p=a.get("profile")
        txt.extend([f"## {a['kind']}　{a['name']}　`{a['key']}`",a["note"]])
        if a.get("sha"):txt.append(f"[打开参考图](frames/{a['ref']})")
        if p:
            if p["aliases"]:txt.append("别名　"+"、".join(p["aliases"]))
            for field,title in zip(FIELDS,HEADINGS[a["kind"]]):txt.append(f"**{title}**　{p[field]}")
            txt.append("### 使用状态")
            for v in p["states"]:
                used=[s["id"] for s in b["shots"] for x in s.get("bindings",[]) if x["key"]==a["key"] and x["state"]==v["id"]]
                txt.append(f"- {v['name']}（{v['id']}）　{v['note']}　·　"+("、".join(used) or "暂未使用"))
            txt.extend(["### 设定图绘制要求",draw_prompt(a,b["look"])])
    for s in b["shots"]:txt.extend([f"## {s['id']}　{s['name']}",*shot_md(b,s)])
    return "\n\n".join(txt)+"\n"
