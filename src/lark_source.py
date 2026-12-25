"""按身份隔离的飞书只读同步。授权在官方页面完成。"""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock
import time
from urllib.parse import urlsplit

import feishu as fs

SCOPES = "im:chat:read im:message:readonly im:message.group_msg:get_as_user"
TYPES = {"text":"文字","post":"富文本","image":"图片","file":"文档","merge_forward":"合并转发",
         "media":"视频","video":"视频","audio":"语音","interactive":"卡片","system":"系统",
         "sticker":"表情","share_chat":"群名片","share_user":"名片","folder":"文件夹"}
Error = fs.SourceError


def begin_login():
    """只能由用户主动发起。device code 只在服务端短暂持有，不经浏览器或日志传输。"""
    reply = fs.run_cli(["auth","login","--scope",SCOPES,"--no-wait","--json"])
    data = reply.get("data", reply)
    url, code = data.get("verification_url",""), data.get("device_code","")
    parsed = urlsplit(url)
    if (not code or parsed.scheme != "https" or parsed.hostname not in
        {"accounts.feishu.cn","accounts.larksuite.com","accounts.larkoffice.com","open.feishu.cn","open.larksuite.com"}
        or parsed.username or parsed.password):
        raise Error("无法取得飞书官方授权入口，请检查本机 CLI 的应用配置")
    return url, code


def finish_login(code):
    if not isinstance(code, str) or not code or code.startswith("-") or len(code) > 4096:
        raise Error("授权请求无效，请重新发起")
    try:
        fs.run_cli(["auth","login","--device-code",code,"--json"], timeout=665)
    except (Error, ValueError, OSError):
        raise Error("飞书授权未完成或已过期，请重新发起授权") from None
    _identity()
    return True


def _identity(actor="user"):
    auth = fs.run_cli(["auth","status","--json"], timeout=8)
    if actor=="bot":
        bot=auth.get("identities",{}).get("bot") or {}
        aid=auth.get("appId","")
        if not bot.get("available") or not re.fullmatch(r"cli_[\w-]+",aid):
            raise Error("本机没有可用的飞书机器人")
        return aid+"/bot",False
    if actor!="user":
        raise Error("未知飞书身份")
    u = auth.get("identities",{}).get("user") or {}
    uid = u.get("openId") or u.get("open_id")
    if not uid or not (u.get("available") or u.get("status") == "refreshable"):
        raise Error("等待飞书用户授权")
    scopes = u.get("scope") or []
    scopes = set(re.split(r"[,\s]+", scopes) if isinstance(scopes,str) else scopes)
    if scopes and not ({"im:chat:read", "im:message.group_msg:get_as_user"} <= scopes
                       and scopes.intersection({"im:message:readonly","im:message"})):
        raise Error("缺少群列表或群消息读取权限，请重新授权")
    return str(auth.get("appId") or "") + "/" + uid, False


def _next(data, seen):
    if type(data.get("has_more")) is not bool:
        raise Error("飞书未返回明确的分页标记，暂停此次同步")
    if not data["has_more"]:
        return ""
    token = data.get("page_token")
    if not token or not isinstance(token, str) or token in seen:
        raise Error("飞书分页位置缺失或重复，暂停此次同步")
    seen.add(token)
    return token


def _chatid(cid):
    if not isinstance(cid,str) or not re.fullmatch(r"oc_[A-Za-z0-9_-]{1,180}", cid):
        raise Error("飞书会话 ID 无效")
    return cid


def _messages_page(params,actor="user"):
    for n in range(4):
        try:
            return fs.get(params,actor=actor)
        except Error as e:
            if n >= 3 or not any(code in str(e) for code in ("429", "超时", "频率")):
                raise
            time.sleep(2**n)


