"""飞书官方 CLI 只读适配器。每次拉取固定使用指定的授权身份。"""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import sys

CST = timezone(timedelta(hours=8))
API = "/open-apis/im/v1/messages"


def iso(ms):
    return datetime.fromtimestamp(int(ms) / 1000, CST).isoformat(timespec="milliseconds").replace(".000+", "+")


from source_error import SourceError

_session=threading.local()


@contextmanager
def workspace(folder):
    previous=getattr(_session,'folder',None)
    _session.folder=Path(folder).resolve()
    _session.folder.mkdir(parents=True,exist_ok=True)
    try:yield
    finally:_session.folder=previous


def environment():
    folder=getattr(_session,'folder',None)
    if not folder:raise SourceError("请先选择组织。")
    # 仅传递 Windows 运行和联网需要的变量，防止继承其他工具的账号配置。
    allowed="SYSTEMROOT WINDIR COMSPEC TEMP TMP USERPROFILE APPDATA LOCALAPPDATA HOMEDRIVE HOMEPATH PROGRAMDATA PATH PATHEXT HTTP_PROXY HTTPS_PROXY NO_PROXY".split()
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    env['LARKSUITE_CLI_CONFIG_DIR']=str(folder)
    return env


def exe():
    embedded=Path(__file__).resolve().parent/"vendor"/"lark-cli.exe"
    if embedded.is_file():return str(embedded)
    if getattr(sys,"frozen",False):raise SourceError("缺少内置飞书组件，请重新提取程序。")
    if os.name == "nt":
        win = Path(os.environ["APPDATA"]) / "npm/node_modules/@larksuite/cli/bin/lark-cli.exe"
        if win.is_file():
            return str(win)
    app = shutil.which("lark-cli.exe" if os.name == "nt" else "lark-cli")
    if not app:
        raise SourceError("找不到官方 lark-cli 可执行文件。请参阅 README。")
    return app


def run_cli(args, data=None, cwd=None, timeout=60):
    try:
        result = subprocess.run([exe(), *args], cwd=cwd, input=json.dumps(data).encode() if data is not None else None,
                                capture_output=True, timeout=timeout, shell=False,env=environment(),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired):
        raise SourceError("CLI 无法启动或连接超时") from None
    try:
        doc = json.loads(result.stdout or result.stderr)
    except (ValueError, UnicodeError):
        doc = {}
    if not isinstance(doc, dict):
        raise SourceError("意外的 CLI 输出结构")
    if result.returncode or doc.get("ok") is False or doc.get("code", 0) != 0:
        if (doc.get("error") or {}).get("subtype")=="not_configured":
            raise SourceError("此组织尚未完成应用创建。")
        # 不打印账号、消息正文、凭据或完整诊断信息
        match = re.search(rb'\b(23\d{4}|9999\d{4}|429)\b', result.stdout + result.stderr)
        code = match.group(1).decode() if match else "未知"
        hints = {
            "230002": "平台要求应用先加入该群。请让群管理员检查群机器人是否已加入",
            "230006": "当前飞书应用未启用所需能力",
            "230027": "所选会话的读取权限不足",
            "230073": "当前用户不可见该话题",
            "231203": "该会话限制读取，请核对群的保密与复制设置",
            "231204": "该应用的对外共享或关联组织配置不支持个人身份读取，需管理员核对应用配置",
            "99991679": "需要重新授予消息读取权限",
            "99991672": "应用缺少读取权限，请联系所在组织的飞书应用管理员",
            "230013": "请确认该组织的应用可用范围包含当前用户",
            "429": "请求频率超限，请稍后刷新"
        }
        if code in hints:
            raise SourceError(f"{hints[code]}（{code}）")
        if b"token_missing" in result.stderr + result.stdout or b"need_user_authorization" in result.stderr + result.stdout:
            raise SourceError("飞书用户授权已过期，请重新授权")
        raise SourceError(f"读取失败（{code}），检查用户授权、群访问权限及网络")
    if args[0] != "auth":
        expected = args[args.index("--as")+1] if "--as" in args else "user"
        if expected not in ("user","bot") or doc.get("identity") not in (None, expected):
            raise SourceError("CLI 返回的授权身份与请求不符")
    return doc


def chat_params(chat_id, start, end):
    return dict(container_id_type="chat", container_id=chat_id, sort_type="ByCreateTimeAsc",
                start_time=str(start), end_time=str(end), page_size=50, with_sender_name="true")


def get(params, suffix="", dry=False, actor="user"):
    # 保留服务器原始 JSON，避免从 CLI 的 Markdown 再猜测图片和转发关系。
    args = ["api", "GET", API + suffix, "--as", actor, "--params", "-", "--format", "json"]
    response = run_cli(args + (["--dry-run"] if dry else []), params)
    if dry:
        return response["data"]["api"]
    item = response.get("data", response)
    if not isinstance(item, dict) or item.get("code", 0) != 0:
        raise SourceError("消息接口未成功返回")
    return item.get("data", item)


