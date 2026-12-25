"""按群库、成员、任务及本次提交保存原件。只有明确关联的补充才拼接。"""

import json, re
from datetime import datetime
from .rules import verify

PREFIX = re.compile(
    r"^(?:再|我再|我)?(?:补充(?:一下|材料|作业)?|补交|补图|补发)(?:[：:，,\s]|$)"
)


class Uncertain(ValueError):
    pass


def when(m):
    try:
        d = datetime.fromisoformat(m["time"])
        if d.tzinfo is not None:
            return d.timestamp()
    except (KeyError, ValueError, TypeError):
        pass
    raise Uncertain("缺少有效的原始发送时间和时区")


def member(m, members):
    if m.get("sender"):
        return m["sender"]
    matches = [uid for uid, name in members.items() if name == m.get("nickname")]
    if len(matches) != 1:
        raise Uncertain("昵称缺失、重名或不在名单，不能确定成员")
    return matches[0]


def source(m):
    return {
        k: m.get(k, default)
        for k, default in [
            ("id", None),
            ("time", None),
            ("text", ""),
            ("read", False),
            ("attachments", []),
        ]
    }


def work_text(m):
    return PREFIX.sub("", m.get("text", ""), count=1).strip()


class Submissions:
    def __init__(self, db, config):
        self.db, self.c = db, config
        db.executescript("""
        CREATE TABLE IF NOT EXISTS parts(
            ref TEXT PRIMARY KEY,member TEXT,task TEXT,chain TEXT,stamp REAL,
            original TEXT,body TEXT,materials TEXT,nickname TEXT);
        CREATE INDEX IF NOT EXISTS part_owner ON parts(member,task,chain,stamp);
        CREATE TABLE IF NOT EXISTS current_submission(
            member TEXT,task TEXT,chain TEXT,PRIMARY KEY(member,task));
        """)

    def current(self, uid, task):
        row = self.db.execute(
            "SELECT chain FROM current_submission WHERE member=? AND task=?",
            (uid, task),
        ).fetchone()
        return row[0] if row else None

    def match(self, m, uid):
        quote = m.get("quote") or {}
        target = m.get("supplement_to") or quote.get("id")
        if not target:
            return None
        row = self.db.execute(
            "SELECT member,task,chain FROM parts WHERE ref=?", (target,)
        ).fetchone()
        if not row:
            if m.get("supplement_to"):
                raise Uncertain("找不到被补充的原消息")
            return None
        if (
            row[0] != uid
            or quote.get("group", m["group"]) != m["group"]
            or any(v and v != row[1] for v in (m.get("task"), quote.get("task")))
        ):
            raise Uncertain("引用消息与当前成员、群或任务不一致")
        if row[2] != self.current(uid, row[1]):
            raise Uncertain("引用的是旧版作业，请确认补充到哪一版")
        return row[1]

    def check(self, m, uid, task):
        row = self.db.execute(
            "SELECT member,task,original FROM parts WHERE ref=?", (m["id"],)
        ).fetchone()
        if not row:
            return False
        if row[:2] != (uid, task) or json.loads(row[2]) != source(m):
            raise Uncertain("相同原消息编号对应不同成员、任务或内容")
        return True

    def bundle(self, e, uid, task):
        parts = e.get("parts")
        t = self.c["tasks"].get(task)
        if not isinstance(parts, list) or not parts or not t or uid not in t["due"]:
            raise Uncertain("材料包缺少有效成员、明确任务或原始消息")
        unique = {}
        for part in parts:
            if (
                not isinstance(part, dict)
                or not part.get("id")
                or part["id"] == e["id"]
            ):
                raise Uncertain("每条原消息需要独立编号")
            if (
                part.get("group", e["group"]) != e["group"]
                or part.get("task", task) != task
                or (
                    ("sender" in part or "nickname" in part)
                    and member(part, self.c["members"]) != uid
                )
            ):
                raise Uncertain("材料包内的群、成员或任务不一致")
            if not when({"time": t["start"]}) <= when(part) <= when({"time": t["end"]}):
                raise Uncertain("包内有原消息不在任务时段")
            if part["id"] in unique and source(part) != source(unique[part["id"]]):
                raise Uncertain("包内原消息编号重复且内容冲突")
            if self.check(part, uid, task):
                if self.db.execute(
                    "SELECT chain FROM parts WHERE ref=?", (part["id"],)
                ).fetchone()[0] != self.current(uid, task):
                    raise Uncertain("材料包混入了旧版提交")
                continue
            prev = self.db.execute(
                "SELECT input FROM events WHERE id=?", (part["id"],)
            ).fetchone()
            if prev:
                old = json.loads(prev[0])
                if (
                    old["type"] != "message"
                    or member(old, self.c["members"]) != uid
                    or (old.get("task") and old["task"] != task)
                    or source(old) != source(part)
                ):
                    raise Uncertain("原消息与已登记事件冲突")
            unique[part["id"]] = part
        return sorted(unique.values(), key=when)

    def history(self, uid, task):
        rows = self.db.execute(
            """SELECT original,body,materials,nickname FROM parts
            WHERE member=? AND task=? AND chain=? ORDER BY stamp,rowid""",
            (uid, task, self.current(uid, task)),
        )
        return [
            (json.loads(raw), body, json.loads(materials), nick)
            for raw, body, materials, nick in rows
        ]

    def collect(self, uid, task, event, items, append):
        chain = self.current(uid, task) if append else None
        if chain is None:
            chain = items[0][0]["id"]
        self.db.execute(
            "INSERT OR REPLACE INTO current_submission VALUES(?,?,?)",
            (uid, task, chain),
        )
        for raw, body, materials in items:
            self.db.execute(
                "INSERT INTO parts VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    raw["id"],
                    uid,
                    task,
                    chain,
                    when(raw),
                    json.dumps(source(raw), ensure_ascii=False),
                    body,
                    json.dumps(materials, ensure_ascii=False),
                    raw.get("nickname")
                    or event.get("nickname")
                    or self.c["members"][uid],
                ),
            )
        rows = self.history(uid, task)
        timeline = [
            dict(
                原消息引用=r["id"],
                昵称=nick,
                时间=r["time"],
                文字=r["text"],
                附件=[
                    {
                        "类型": a["type"],
                        "已读取": a.get("read") is True,
                        "正文": a.get("content", ""),
                    }
                    for a in materials
                ],
            )
            for r, _, materials, nick in rows
        ]
        t = self.c["tasks"][task]
        combined = {
            "read": all(raw["read"] is True for raw, *_ in rows),
            "attachments": [a for _, _, materials, _ in rows for a in materials],
        }
        text = "\n".join(body for _, body, _, _ in rows if body)
        status, why = verify(combined, text, t)
        if (
            len(rows) > 1
            and status == "需补充材料"
            and t.get("combine_materials", True)
        ):
            # 按允许的材料类型汇总文字，保留原有无法读取的拦截。
            contents = [text] if "文字" in t["accept"] else []
            contents.extend(
                a.get("content", "")
                for a in combined["attachments"]
                if a["type"] in t["accept"]
            )
            result, _ = verify(
                {"read": True}, "\n".join(contents), {**t, "accept": ["文字"]}
            )
            if result == "已通过":
                status, why = result, "合并多条有效材料后满足字数和关键词要求"
        return status, why, timeline
