"""Loopback transport copied from main.Handler and Server, with only offline assets."""
from pathlib import Path
import json,time,secrets
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from source_error import SourceError

def error_text(e):
    if isinstance(e,(SourceError,ValueError)):return str(e)[:170]
    return "模拟请求失败 "+type(e).__name__

ASSETS=Path(__file__).resolve().parent/"assets"
FILES={"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","application/javascript; charset=utf-8"),
       "/style.css":("style.css","text/css; charset=utf-8"),"/mark.svg":("mark.svg","image/svg+xml"),
       "/offline.js":("offline.js","application/javascript; charset=utf-8"),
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
        raw=(ASSETS/file[0]).read_bytes()
        if file[0]=="index.html":raw=raw.replace(b"/window.js",b"/offline.js")
        self.reply(200,raw,file[1])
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
    def server_bind(self):
        from socketserver import TCPServer
        TCPServer.server_bind(self)
        self.server_name,self.server_port=self.server_address[:2]
    def __init__(self,core):
        super().__init__(("127.0.0.1",0),Handler)
        self.host="127.0.0.1:"+str(self.server_address[1])
        self.token=secrets.token_urlsafe(32)
        self.url="http://"+self.host+"/#"+self.token
        self.core=core
        self.last=time.monotonic()
        self.timeout=1.0