def unread(kind, reason):
    return {"类型": kind, "已读取": False, "正文": "", "原因": reason}


def forward(mid,actor="user"):
    if not re.fullmatch(r"om_[\w-]+", mid):
        return []
    data = get({}, "/" + mid,actor=actor)
    if data.get("items") is None:
        return []
    if data.get("has_more"):
        raise SourceError("转发内容不完整")
    return [msg for msg in data.get("items", []) if msg.get("message_id") != mid]


def body(row):
    content = row.get("body", {}).get("content", {})
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            return {}
    return content if isinstance(content, dict) else {}


def parse(row, asset=None, expand=None):
    """返回原文和材料列表。转发里的发言人不当作当前群的提交者。"""
    typ, mid = row.get("msg_type"), row["message_id"]
    data, attachments = body(row), []
    if row.get("deleted"):
        return "", []

    def attach(obj, kind):
        key = obj.get("image_key" if kind == "图片" else "file_key", "")
        name = obj.get("file_name", "")
        try:
            a = asset(mid, key, kind, name) if asset else unread(kind, "未启用附件读取")
        except (SourceError, ValueError, OSError, RuntimeError):
            a = unread(kind, "读取失败，核对权限或重试")
        attachments.append(dict(a, 文件名=name, 资源引用=key))

    if typ == "text" and isinstance(data.get("text"), str):
        return data["text"], []
    if typ in ("image", "file"):
        attach(data, "图片" if typ == "image" else "文档")
        return "", attachments
    if typ == "post":
        post = data.get("zh_cn", data)
        lines = [post.get("title", "")]
        for line in post.get("content", []):
            parts = []
            for obj in line:
                if obj.get("tag") == "img":
                    attach(obj, "图片")
                elif obj.get("tag") == "a":
                    parts.extend([obj.get("text",""), " ", obj.get("href","")])
                elif obj.get("tag") == "at":
                    parts.append("@" + str(obj.get("user_name") or obj.get("user_id") or ""))
                elif obj.get("tag") == "text":
                    parts.append(obj.get("text", ""))
                else:
                    attachments.append(unread("富文本片段", "存在未解析的富文本节点"))
            lines.append("".join(parts))
        text = "\n".join(filter(None, lines))
        if text or attachments:
            return text, attachments
    if typ == "merge_forward":
        try:
            children = expand(mid) if expand else []
        except (SourceError, ValueError, OSError):
            children = []
        if not children:
            return "", [unread("转发", "未取得原文，需复核")]
        for msg in children:
            text, files = parse(msg, (lambda _, *args: asset(mid, *args)) if asset else None)
            complete = not msg.get("deleted") and bool(text or files) and all(a["已读取"] for a in files)
            attachments.append({"类型":"转发", "已读取":bool(complete), "正文":text,
                                "原因":"" if complete else "原文或子附件不完整", "附件":files,
                                "原消息引用":msg.get("message_id"), "原作者":msg.get("sender",{}).get("id"),
                                "原时间":iso(msg["create_time"]) if msg.get("create_time") else None})
        return "", attachments
    if typ == "system":
        text=str(data.get("text") or data.get("template") or "")
        for name,value in data.items():
            if name in ("text","template"):continue
            if isinstance(value,list):
                value="、".join(str(x.get('name') or x.get('id') or '') if isinstance(x,dict) else str(x) for x in value)
            if isinstance(value,dict):
                value=value.get("zh_cn") or value.get("en_us") or value.get("text") or ""
            if isinstance(value,(str,int,float)):
                text=text.replace("{"+name+"}",str(value))
        return text, []
    if typ == "interactive":
        lines=[]
        def walk(obj,depth=0):
            if depth>20:return
            if isinstance(obj,list):
                for v in obj:walk(v,depth+1)
            elif isinstance(obj,dict):
                if obj.get("image_key"):
                    attach(obj,"图片")
                for key in ("text","content","href"):
                    s=obj.get(key)
                    if isinstance(s,str) and s.strip():
                        lines.append(s.strip())
                    elif isinstance(s,(list,dict)):walk(s,depth+1)
                for key in ("elements","columns","actions","body","title"):
                    if key in obj:walk(obj[key],depth+1)
        if isinstance(data.get("title"),str) and data["title"].strip():lines.append(data["title"].strip())
        walk(data.get('elements') or data.get('body') or [])
        if lines or attachments:return "\n".join(lines),attachments
    return "", [unread(typ or "未知", "缺少正文或暂不支持该消息类型")]
