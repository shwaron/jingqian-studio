"""Small loopback bridge. All project operations go through the Harness registry."""
import json
import secrets

PREFIX="/api/harness/v1/"
LOCAL=frozenset({
    "studio_list","studio_topics","studio_create","studio_status","studio_story",
    "studio_director_sheet","studio_assets","studio_shot","studio_graph","studio_check",
    "studio_preview","studio_propose","studio_proposal","studio_stage_png","studio_write",
    "studio_preview_artwork","studio_stage_artset","studio_write_artwork","studio_packet","studio_codex_art",
})
LIMIT=2_000_000

def schema():
    import harness
    return dict(protocol="jingqian/harness-v1",endpoint=PREFIX+"{tool}",method="POST",
                authentication="same-origin X-Studio or an explicitly configured local client token",
                tools=[entry for entry in harness.manifest() if entry["name"] in LOCAL])

def allowed(req):
    # Browser callers stay inside the existing per-launch session. Non-browser
    # clients opt in using a separate key chosen at process startup.
    if not req.allowed():return False
    origin=req.headers.get("Origin")
    if origin is not None:
        return (origin=="http://"+req.headers["Host"] and
                secrets.compare_digest(req.headers.get("X-Studio","").encode(),req.server.token.encode()))
    token=req.server.harness_token
    return bool(token and secrets.compare_digest(req.headers.get("Authorization","").encode(),
                                                 ("Bearer "+token).encode()))

def reject_number(value):
    raise ValueError("数字须为有限值")

def post(req,name,busy):
    if not allowed(req):return req.out(403,dict(code="access_denied",error="需要本机工作台或已配置的本地客户端。"))
    if name not in LOCAL:return req.out(404,dict(code="unknown_tool",error="此操作未开放。"))
    if req.headers.get_content_type()!="application/json":
        return req.out(415,dict(code="invalid_media",error="请用 application/json。"))
    try:
        size=int(req.headers.get("Content-Length","0"))
        if not 0<size<=LIMIT:return req.out(413,dict(code="invalid_size",error="请发送 2 MB 以内的 JSON。"))
        raw=req.rfile.read(size)
        if len(raw)!=size:raise ValueError("请求体不完整")
        data=json.loads(raw.decode("utf-8-sig"),parse_constant=reject_number)
        if not isinstance(data,dict):raise ValueError("参数必须是 JSON 对象")
        import harness
        from pydantic import ValidationError
        try:
            if harness.TOOLS[name][2] and busy(data.get("project")):
                return req.out(409,dict(code="busy",error="工作台正在处理该项目，稍后再试。"))
            result=harness.run_tool(name,data)
        except ValidationError as exc:
            issues=[{"field":".".join(map(str,e["loc"])),"type":e["type"]} for e in exc.errors(include_input=False)[:8]]
            return req.out(422,dict(code="invalid_args",error="参数有误，请核对字段和类型。",fields=issues))
        return req.out(200,result)
    except (ValueError,KeyError,TypeError,IndexError,AttributeError,OverflowError,RecursionError) as exc:
        msg=str(exc)[:240] if type(exc) is ValueError else "请核对项目、镜号和参数格式。"
        code=next((k for k in ("STALE_VERSION","STALE_PREVIEW") if msg.startswith(k)),"invalid_request")
        return req.out(409 if code.startswith("STALE_") or "正在" in msg else 422,dict(code=code,error=msg))
    except OSError:
        return req.out(409,dict(code="file_unavailable",error="项目文件缺失或正在使用中，请重新读取工作台。"))
