"""只查询用户已有的 archive.sqlite，不复制源库、不调用原程序。"""
from pathlib import Path
from contextlib import contextmanager
import sqlite3
import re

DEFAULT = Path.home()/"Documents/微信聊天档案/archive.sqlite"
GROUP = "群聊"
DIRECT = "联系人"


def fingerprint(path):
    p = Path(path)
    def mark(f):
        try:
            stat = f.stat()
            return (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        except OSError:
            return ()
    return (mark(p),mark(p.with_name(p.name+"-wal")))


@contextmanager
def connection(path):
    p = Path(path)
    if not p.is_file():
        raise ValueError("未找到聊天档案，请在数据源设置中选择已有 archive.sqlite。")
    with p.open("rb") as f:
        if f.read(16) != b"SQLite format 3\x00":
            raise ValueError("仅支持明文 SQLite 聊天档案。")
    db = sqlite3.connect(p.resolve().as_uri()+"?mode=ro", uri=True, timeout=3)
    try:
        db.row_factory=sqlite3.Row
        db.execute("pragma query_only=on")
        db.execute("pragma trusted_schema=off")
        db.execute("begin")
        if {r[0] for r in db.execute("select name from sqlite_master where type='table' and name in ('chats','messages')")} != {"chats","messages"}:
            raise ValueError("缺少 chats / messages 表，请检查是否选择了聊天档案。")
        yield db
    finally:
        db.close()


def list_chats(root):
    with connection(root) as db:
        # 有些写入方先追加消息，稍后才维护 chats.n/last。直接按消息表的索引汇总。
        return [dict(id=r["uid"],name=r["name"] or r["uid"],kind="group" if r["kind"]==GROUP else "direct",
                     count=int(r["n"]),latest=int(r["last"] or 0),alias=r["terms"] or "")
                for r in db.execute("""SELECT c.uid,c.name,c.kind,m.n,m.last,c.terms FROM chats c
                    JOIN (SELECT uid,count(*) n,max(t) last FROM messages GROUP BY uid) m ON c.uid=m.uid
                    WHERE c.kind IN (?,?) ORDER BY m.last DESC,c.uid""",(GROUP,DIRECT))]


def clean(row):
    text=row["body"] or ""
    typ="文字"
    marker=re.match(r"^\[(图片|语音|视频|文件|表情|动画表情|链接|小程序|系统消息|系统|拍一拍|转账|红包|位置|名片|聊天记录|分享|引用)\]",text)
    if marker:
        typ=marker[1]
        if typ=="分享" and re.match(r'^\[分享\]\s*(?:我|你|["“].{1,160}?["”])\s*拍了拍',text):
            typ="拍一拍"
    return {"id":str(row["rid"]), "sender":row["sender"] or "未知", "sender_id":"",
            "ts":int(row["t"]), "text":text,"type":typ,"reply":"","attachments":[],
            "status":"档案原文" if not marker else "档案中的标记或摘要","seq":str(row["seq"])}


def messages(root,chat_id,limit=80,offset=0,query="",category=""):
    with connection(root) as db:
        args=[chat_id]
        cond="uid=?"
        if category:
            def matches(body):
                return int(category_match(clean(dict(body=body,rid=0,sender="",t=0,seq=0)),category))
            db.create_function('matches_kind',1,matches,deterministic=True)
            cond+=" and matches_kind(body)=1"
        if query:
            cond+=" and (instr(lower(body),lower(?))>0 or instr(lower(sender),lower(?))>0)"
            args += [query,query]
        count=db.execute("select count(*) from messages where "+cond,args).fetchone()[0]
        rows=db.execute("select rowid rid,t,seq,sender,body from messages where "+cond+
                        " order by t desc,seq desc,rowid desc limit ? offset ?",(*args,limit,offset))
        return {"items":[clean(r) for r in rows],"total":count}


def category_match(m,category):
    kind=m.get("type")
    if not category:return True
    if category=='file':return kind in ('文档','文件')
    if category=='image':return kind=='图片'
    event=kind in ('系统','系统消息','拍一拍','pat','system','10000','10002','62')
    return event if category=='system' else not event

def iter_messages(root,chat_id):
    with connection(root) as db:
        rows=db.execute("select rowid rid,t,seq,sender,body from messages where uid=? order by t,seq,rowid",(chat_id,))
        for r in rows:
            yield clean(r)


def hits(root,q):
    # 同一秒内可能有多位成员发言，不能按秒或正文去重。
    with connection(root) as db:
        return {r[0]:r[1] for r in db.execute(
            "select uid,count(*) from messages where instr(lower(body),lower(?))>0 or instr(lower(sender),lower(?))>0 group by uid",(q,q))}
