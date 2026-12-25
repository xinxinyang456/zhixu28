"""本地微信明文快照适配器。不会打开微信进程、下载材料或改写源文件。"""
from collections import defaultdict
from contextlib import closing, ExitStack
from functools import lru_cache
import heapq
import re
from pathlib import Path
import sqlite3
from threading import RLock

from wechat_plain import TYPES, SUBTYPES, details, qualify, table_for, unpack

DEFAULT = Path("D:/Deploy/TEMP/decrypted")
_PART = re.compile(r"(?:biz_)?message(?:_?\d+)?\.db", re.I)
_REQUIRED = {"local_id", "server_id", "local_type", "real_sender_id", "create_time", "message_content"}
_LOCK = RLock()


def _paths(root):
    base = Path(root).resolve()
    if not base.is_dir():
        return
    for p in (base/"contact/contact.db", base/"contact.db"):
        if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(base):
            yield p
    for folder in (base/"message", base):
        if folder.is_dir() and not folder.is_symlink() and folder.resolve().is_relative_to(base):
            for p in sorted(folder.glob("*.db")):
                if _PART.fullmatch(p.name) and not p.is_symlink() and p.is_file():
                    yield p


def fingerprint(root=DEFAULT):
    """比较文件清单、写入时间、大小及文件标识；不读聊天正文。"""
    meta = []
    for p in _paths(root):
        for suffix in ("", "-wal", "-journal"):
            f = p.with_name(p.name + suffix)
            try:
                st = f.stat()
            except FileNotFoundError:
                continue
            if not suffix or st.st_size:
                meta.append((str(f), st.st_mtime_ns, st.st_size, st.st_ino))
    return tuple(meta)


def _open(path):
    if not qualify(path):
        raise ValueError("文件不是可读取的明文 SQLite，请检查数据目录。")
    for suffix in ("-wal", "-journal"):
        side = path.with_name(path.name+suffix)
        if side.exists() and side.stat().st_size:
            raise ValueError("明文库有未合并事务，暂停读取。请等待写入方完成并发布完整快照。")
    # 只消费完整的静态明文副本，无需数据库锁，也不会在来源目录生成日志文件。
    db = sqlite3.connect(path.as_uri()+"?mode=ro&immutable=1", uri=True, timeout=0.1)
    try:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA temp_store=MEMORY")
        db.text_factory = lambda b: b.decode("utf-8", "replace")
        return db
    except BaseException:
        db.close()
        raise


def _names(paths):
    # 优先使用当前账号子目录，根目录的旧副本只作回退。
    for p in paths:
        if p.name.lower() != "contact.db" or not qualify(p):
            continue
        try:
            with closing(_open(p)) as db:
                fields = {r[1].lower() for r in db.execute("PRAGMA table_info(contact)")}
                if not {"username","nick_name"} <= fields:
                    continue
                remark = "remark" if "remark" in fields else "NULL"
                return {uid: (nick or "", label or "") for uid, nick, label in db.execute(
                    f"SELECT username,nick_name,{remark} FROM contact") if uid}
        except sqlite3.DatabaseError:
            continue
    return {}


def _safe_uid(uid):
    return isinstance(uid, str) and bool(uid) and "\x00" not in uid


