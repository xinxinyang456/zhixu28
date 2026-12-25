"""沿用社群消息接入 v2 的任务关联、上下文和投递编号规则。"""
import json,hashlib,re

def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(dump(value).encode()).hexdigest()[:24]


def boot(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS state(k TEXT PRIMARY KEY, v TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS source(mid TEXT PRIMARY KEY, stamp INTEGER, raw TEXT, mat TEXT);
    CREATE TABLE IF NOT EXISTS current(mid TEXT PRIMARY KEY, rev INTEGER, payload TEXT);
    CREATE TABLE IF NOT EXISTS outbox(seq INTEGER PRIMARY KEY AUTOINCREMENT,
      eid TEXT UNIQUE NOT NULL, mid TEXT NOT NULL, rev INTEGER NOT NULL, payload TEXT NOT NULL);
    """)


def getstate(db, key, default=None):
    row = db.execute("SELECT v FROM state WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def put(db, key, value):
    db.execute("INSERT OR REPLACE INTO state VALUES(?,?)", (key, dump(value)))


def bind(messages,config):
    index={m['原消息引用']:m for m in messages}
    tasks=set(config.get('tasks',[]))
    bindings=config.get("bindings",{})
    thread_tasks={}
    def tags_of(m):
        return set(re.findall(r"(?:^|\s)#([A-Za-z][A-Za-z0-9_-]*)(?![A-Za-z0-9_-])", m["文字"]))
    def readable(m):
        first = re.split(r"[。；;\n]",m["文字"],maxsplit=1)[0]
        if re.search(r"[?？]",first) or re.search(r"(?:#提交|#补充|补充[：:])\s*(?:请问|怎么|如何|能否|是否)",first):
            return False
        return all(a.get("已读取") is True and a.get("正文","").strip() and not a.get("需复核")
                   for a in m["附件"] if a["类型"] in ("图片","文档","文件","转发"))
    def resolve(m, seen):
        if m["撤回"] or m["消息类型"] in ("system","merge_forward") or m["发送者类型"] in ("app","bot"):
            return None, False, "撤回、系统或转发"
        ref = m["原消息引用"]
        if ref in seen or len(seen)>40:
            return None, False, "循环或过长的引用"
        if ref in bindings:
            task = bindings[ref]
            return (task, True, "已核对的材料编号") if task in tasks else (None, False, "未知任务")
        tags = tags_of(m)
        if tags:
            if len(tags) != 1 or not tags <= tasks:
                return None, False, "任务冲突或未知"
            return next(iter(tags)), bool(re.search(r"(?:^|\s)#提交(?=$|[\s，。,:：])", m["文字"])), "显式标签"
        parent = index.get(m["回复引用"])
        if parent and m["平台成员ID"] and parent["平台成员ID"] == m["平台成员ID"]:
            if parent["原时间戳"] > m["原时间戳"]:
                return None, False, "父消息时间在后"
            task, eligible, _ = resolve(parent, seen | {ref})
            anchors=thread_tasks.get(m.get("话题"),{})
            if task and any(k!=task and stamp<m["原时间戳"] for k,stamp in anchors.items()):
                return None,False,"引用与话题冲突"
            file_only = not m["文字"].strip() and m["消息类型"] in ("image","file") and m["附件"] and all(a["类型"] in ("图片","文档","文件") for a in m["附件"])
            supplement = m["文字"].lstrip().startswith(("补充：","补充:","#补充")) or file_only
            if task:
                return task, bool(eligible and readable(parent) and supplement), "同作者回复链"
        return None, False, "未指定"

    for m in index.values():
        topic=m.get("话题")
        if topic and not m["撤回"] and m["消息类型"] not in ("system","merge_forward") and m["发送者类型"] not in ("app","bot"):
            ids=tags_of(m)
            if len(ids)==1 and ids<=tasks:
                k=next(iter(ids))
                seen=thread_tasks.setdefault(topic,{})
                seen[k]=min(seen.get(k,m["原时间戳"]),m["原时间戳"])
    for m in index.values():
        task, candidate, link = resolve(m, set())
        m["任务"], m["关联依据"] = task, link
        m["可合并"] = bool(candidate and readable(m) and m["成员"] and (m["文字"] or m["附件"]))
        m["待核验"] = [] if m["撤回"] else (
            (["身份未映射"] if not m["成员"] and m["消息类型"] != "system" else [])
            + (["任务未确定"] if not task and (m["附件"] or link in ("任务冲突或未知","未知任务","循环或过长的引用","引用与话题冲突","父消息时间在后")
               or m["文字"].lstrip().startswith(("补充：","补充:","#补充","打卡：","打卡:")) or "#提交" in m["文字"]) else [])
            + (["材料未读完整"] if any(not a["已读取"] for a in m["附件"]) else []))
    return sorted(index.values(), key=lambda m: (m["原时间戳"], m["原消息引用"]))


def context(messages):
    # 预览用的全量快照。处理端若按单条消息累计，绝不能再追加这一份。
    groups = {}
    for m in messages:
        if not m["可合并"]:
            continue
        key = tuple(m[k] for k in ("平台","群ID","平台成员ID","成员","任务"))
        pack = groups.setdefault(key, {k:m[k] for k in ("平台","群ID","群","平台成员ID","成员","任务")})
        fields = ("原消息引用","昵称","时间","文字","附件")
        pack.setdefault("材料明细", []).append({k:m[k] for k in fields})
    for k, pack in groups.items():
        pack["包ID"] = digest(k)
        pack["版本"] = digest(pack["材料明细"])
    return list(groups.values())


def stage(db, messages, stream):
    changed = 0
    for m in messages:
        mid = m["原消息引用"]
        prior = db.execute("SELECT rev,payload FROM current WHERE mid=?", (mid,)).fetchone()
        encoded = dump(m)
        if prior and prior[1] == encoded:
            continue
        rev = prior[0]+1 if prior else 1
        eid = digest([stream, mid, rev, m])
        db.execute("INSERT INTO outbox(eid,mid,rev,payload) VALUES(?,?,?,?)", (eid,mid,rev,encoded))
        db.execute("INSERT OR REPLACE INTO current VALUES(?,?,?)", (mid,rev,encoded))
        changed += 1
    return changed


def changes(db, after=0):
    rows = db.execute("SELECT seq,eid,rev,payload FROM outbox WHERE seq>? ORDER BY seq", (after,))
    return [{"序号":seq, "投递编号":eid, "修订":rev, **json.loads(data)} for seq,eid,rev,data in rows]


