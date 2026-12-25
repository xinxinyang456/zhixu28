"""Explicit-only model configuration. No business DB, prompt input, or chat imports."""
import ctypes
import http.client
import json
import msvcrt
import os
import re
import ssl
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from source_error import SourceError

DEFAULT = "https://api.deepseek.com/v1"
LOCAL = {"localhost", "127.0.0.1", "::1"}
TEST_TEXT = "Reply with only OK."
LIMIT = 2 * 1024 * 1024


class Blob(ctypes.Structure):
    _fields_ = [('n', ctypes.c_uint32), ('ptr', ctypes.c_void_p)]


def protect(raw, decrypt=False):
    # Current Windows user scope. No local-machine scope or plaintext fallback.
    buf = ctypes.create_string_buffer(raw)
    src = Blob(len(raw), ctypes.addressof(buf))
    out = Blob()
    dll = ctypes.WinDLL('crypt32.dll')
    fn = dll.CryptUnprotectData if decrypt else dll.CryptProtectData
    fn.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                   ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(Blob)]
    try:
        if not fn(ctypes.byref(src), None, None, None, None, 1, ctypes.byref(out)):
            raise SourceError("当前 Windows 账户无法保护或打开配置。原文件已保留。")
        return ctypes.string_at(out.ptr, out.n)
    finally:
        ctypes.memset(ctypes.addressof(buf), 0, len(buf))
        if out.ptr:
            ctypes.memset(out.ptr, 0, out.n)
            ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(out.ptr))


def endpoint(value):
    value = value.strip() or DEFAULT
    try:
        if len(value)>500 or any(c in value for c in "\\?#@") or not re.fullmatch(r'[!-~]+', value):
            raise ValueError
        u = urlsplit(value)
        host, port = u.hostname, u.port
        if not host or port==0 or u.netloc.endswith(':') or not (
                host=="::1" or re.fullmatch(r"[a-z0-9.-]+",host)):
            raise ValueError
        if u.scheme!="https" and not (u.scheme=="http" and host in LOCAL):
            raise ValueError
        path = u.path.rstrip('/')
        if not re.fullmatch(r'(?:/[A-Za-z0-9._~-]+)*',path) or set(path.split('/')) & {'.','..'}:
            raise ValueError
        if path.endswith(('/chat/completions','/models')):
            raise SourceError("请填基础地址，去掉末尾的 /chat/completions 或 /models。")
        address = '[::1]' if host=='::1' else host
        if port and port != (443 if u.scheme=='https' else 80):
            address += ':'+str(port)
        return u.scheme+'://'+address+(path or '/v1')
    except ValueError:
        raise SourceError("请填写有效的 HTTPS 基础地址。本机回环服务也可使用 HTTP。不要附带参数或密钥。") from None


def valid_model(s):
    return isinstance(s,str) and bool(re.fullmatch(r"[\w.:/+\-@]{1,180}",s))


def request_model(base, key, model, action, fixture, *, job=None):
    u = urlsplit(base)
    if fixture and u.hostname not in {"127.0.0.1","::1"}:
        raise SourceError("隔离测试仅允许本机回环模拟服务。")
    headers = {"Accept":"application/json","Content-Type":"application/json","Connection":"close"}
    if key:
        headers['Authorization']='Bearer '+key
    listing=action=='models'
    payload=None if listing else json.dumps(dict(model=model,stream=False,
            messages=[dict(role='user',content=TEST_TEXT)],max_tokens=16)).encode()
    if job is not None:
        if action!="live":raise SourceError("不支持的任务。")
        payload=json.dumps(dict(model=model,stream=False,temperature=0,max_tokens=320,
          messages=[dict(role="system",content=job[0]),dict(role="user",content=json.dumps(job[1],ensure_ascii=False))])).encode()
    # Short, structured extraction should leave tokens for the result. This
    # provider-specific option must never be sent to other compatible APIs.
    if payload and base==DEFAULT and model.startswith('deepseek-'):
        options=json.loads(payload)
        options['thinking']={'type':'disabled'}
        if job is not None:
            options['response_format']={'type':'json_object'}
        payload=json.dumps(options).encode()
    conn=None
    try:
        cls=http.client.HTTPSConnection if u.scheme=="https" else http.client.HTTPConnection
        conn=cls(u.hostname,u.port,timeout=12)
        conn.request("GET" if listing else "POST",u.path+('/models' if listing else '/chat/completions'),payload,headers)
        reply=conn.getresponse()
        if reply.status in (401,403):
            raise SourceError("认证失败。请检查密钥、服务地址和模型使用权限。")
        if reply.status==429:
            raise SourceError("调用受限。请检查配额或稍后重试。")
        if 300<=reply.status<400:
            raise SourceError("已拒绝重定向。请直接填写最终服务的基础地址。")
        if reply.status!=200:
            raise SourceError("服务返回 HTTP %d。请核对地址与模型，若不支持列出模型可手填。"%reply.status)
        raw=reply.read(LIMIT+1)
        if len(raw)>LIMIT:
            raise SourceError("响应超过大小限制，请手动输入模型 ID。")
        obj=json.loads(raw)
        if listing:
            models=sorted({x['id'] for x in obj['data'] if isinstance(x,dict)
                           and valid_model(x.get('id')) and not (key and key in x['id'])})
            if not models:
                raise SourceError("没有可用的模型 ID，可手动填写。")
            return dict(models=models[:1000],total=len(models))
        if obj['choices'][0].get('finish_reason')=='length':
            raise SourceError("模型输出已截断，未采用结果。请缩短输入或切换模型。")
        answer=obj['choices'][0]['message']['content']
        if not isinstance(answer,str) or not answer.strip():
            raise SourceError("模型未返回文本，请检查该模型是否支持短对话测试。")
        if job is not None:
            if len(answer)>6000 or (key and len(key)>6 and key in answer):raise SourceError("模型响应不可用")
            outcome=json.loads(answer)
            if type(outcome) is not dict:raise SourceError("模型格式异常")
            return outcome
        return dict(ok=True)
    except SourceError:
        raise
    except ssl.SSLError:
        raise SourceError("TLS 验证失败。请检查地址和证书。") from None
    except TimeoutError:
        raise SourceError("连接超时，请稍后重试。") from None
    except (http.client.HTTPException,OSError):
        raise SourceError("无法连接到该接口，请检查服务是否运行及地址是否正确。") from None
    except Exception:
        raise SourceError("接口返回格式不兼容。请确认支持 Chat Completions 或手动填写模型。") from None
    finally:
        if conn:conn.close()


