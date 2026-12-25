"""群内的提问计数、候选队列及人工审核版本。写操作由调用者管理事务。"""

import json
from datetime import datetime, timedelta
from .rules import AnswerBank, normalize, answer

SCHEMA = """
CREATE TABLE IF NOT EXISTS faq_hits(
 task TEXT, term TEXT, ref TEXT, member TEXT, at REAL, original TEXT,
 PRIMARY KEY(task,term,ref));
CREATE INDEX IF NOT EXISTS faq_window ON faq_hits(task,term,at);
CREATE TABLE IF NOT EXISTS faq_cases(
 id INTEGER PRIMARY KEY, task TEXT, term TEXT, question TEXT,
 opened TEXT, state TEXT DEFAULT '待审核', closed TEXT, days INTEGER, reviewer TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS faq_one_open ON faq_cases(task,term) WHERE state='待审核';
CREATE TABLE IF NOT EXISTS faq_versions(
 rev INTEGER PRIMARY KEY, fid TEXT, content TEXT, at TEXT, operator TEXT, ticket INTEGER);
"""


class FAQ:
    def __init__(self, db, config):
        self.db, self.config = db, config
        rule = config.get("faq_policy", {})
        self.port = rule.get("port", 8765)
        self.days = rule.get("days", 7)
        self.people = rule.get("members", 3)
        if any(type(n) != int or n < 1 for n in (self.days, self.people)):
            raise ValueError("统计天数和人数必须是正整数")
        self.rev = -1
        db.executescript(SCHEMA)
        self.refresh()

    def refresh(self):
        rev = self.db.execute(
            "SELECT coalesce(max(rev),0) FROM faq_versions"
        ).fetchone()[0]
        if rev == self.rev:
            return
        items = {str(f["id"]): f for f in self.config["faq"]}
        for fid, raw in self.db.execute(
            "SELECT fid,content FROM faq_versions ORDER BY rev"
        ):
            items[fid] = json.loads(raw)
        self.items = items
        self.bank = AnswerBank(items.values())
        self.rev = rev

    def observe(self, task, question, member, now, ref, term=None):
        term = term or normalize(question)
        if term != normalize(question):
            # 规范问法只取既有原文。仅审核该问法，AI 不自动发布别名。
            prior = self.db.execute(
                "SELECT original FROM faq_hits WHERE task=? AND term=? ORDER BY at LIMIT 1",
                (task, term),
            ).fetchone()
            if not prior:
                term = normalize(question)
        if (
            member not in self.config["members"]
            or task not in self.config["tasks"]
            or not term
        ):
            return None
        self.db.execute(
            "INSERT OR IGNORE INTO faq_hits VALUES(?,?,?,?,?,?)",
            (task, term, ref, member, now.timestamp(), question),
        )
        start = now.timestamp() - timedelta(days=self.days).total_seconds()
        count, total = self.db.execute(
            """SELECT count(distinct member),count(*) FROM faq_hits
        WHERE task=? AND term=? AND at>? AND at<=?""",
            (task, term, start, now.timestamp()),
        ).fetchone()
        if count < self.people:
            return None
        cur = self.db.execute(
            """INSERT OR IGNORE INTO faq_cases(task,term,question,opened,days)
        VALUES(?,?,?,?,?)""",
            (
                task,
                term,
                prior[0] if term != normalize(question) else question,
                now.isoformat(),
                self.days,
            ),
        )
        if cur.rowcount:
            return dict(
                候选编号=cur.lastrowid,
                审核入口=f"http://127.0.0.1:{self.port}/#case-{cur.lastrowid}",
                提问=question,
                统计天数=self.days,
                提问人数=count,
                消息数=total,
            )

    def pending(self):
        for ticket, task, term, q, opened, days in self.db.execute(
            """SELECT id,task,term,question,opened,days
                FROM faq_cases WHERE state='待审核' ORDER BY id DESC"""
        ):

            end = datetime.fromisoformat(opened).timestamp()
            hits = self.db.execute(
                """SELECT member,original,ref FROM faq_hits
                WHERE task=? AND term=? AND at>? AND at<=? ORDER BY at""",
                (task, term, end - days * 86400, end),
            ).fetchall()
            yield ticket, task, q, opened, hits

    def review(
        self, *, rev, operator, now, ticket=None, fid=None, body="", dismiss=False
    ):
        """审核候选或更正已有答案。不能通过普通群消息调用。"""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.refresh()
            if rev != self.rev or not operator.strip():
                raise ValueError("请刷新页面并填写审核人")
            if ticket:
                case = self.db.execute(
                    "SELECT task,term,question FROM faq_cases WHERE id=? AND state='待审核'",
                    (ticket,),
                ).fetchone()
                if not case:
                    raise ValueError("该候选已经处理")
                task, term, q = case
                if task not in self.config["tasks"]:
                    raise ValueError("任务已移除")
                self.db.execute(
                    "UPDATE faq_cases SET state=?,closed=?,reviewer=? WHERE id=?",
                    (
                        "已忽略" if dismiss else "已采纳",
                        now.isoformat(),
                        operator.strip(),
                        ticket,
                    ),
                )
                if dismiss:
                    self.db.execute(
                        "DELETE FROM faq_hits WHERE task=? AND term=?", (task, term)
                    )
                    return
                matches = [
                    f
                    for f in self.items.values()
                    if f.get("task") == task and term in map(normalize, f["questions"])
                ]
                if len(matches) > 1 or any(f["approved"] for f in matches):
                    raise ValueError("已有匹配条目，请在答案库修改后忽略候选")
                # 未审核条目若有多条别名，不把未展示给审核人的别名一起发布。
                if matches and len(matches[0]["questions"]) == 1:
                    entry = matches[0]
                else:
                    new_id = f"FAQ-{ticket}"
                    if new_id in self.items:
                        raise ValueError("编号冲突")
                    entry = dict(id=new_id, task=task, questions=[q])
            elif fid in self.items and self.items[fid]["approved"] and not dismiss:
                entry = self.items[fid]
            else:
                raise ValueError("无效的审核操作")
            if not body.strip() or len(body) > 2000:
                raise ValueError("请填入 1 至 2000 字的答案")
            entry = {**entry, "approved": True, "answer": body.strip()}
            bank = AnswerBank(
                [f for f in self.items.values() if f["id"] != entry["id"]] + [entry]
            )
            if ticket and answer(q, bank, task)[2] != entry["answer"]:
                raise ValueError("问法冲突，未发布")
            self.db.execute(
                "INSERT INTO faq_versions(fid,content,at,operator,ticket) VALUES(?,?,?,?,?)",
                (
                    str(entry["id"]),
                    json.dumps(entry, ensure_ascii=False),
                    now.isoformat(),
                    operator.strip(),
                    ticket,
                ),
            )
        self.refresh()
