"""Validate ten editorial decisions, bind them to the source snapshot and build a portable page."""
from collect import DAY, NOW, ROOT, WORK, ARCHIVE, read, save, norm, same, history, valid
from datetime import date
import json

def compile_issue(rows,pool):
    if pool["day"]!=DAY or not isinstance(rows,list) or len(rows)!=10:
        raise ValueError("日期需为今天，选题必须恰好 10 个")
    old=history()
    cards=[]
    used=set()
    index={s["id"]:s for s in pool["items"]}
    for row in rows:
        if not all(isinstance(row.get(k),str) and row[k].strip() for k in ("title","tag","hook","why","how","window","ref")):
            raise ValueError(f"字段不完整 {row}")
        if type(row.get("seconds")) is not int or not 10<=row["seconds"]<=600:
            raise ValueError("seconds 应为10至600的整数")
        if any(same(norm(x["title"]),norm(row["title"])) for x in old+cards):
            raise ValueError("标题重复 "+row["title"])
        ids=row["ref"].split()
        if not ids or used.intersection(ids):raise ValueError("来源重复")
        used.update(ids)
        sources=[index[i] for i in ids]
        if any(x.get("repeat") for x in sources) and not row.get("update"):
            raise ValueError("近七天已选，无实质进展请换题")
        refs=[]
        for s in sources:
            for r in s["refs"]:
                if not valid(r["url"]) or not r["evidence"]: raise ValueError("来源无效")
                refs.append(dict(signal=s["name"],source=r["source"],url=r["url"],text=r["evidence"]))
        if not refs:raise ValueError("缺少证据")
        cards.append(dict(**row,signal=sources[0]["name"],links=refs,base=sources[0].get("base")))
    return dict(day=DAY,generated=NOW.strftime("%H:%M"),count=len(index),status=pool["status"],cards=cards)

def markdown(issue):
    lines=["# 每日视频选题 · "+issue["day"],"",f'北京时间 {issue["generated"]} 整理 · {issue["count"]} 条候选 · 10 个选题',"",
           "排序综合考虑账号方向、热度证据与拍摄可行性。榜单名次为采集快照，播放量为样本统计。",""]
    for n,c in enumerate(issue["cards"],1):
        lines += [f'## {n:02d}　{c["title"]}',"",f'{c["tag"]} · {c["seconds"]} 秒 · {c["window"]}',"",
                  "> "+c["hook"],"","**为什么拍**　"+c["why"],"","**拍法**　"+c["how"],""]
        for link in c["links"]:
            lines.append(f'- [{link["source"]} · {link["text"]}](<{link["url"]}>)　{link["signal"]}')
        lines.append("")
    lines+=["## 采集记录",""]
    for k,v in issue["status"].items():
        lines.append(f'- {k}　'+(f'{v["time"]}　{v["count"]} 条' if v else "本期未取到数据"))
    return "\n".join(lines)+"\n"

def publish():
    pool=read(WORK/"pool.json") if (WORK/"pool.json").exists() else dict(day=DAY,status={},items=[])
    extra=WORK/"extra.json"
    if extra.exists():
        for n,s in enumerate(read(extra),1):
            if not valid(s["url"]) or not s["evidence"].strip() or not 0 <= (NOW.date()-date.fromisoformat(s["date"])).days <= 2:
                raise ValueError("补充资料需要近三天的日期、证据与 HTTPS 原始链接")
            pool["items"].append(dict(id=f"W{n}",name=s["name"],refs=[dict(source=s["source"],url=s["url"],evidence=s["date"]+" · "+s["evidence"])]))
        pool["status"]["联网补充"]=dict(count=len(read(extra)),time=NOW.strftime("%m-%d %H:%M"))
    issue=compile_issue(read(WORK/"picks.json"),pool)
    md=markdown(issue)
    past=[read(p) for p in sorted(ARCHIVE.glob("????-??-??.json"),reverse=True) if p.stem<DAY][:89]
    payload=json.dumps([issue,*past],ensure_ascii=False).replace("<",r"\u003c")
    template=(ROOT/"template.html").read_text(encoding="utf-8")
    assert template.count("__ISSUES__")==1
    html=template.replace("__ISSUES__",payload)
    save(ARCHIVE/f"{DAY}.json",issue)
    save(ARCHIVE/f"{DAY}.md",md)
    save(ROOT/"今日选题.md",md)
    save(ROOT/"视频选题中心.html",html)
    print(DAY,"已发布",len(issue["cards"]),"题",len(past),"期历史")
if __name__=="__main__":publish()
