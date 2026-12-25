"""Local, user-triggered discovery and paste import. No clipboard, client or account access."""
import hashlib
import json
import os
import re
import stat
import time
import uuid
from collections import deque, Counter
from contextlib import contextmanager
from pathlib import Path
from datetime import date, datetime, timezone, timedelta
from source_error import SourceError

FORMAT = "wechat-local-chat-v1"
ZONE = timezone(timedelta(hours=8))
LIMIT = 250000
TIME = r"(?:(?P<day>\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)\s+)?(?P<hm>\d{1,2}[:：]\d{2}(?:[:：]\d{2})?)"
HEADER = re.compile(r"^(?P<who>.{1,80}?)\s+" + TIME + r"(?:\s*[:：]\s*|\s+|$)(?P<body>.*)$")
PREFIX = re.compile(r"^"+ TIME + r"\s+(?P<who>[^:：]{1,80})(?:[:：]\s*(?P<body>.*))?$")
LABEL = re.compile(r"^([^\s:：][^:：\n]{0,59})[:：]\s*(.*)$")
SKIP = {"sha256.json","sha256-dev.json","package.json","package-lock.json","source.json","config.json",
        "manifest.json","tsconfig.json","settings.json","desktop.ini","index.json"}
EXCLUDE = {"node_modules","__pycache__","appdata","windows","program files","programdata","$recycle.bin","system volume information","xwechat_files","wechat files","db_storage","cache","wxwork","venv"}
BLOCK = sum(getattr(stat, k, 0) for k in ("FILE_ATTRIBUTE_REPARSE_POINT","FILE_ATTRIBUTE_OFFLINE",
           "FILE_ATTRIBUTE_RECALL_ON_DATA_ACCESS","FILE_ATTRIBUTE_RECALL_ON_OPEN"))

def local(path):
    try:
        path=Path(path).absolute()
        if str(path).startswith(("\\\\","//")):return False
        if os.name=="nt":
            import ctypes
            if ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2,3):return False
        for p in [*reversed(path.parents),path]:
            st=p.lstat()
            if stat.S_ISLNK(st.st_mode) or getattr(st,"st_file_attributes",0)&BLOCK:return False
        return True
    except (ValueError,OSError):return False

def places():
    home=Path.home()
    roots=[home/name for name in ("Desktop","Documents","Downloads")]
    if os.name=="nt":
        import ctypes
        for code in (16,5):
            buf=ctypes.create_unicode_buffer(32768)
            if ctypes.windll.shell32.SHGetFolderPathW(None,code|0x4000,None,0,buf)==0 and buf.value:
                roots.append(Path(buf.value))
    return list(dict.fromkeys(roots))

def discover(roots, chosen=False, extra=()):
    """Find likely exports by metadata only, with strict ceilings. No file content reads."""
    hits={}; seen=set(); checked=0; limited=False; skipped=0
    queue=deque((Path(p),0) for p in roots)
    start=time.monotonic()
    def add(p,kind):
        if p in hits or not local(p):return
        meta=p.stat()
        hits[p]=dict(title=p.name,location=str(p.parent),kind=kind,modified=int(meta.st_mtime))
    for p in extra:
        try:
            if local(p) and p.is_file():add(p,"本机聊天档案" if p.name=="archive.sqlite" else "上次使用的文件")
            elif local(p) and p.is_dir():queue.appendleft((p,0))
        except OSError:skipped+=1
    while queue:
        folder,level=queue.popleft()
        if len(seen)>=220 or checked>=5500 or len(hits)>=35 or time.monotonic()-start>4:
            limited=True;break
        if folder in seen:continue
        if not local(folder) or folder==Path(folder.anchor):
            skipped+=1;continue
        seen.add(folder)
        try:
            with os.scandir(folder) as it:
                for entry in it:
                    checked+=1
                    if checked>5500 or len(hits)>=35 or time.monotonic()-start>4:
                        limited=True;break
                    n=entry.name.lower()
                    if n.startswith((".","~","$")) or n in SKIP or n in EXCLUDE:continue
                    if re.search(r"password|token|credential|secret|auth[._-]|密钥|凭据|密码|cookie",n):continue
                    path=Path(entry.path)
                    if entry.is_dir(follow_symlinks=False):
                        if level<(3 if chosen else 2) and (chosen or level==0 or re.search(r"档案|聊|导出|微信|wechat|chat|export|archive|message|知序|快照|outputs",n)):
                            queue.append((path,level+1))
                        continue
                    if not entry.is_file(follow_symlinks=False):continue
                    likely=chosen or re.search(r"档案|聊天|群聊|微信|wechat|chat|archive|messages?|群消息",n)
                    if n.endswith((".sqlite",".sqlite3")) and likely:add(path,"SQLite 档案候选")
                    elif n.endswith(".json") and likely:add(path,"群聊 JSON 候选")
                    elif re.fullmatch(r"(?:biz_)?message_?\d*\.db",n):
                        parent=folder.parent if folder.name.lower()=="message" and level else folder
                        if chosen or re.search(r"明文|快照|解密|decrypted|档案",str(parent),re.I):
                            add(parent,"本地快照候选")
        except OSError:skipped+=1
    choices={uuid.uuid4().hex:(p,data) for p,data in sorted(hits.items(),key=lambda pair:pair[1]['modified'],reverse=True)}
    return choices,dict(choices=[dict(token=k,**x[1]) for k,x in choices.items()],limited=limited,skipped=skipped,folders=len(seen))

