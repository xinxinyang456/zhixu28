"""消息回执、人工处理与看板投影。只采集展示需要的字段。"""

import json
from datetime import datetime
from urllib.parse import urlsplit

SCHEMA = """
CREATE TABLE IF NOT EXISTS message_ai(ref TEXT PRIMARY KEY, outcome TEXT);
CREATE TABLE IF NOT EXISTS delivery(send_id TEXT PRIMARY KEY, status TEXT, stamp TEXT, actor TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS handling(ticket TEXT PRIMARY KEY, state TEXT, operator TEXT, note TEXT, stamp TEXT,revision INTEGER);
"""


def delivery(engine):
    e, db = engine.e, engine.db
    sid = e["send_id"]
    ref, idx = sid.rsplit(":", 1)
    old = db.execute("select output from events where id=?", (ref,)).fetchone()
    if not old or not idx.isdigit():
        raise ValueError("未知发送编号")
    msg = next(
        (m for m in json.loads(old[0])["抓取小人"] if m["发送编号"] == sid), None
    )
    status = e["status"]
    if not msg or status not in ("已发送", "已送达", "发送失败"):
        raise ValueError("发送编号或回执状态无效")
    previous = db.execute(
        "select status,stamp,actor from delivery where send_id=?", (sid,)
    ).fetchone()
    if previous and (
        engine.now < datetime.fromisoformat(previous[1])
        or (previous[0] == "已送达" and status != "已送达")
    ):
        raise ValueError("回执过期或试图回退已送达状态")
    actor = e.get("by") or (previous[2] if previous else None)
    if actor not in (None, "AI", "人工", "规则"):
        raise ValueError("回复来源无效")
    db.execute(
        "insert or replace into delivery values(?,?,?,?,?)",
        (sid, status, e["time"], actor, e.get("note", "")),
    )
    engine.user = msg["接收人"]
    engine.task = msg.get("任务")
    engine.record("发送回执", status, e.get("note", ""), 发送编号=sid, 原发送引用=ref)
    if msg.get("答疑编号") and status != "发送失败":
        engine.feedback(msg["答疑编号"], actor)


def handle(engine):
    e, db = engine.e, engine.db
    ref, idx = e["ticket"].rsplit(":", 1)
    source = db.execute("select output from events where id=?", (ref,)).fetchone()
    if not source or not idx.isdigit():
        raise ValueError("找不到人工事项")
    items = json.loads(source[0])["运营人员"]
    if (
        int(idx) >= len(items)
        or str(int(idx)) != idx
        or items[int(idx)]["类别"] == "跟进清单"
    ):
        raise ValueError("无效人工事项")
    row = items[int(idx)]
    state = e["state"]
    op = e.get("operator", "").strip()
    note = e.get("note", "").strip()
    if (
        state not in ("跟进中", "已办结", "待处理")
        or not op
        or (state == "已办结" and not note)
    ):
        raise ValueError("请填写负责人，办结时需写处理结果")
    last = db.execute(
        "select revision from handling where ticket=?", (e["ticket"],)
    ).fetchone()
    rev = last[0] if last else 0
    if e.get("revision") != rev:
        raise ValueError("该事项已有更新，请刷新后重试")
    db.execute(
        "insert or replace into handling values(?,?,?,?,?,?)",
        (e["ticket"], state, op, note, e["time"], rev + 1),
    )
    engine.user, engine.task = row["成员"], row["任务"]
    engine.record("人工进度", state, note, 负责人=op, 事项编号=e["ticket"])


def topic(text):
    for label, words in [
        ("请假与补交", ("请假", "延期", "补交", "补卡")),
        ("饮食记录", ("饮食", "早餐", "晚餐", "饮水")),
        ("截止时间", ("几点", "截止", "什么时候")),
        ("材料格式", ("图片", "截图", "文档", "文件")),
        ("打卡要求", ("作业", "千字", "打卡", "提交", "字数")),
        ("群内规则", ("群规", "规则", "入群")),
    ]:
        if any(w in text for w in words):
            return label
    return "未分类"


def attachment(a, c):
    raw = a.get("url", "")
    link = None
    if isinstance(raw, str):
        try:
            url = urlsplit(raw)
            if (
                url.scheme == "https"
                and url.hostname
                and url.hostname in c.get("file_hosts", [])
                and not url.username
                and not url.password
                and not url.query
                and not url.fragment
                and "\\" not in raw
            ):
                link = raw
        except ValueError:
            pass
    return dict(
        kind=a["type"],
        read=a.get("read") is True,
        content=a.get("content", "") if a.get("read") is True else "",
        name=a.get("name"),
        url=link,
    )


