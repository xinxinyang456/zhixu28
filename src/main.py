"""双击启动。只绑定回环地址，浏览器仅连接这次启动的本机服务。"""
import argparse
from contextlib import contextmanager
import json
import os
import secrets
import subprocess
import sys
import time
import threading
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
import webbrowser
from appcore import error_text
from hub import Hub


ASSETS=Path(__file__).resolve().parent/"assets"
HOME=Path(sys.executable).resolve().parent if getattr(sys,"frozen",False) else Path(__file__).resolve().parent.parent
FILES={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","application/javascript; charset=utf-8"),
       "/style.css":("style.css","text/css; charset=utf-8"),"/mark.svg":("mark.svg","image/svg+xml"),
       "/window.js":("window.js","application/javascript; charset=utf-8"),
       "/live.js":("live.js","application/javascript; charset=utf-8"),
       "/daily.js":("daily.js","application/javascript; charset=utf-8"),
       "/directory.js":("directory.js","application/javascript; charset=utf-8"),
       "/live.css":("live.css","text/css; charset=utf-8"),
       "/shell.css":("shell.css","text/css; charset=utf-8"),
       "/ai.js":("ai.js","application/javascript; charset=utf-8"),
       "/ai.css":("ai.css","text/css; charset=utf-8"),
       "/ops.css":("ops.css","text/css; charset=utf-8"),
       "/ops.js":("ops.js","application/javascript; charset=utf-8")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def reply(self,status,data,mime="application/json; charset=utf-8"):
        if not isinstance(data,bytes):
            data=json.dumps(data,ensure_ascii=False,separators=(",",":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        try:self.wfile.write(data)
        except OSError:pass
    def do_GET(self):
        file=FILES.get(urlparse(self.path).path)
        if self.headers.get("Host")!=self.server.host or not file:
            self.reply(404,{})
            return
        self.reply(200,(ASSETS/file[0]).read_bytes(),file[1])
    def do_POST(self):
        srv=self.server
        if (self.headers.get("Host")!=srv.host or not self.path.startswith("/api/") or
            self.headers.get("Origin")!="http://"+srv.host or
            not secrets.compare_digest(self.headers.get("X-Archive",""),srv.token)):
            return self.reply(403,{"error":"连接已失效，请重新打开程序。"})
        srv.last=time.monotonic()
        try:
            size=int(self.headers.get("Content-Length","0"))
            if not 0<size<=3500000:raise ValueError("请求太大或为空。")
            payload=json.loads(self.rfile.read(size))
            if type(payload) is not dict:raise ValueError("请求参数不正确。")
            out=srv.core.call(self.path.split("/")[2],payload)
            self.reply(200,out)
        except Exception as e:
            self.reply(400,{"error":error_text(e)})


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self,core):
        super().__init__(("127.0.0.1",0),Handler)
        self.host="127.0.0.1:"+str(self.server_address[1])
        self.token=secrets.token_urlsafe(32)
        self.url="http://"+self.host+"/#"+self.token
        self.core=core
        self.last=time.monotonic()
        self.timeout=1.0


# Windows can allocate a dynamic port (observed 2049) that the local
# browser refuses. Never relax the browser policy or publish a rejected URL.
_RESTRICTED_PORTS={1719,1720,1723,2049,3659,4045,4190,5060,5061,6000,6566,
                   6665,6666,6667,6668,6669,6697,10080}

@contextmanager
def browser_server(core):
    for _ in range(8):
        with Server(core) as srv:
            port=srv.server_address[1]
            if port>=1024 and port not in _RESTRICTED_PORTS:
                yield srv
                return
    raise RuntimeError("本机分配的端口不适用于浏览器，请关闭后再启动知序。")


def open_app(url):
    if os.name=="nt":
        for env,name in (("PROGRAMFILES(X86)","Microsoft/Edge/Application/msedge.exe"),
                         ("PROGRAMFILES","Microsoft/Edge/Application/msedge.exe"),
                         ("PROGRAMFILES","Google/Chrome/Application/chrome.exe")):
            exe=Path(os.environ.get(env,""))/name
            if exe.is_file():
                try:
                    subprocess.Popen([str(exe),"--app="+url,"--window-size=1330,875","--no-first-run"],
                                     creationflags=subprocess.CREATE_NO_WINDOW)
                    return
                except OSError:pass
    if not webbrowser.open(url):raise RuntimeError("未能打开本地界面，请检查默认浏览器。")


def launch():
    parser=argparse.ArgumentParser()
    parser.add_argument("--test-fixture",type=Path)
    parser.add_argument("--port-file",type=Path)
    parser.add_argument("--verify-existing",action="store_true")
    args=parser.parse_args()
    if args.test_fixture and args.port_file:
        base=args.port_file.resolve().parent/"test-storage"
    else:
        base=Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"GroupArchive"/"Manager"
    state=Hub(base,fixture=args.test_fixture,live=args.verify_existing)
    try:
        with browser_server(state) as srv:
            if args.test_fixture and args.port_file:
                # Fixture launchers poll for existence. Publish only the complete URL.
                pending=args.port_file.with_suffix(".pending")
                pending.write_text(srv.url,encoding="utf-8")
                pending.replace(args.port_file)
            else:
                open_app(srv.url)
            # In an isolated fixture session there is no desktop owner to close the app.
            idle=15 if args.test_fixture and args.port_file and not args.verify_existing else 150
            while time.monotonic()-srv.last<idle or state.working():
                srv.handle_request()
    finally:
        state.shutdown()


if __name__=="__main__":
    try:launch()
    except Exception as exc:
        if os.name=="nt" and "--test-fixture" not in sys.argv:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None,error_text(exc),"社群档案",16)
        sys.exit(1)