@lru_cache(maxsize=3)
def _catalog(signature):
    paths = [Path(x[0]) for x in signature if x[0].lower().endswith(".db")]
    names = _names(paths)
    parts = defaultdict(list)
    stats = {}
    for path in paths:
        if not _PART.fullmatch(path.name) or not qualify(path):
            continue
        with closing(_open(path)) as db:
            tables = {x[0].lower() for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "name2id" not in tables:
                continue
            for uid, in db.execute("SELECT DISTINCT user_name FROM Name2Id"):
                if not _safe_uid(uid):
                    continue
                table = table_for(uid)
                if table.lower() not in tables:
                    continue
                cols = {r[1].lower() for r in db.execute(f"PRAGMA table_info({table})")}
                if not _REQUIRED <= cols:
                    raise ValueError("消息表结构不兼容，已停止，避免误报完整。")
                n, last = db.execute(f"SELECT count(*), max(create_time) FROM {table}").fetchone()
                repeated = db.execute(f"SELECT count(*)-count(DISTINCT server_id) FROM {table} WHERE server_id!=0").fetchone()[0]
                parts[uid].append(path)
                total, latest, dup = stats.get(uid, (0, 0, False))
                stats[uid] = total+n-repeated, max(latest, int(last or 0)), bool(repeated or dup)
    if not parts:
        raise ValueError("没有找到明文消息表，请选择包含 message 和 contact 的快照目录。")
    chats = {}
    for uid, files in parts.items():
        n, latest, dup = stats[uid]
        if len(files)>1 or dup:
            # 同一条消息跨分片时，按时间、本地序号、文件取最新副本。
            # 记录冲突编号的获选行，防止浏览与导出因顺序相反而选择不同版本。
            n, ids, winners = 0, {}, {}
            for path in files:
                with closing(_open(path)) as db:
                    for value,ts,lid in db.execute(f"SELECT server_id,create_time,local_id FROM {table_for(uid)}"):
                        if not value or str(value)=="0":
                            n += 1
                            continue
                        source = (int(ts or 0),int(lid),path.name)
                        sid = str(value)
                        if sid not in ids:
                            ids[sid] = source
                            n += 1
                        else:
                            ids[sid] = winners[sid] = max(ids[sid],source)
            stats[uid] = n, latest, winners
        nick, remark = names.get(uid, ("",""))
        group = uid.endswith("@chatroom")
        title = (nick or remark) if group else (remark or nick)
        chats[uid] = dict(id=uid, name=title or uid, kind="group" if group else "direct", count=n,
                          latest=latest, alias=" ".join(x for x in (nick,remark) if x and x != title))
    return names, dict(parts), stats, chats


def _index(root):
    sig = fingerprint(root)
    with _LOCK:
        result = _catalog(sig)
    if fingerprint(root) != sig:
        raise ValueError("明文快照正在更新，请稍后重试。")
    return sig, result


def list_chats(root=DEFAULT):
    _, (_, _, _, chats) = _index(root)
    return sorted((dict(v) for v in chats.values()), key=lambda item: (-item["latest"],item["id"]))


def _item(source, names):
    ts, lid, part, sid, typeid, sender, blob = source
    ref = str(sid) if sid and str(sid)!="0" else f"{part}:{lid}"
    rawid = int(typeid or 0)
    kind = TYPES.get(rawid & 0xffffffff, "其他")
    if kind == "应用消息":
        kind = SUBTYPES.get(rawid >> 32, kind)
    try:
        text = unpack(blob)
        if sender and text.startswith(sender+":\n"):
            text = text[len(sender)+2:]
        text, files, parent, phase = details(text, kind, ref)
    except (ValueError, TypeError):
        text, files, parent, phase = "", [], None, "正文无法读取，待核验"
    nick, remark = names.get(sender, ("",""))
    fallback = "系统" if kind == "系统" else (sender or "未知发送者")
    return dict(id=ref, sender=remark or nick or fallback, sender_id=sender or "", ts=ts,
                text=text, type=kind, reply=parent or "", attachments=files, status=phase)


def _rows(db, root, path, chat_id, reverse, window):
    t = table_for(chat_id)
    sort = "DESC" if reverse else "ASC"
    # 先按时间对行号排序，不要求 SQLite 把多万条正文一起放到排序缓冲区。
    keys = f"SELECT rowid FROM {t} ORDER BY create_time {sort},local_id {sort} LIMIT ? OFFSET ?"
    sql = (f"SELECT m.rowid,m.create_time,m.local_id,m.server_id,m.local_type,n.user_name,"
           f"CAST(m.message_content AS BLOB) FROM {t} m LEFT JOIN Name2Id n ON m.real_sender_id=n.rowid "
           f"WHERE m.rowid IN (")
    part = path.relative_to(root).as_posix()
    cursor = db.execute(keys,window)
    while batch := cursor.fetchmany(128):
        ordered = [r[0] for r in batch]
        records = {r[0]: r for r in db.execute(sql+",".join("?" for _ in ordered)+")", ordered)}
        for key in ordered:
            if key not in records:
                raise ValueError("明文库更新中，暂不读取不一致的批次。")
            _,ts,lid,sid,typ,sender,payload = records[key]
            yield int(ts or 0),int(lid),part,sid,typ,sender,payload


def _stream(root, index, chat_id, reverse=False, window=(-1,0)):
    names, parts, stats, _ = index
    if not _safe_uid(chat_id) or chat_id not in parts:
        raise ValueError("会话已不存在，刷新列表后重试。")
    files = parts[chat_id]
    dup = stats[chat_id][2]
    with ExitStack() as stack:
        cursors = [_rows(stack.enter_context(closing(_open(path))), Path(root).resolve(), path,
                         chat_id, reverse, window) for path in files]
        for item in heapq.merge(*cursors, key=lambda x:x[:3], reverse=reverse):
            sid = str(item[3] or 0)
            if dup and sid in dup and dup[sid] != (item[0],item[1],Path(item[2]).name):
                continue
            yield _item(item,names)


def iter_messages(root, chat_id):
    sig, index = _index(root)
    yield from _stream(root,index,chat_id)
    if fingerprint(root) != sig:
        raise ValueError("导出期间明文源发生变化，请重新导出。")


def _matches(row, phrase):
    return phrase in row["text"].casefold() or phrase in row["sender"].casefold() or phrase in row["type"].casefold()


def messages(root,chat_id,limit=80,offset=0,query="",category=""):
    from archive import category_match
    sig, index = _index(root)
    _, parts, stats, _ = index
    if not _safe_uid(chat_id) or chat_id not in parts:
        raise ValueError("未找到指定会话。")
    limit, offset = max(1,int(limit)), max(0,int(offset))
    phrase = str(query or "").strip().casefold()
    total, _, dup = stats[chat_id]
    if not category and not phrase and len(parts[chat_id])==1 and not dup:
        items = list(_stream(root,index,chat_id,True,(limit,offset)))
    else:
        items = []
        count = 0
        for item in _stream(root,index,chat_id,True):
            if category and not category_match(item,category):
                continue
            if phrase and not _matches(item,phrase):
                continue
            if offset <= count < offset+limit:
                items.append(item)
            count+=1
            if not phrase and not category and len(items)>=limit:
                break
        if phrase or category:
            total = count
    if fingerprint(root)!=sig:
        raise ValueError("数据源已刷新，请重新读取。")
    return {"items":items,"total":total}


def search_all(root,query,limit=80):
    """跨会话搜索，按时间保留最新 N 个命中，不持久化消息正文。"""
    q = str(query or "").strip().casefold()
    if not q:
        return {"items":[],"total":0}
    sig,index = _index(root)
    newest = []
    count = 0
    for uid, m in index[3].items():
        for row in _stream(root,index,uid):
            if _matches(row,q):
                count += 1
                rec = (row["ts"],count,dict(row,chat_id=uid,chat_name=m["name"]))
                if len(newest)<limit:
                    heapq.heappush(newest,rec)
                elif newest and rec[:2]>newest[0][:2]:
                    heapq.heapreplace(newest,rec)
    if fingerprint(root)!=sig:
        raise ValueError("数据源已刷新，请重新查询。")
    return {"items":[i[-1] for i in sorted(newest,reverse=True)],"total":count}