def when(day,hm):
    if not day or not hm:raise SourceError("有消息缺少日期或时间。请按原消息补填，或在每条前写上日期、时间。")
    try:
        d=date(*map(int,re.split("[-./年月]",day.rstrip("日"))))
        if d.year<1990 or d.year>2100:raise ValueError()
        h,m,*ss=map(int,hm.replace("：",":").split(":"))
        if len(ss)>1:raise ValueError()
        return datetime(d.year,d.month,d.day,h,m,ss[0] if ss else 0,tzinfo=ZONE).isoformat()
    except (TypeError,ValueError):raise SourceError("请核对日期与时间，例如 2026-12-24 19:30。") from None

def parse(d):
    text=d.get("text")
    if not isinstance(text,str) or not text.strip() or len(text)>LIMIT or "\0" in text:
        raise SourceError("请粘贴 1 到 25 万个字符的群聊文字。")
    day=d.get("day","");hm=d.get("time","");who=d.get("sender","").strip()
    if not all(isinstance(x,str) and len(x)<=80 for x in (day,hm,who)):raise SourceError("请核对补填信息。")
    out=[];current=None
    def finish():
        if not current:return
        author,stamp,parts,manual=current
        body="\n".join(parts).strip()
        if not body:raise SourceError("有发言人缺少正文，请补齐或移除空记录。")
        if not author or len(author)>80:raise SourceError("发言人不能为空或超过 80 个字符。")
        if len(out)>=1000:raise SourceError("每批最多 1000 条，请分批粘贴。")
        kind={"[图片]":"image","[文件]":"file","[语音]":"voice","[视频]":"video"}.get(body,"text")
        out.append(dict(sender=author,timestamp=stamp,content=body,type=kind,manual_time=manual))
    if who:
        current=(who,when(day,hm),[text],True)
    else:
        for i,line in enumerate(text.strip().splitlines(),1):
            s=line.strip()
            hit=PREFIX.fullmatch(s) or HEADER.fullmatch(s)
            if hit:
                finish()
                g=hit.groupdict()
                current=(g["who"].strip().rstrip(":："),when(g["day"] or day,g["hm"]),[g["body"] or ""],not g["day"])
                continue
            label=LABEL.fullmatch(s)
            if label and not re.match(r"^(?:https?|ftp|\d+)$",label[1],re.I) and (not label[2] or not current or current[3] and hm):
                finish()
                current=(label[1].strip(),when(day,hm),[label[2]],True)
            elif current:current[2].append(line)
            elif s:raise SourceError(f"第 {i} 行未识别。多条请按示例排版，只有正文时请展开下方补填单条信息。")
    finish()
    if not out:raise SourceError("没有可导入的消息。")
    return out

def data_bytes(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")

def digest(value):
    return hashlib.sha256(data_bytes(value)).hexdigest()

def publish(path,data):
    temp=path.with_name("."+uuid.uuid4().hex+".tmp")
    with temp.open("xb") as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    os.replace(temp,path)

@contextmanager
def guard(folder):
    import msvcrt
    with (folder/"paste.lock").open("a+b") as f:
        f.seek(0)
        try:msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise SourceError("另一窗口正在导入，请稍后再试。") from None
        try:yield
        finally:
            f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)

def load_store(path):
    if not path.exists():return dict(schema_version=FORMAT,chat_count=0,message_count=0,chats=[])
    try:
        if not local(path) or path.stat().st_size>48*1024*1024:raise ValueError()
        data=json.loads(path.read_text("utf-8"))
        groups=data["chats"]
        if data["schema_version"]!=FORMAT or not groups or len(groups)!=data["chat_count"]:raise ValueError()
        if len(set(c["chat_id"] for c in groups))!=len(groups):raise ValueError()
        if sum(c["message_count"] for c in groups)!=data["message_count"]:raise ValueError()
        for c in groups:
            if c['chat_type']!='group' or not c["display_name"] or not c['chat_id'].startswith('paste-'):raise ValueError()
            if len(c["messages"])!=c["message_count"] or len(set(m['message_id'] for m in c["messages"]))!=c["message_count"]:raise ValueError()
            for m in c["messages"]:
                if not datetime.fromisoformat(m["timestamp"]).tzinfo or not m["sender"] or not m["content"]:raise ValueError()
        return data
    except (KeyError,ValueError,TypeError,AttributeError,OSError):
        raise SourceError("本机粘贴档案无法核验，已保留原文件。请先备份检查。") from None

def plan(path,d):
    data=load_store(path)
    version=digest(data)
    msgs=parse(d)
    gid=d.get("gid") or ""
    if gid:
        group=next((c for c in data["chats"] if c["chat_id"]==gid),None)
        if group is None:raise SourceError("找不到该粘贴群，请重新选择。")
    else:
        name=d.get("name","").strip()
        if not 1<=len(name)<=80 or "\n" in name:raise SourceError("请填写本群名称，最多 80 个字符。")
        if any(c["display_name"].casefold()==name.casefold() for c in data["chats"]):raise SourceError("该名称已存在。追加请选择已有群，不同群请用不同名称。")
        group=dict(chat_id="paste-"+uuid.uuid4().hex,chat_type="group",display_name=name,message_count=0,messages=[])
        data["chats"].append(group)
    old={m["message_id"] for m in group["messages"]}
    occurrences=Counter()
    added=0
    for msg in msgs:
        k=digest([msg["timestamp"],msg["sender"],msg["content"]])
        occurrences[k]+=1
        mid=k+"-"+str(occurrences[k])
        if mid not in old:
            group["messages"].append(dict(msg,message_id=mid))
            added+=1
    group["message_count"]+=added
    data.update(chat_count=len(data["chats"]),message_count=data["message_count"]+added)
    if len(data_bytes(data))>48*1024*1024:raise SourceError("粘贴档案已达容量上限，未写入。")
    proof=digest([version,gid,group["display_name"],msgs])
    return data,group["chat_id"],dict(proof=proof,name=group["display_name"],added=added,skipped=len(msgs)-added,rows=msgs)