class Trace:
    def __init__(self, db, local):
        self.local = local
        self.ai = dict(db.execute("select ref,outcome from message_ai"))
        self.delivered = {
            sid: dict(status=status, at=local(stamp), actor=actor, note=note)
            for sid, status, stamp, actor, note in db.execute("select * from delivery")
        }
        self.handled = {
            ticket: dict(
                state=state, owner=owner, note=note, updated=local(stamp), revision=rev
            )
            for ticket, state, owner, note, stamp, rev in db.execute(
                "select * from handling"
            )
        }
        self.cases = {
            i: dict(
                review=state,
                closed=local(closed) if closed else None,
                reviewer=reviewer,
            )
            for i, state, closed, reviewer in db.execute(
                "select id,state,closed,reviewer from faq_cases"
            )
        }
        for sid, body in db.execute("""
            select json_extract(input,'$.send_id'),json_extract(input,'$.reply')
            from events where json_extract(input,'$.type')='delivery'
            and json_extract(input,'$.status') in ('已发送','已送达')
            and json_extract(input,'$.reply') is not null order by rowid
        """):
            if sid in self.delivered:
                self.delivered[sid]["actual"] = body
        self.queue = []
        self.manual = []
        self.faq = []
        self.initial = {}
        self.answers = {}
        self.ack = {}

    def ingest(self, ref, when, result, kind):
        rows = result["日课小人"]
        for r in rows:
            if r["类别"] == "答疑":
                qid = r["答疑编号"]
                self.initial.setdefault(qid, r)
                if r["是否已回复"] and kind in ("ack", "delivery"):
                    self.ack[qid] = dict(
                        at=when, actor=r.get("回复来源"), body=r.get("实际回复")
                    )
            if r["类别"] == "答案库" and "候选编号" in r:
                self.faq.append(
                    dict(
                        id=r["候选编号"],
                        task=r["任务"],
                        question=r["提问"],
                        members=r["提问人数"],
                        messages=r["消息数"],
                        days=r["统计天数"],
                        time=when,
                        ref=ref,
                        **self.cases.get(r["候选编号"], dict(review="待核对")),
                    )
                )
        for i, r in enumerate(result["运营人员"]):
            if r["类别"] == "跟进清单":
                continue
            ticket = f"{ref}:{i}"
            self.manual.append(
                dict(
                    id=ticket,
                    ref=ref,
                    uid=r["成员"],
                    task=r["任务"],
                    kind=r["类别"],
                    time=when,
                    problem=r.get("问题", ""),
                    reason=r["原因"],
                    next=r.get("建议下一步", ""),
                    result=r["处理结果"],
                    qid=r.get("答疑编号"),
                    candidate=r.get("候选编号"),
                    **self.handled.get(ticket, dict(state="待处理", revision=0)),
                )
            )
        for m in result["抓取小人"]:
            sid = m["发送编号"]
            # 旧版本没有任务字段时，只在候选唯一时回填。
            ts = {
                r["任务"]
                for r in rows
                if r["成员"] == m["接收人"]
                and r["任务"]
                and (m["类别"] != "催办" or r["类别"] == "催办")
            }
            task = m.get("任务") or (next(iter(ts)) if len(ts) == 1 else None)
            item = dict(
                id=sid,
                ref=ref,
                uid=m["接收人"],
                task=task,
                time=when,
                kind=m["类别"],
                text=m["内容"],
                qid=m.get("答疑编号"),
                **self.delivered.get(sid, dict(status="已生成")),
            )
            self.queue.append(item)
            if item["qid"]:
                self.answers[item["qid"]] = item

    def question(self, q):
        qid = q["答疑编号"]
        first = self.initial.get(qid, q)
        reply = self.ack.get(qid, {})
        draft = self.answers.get(qid, {})
        return dict(
            ref=q["原消息引用"],
            category=topic(q["提问"]),
            basis=first["原因"],
            result=q["处理结果"],
            draft=draft.get("text"),
            sendId=draft.get("id"),
            actor=q.get("回复来源"),
            answer=q.get("实际回复"),
            repliedAt=reply.get("at"),
            receipt=draft.get("status"),
            updateRef=q.get("更新引用"),
        )