def _format(row,actor="user"):
    typ = row.get("msg_type", "")
    sender = row.get("sender") or {}
    who = sender.get("id") or ""
    mid = row["message_id"]
    stamp = int(row["create_time"])
    deleted = bool(row.get("deleted"))
    text, att = "", []
    if not deleted:
        try:
            text, att = fs.parse(row, expand=lambda mid:fs.forward(mid,actor))
            if not isinstance(text,str):
                raise ValueError
        except (TypeError, AttributeError, KeyError, ValueError, OverflowError, OSError):
            text, att = "", [fs.unread(typ or "未知","结构化消息无法解析")]
        if typ == "merge_forward":
            text = "\n".join(a.get("正文","") for a in att if a.get("正文"))
        elif not text:
            body = fs.body(row)
            text = str(body.get("file_name") or body.get("title") or body.get("text") or "")
        for a in att:
            if "资源引用" not in a:
                body = fs.body(row)
                a["资源引用"] = body.get("file_key") or body.get("image_key") or ""
        for mention in sorted(row.get("mentions") or [], key=lambda x:len(x.get("key") or ""),reverse=True):
            if mention.get("name") and mention.get("key"):
                text=text.replace(mention["key"],"@"+mention["name"])
    status = ("已撤回" if deleted else "仅引用或待核验" if any(not a["已读取"] for a in att)
              else "已读取" if text or att else "待核验")
    return {"id":mid, "sender":sender.get("sender_name") or sender.get("name") or who or "未知发送者",
            "sender_id":who,"ts":stamp//1000,"text":text,"type":"撤回" if deleted else TYPES.get(typ,typ or "其他"),
            "reply":row.get("parent_id") or row.get("root_id") or "", "attachments":att,"status":status,
            "thread_id":row.get("thread_id") or "", "ts_ms":stamp,"deleted":deleted,
            "updated":int(row.get("update_time") or stamp)}