class Settings:
    def __init__(self,root,fixture=False):
        self.path=Path(root)/'Settings'/'ai.bin'
        self.lock=threading.Lock()
        self.fixture=fixture

    @contextmanager
    def storage(self):
        with self.lock:
            self.path.parent.mkdir(exist_ok=True,parents=True)
            with self.path.with_suffix('.lock').open('a+b') as f:
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                try:yield
                finally:
                    f.seek(0)
                    msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

    def read(self):
        if not self.path.exists():
            return dict(base=DEFAULT,model='',secret='',revision='initial')
        c=json.loads(protect(self.path.read_bytes(),True))
        if set(c)!={'base','model','secret','revision'} or not all(isinstance(x,str) for x in c.values()):
            raise SourceError("模型配置不可读，原文件已保留。")
        return c

    def public(self,c):
        return dict(base=c['base'],model=c['model'],hasKey=bool(c['secret']),
                    revision=c['revision'],fixture=self.fixture)

    def handle(self,d):
        try:
            return self.apply(d)
        except SourceError:raise
        except Exception:
            raise SourceError("配置暂不可用，请重新打开配置中心。未返回密钥或服务原文。") from None

    def skill(self,revision,system,data):
        with self.storage():
            c=self.read()
            if not revision or revision!=c["revision"] or not valid_model(c["model"]):
                raise SourceError("请重新确认本群模型授权。")
        return request_model(c["base"],c["secret"],c["model"],"live",self.fixture,job=(system,data))

    def apply(self,d):
        a=d.get('action')
        if a not in ('read','models','test','save','clear'):
            raise SourceError("不支持此操作。")
        with self.storage():
            old=self.read()
            if a=='read':return self.public(old)
            if d.get('revision')!=old['revision']:
                raise SourceError("配置已在其他窗口更新，请重新载入。")
            base=endpoint(d.get('base',''))
            model=d.get('model','').strip()
            key=d.get('secret','').strip()
            if d.get('reuse') is True:
                if old['base']!=base or not old['secret'] or key:
                    raise SourceError("接口已变化，不能沿用旧密钥，请重新输入。")
                key=old['secret']
            if key and not re.fullmatch(r'[!-~]{1,4096}',key):
                raise SourceError("密钥格式无效，请检查空格和换行。")
            if a=='clear':
                base,model,key=DEFAULT,'',''
            else:
                if a!='models' and not valid_model(model):
                    raise SourceError("请选择或输入有效的模型 ID。")
                if key and (key==model or key in base):
                    raise SourceError("请把密钥仅填在 API Key 栏。")
                if not key and urlsplit(base).hostname not in LOCAL:
                    raise SourceError("请填写 API Key，本机服务可以留空。")
            if a in ('save','clear'):
                c=dict(base=base,model=model,secret=key,revision=uuid.uuid4().hex)
                raw=protect(json.dumps(c,ensure_ascii=False).encode())
                tmp=self.path.with_suffix('.'+c['revision']+'.tmp')
                with tmp.open('xb') as f:
                    f.write(raw)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp,self.path)
                return self.public(c)
        # This settings action only lists models or tests a fixed message. Group jobs use skill().
        return request_model(base,key,model,a,self.fixture)
