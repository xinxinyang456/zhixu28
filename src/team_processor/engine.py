import json, sqlite3
from . import trace_data
from datetime import datetime, timedelta
from .rules import split, answer, verify
from .faq import FAQ
from .support import snapshot
from .submission_context import Submissions, Uncertain, member, PREFIX, work_text
from .ai_bridge import AI
from .rules import normalize


def dt(value):
    t = datetime.fromisoformat(value)
    if t.tzinfo is None:
        raise ValueError("时间必须带时区")
    return t


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True)


class Engine:
    """每库一个群。事件、状态与输出原子提交，重复事件不产生新输出。"""

    def __init__(self, config, path=":memory:"):
        self.c = config
        for t in config["tasks"].values():
            if (
                not dt(t["start"]) <= dt(t["remind"]) <= dt(t["end"])
                or not set(t["due"]) <= config["members"].keys()
            ):
                raise ValueError("任务时间或名单错误")
        self.db = sqlite3.connect(path, timeout=10)
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS events(id TEXT PRIMARY KEY, input TEXT, output TEXT);
        CREATE TABLE IF NOT EXISTS export_queue(ref TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS status(task TEXT, member TEXT, kind TEXT, result TEXT, ref TEXT,
          PRIMARY KEY(task,member,kind));
        CREATE TABLE IF NOT EXISTS questions(id TEXT PRIMARY KEY, record TEXT);
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT);
        """)
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO meta VALUES('group',?)", (config["group"],)
            )
            if (
                self.db.execute("SELECT v FROM meta WHERE k='group'").fetchone()[0]
                != config["group"]
            ):
                raise ValueError("数据库属于其他群")

        self.db.executescript(trace_data.SCHEMA)
        self.faq = FAQ(self.db, config)

        self.submissions = Submissions(self.db, config)
        self.ai = AI(self.db, path, config["group"])

    def resolve_task(self, m):
        task = m.get("task")
        quote = m.get("quote") or {}
        if not task and quote.get("group", m["group"]) == m["group"]:
            task = quote.get("task")
        if not task:
            active = [
                k
                for k, t in self.c["tasks"].items()
                if dt(t["start"]) <= self.now <= dt(t["end"]) and self.user in t["due"]
            ]
            if len(active) == 1:
                task = active[0]
        return task

    def prepare(self, e):
        self.user = member(e, self.c["members"])
        self.append = False
        self.parts = None
        self.context_error = None
        self.skip = False
        self.message_input = {**e, "_prior": []}
        if e["type"] == "bundle":
            self.parts = self.submissions.bundle(e, self.user, self.task)
            if not self.parts:
                self.skip = True
                return
            self.append = True
            self.now = dt(self.parts[-1]["time"])
            self.message_input = {
                **e,
                "text": "\n".join(work_text(p) for p in self.parts),
                "submission": True,
                "read": all(p.get("read") is True for p in self.parts),
                "attachments": [
                    a for p in self.parts for a in p.get("attachments", [])
                ],
            }
        else:
            parsed = split(e)
            explicit = bool(PREFIX.match(e.get("text", "")))
            extra = (
                split({**e, "text": work_text(e), "submission": True})["打卡"]
                if explicit
                else ""
            )
            flag = (
                e.get("supplement") is True
                or bool(e.get("supplement_to"))
                or (explicit and (extra or not parsed.get("答疑")))
            )
            linked = None
            if (
                flag
                or e.get("attachments")
                or (
                    not parsed
                    and normalize(e.get("text", ""))
                    not in {"谢谢", "好的", "收到", "谢谢老师", "好"}
                )
            ):
                linked = self.submissions.match(e, self.user)
            self.task = linked or self.resolve_task(e)
            if not self.task and e.get("attachments") and not parsed:
                raise Uncertain("单独附件没有明确任务，请确认材料归属")
            if self.submissions.check(e, self.user, self.task):
                self.skip = True
                return
            pending = self.db.execute(
                """SELECT result FROM status WHERE member=? AND task=? AND kind='打卡'""",
                (self.user, self.task),
            ).fetchone()
            attachment = (
                bool(e.get("attachments"))
                and pending in [("需补充材料",), ("待核验",), ("已收到",)]
                and (not parsed or e.get("submission") is True)
            )
            if pending == ("已收到",) and (
                e.get("submission") is True or (e.get("more") is True and not parsed)
            ):
                flag = True
            if e.get("more") is True:
                self.message_input["submission"] = True
            if flag or linked or attachment:
                self.append = True
                self.message_input = {**e, "text": work_text(e), "submission": True}
        if self.append and not self.task:
            raise Uncertain("有多项任务或找不到适用任务，无法判断补充到哪里")
        if self.append and self.task:
            prior = self.submissions.history(self.user, self.task)
            self.message_input = {
                **self.message_input,
                "_prior": [
                    {
                        "text": text,
                        "materials": [
                            a.get("content", "") for a in mats if a.get("read") is True
                        ],
                    }
                    for _, text, mats, _ in prior
                ],
            }

    def run(self, e, *, enqueue=False):
        self.e = e
        self.now = dt(e["time"])
        self.user = e.get("sender")
        self.task = e.get("task")
        if e["group"] != self.c["group"]:
            raise ValueError("群不匹配")
        self.analysis = None
        self.context_error = None
        self.skip = False
        if (
            e["type"] in ("message", "bundle")
            and not self.db.execute(
                "SELECT 1 FROM events WHERE id=?", (e["id"],)
            ).fetchone()
        ):
            try:
                self.prepare(e)
                if not self.skip and self.user in self.c["members"]:
                    self.faq.refresh()
                    self.analysis = self.ai.analyze(
                        self.message_input,
                        self.task,
                        self.c["tasks"].get(self.task),
                        self.faq,
                    )
            except Uncertain as exc:
                self.context_error = str(exc)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            old = self.db.execute(
                "SELECT input FROM events WHERE id=?", (e["id"],)
            ).fetchone()
            if old:
                if old[0] != dump(e):
                    raise ValueError("事件编号冲突")
                return {"抓取小人": [], "日课小人": [], "运营人员": []}
            self.out = {"抓取小人": [], "日课小人": [], "运营人员": []}
            actions = {
                "message": self.message,
                "bundle": self.message,
                "tick": self.tick,
                "followup": self.followup,
                "sync": self.sync,
                "ack": self.feedback,
                "delivery": lambda: trace_data.delivery(self),
                "handling": lambda: trace_data.handle(self),
                "resolve": self.feedback,
                "import": self.seed,
            }
            if self.context_error:
                self.manual(
                    self.record(
                        "材料归属",
                        "待核验",
                        self.context_error,
                        昵称=e.get("nickname") or self.c["members"].get(self.user),
                    ),
                    "核对原始成员编号、任务和发送时间，再以新事件提交",
                )
                if self.user in self.c["members"]:
                    if not self.task:
                        self.hold("打卡")
                    elif self.user in self.c["tasks"].get(self.task, {}).get("due", []):
                        self.db.execute(
                            "INSERT OR IGNORE INTO status VALUES(?,?,?,?,?)",
                            (self.task, self.user, "打卡", "待核验", e["id"]),
                        )
            elif not self.skip:
                actions[e["type"]]()
            if e["type"] in ("message", "bundle"):
                outcome = (
                    "未调用"
                    if self.analysis is None
                    else self.analysis.get("error", "成功")
                )
                self.db.execute(
                    "insert into message_ai values(?,?)", (e["id"], outcome)
                )
            self.db.execute(
                "INSERT INTO events VALUES(?,?,?)", (e["id"], dump(e), dump(self.out))
            )
            if enqueue:
                self.db.execute("INSERT INTO export_queue VALUES(?)", (e["id"],))
            return self.out

    def record(self, kind, status, why, **fields):
        row = dict(
            群=self.c["group"],
            成员=self.user,
            任务=self.task,
            类别=kind,
            处理结果=status,
            原因=why,
            原消息引用=self.e["id"],
            时间=self.e["time"],
            **fields,
        )
        self.out["日课小人"].append(row)
        return row

    def send(self, body, kind, **fields):
        self.out["抓取小人"].append(
            dict(
                会话=self.c["group"],
                任务=self.task,
                接收人=self.user,
                内容=body,
                类别=kind,
                引用=self.e["id"],
                发送编号=f"{self.e['id']}:{len(self.out['抓取小人'])}",
                **fields,
            )
        )

    def manual(self, row, next_step):
        item = {
            **row,
            "问题": row.get("提问") or self.e.get("text") or row["类别"],
            "建议下一步": next_step,
        }
        self.out["运营人员"].append(item)
        self.out["日课小人"].append(
            {**item, "类别": "人工事项", "来源类别": row["类别"]}
        )

    def save(self, kind, result):
        self.db.execute(
            """INSERT INTO status VALUES(?,?,?,?,?)
          ON CONFLICT(task,member,kind) DO UPDATE SET result=excluded.result,ref=excluded.ref
          WHERE status.result NOT IN ('已通过','已准假')""",
            (self.task, self.user, kind, result, self.e["id"]),
        )

    def seed(self):
        if self.user not in self.c["tasks"][self.task]["due"]:
            raise ValueError("不在应交名单")
        kind, result = self.e["kind"], self.e["result"]
        if kind == "答疑":
            row = self.record(
                kind,
                result,
                "历史记录",
                答疑编号=self.e["qid"],
                提问=self.e["question"],
                是否已回复=self.e["replied"],
                是否已解决=self.e["resolved"],
            )
            self.db.execute(
                "INSERT INTO questions VALUES(?,?)", (self.e["qid"], dump(row))
            )
        else:
            valid = {
                "打卡": ["已拒绝", "已收到", "待核验", "需补充材料", "已通过"],
                "请假": ["已准假", "待审批", "已拒绝"],
            }
            if result not in valid[kind]:
                raise ValueError("历史状态无效")
            self.db.execute(
                "INSERT OR REPLACE INTO status VALUES(?,?,?,?,?)",
                (self.task, self.user, kind, result, self.e["id"]),
            )
            self.record(kind, result, self.e.get("reason", "历史记录或人工更新"))

    def feedback(self, q=None, actor=None):
        q = q or self.e["qid"]
        data = self.db.execute(
            "SELECT record FROM questions WHERE id=?", (q,)
        ).fetchone()
        if not data:
            raise ValueError("未知答疑编号")
        row = json.loads(data[0])
        if self.e["type"] in ("ack", "delivery"):
            row["是否已回复"] = True
            by = actor or self.e.get("by")
            if by not in (None, "AI", "规则", "人工"):
                raise ValueError("未知回复来源")
            if by:
                row["回复来源"] = by
            if self.e.get("reply"):
                row["实际回复"] = self.e["reply"]
        else:
            row["是否已解决"] = self.e["resolved"]
        row.update(
            时间=self.e["time"],
            更新引用=self.e["id"],
            处理结果=(
                "已解决"
                if row["是否已解决"]
                else ("已回复" if row["是否已回复"] else "未解决")
            ),
            原因=self.e["type"],
        )
        self.db.execute("UPDATE questions SET record=? WHERE id=?", (dump(row), q))
        self.out["日课小人"].append(row)

    def hold(self, kind):
        if self.user in self.c["members"]:
            for key, task in self.c["tasks"].items():
                if self.user in task["due"] and dt(task["start"]) <= self.now <= dt(
                    task["end"]
                ):
                    self.db.execute(
                        "INSERT OR IGNORE INTO status VALUES(?,?,?,?,?)",
                        (key, self.user, kind, "待核验", self.e["id"]),
                    )

    def message(self):
        m = self.message_input
        intents = split(m)
        tasks = self.c["tasks"]
        if not self.user:
            raise ValueError("缺发送者")
        t = tasks.get(self.task)
        ai = self.analysis or {}
        if "error" in ai:
            self.record("AI", "已回退普通模式", ai["error"])
        features = ai.get("features", [])
        suggestions = ai.get("questions", {})
        data = ai.get("data", {})
        ai_leave = False
        if "intent" in features:
            existing = intents.get("答疑", [])
            for raw, _, _ in suggestions.values():
                if not any(
                    normalize(raw) in normalize(q) or normalize(q) in normalize(raw)
                    for q in existing
                ):
                    intents.setdefault("答疑", []).append(raw)
            if data["submission"]:
                intents.setdefault("打卡", m.get("text", ""))
            if data["leave"] and "请假" not in intents:
                ai_leave = True
                intents["请假"] = ""
        idx = ai.get("image_index")
        if (
            idx is not None
            and data.get("ocr")
            and not m["attachments"][idx].get("content")
        ):
            attachments = list(m["attachments"])
            attachments[idx] = {**attachments[idx], "content": data["ocr"]}
            m = {**m, "attachments": attachments}
        if not intents:
            if m.get("read") is not True:
                self.manual(
                    self.record("消息", "待核验", "无法确认原文"),
                    "重新抓取原件并确认意图",
                )
                self.hold("打卡")
            else:
                self.record("聊天", "无需处理", "未命中业务规则")
            return
        if "答疑" in intents:
            self.faq.refresh()
        for i, q in enumerate(intents.get("答疑", [])):
            qid = f"{m['id']}/q{i+1}"
            if m.get("read") is not True:
                status, why, body = "待人工", "原文未读全", None
            elif not t and not any(
                f.get("task") is None and f["approved"] for f in self.faq.items.values()
            ):
                status, why, body = "需追问", "任务不明确", "请说明你问的是哪项任务。"
            else:
                status, why, body = answer(q, self.faq.bank, self.task if t else None)
            _, fid, term = suggestions.get(normalize(q), (None, None, None))
            if (
                fid
                and self.faq.rev == ai.get("revision")
                and status == "待人工"
                and why == "没有唯一可信的已审核答案"
            ):
                approved = self.faq.items.get(fid)
                if (
                    approved
                    and approved["approved"]
                    and approved.get("task") in (None, self.task if t else None)
                ):
                    status, why, body = (
                        "已拟答",
                        fid + " · AI 语义匹配",
                        approved["answer"],
                    )
            row = self.record(
                "答疑",
                status,
                why,
                答疑编号=qid,
                提问=q,
                是否已回复=False,
                是否已解决=False,
            )
            self.db.execute("INSERT INTO questions VALUES(?,?)", (qid, dump(row)))
            if body:
                self.send(body, status, 答疑编号=qid)
            else:
                self.manual(row, "核对原文和运营规则后答复")
                if status == "待人工" and m.get("read") is True and t:
                    candidate = self.faq.observe(
                        self.task, q, self.user, self.now, m["id"], term
                    )
                    if candidate:
                        desc = f"近{self.faq.days}天有{candidate['提问人数']}名成员提问，达到常见问题门槛"
                        self.manual(
                            self.record("答案库", "待审核", desc, **candidate),
                            f"在答案库审核页打开候选 #{candidate['候选编号']}，填写标准答案或忽略",
                        )
        for kind in ("打卡", "请假"):
            if kind not in intents:
                continue
            if (
                not t
                or self.user not in t["due"]
                or not dt(t["start"]) <= self.now <= dt(t["end"])
            ):
                row = self.record(kind, "待核验", "成员、任务或提交时段无法确认")
                self.manual(row, "核对名单、任务编号和时间")
                self.send("请补充成员和任务编号，方便核实。", "追问")
                self.hold(kind)
                continue
            if kind == "打卡":
                receipt = self.record(kind, "已收到", "成员及任务已确认")
                self.save(kind, "已收到")
                if self.parts:
                    items = []
                    offset = 0
                    for p in self.parts:
                        body = split({**p, "text": work_text(p), "submission": True})[
                            "打卡"
                        ]
                        end = offset + len(p.get("attachments", []))
                        items.append((p, body, m["attachments"][offset:end]))
                        offset = end
                else:
                    items = [(self.e, intents[kind], m.get("attachments", []))]
                status, why, timeline = self.submissions.collect(
                    self.user, self.task, self.e, items, self.append
                )
                if self.e.get("more") is True:
                    receipt.update(
                        材料明细=timeline,
                        昵称=timeline[-1]["昵称"],
                        原因="已保存，等待后续材料",
                    )
                    continue
                if self.append and len(timeline) > 1:
                    why = f"已合并 {len(timeline)} 条消息。" + why
                if (
                    status == "已通过"
                    and "work" in features
                    and data["work"] == "review"
                ):
                    status, why = "待核验", "AI 提示作业内容需人工复核"
            else:
                rule = t["leave"]
                if (
                    ai_leave
                    or m.get("read") is not True
                    or any(
                        x in m.get("text", "")
                        for x in (
                            "明天",
                            "后天",
                            "昨天",
                            "下周",
                            "取消",
                            "撤销",
                            "多天",
                            "两天",
                        )
                    )
                    or not rule["auto"]
                    or self.now > dt(rule["until"])
                ):
                    status, why = "待审批", "请假内容、时间或审批权限需人工确认"
                elif rule["reason_required"] and not intents[kind]:
                    status, why = "需补充材料", "请补充请假原因"
                else:
                    status, why = "已准假", "符合自动准假规则"
            self.save(kind, status)
            row = self.record(kind, status, why)
            if kind == "打卡" and (self.append or self.e.get("nickname")):
                row.update(材料明细=timeline, 昵称=timeline[-1]["昵称"])
            if status in ("待核验", "待审批"):
                self.manual(row, "复核原件和规则，再更新结果")
            self.send(
                f"{t['name']} · {kind}{status}。{why}",
                "补交提醒" if status == "需补充材料" else kind,
            )

    def followup(self):
        report = snapshot(self.submissions, self.c, self.now, self.task)
        item = self.record(
            "跟进清单",
            "已生成" if report["同步有效"] else "暂无法确认",
            report["说明"],
            **{k: v for k, v in report.items() if k != "群"},
        )
        self.out["运营人员"].append(item.copy())

    def sync(self):
        if (
            self.e["complete"] is True
            and self.db.execute("select 1 from meta where k='exchange_busy'").fetchone()
        ):
            raise ValueError("交接文件处理中或有错误，暂不能确认同步完整")
        observed = self.now.isoformat()
        self.db.execute(
            "INSERT OR REPLACE INTO meta VALUES('sync',?)",
            (observed if self.e["complete"] is True else "",),
        )
        if self.e["complete"] is True:
            self.db.execute("DELETE FROM meta WHERE k LIKE 'pause/%'")

    def tick(self):
        sync = self.db.execute(
            "SELECT v FROM meta WHERE k='sync' AND NOT EXISTS (SELECT 1 FROM meta WHERE k='exchange_busy')"
        ).fetchone()
        for self.task, t in self.c["tasks"].items():
            self.user = None
            if not dt(t["remind"]) <= self.now <= dt(t["end"]):
                continue
            if (
                not sync
                or not sync[0]
                or not timedelta(0)
                <= self.now - dt(sync[0])
                <= timedelta(minutes=self.c.get("sync_minutes", 15))
            ):
                added = self.db.execute(
                    "INSERT OR IGNORE INTO meta VALUES(?,?)",
                    ("pause/" + self.task, self.e["id"]),
                )
                if not added.rowcount:
                    continue
                self.manual(
                    self.record("催办", "暂无法确认", "同步未完成，暂停催办"),
                    "确认同步完成后重新筛选",
                )
                continue
            blocked = set()
            for uid, kind, result, ref in self.db.execute(
                "SELECT member,kind,result,ref FROM status WHERE task=?", (self.task,)
            ):
                if (
                    kind == "打卡"
                    and result == "已收到"
                    and self.submissions.current(uid, self.task)
                ):
                    added = self.db.execute(
                        "INSERT OR IGNORE INTO meta VALUES(?,?)",
                        ("incomplete/" + ref, self.e["id"]),
                    )
                    if added.rowcount:
                        self.user = uid
                        self.manual(
                            self.record(
                                "材料归属",
                                "待核验",
                                "已收到部分材料，尚未收到结束标记",
                                最后材料引用=ref,
                            ),
                            "核实是否已交齐，补齐后重新核验",
                        )
                if result != "已拒绝":
                    blocked.add(uid)
            for self.user in dict.fromkeys(t["due"]):
                if self.user in blocked:
                    continue
                self.send(f"请在 {t['end'][11:16]} 前提交{t['name']}。", "催办")
                self.record("催办", "已生成", "名单内未交、未请假且未提醒")
                self.save("催办", "已生成")