class LarkSource:
    """每一页都持久化。读取和写入各用独立连接，中断后先完成上一次的时间窗。"""
    def __init__(self,data_dir,actor="user"):
        if actor not in ("user","bot"):raise ValueError("未知的授权身份")
        self.actor=actor
        folder=Path(data_dir)
        folder.mkdir(parents=True,exist_ok=True)
        self.path=folder/("feishu-cache.sqlite3" if actor=="user" else "feishu-bot.sqlite3")
        self._mutex=Lock()
        self._active={}
        with self._db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
            CREATE TABLE IF NOT EXISTS account(owner TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS chats(
              cid TEXT PRIMARY KEY, name TEXT, kind TEXT, alias TEXT, pos INTEGER,
              from_s INTEGER, checkpoint INTEGER DEFAULT 0, listed INTEGER DEFAULT 1);
            CREATE TABLE IF NOT EXISTS messages(
              cid TEXT, mid TEXT, ts INTEGER, edited INTEGER, deleted INTEGER, sender TEXT,
              content TEXT, payload TEXT, PRIMARY KEY(cid,mid));
            CREATE INDEX IF NOT EXISTS by_time ON messages(cid,ts,mid);
            CREATE TABLE IF NOT EXISTS topics(
              cid TEXT, tid TEXT, checked INTEGER DEFAULT 0, blocked INTEGER DEFAULT 0,
              PRIMARY KEY(cid,tid));
            CREATE TABLE IF NOT EXISTS jobs(
              cid TEXT, tid TEXT, start INTEGER, stop INTEGER, token TEXT DEFAULT '',
              PRIMARY KEY(cid,tid));
            """)

    @contextmanager
    def _db(self):
        db=sqlite3.connect(self.path,timeout=15)
        db.row_factory=sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def _auth(self, bind=True):
        owner,private=_identity(self.actor)
        with self._db() as db:
            if bind:
                db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT owner FROM account LIMIT 1").fetchone()
            if row and row[0]!=owner:
                raise Error("本机缓存属于另一个飞书账号，请切回原账号或使用独立数据目录")
            if not row and bind:
                db.execute("INSERT INTO account VALUES (?)",(owner,))
        return owner,private

    def status(self):
        try:
            _,private=self._auth(False)
            return {"ready":True,"message":"机器人凭据可用" if self.actor=="bot" else "用户已授权，具体会话受可见范围限制","direct":private}
        except Error as ex:
            return {"ready":False,"message":str(ex),"direct":False}

    def list_chats(self):
        owner,private=self._auth()
        private=False
        seen,known,token=set(),{},""
        while True:
            args=["im","+chat-list","--as",self.actor,"--sort","active_time",
                  "--page-size","100","--format","json"]
            if private:
                args.extend(["--types","group,p2p"])
            if token:
                args.extend(["--page-token",token])
            data=fs.run_cli(args).get("data",{})
            rows=data.get("chats",data.get("items"))
            if rows is None and ("chats" in data or "items" in data) and data.get("has_more") is False:
                rows=[]
            if not isinstance(rows,list):
                raise Error("飞书未返回会话列表")
            for row in rows:
                if row.get("chat_status") in ("dissolved","dissolved_save"):
                    continue
                cid=_chatid(row.get("chat_id"))
                kind="direct" if row.get("chat_mode")=="p2p" else "group"
                if kind=="direct" and not private:
                    continue
                known[cid]=(cid,row.get("name") or cid,kind,
                            "外部群" if row.get("external") and kind=="group" else "",len(known))
            token=_next(data,seen)
            if not token:
                break
        if _identity(self.actor)[0]!=owner:
            raise Error("飞书账号已变化，暂停更新会话")
        with self._db() as db:
            db.execute("UPDATE chats SET listed=0")
            db.executemany("""INSERT INTO chats(cid,name,kind,alias,pos) VALUES(?,?,?,?,?)
            ON CONFLICT(cid) DO UPDATE SET name=excluded.name,kind=excluded.kind,
            alias=excluded.alias,pos=excluded.pos,listed=1""",known.values())
        return [c for c in self.cached_chats() if c["listed"]]

    def cached_chats(self):
        with self._db() as db:
            rows=db.execute("""SELECT cid AS id,name,kind,alias,listed,checkpoint AS synced_to,
                (SELECT COUNT(*) FROM messages m WHERE m.cid=c.cid) AS count,
                COALESCE((SELECT MAX(ts) FROM messages m WHERE m.cid=c.cid),0)/1000 AS latest,
                EXISTS(SELECT 1 FROM jobs j WHERE j.cid=c.cid) AS pending,
                (SELECT COUNT(*) FROM topics t WHERE t.cid=c.cid AND t.blocked=1) AS skipped_topics,
                from_s FROM chats c WHERE listed=1 OR checkpoint>0 OR
                EXISTS(SELECT 1 FROM jobs j WHERE j.cid=c.cid) ORDER BY listed DESC,pos""")
            result=[]
            for row in rows:
                c=dict(row)
                c["pending"]=bool(c["pending"])
                c["complete"]=bool(c["synced_to"] and c["from_s"]==0 and not c["pending"] and not c["skipped_topics"])
                result.append(c)
            return result

    def _job_pages(self,cid,job,progress):
        tid,start,stop,token=job["tid"],job["start"],job["stop"],job["token"]
        seen={token}
        page=0
        while True:
            if tid:
                params=dict(container_id_type="thread",container_id=tid,sort_type="ByCreateTimeDesc",
                            page_size=50,with_sender_name="true")
            else:
                params=fs.chat_params(cid,start,stop)
                if not start:
                    params.pop("start_time",None)
            if token:
                params["page_token"]=token
            try:
                response=_messages_page(params,self.actor)
            except Error as e:
                if tid and "230073" in str(e):
                    with self._db() as db:
                        db.execute("UPDATE topics SET blocked=1,checked=? WHERE cid=? AND tid=?",(stop,cid,tid))
                        db.execute("DELETE FROM jobs WHERE cid=? AND tid=?",(cid,tid))
                        self._checkpoint(db,cid,stop)
                    return
                if token and ("230001" in str(e) or "token" in str(e).lower()):
                    with self._db() as db:
                        db.execute("UPDATE jobs SET token='' WHERE cid=? AND tid=?",(cid,tid))
                raise
            rows=response.get("items")
            if rows is None and "items" in response and response.get("has_more") is False:
                rows=[]
            if not isinstance(rows,list):
                raise Error("消息列表缺失，保留上次同步位置")
            newtoken=_next(response,seen)
            page+=1
            batch,topics=[],set()
            for row in rows:
                if not row.get("message_id") or (row.get("chat_id") and row["chat_id"]!=cid):
                    raise Error("消息 ID 或归属异常，保留上次同步位置")
                if not re.fullmatch(r"\d{13}",str(row.get("create_time",""))):
                    raise Error("飞书消息时间无效")
                topic=row.get("thread_id")
                if topic:
                    if not re.fullmatch(r"omt_[A-Za-z0-9_-]+",topic) or tid and topic!=tid:
                        raise Error("话题归属异常")
                    if not tid:
                        topics.add(topic)
                ts=int(row["create_time"])
                if ts<start*1000 or ts>=stop*1000:
                    continue
                info=_format(row,self.actor)
                batch.append((cid,row["message_id"],ts,int(row.get("update_time") or ts),
                              bool(row.get("deleted")),info["sender"],info["text"],
                              json.dumps(info,ensure_ascii=False,separators=(",",":"))))
            if tid and rows and max(int(row["create_time"]) for row in rows)<start*1000:
                newtoken=""
            with self._db() as db:
                db.executemany("""INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)
                ON CONFLICT(cid,mid) DO UPDATE SET ts=excluded.ts,edited=excluded.edited,
                   deleted=excluded.deleted,sender=excluded.sender,content=excluded.content,payload=excluded.payload
                WHERE (messages.deleted=0 AND (excluded.deleted OR excluded.edited>=messages.edited))
                   AND messages.payload!=excluded.payload""",batch)
                db.executemany("INSERT OR IGNORE INTO topics(cid,tid) VALUES(?,?)",[(cid,t) for t in topics])
                if newtoken:
                    db.execute("UPDATE jobs SET token=? WHERE cid=? AND tid=?",(newtoken,cid,tid))
                else:
                    if tid:
                        db.execute("UPDATE topics SET checked=?,blocked=0 WHERE cid=? AND tid=?",(stop,cid,tid))
                    else:
                        first=db.execute("SELECT from_s FROM chats WHERE cid=?",(cid,)).fetchone()[0]
                        db.execute("""INSERT OR IGNORE INTO jobs(cid,tid,start,stop)
                            SELECT cid,tid,?,? FROM topics WHERE cid=? AND checked=0""",(first,stop,cid))
                        db.execute("""INSERT OR IGNORE INTO jobs(cid,tid,start,stop)
                            SELECT cid,tid,MAX(?,checked-120),? FROM topics WHERE cid=? AND checked>0
                            ORDER BY checked,tid LIMIT 6""",(first,stop,cid))
                    db.execute("DELETE FROM jobs WHERE cid=? AND tid=?",(cid,tid))
                    self._checkpoint(db,cid,stop)
            progress(("话题" if tid else "会话")+f"第 {page} 页，核对 {len(batch)} 条")
            if not newtoken:
                break
            token=newtoken

    @staticmethod
    def _checkpoint(db,cid,stop):
        if not db.execute("SELECT 1 FROM jobs WHERE cid=? LIMIT 1",(cid,)).fetchone():
            db.execute("UPDATE chats SET checkpoint=? WHERE cid=?",(stop,cid))

    def _drain(self,cid,progress):
        while True:
            with self._db() as db:
                job=db.execute("SELECT * FROM jobs WHERE cid=? ORDER BY tid LIMIT 1",(cid,)).fetchone()
            if not job:
                return
            self._job_pages(cid,job,progress)

    def sync(self,chat_id,since=0,until=0,progress=None):
        cid=_chatid(chat_id)
        since,until=max(0,int(since or 0)),int(until or time.time())
        if until<=since:
            raise Error("同步截止时间需晚于开始时间")
        progress=progress or (lambda _:None)
        with self._mutex:
            lock=self._active.setdefault(cid,Lock())
        if not lock.acquire(blocking=False):
            raise Error("这个会话已在同步中")
        try:
            _,private=self._auth()
            with self._db() as db:
                chat=db.execute("SELECT * FROM chats WHERE cid=? AND listed=1",(cid,)).fetchone()
                if not chat:
                    raise Error("请先刷新飞书会话列表，再选择已加入的会话")
                if chat["kind"]=="direct" and not private:
                    raise Error("未取得单聊读取权限")
                retry=db.execute("SELECT stop FROM jobs WHERE cid=? LIMIT 1",(cid,)).fetchone()
                if not retry:
                    start=since if chat["from_s"] is None else chat["from_s"]
                    mark=chat["checkpoint"]
                    if mark>until:
                        raise Error("截止时间早于已同步位置，请核对本机时间")
                    db.execute("UPDATE chats SET from_s=? WHERE cid=?",(start,cid))
                    db.execute("INSERT INTO jobs(cid,tid,start,stop) VALUES(?,?,?,?)",
                               (cid,"",max(start,mark-120),until))
            self._drain(cid,progress)
            if retry and retry["stop"]<until:
                progress("已完成中断前的时间段，补齐后续消息")
                with self._db() as db:
                    db.execute("INSERT INTO jobs(cid,tid,start,stop) SELECT cid,'',MAX(from_s,checkpoint-120),? FROM chats WHERE cid=?",
                               (until,cid))
                self._drain(cid,progress)
            result=next(c for c in self.cached_chats() if c["id"]==cid)
            progress(f'已缓存 {result["count"]} 条'+(f'，{result["skipped_topics"]} 个话题不可见' if result["skipped_topics"] else ""))
            return result
        finally:
            lock.release()

    def one_message(self,chat_id,mid):
        with self._db() as db:
            row=db.execute("SELECT payload FROM messages WHERE cid=? AND mid=? AND deleted=0",(_chatid(chat_id),mid)).fetchone()
            if not row:raise Error("这条消息不在当前群中，或已经撤回。")
            return json.loads(row[0])

    def messages(self,chat_id,limit=80,offset=0,query="",category=""):
        cond="cid=?"
        values=[_chatid(chat_id)]
        if category in ("image","file"):
            cond+=" AND deleted=0 AND EXISTS (SELECT 1 FROM json_each(messages.payload,'$.attachments') AS a WHERE substr(json_extract(a.value,'$.资源引用'),1,?)=?)"
            prefix="img_" if category=="image" else "file_"
            values.extend([len(prefix),prefix])
        elif category=="system":
            cond+=" AND json_extract(payload,'$.type') IN ('系统','拍一拍')"
        elif category=="conversation":
            cond+=" AND json_extract(payload,'$.type') NOT IN ('系统','拍一拍')"
        elif category:raise Error("未知筛选类型。")
        if query:
            cond+=" AND (instr(lower(sender),lower(?)) OR instr(lower(content),lower(?)))"
            values.extend([str(query),str(query)])
        with self._db() as db:
            db.execute("BEGIN")
            total=db.execute("SELECT COUNT(*) FROM messages WHERE "+cond,values).fetchone()[0]
            rows=db.execute("SELECT payload FROM messages WHERE "+cond+
                            " ORDER BY ts DESC,mid DESC LIMIT ? OFFSET ?",values+[min(2000,max(1,int(limit))),max(0,int(offset))])
            return {"items":[json.loads(r[0]) for r in rows],"total":total}

    def iter_messages(self,chat_id):
        with self._db() as db:
            for row in db.execute("SELECT payload FROM messages WHERE cid=? ORDER BY ts,mid",(_chatid(chat_id),)):
                yield json.loads(row[0])
