"""镜前. Run from any working directory. 'status' and 'build' are entirely offline."""
import argparse
import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path

from board import (DEFAULT,board,brief,build,digest,lock,page,pending,project,read,record,require)
from pipeline import Pipeline

def say(result):
    if result is not None:
        print(json.dumps(result,ensure_ascii=False,indent=2,default=str))

def make_server(root):
    token=secrets.token_urlsafe(36)
    b=board(root)
    class Review(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def send(self,code,data,kind="text/plain; charset=utf-8"):
            if isinstance(data,str):data=data.encode("utf-8")
            self.send_response(code)
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Content-Type",kind)
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def allowed(self):
            return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def do_GET(self):
            if not self.allowed():return self.send(403,"仅限本机")
            if self.path=="/":
                return self.send(200,page(root,b,token),"text/html; charset=utf-8")
            for frame in b["frames"]:
                if self.path=="/"+frame["file"]:
                    path=root/frame["file"]
                    if digest(path)!=frame["sha"]:return self.send(409,"请重新打开审片台")
                    return self.send(200,path.read_bytes(),"image/png")
            self.send(404,"无此资源")
        def do_POST(self):
            if self.path!="/review" or not self.allowed() or self.headers.get("X-Review")!=token or \
                    self.headers.get("Origin")!="http://"+self.headers["Host"]:
                return self.send(403,"拒绝请求")
            try:
                size=int(self.headers.get("Content-Length","0"))
                require(1<=size<=200000,"无效数据大小")
                form=json.loads(self.rfile.read(size))
                with lock(root):
                    record(root,b,form,"browser")
                    build(root,b)
                self.send(200,"已保存")
            except (ValueError,TypeError,KeyError,AttributeError,OSError):
                self.send(409,"分镜版本、审核格式或文件状态已改变，请检查后重新打开审片台。")
    return ThreadingHTTPServer(("127.0.0.1",0),Review)

def cli():
    parser=argparse.ArgumentParser(description="镜前 · 分镜台")
    parser.add_argument("--project",default=DEFAULT)
    cmds=parser.add_subparsers(dest="op",required=True)
    p=cmds.add_parser("new",help="从已归档的每日选题导入创作任务")
    p.add_argument("day")
    p.add_argument("number",type=int)
    for s in ("build","status","serve"):
        cmds.add_parser(s)
    p=cmds.add_parser("review",help="导入用户导出的审核 JSON")
    p.add_argument("file",type=Path)
    p=cmds.add_parser("confirm",help="仅在用户明确同意整版分镜后登记口头审核")
    p.add_argument("version")
    p.add_argument("--quote",required=True)
    for s in ("pack","submit","resume","ingest","accept","reject","rewind"):
        p=cmds.add_parser(s)
        p.add_argument("shot")
        if s in ("submit","resume"):p.add_argument("--wait",type=int,default=300)
        if s=="submit":p.add_argument("--input-hash",help="人工复核后的本镜实际输入摘要")
        if s=="submit":p.add_argument("--charge",required=True,help="已明确授权的版本/镜号/秒数，仅此一次")
        if s=="resume":p.add_argument("--task")
        if s=="ingest":p.add_argument("file",type=Path)
        if s in ("accept","reject","rewind"):p.add_argument("--note",required=True)
        if s=="accept":p.add_argument("--reviewed-warning",action="store_true")
        if s=="reject":p.add_argument("--settled",action="store_true")
    p=cmds.add_parser("assemble")
    p.add_argument("--mix",type=Path,help="可选全片混音文件")
    a=parser.parse_args()
    op=a.op
    root=project(a.project)
    if op=="new":
        brief(root,a.day,a.number)
        return read(root/"brief.json")
    if op=="serve":
        with make_server(root) as service:
            url=f"http://127.0.0.1:{service.server_port}/"
            print("本机审片台",url,"关闭窗口即停止。")
            webbrowser.open(url)
            try:service.serve_forever()
            except KeyboardInterrupt:pass
        return
    with lock(root):
        flow=Pipeline(root)
        b=flow.b
        if op=="status":return flow.status()
        if op in ("build","review","confirm"):
            if op=="review":record(root,b,read(a.file),"export")
            if op=="confirm":
                require(a.version==b["version"][:12] and a.quote.strip(),"缺少正确的审核版本或用户原话")
                form=pending(b)
                for x in form["decisions"]:x["decision"]="approve"
                record(root,b,form,"chat: "+a.quote)
            build(root,b)
            return flow.status()
        if op=="pack":return str(flow.package(a.shot)[0])
        if op=="submit":return flow.submit(a.shot,a.charge,a.wait,reviewed=a.input_hash)
        if op=="resume":return flow.resume(a.shot,a.wait,a.task)
        if op=="ingest":return flow.ingest(a.shot,a.file.resolve())
        if op=="accept":return flow.accept(a.shot,a.note,a.reviewed_warning)
        if op=="reject":return flow.reject(a.shot,a.note,a.settled)
        if op=="rewind":return flow.rewind(a.shot,a.note)
        if op=="assemble":return flow.join(a.mix)
if __name__=="__main__":
    try:say(cli())
    except (OSError,ValueError,KeyError,IndexError,TypeError) as err:
        print("停止：",str(err),file=sys.stderr)
        sys.exit(2)
