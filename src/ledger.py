"""消费游标、业务事实和决策在同一 SQLite 事务中发布。"""

import json, sqlite3
from contextlib import contextmanager, nullcontext
from pathlib import Path
from datetime import datetime
from brain import valid, understand, answer_all, time8, health, TZ, key
from learning import schedule, review_key
from receiver import read_batch, latest
from packets import dump
import provenance
import review_legacy

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS streams(sid TEXT PRIMARY KEY, generation TEXT, high INTEGER, batch TEXT, status TEXT, active INTEGER, signature TEXT, processed TEXT);
CREATE TABLE IF NOT EXISTS events(sid TEXT, generation TEXT, seq INTEGER, ref TEXT, rev INTEGER, event_id TEXT, raw TEXT, PRIMARY KEY(sid,generation,seq),UNIQUE(sid,generation,ref,rev),UNIQUE(sid,generation,event_id));
CREATE TABLE IF NOT EXISTS configs(sid TEXT PRIMARY KEY, version INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS answer_history(
 sid TEXT, generation TEXT, qid TEXT, config_version INTEGER, entry_id TEXT,
 entry_digest TEXT, ref TEXT, revision INTEGER, event_id TEXT, question_index INTEGER,
 first_signature TEXT, created TEXT, PRIMARY KEY(sid,generation,qid,config_version,entry_id,entry_digest));
CREATE TABLE IF NOT EXISTS history(sid TEXT, serial INTEGER PRIMARY KEY, at TEXT, operator TEXT, kind TEXT, object_id TEXT, raw TEXT);
CREATE TABLE IF NOT EXISTS facts(sid TEXT, ref TEXT, day TEXT, uid TEXT, at TEXT, data TEXT, PRIMARY KEY(sid,ref));
CREATE TABLE IF NOT EXISTS questions(sid TEXT, id TEXT, day TEXT, ref TEXT, data TEXT, PRIMARY KEY(sid,id));
CREATE TABLE IF NOT EXISTS learning(sid TEXT, day TEXT, task TEXT, uid TEXT, id TEXT,data TEXT, PRIMARY KEY(sid,day,task,uid));
CREATE TABLE IF NOT EXISTS reports(sid TEXT, day TEXT, data TEXT, PRIMARY KEY(sid,day));
CREATE TABLE IF NOT EXISTS coverage(sid TEXT,generation TEXT,task_key TEXT,checked TEXT,PRIMARY KEY(sid,generation,task_key));
CREATE INDEX IF NOT EXISTS facts_day ON facts(sid,day,at);
CREATE INDEX IF NOT EXISTS qa_day ON questions(sid,day);
CREATE INDEX IF NOT EXISTS actions ON history(sid,kind,serial);
CREATE TABLE IF NOT EXISTS checks(minute INTEGER PRIMARY KEY, at TEXT, active INTEGER, errors INTEGER, fresh INTEGER, high INTEGER);
"""
EMPTY = {"members": {}, "tasks": {}, "faq": []}


def config(db, sid):
    row = db.execute("SELECT version,data FROM configs WHERE sid=?", (sid,)).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, json.loads(dump(EMPTY)))


def retired_reviews(db, sid, decisions, confirmed, withheld):
    """A review may continue only from the last committed projection of this stream.
    Never reuse its handle after the supporting row disappeared, even if values return.
    """
    audited = [(oid, d) for oid, d in decisions.items() if d.get("evidence")]
    if not audited:
        return {}
    live = set()
    if confirmed:
        live = {r[0] for r in db.execute(
            """SELECT id FROM learning WHERE sid=? AND json_extract(data,'$.reviewHeld')=0
               AND json_array_length(data,'$.binding')>0""", (sid,)
        )}
    retired = {}
    for oid, decision in audited:
        if oid in live and decision["serial"] not in withheld:
            continue
        e = decision["evidence"]
        base = review_key(e["task"], e["uid"], e["definition"], e["binding"])
        retired[base] = max(retired.get(base, 0), decision["serial"])
    return retired


def evaluate(db, st, now, pending=False):
    sid = st["流ID"]
    gen = st["库版本"]
    version, c = config(db, sid)
    decisions = {
        i: dict(json.loads(j), serial=n)
        for i, j, n in db.execute(
            "SELECT object_id,raw,serial FROM history WHERE sid=? AND kind=? ORDER BY serial",
            (sid, "review/" + gen),
        )
    }
    checkpoints = [
        (time8(t[n]) <= now)
        for t in c["tasks"].values()
        for n in ("start", "remind", "end")
    ]
    confirmed = st.get("协议版本") != "2.0" or c.get("roster_confirmed") is True
    if confirmed and not health(st, now) and st.get("接入于"):
        for k, t in c["tasks"].items():
            if (
                time8(st["接入于"]) <= time8(t["start"])
                and time8(t["end"]) <= time8(st["同步至"]) <= now
            ):
                db.execute(
                    "INSERT OR IGNORE INTO coverage VALUES(?,?,?,?)",
                    (sid, gen, key(k, t), st["同步至"]),
                )
    verified = {
        r[0]
        for r in db.execute(
            "SELECT task_key FROM coverage WHERE sid=? AND generation=?", (sid, gen)
        )
    }
    st = {**st, "已核对任务": verified}
    sig = key(
        "v1.12-legacy-continuity",
        sid,
        gen,
        st["最新序号"],
        st.get("协议版本"),
        st["批次"],
        version,
        decisions,
        str(now.date()),
        health(st, now),
        checkpoints,
        st.get("群"),
        st.get("同步状态"),
        sorted(verified),
        [
            bool(st.get("同步至") and time8(st["同步至"]) >= time8(t[point]))
            for t in c["tasks"].values()
            for point in ("remind","end")
        ],
    )
    if db.execute(
        "SELECT 1 FROM streams WHERE sid=? AND signature=?", (sid, sig)
    ).fetchone():
        return False
    events = [
        json.loads(r[0])
        for r in db.execute(
            "SELECT raw FROM events WHERE sid=? AND generation=? ORDER BY seq",
            (sid, gen),
        )
    ]
    current = latest(events)
    facts = understand(current, c)
    qs = answer_all(facts, c, decisions, version)
    # Read the previous projection before replacing it, under this same write lock.
    # Unbound legacy learning decisions are historical only. QA uses its own contract.
    reasons, missing = review_legacy.inspect(db, st, events, decisions, pending)
    decisions = {oid: d for oid, d in decisions.items()
                 if d.get("evidence") or d.get("state") in ("未处理", "已回复", "已解决")}
    st["失效审核"] = retired_reviews(db, sid, decisions, confirmed, reasons)
    st["旧审原因"], st["缺少依据"] = reasons, missing
    reports = schedule(facts, qs, c, st, now, decisions)
    provenance.attach(facts, qs, reports, current, st, sig, version, decisions)
    # Store only immutable draft provenance. history(kind=config/faq,object_id=version)
    # contains the exact approved payload, never consult old drafts to answer.
    for q in qs:
        e = q["evidence"]
        if e:
            db.execute(
                """INSERT INTO answer_history VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT DO NOTHING""",
                (sid, gen, q["id"], version, e["entryId"], e["entryDigest"], q["ref"],
                 q["origin"]["revision"], q["origin"]["event"], q["questionIndex"],
                 sig, now.isoformat()),
            )
    for table in ("facts", "questions", "reports", "learning"):
        db.execute("DELETE FROM " + table + " WHERE sid=?", (sid,))
    db.executemany(
        "INSERT INTO facts VALUES(?,?,?,?,?,?)",
        ((sid, x["ref"], x["day"], x["uid"], x["at"], dump(x)) for x in facts),
    )
    db.executemany(
        "INSERT INTO questions VALUES(?,?,?,?,?)",
        ((sid, x["id"], x["day"], x["ref"], dump(x)) for x in qs),
    )
    for day, r in reports.items():
        r["trace"]["reviewPolicy"] = 9
        db.executemany(
            "INSERT INTO learning VALUES(?,?,?,?,?,?)",
            ((sid, day, x["task"], x["uid"], x["id"], dump(x)) for x in r["rows"]),
        )
        db.execute("INSERT INTO reports VALUES(?,?,?)", (sid, day, dump(r)))
    db.execute(
        "UPDATE streams SET signature=?,processed=? WHERE sid=?",
        (sig, now.isoformat(), sid),
    )
    return True


class Ledger:
    def __init__(self, root, feed=None):
        self.feed = feed
        self.root = Path(root)
        self.root.mkdir(exist_ok=True, parents=True)
        self.path = self.root / "business.sqlite"
        with self.tx() as db:
            db.executescript(SCHEMA + provenance.SCHEMA)
            db.execute(
                """INSERT OR IGNORE INTO batches SELECT sid,generation,batch,high,processed FROM streams"""
            )

    @contextmanager
    def tx(self, write=False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                else:
                    db.execute("BEGIN")
                yield db
        finally:
            db.close()

    def activate(self, sids):
        with self.tx(True) as db:
            db.execute("UPDATE streams SET active=0")
            db.executemany(
                "UPDATE streams SET active=1 WHERE sid=?", [(s,) for s in sids]
            )

    def heartbeat(self, error_count, now=None):
        now = now or datetime.now(TZ)
        minute = int(now.timestamp() // 60)
        with self.tx(True) as db:
            items = list(db.execute("SELECT status,high FROM streams WHERE active=1"))
            fresh = sum(not health(json.loads(s), now) for s, _ in items)
            db.execute(
                """INSERT INTO checks VALUES(?,?,?,?,?,?) ON CONFLICT(minute) DO UPDATE SET
                at=excluded.at,active=excluded.active,errors=max(errors,excluded.errors),fresh=excluded.fresh,high=excluded.high""",
                (
                    minute,
                    now.isoformat(timespec="seconds"),
                    len(items),
                    error_count,
                    fresh,
                    sum(h for _, h in items),
                ),
            )
            db.execute("DELETE FROM checks WHERE minute<?", (minute - 31 * 1440,))

    def ingest(self, folder, now=None, expected=None):
        st, events = read_batch(folder)
        if expected is not None and st["流ID"] != expected:
            raise ValueError("交接目录与流标识不匹配")
        return self.accept(st, events, now)

    def rejected(self, sid, stage, error, now=None):
        """Called after the ingest transaction has rolled back. Never persist raw exceptions."""
        detail = error if isinstance(error, str) else type(error).__name__
        if detail not in {
            "OSError",
            "PermissionError",
            "DatabaseError",
            "OperationalError",
            "IntegrityError",
            "SourceError",
            "ValueError",
            "RuntimeError",
            "KeyError",
            "TypeError",
            "JSONDecodeError",
            "FileNotFoundError",
            "UnicodeDecodeError",
            "AttributeError",
        }:
            detail = "OtherError"
        with self.tx(True) as db:
            provenance.receipt(
                db, sid, now or datetime.now(TZ), stage, "rejected", detail
            )
            db.execute("UPDATE streams SET active=0 WHERE sid=?", (sid,))

    def accept(self, st, events, now=None):
        now = now or datetime.now(TZ)
        sid, gen = st["流ID"], st["库版本"]
        if (
            st.get("本轮分页完成") is not True
            or st["最新序号"] != len(events)
            or not st.get("批次")
        ):
            raise ValueError("批次不完整")
        with self.tx(True) as db:
            old = db.execute("SELECT * FROM streams WHERE sid=?", (sid,)).fetchone()
            high = provenance.validate(db, st, events, old)
            st = dict(st)
            if old and old["generation"] == gen:
                st["接入于"] = json.loads(old["status"]).get("接入于", now.isoformat())
            else:
                st["接入于"] = now.isoformat()
            for i, m in enumerate(events[high:], high + 1):
                if (
                    m["流ID"] != sid
                    or m["群ID"] != st["群ID"]
                    or m["平台"] != st["来源"]
                    or m["序号"] != i
                ):
                    raise ValueError("来源、群或序号不匹配")
                rev = db.execute(
                    "SELECT coalesce(max(rev),0) FROM events WHERE sid=? AND generation=? AND ref=?",
                    (sid, gen, m["原消息引用"]),
                ).fetchone()[0]
                if m["修订"] != rev + 1:
                    raise ValueError("修订不连续")
                db.execute(
                    "INSERT INTO events VALUES(?,?,?,?,?,?,?)",
                    (sid, gen, i, m["原消息引用"], m["修订"], m["投递编号"], dump(m)),
                )
            db.execute(
                """INSERT INTO streams VALUES(?,?,?,?,?,1,'','') ON CONFLICT(sid) DO UPDATE SET
                generation=excluded.generation,high=excluded.high,batch=excluded.batch,status=excluded.status,active=1""",
                (sid, gen, len(events), st["批次"], dump(st)),
            )
            db.execute(
                "INSERT OR IGNORE INTO batches VALUES(?,?,?,?,?)",
                (sid, gen, st["批次"], len(events), now.isoformat()),
            )
            changed = evaluate(db, st, now)
            if changed or (old and not old["active"]):
                provenance.receipt(
                    db, sid, now, "intake", "committed", str(len(events) - high)
                )
            return dict(added=len(events) - high, recomputed=changed, high=len(events))

    def change(self, sid, p, now=None):
        now = now or datetime.now(TZ)
        # Managed changes take the same publication lock as sync, in consumer -> business order.
        lock = self.feed.publication_lock() if self.feed is not None else nullcontext()
        with lock, self.tx(True) as db:
            item = db.execute(
                "SELECT status,batch,signature FROM streams WHERE sid=? AND active=1",
                (sid,),
            ).fetchone()
            if not item or item["signature"] != p.get("signature"):
                raise ValueError("数据已变化，请刷新后再复核")
            st = json.loads(item[0])
            if self.feed is not None:
                from read_guard import pending_publication
                if pending_publication(self.path,st):
                    raise ValueError("消息或覆盖已变化，请等待业务同步后重新核对")
            version, c = config(db, sid)
            operator = str(p.get("operator") or "本机审核人").strip()[:80]
            if not operator:
                raise ValueError("请填写审核人")
            typ = p["action"]
            if typ in ("faq", "config"):
                if typ == "faq":
                    q = p["question"].strip()
                    body = p["answer"].strip()
                    task = p.get("task") or None
                    if not q or not body:
                        raise ValueError("请填写问题和答案")
                    fid = p.get("fid") or "K" + key(task, q)[:10]
                    f = next((f for f in c["faq"] if f["id"] == fid), None)
                    if p.get("fid") and f is None:
                        raise ValueError("答案条目不存在，请刷新后再审核")
                    if f and (q != f["questions"][0].strip() or task != f.get("task")):
                        raise ValueError("问题或适用范围已变化，请重新审核")
                    if f is None:
                        c["faq"].append(
                            dict(
                                id=fid,
                                task=task,
                                approved=True,
                                questions=[q],
                                answer=body,
                            )
                        )
                    else:
                        f.update(approved=True, answer=body)
                else:
                    previous = c
                    c = json.loads(dump(p["config"]))
                try:
                    valid(c)
                except (KeyError, AttributeError, TypeError, IndexError) as e:
                    raise ValueError(
                        "配置不完整，请按模板检查成员、任务和答案字段"
                    ) from e
                # The initial config imports a pre-reviewed snapshot. On later
                # imports only identical approved entries keep that status.
                if typ == "config" and version:
                    prior = {f["id"]: f for f in previous["faq"]}
                    for f in c["faq"]:
                        task = f.get("task")
                        if f != prior.get(f["id"]) or (
                            task and previous["tasks"].get(task) != c["tasks"].get(task)
                        ):
                            f["approved"] = False
                payload = dump(c)
                oid = str(version + 1)
                db.execute(
                    "INSERT OR REPLACE INTO configs VALUES(?,?,?)",
                    (sid, version + 1, payload),
                )
            elif typ == "review":
                oid = p["id"]
                state = p["state"]
                note = p["note"].strip()
                if not note:
                    raise ValueError("请输入复核依据")
                decision = dict(state=state, note=note)
                if state in ("未处理", "已回复", "已解决"):
                    ok = db.execute(
                        "SELECT 1 FROM questions WHERE sid=? AND id=?", (sid, oid)
                    ).fetchone()
                elif state in ("已通过", "需补充材料", "已准假", "待核验"):
                    if st.get("协议版本")=="2.0" and c.get("roster_confirmed") is not True:
                        raise ValueError("请先核对并确认应交名单")
                    ok = db.execute(
                        """SELECT data FROM learning WHERE sid=? AND id=?
                           AND json_array_length(data,'$.refs')>0 ORDER BY day LIMIT 1""",
                        (sid, oid),
                    ).fetchone()
                else:
                    raise ValueError("无法识别的复核状态")
                if not ok:
                    raise ValueError("记录已变化或无证据")
                if state not in ("未处理", "已回复", "已解决"):
                    row = json.loads(ok[0])
                    if not row.get("binding") or not row.get("origins"):
                        raise ValueError("缺少审核版本依据，请重新同步后复核")
                    task = row["task"]
                    definition = c["tasks"][task]
                    after = row.get("afterReview")
                    if oid != review_key(task, row["uid"], definition, row["binding"], after):
                        raise ValueError("任务与审核依据不一致，请重新核对")
                    # Freeze the pre-decision projection inside the same write transaction.
                    decision["evidence"] = dict(
                        objectId=oid, task=task, uid=row["uid"], definition=definition,
                        configVersion=version, generation=st["库版本"], high=st["最新序号"],
                        batch=item["batch"], version=item["signature"],
                        origins=row["origins"], binding=row["binding"], reviewPolicy=9,
                    )
                    if after is not None:
                        decision["evidence"]["afterReview"] = after
                payload = dump(decision)
                typ += "/" + st["库版本"]
            else:
                raise ValueError("无此操作")
            db.execute(
                "INSERT INTO history(sid,at,operator,kind,object_id,raw) VALUES(?,?,?,?,?,?)",
                (sid, now.isoformat(), operator, typ, oid, payload),
            )
            evaluate(db, st, now, pending=True)
            provenance.receipt(db, sid, now, p["action"], "committed")

    def list(self):
        with self.tx() as db:
            return [
                dict(
                    sid=r["sid"],
                    status=json.loads(r["status"]),
                    high=r["high"],
                    processed=r["processed"],
                    effective=r["n"],
                    latest=r["latest"],
                    questions=r["qs"],
                )
                for r in db.execute("""SELECT s.*,
                (SELECT COUNT(*) FROM facts f WHERE f.sid=s.sid) n,(SELECT MAX(day) FROM facts f WHERE f.sid=s.sid AND json_extract(data,'$.labels[0]')!='系统') latest,
                (SELECT COUNT(*) FROM questions q WHERE q.sid=s.sid) qs FROM streams s WHERE active=1 ORDER BY sid""")
            ]

    def view(self, sid, day="", ref="", expected=None, now=None):
        with self.tx() as db:
            row = db.execute(
                "SELECT * FROM streams WHERE sid=? AND active=1", (sid,)
            ).fetchone()
            if not row:
                raise ValueError("请选择当前已接入的群")
            if expected is not None and expected != row["signature"]:
                raise ValueError("批次或审核已更新，请重新核对后再查看证据")
            st = json.loads(row["status"])
            if ref:
                r = db.execute(
                    "SELECT data FROM facts WHERE sid=? AND ref=?", (sid, ref)
                ).fetchone()
                if not r:
                    raise ValueError("消息已撤回或不可见")
                x = json.loads(r[0])
                links = db.execute(
                    "SELECT data FROM facts WHERE sid=? AND ref=?", (sid, x["parent"])
                ).fetchone()
                source = db.execute(
                    "SELECT raw FROM events WHERE sid=? AND generation=? AND ref=? ORDER BY rev DESC LIMIT 1",
                    (sid, row["generation"], ref),
                ).fetchone()
                return dict(
                    signature=row["signature"],
                    fact=x,
                    source=json.loads(source[0]),
                    parent=json.loads(links[0]) if links else None,
                )
            days = [
                x[0]
                for x in db.execute(
                    "SELECT day FROM reports WHERE sid=? ORDER BY day DESC", (sid,)
                )
            ]
            peak = db.execute(
                "SELECT day FROM questions WHERE sid=? GROUP BY day ORDER BY count(*) DESC,day DESC LIMIT 1",
                (sid,),
            ).fetchone()
            if not day:
                day = db.execute(
                    "SELECT max(day) FROM facts WHERE sid=? AND json_extract(data,'$.labels[0]')!='系统'",
                    (sid,),
                ).fetchone()[0] or str(datetime.now(TZ).date())

            def many(sql, *args):
                return [json.loads(x[0]) for x in db.execute(sql, args)]

            reports = many("SELECT data FROM reports WHERE sid=? AND day=?", sid, day)
            facts = many(
                "SELECT json_remove(data,'$.files') FROM facts WHERE sid=? AND day=? ORDER BY at",
                sid,
                day,
            )
            qs = many(
                "SELECT data FROM questions WHERE sid=? AND day=? ORDER BY json_extract(data,'$.at')",
                sid,
                day,
            )
            participants = [
                dict(x)
                for x in db.execute(
                    "SELECT uid,json_extract(data,'$.name') name,max(at) last FROM facts WHERE sid=? AND uid!='' AND json_extract(data,'$.labels[0]')!='系统' GROUP BY uid ORDER BY last DESC",
                    (sid,),
                )
            ]
            v, c = config(db, sid)
            if reports:
                reports[0].update(sync=st.get("同步状态"), asOf=st.get("同步至"))
                if now is not None:
                    from read_guard import protect, pending_publication

                    protect(reports[0], st, now, pending_publication(self.path,st))
            return dict(
                signature=row["signature"],
                sid=sid,
                days=days,
                day=day,
                peak=peak[0] if peak else None,
                status=st,
                report=reports[0] if reports else None,
                processed=row["processed"],
                facts=facts,
                questions=qs,
                config=c,
                version=v,
                participants=participants,
            )
