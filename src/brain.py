"""本地可解释的四类助手。输入只当作数据。"""

import re, hashlib, json
from collections import defaultdict
from datetime import datetime, timedelta, timezone, date
from processor import rules

TZ = timezone(timedelta(hours=8))


def time8(s):
    x = datetime.fromisoformat(s)
    if x.tzinfo is None:
        raise ValueError("日期需要时区，例如 +08:00")
    return x.astimezone(TZ)


def day8(s):
    return time8(s).date().isoformat()


def add(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def key(*a):
    return hashlib.sha256(
        json.dumps(a, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()[:28]


def valid(c):
    if not isinstance(c, dict):
        raise ValueError("请使用 JSON 对象")
    if type(c.get("roster_confirmed", False)) is not bool:
        raise ValueError("名单确认状态必须为布尔值")
    for k, t in [("tasks", dict), ("members", dict), ("faq", list)]:
        if not isinstance(c.get(k), t):
            raise ValueError("缺少或无法识别 " + k)
    if not all(
        k.strip() and isinstance(n, str) and n.strip() for k, n in c["members"].items()
    ):
        raise ValueError("请核对成员编号和昵称")
    if len(c["tasks"]) > 300 or len(c["members"]) > 20000:
        raise ValueError("请按期次拆分任务或名单")
    for tid, t in c["tasks"].items():
        if not isinstance(t.get("series", ""), str):
            raise ValueError("任务系列编号应为字符串")
        if (
            not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,39}", tid)
            or not isinstance(t.get("name"), str)
            or not t["name"].strip()
        ):
            raise ValueError("任务编号要以字母开头，任务名不能为空")
        if not time8(t["start"]) <= time8(t["remind"]) <= time8(t["end"]):
            raise ValueError("请核对开始、提醒和截止时间")
        if time8(t["end"]) - time8(t["start"]) > timedelta(days=366):
            raise ValueError("任务跨度不能超过一年")
        if (
            not isinstance(t["due"], list)
            or not t["due"]
            or len(set(t["due"])) != len(t["due"])
            or set(t["due"]) - c["members"].keys()
        ):
            raise ValueError("应交名单必须来自本群成员且不能重复")
        if (
            not isinstance(t["accept"], list)
            or not t["accept"]
            or set(t["accept"]) - {"文字", "图片", "文档", "转发"}
        ):
            raise ValueError("材料须为文字、图片、文档或转发")
        if (
            type(t["min_chars"]) != int
            or t["min_chars"] < 0
            or not isinstance(t["required"], list)
            or any(not isinstance(x, str) for x in t["required"])
        ):
            raise ValueError("请检查字数和关键词")
        l = t.get("leave", {})
        if l.get("auto") is True:
            time8(l["until"])
    seen = set()
    for f in c["faq"]:
        if (
            not f["id"]
            or not isinstance(f["id"], str)
            or f["id"] in seen
            or f.get("task") not in [None, *c["tasks"]]
        ):
            raise ValueError("答案编号重复或任务不存在")
        seen.add(f["id"])
        if (
            type(f["approved"]) != bool
            or not f["answer"].strip()
            or not isinstance(f["questions"], list)
            or not f["questions"]
            or any(not rules.normalize(s) for s in f["questions"])
        ):
            raise ValueError("请检查答案、问法和审核状态")
    return c


HELP = re.compile(
    "求助|卡住|搞不定|不太会|没看懂|打不开|报错|不会操作|做不出来|失败了|看不懂|没弄明白|搞不懂|无法提交|无法打开"
)
EXTRA = re.compile(
    "求助|转人工|请教|哪儿|为啥|咋办|怎样|有谁知道|能不能|行不行|有没[有]|[吗么嘛]$"
)
SUB = re.compile(
    r"^(?:(?:今日|今天|我要|我来|补|第[一二三四五六七八九十\d]+天)\s*)?#?(?:提交作业|交作业|打卡|补交|补充材料|补充[：:]|提交[：:]|补卡|作业[：:])"
)
TOPICS = {
    "作业与打卡": "打卡|作业|提交|补交|心得",
    "请假和延期": "请假|延期|截止",
    "投流与推广": "投流|推广|流量|曝光|点击|投放",
    "成交与收益": "利润|成交|出单|收入|收益|毛利|转化率",
    "商品和定价": "定价|价格|选品|上架|商品|货源",
    "账号与平台": "账号|帐号|闲鱼|平台|违规|封号",
    "资料与工具": "文档|文件|链接|教程|插件|软件|工具|脚本",
    "操作困难": HELP.pattern,
}


def chunks(text):
    parts = re.split(r"(?<=[?？。！!；;])|\n+", text)
    return [s.strip() for s in parts if s.strip()]


def subquestions(text, tasks, scope, fallback, given, faq):
    """Bind each clause to its own task, without stripping conditional prefixes."""
    items = []
    context = fallback
    blocked = False
    # Query strings are not questions. Keep a placeholder so a link cannot
    # silently disappear and turn an unreviewed context into an exact match.
    text = re.sub(r"https?://[^\s\u4e00-\u9fff，。？！]+", "[链接]", text, flags=re.I)
    for raw in chunks(text):
        part = re.sub(r"^(@[^\s，,]{1,32}[，,\s]+)+", "", raw).strip()
        tags = set(re.findall(
            r"(?<![A-Za-z0-9_-])#?([A-Za-z][A-Za-z0-9_-]*)(?![A-Za-z0-9_-])", part
        ))
        local = tags & tasks.keys()
        local.update(k for k, t in tasks.items() if t["name"] in part)
        if given:
            local.add(given)
        unknown = any(k not in tasks and (("#" + k) in part or re.fullmatch(r"D\d+", k)) for k in tags)
        if local or unknown:
            blocked = unknown or len(local) != 1 or not local <= scope
            context = None if blocked else next(iter(local))
        if context:
            part = re.sub(r"^#?" + re.escape(context) + r"(?![A-Za-z0-9_-])[\s，,：:]*", "", part)
        if not part:
            continue
        # A comma can qualify the entire question. Do not match just its suffix.
        identified = rules.QUESTION.search(part) or EXTRA.search(part) or HELP.search(part)
        if not identified and not any(
            rules.normalize(part) == rules.normalize(a)
            for f in faq if f["approved"] for a in f["questions"]
        ):
            continue
        if rules.normalize(part):
            items.append(dict(text=part, task=context, blocked=blocked))
    return items


def ordered_events(events):
    """Only resolve ties with actual reply edges. Do not pull future parents forward."""
    index = {m["原消息引用"]: m for m in events}
    seen = set()
    for m in sorted(events, key=lambda e: (e["原时间戳"], e["原消息引用"])):
        chain = []
        while m and m["原消息引用"] not in seen:
            seen.add(m["原消息引用"])
            chain.append(m)
            parent = index.get(m["回复引用"] or m["根引用"])
            if not parent or parent["原时间戳"] != m["原时间戳"]:
                break
            m = parent
        yield from reversed(chain)


def understand(events, c):
    facts = []
    parents = {}
    # Keep the precise dependency even when inference still names the same task.
    context = {}
    threads = defaultdict(dict)
    tasks = c["tasks"]
    for m in ordered_events(events):
        if m["撤回"]:
            continue
        text = m["文字"].strip()
        mid = m["原消息引用"]
        uid = m["平台成员ID"] or ""
        ts = time8(m["时间"])
        kind = m["消息类型"]
        files = m["附件"]
        fact = dict(
            ref=mid,
            rev=m["修订"],
            uid=uid,
            name=m["昵称"] or "未识别",
            at=ts.isoformat(),
            day=str(ts.date()),
            kind=kind,
            text=text,
            files=files,
            parent=m["回复引用"] or m["根引用"],
            thread=m["话题"],
            history=bool(m["历史背景"]),
            labels=[],
            questions=[],
            task=None,
            reason="",
            help=False,
            check=False,
            leave=None,
            body="",
            topics=[],
            flags=[],
            more=m.get("more", False),
        )
        facts.append(fact)
        if (
            kind in ("system", "系统消息", "pat", "10000", "10002")
            or m["发送者类型"] in ("app", "bot")
            or re.match(r"^\[(?:系统|拍一拍|系统消息)\]", text)
        ):
            fact["labels"] = ["系统"]
            continue
        if kind in (
            "merge_forward",
            "分享",
            "链接",
            "小程序",
            "卡片",
            "interactive",
            "link",
        ) or text.startswith(("[分享]", "[聊天记录]")):
            fact["labels"] = ["转发"]
            fact["flags"] = ["仅作引用，核实原作者"]
            continue
        parent = parents.get(fact["parent"])
        scope = {
            k for k, t in tasks.items() if time8(t["start"]) <= ts <= time8(t["end"])
        }
        tags = set(
            re.findall(
                r"(?<![A-Za-z0-9_-])#?([A-Za-z][A-Za-z0-9_-]{0,39})(?![A-Za-z0-9_-])",
                text,
            )
        )
        explicit = tags & tasks.keys()
        # A named but expired task still carries evidence. Never fall through
        # to the sole open task, or discard a name conflicting with an ID.
        explicit.update(k for k, t in tasks.items() if t["name"] in text)
        # Packet hints inherited from the parent must be revalidated against
        # the latest parent revision, sender, business time and topic.
        given = None if m.get("关联依据") == "同作者回复链" else m.get("任务")
        if given:
            explicit.add(given)
        unknown = m.get("关联依据") == "未知任务" or any(
            k not in tasks and ("#" + k in text or re.fullmatch(r"D\d+", k)) for k in tags
        )
        topic = threads[fact["thread"]] if fact["thread"] else {}
        anchors = {k for k, (at, _) in topic.items() if at < m["原时间戳"]}
        tid = None
        why = "未配置任务" if not tasks else "无法唯一确定任务或不在时段内"
        candidate_tasks = set()
        if not unknown:
            if explicit:
                candidate_tasks = explicit
                if len(explicit) == 1 and explicit <= scope:
                    tid = next(iter(explicit))
                    why = "任务标识"
            elif fact["parent"]:
                if parent and uid and parent["uid"] == uid and parent["task"]:
                    candidate_tasks = {parent["task"]} | anchors
                    if len(candidate_tasks) == 1 and parent["task"] in scope:
                        tid = parent["task"]
                        why = "引用任务"
            elif anchors:
                candidate_tasks = anchors
                if len(anchors) == 1 and anchors <= scope:
                    tid = next(iter(anchors))
                    why = "话题所属任务"
            elif len(scope) == 1:
                tid = next(iter(scope))
                why = "唯一开放任务"
        if candidate_tasks and not tid:
            fact["reviewTasks"] = sorted(scope & candidate_tasks)
        fact.update(task=tid, reason=why)
        if why == "引用任务":
            fact["taskContext"] = context[parent["ref"]]
        elif why == "话题所属任务":
            fact["taskContext"] = context[topic[tid][1]]
        parents[mid] = fact
        context[mid] = dict(ref=mid, revision=fact["rev"], seq=m.get("序号"), event=m.get("投递编号"))
        if "taskContext" in fact:
            # A fixed-size lineage digest avoids recursively embedding long reply chains.
            context[mid]["upstream"] = key(fact["taskContext"])
        if tid and fact["thread"] and explicit:
            topic.setdefault(tid, (m["原时间戳"], mid))
        normalized = re.sub(r"^(@[^\s，,]{1,32}[，,\s]+)+", "", text)
        normalized = re.sub(
            r"https?://[^\s\u4e00-\u9fff，。？！]+", "", normalized, flags=re.I
        )
        # Keep a submission marker visible even if the task is disputed.
        # The original text and the unresolved task are retained for review.
        if not tid and (unknown or explicit):
            normalized = re.sub(
                r"^(?:#?[A-Za-z][A-Za-z0-9_-]*[\s,，:：]+)+(?=#提交|打卡|补交|补充[:：])",
                "", normalized,
            )
        if tid:
            normalized = re.sub(
                r"(?<![A-Za-z0-9_-])#?" + re.escape(tid) + r"(?![A-Za-z0-9_-])",
                "",
                normalized,
            ).strip(" ：:，,")
        normalized = re.sub(
            r"^(?:#提交|#补充|补卡|补充材料|提交[：:]|作业[：:]|补充[：:])",
            "打卡：",
            normalized,
        )
        normalized = re.sub(
            r"^((?:今天|今日)?打卡|补交)(?=[^\s，,:：?？])", r"\1：", normalized
        )
        intents = rules.split({"text": normalized})
        meta = subquestions(text, tasks, scope, None if explicit or unknown else tid, given, c["faq"])
        if not tid and (unknown or fact["parent"] or anchors or explicit):
            for part in meta:
                if not part["task"]:
                    part["blocked"] = True
        asks = [a["text"] for a in meta]
        fact["questionMeta"] = meta
        help_ = bool(HELP.search(text))
        leave = intents.get("请假")
        if leave is None and not asks:
            match = re.match(
                r"^(?:我|今天|今日|老师[，,]?)?(.{0,40}?)申请请假(.*)$", normalized
            )
            if match:
                leave = "".join(match.groups())
        material = any(a["类型"] in ("图片", "文件", "文档", "转发") for a in files)
        unread = any(
            not a["已读取"] or not a.get("正文","").strip() or a.get("需复核")
            for a in files if a["类型"] in ("图片","文件","文档","转发")
        )
        follow = bool(parent and uid and tid and parent["uid"] == uid and parent["check"]
                      and parent["task"] == tid and not parent["flags"])
        supplement = bool(m.get("supplement") or re.search(
            r"(?:^|\s)(?:#补充|补充[：:]|补充材料|补交)", text
        ))
        needs_parent = bool(fact["parent"] and (supplement or (material and not asks and not normalized)))
        conflict = needs_parent and not follow
        checked = m.get("关联依据") == "已核对的材料编号" and m.get("可合并") is True
        check = not conflict and not unread and (
            "打卡" in intents
            or m.get("submission") is True
            or bool(m.get("supplement") and follow)
            or bool(SUB.match(normalized) and not asks)
            or bool(not asks and (checked or (material and (explicit or follow))))
        )
        body = intents.get(
            "打卡", normalized if check and kind not in ("image", "file") else ""
        )
        if kind in ("image", "file") and not SUB.search(normalized):
            body = ""
        if normalized in ("打卡", "补交", "提交作业", "交作业"):
            body = ""
        labels = [
            k
            for k, v in [
                ("提问", asks),
                ("求助", help_),
                ("请假", leave is not None),
                (
                    "补交"
                    if "补交" in text or follow or m.get("supplement")
                    else "打卡",
                    check,
                ),
            ]
            if v
        ]
        if conflict or (material and (not labels or unread)):
            labels.append("材料")
        flags = []
        if not tid and (check or leave is not None or unknown or conflict or material):
            flags.append(why)
        if conflict:
            flags.append("补交引用与本人任务不一致或原件无法确认")
        if (check or leave is not None) and tid and uid not in tasks[tid]["due"]:
            flags.append("成员未在应交名单内")
        if not uid:
            flags.append("缺稳定成员编号")
        if kind == "ocr" or m.get("read") is False or str(m.get("时间依据","")).startswith("手动粘贴"):
            flags.append("需核对原消息")
        if unread:
            flags.append("材料需核验")
        fact.update(
            labels=labels or ["聊天"],
            questions=asks,
            help=help_,
            check=check,
            leave=leave,
            body=body,
            flags=flags,
            topics=[k for k, p in TOPICS.items() if re.search(p, text)],
        )
    return facts


def answer_all(facts, c, actions, config_version=None):
    bank = rules.AnswerBank(c["faq"])
    out = []
    replies = defaultdict(list)
    for m in facts:
        if (
            m["parent"]
            and m["uid"]
            and m["kind"] in ("text", "post")
            and m["labels"] not in (["转发"], ["系统"])
            and len(rules.normalize(m["text"])) >= 4
            and not m["questions"]
            and not m["check"]
            and m["leave"] is None
        ):
            replies[m["parent"]].append(m)
    for x in facts:
        for i, q in enumerate(x["questions"]):
            meta = x["questionMeta"][i]
            task = meta["task"]
            audit = {}
            if "转人工" in x["text"]:
                state, basis, draft = "待人工", "对方要求转人工", None
            elif "需核对原消息" in x["flags"]:
                state, basis, draft = "待人工", "需先核对采集文字", None
            elif meta["blocked"]:
                state, basis, draft = "待人工", "任务冲突、未配置或已过期", None
            else:
                state, basis, draft = rules.answer(q, bank, task, audit=audit)
            evidence = None
            if "entry" in audit:
                f = audit["entry"]
                evidence = dict(entryId=f["id"], alias=audit["alias"], scope=f.get("task"),
                                configVersion=config_version, entryDigest=key(f))
            ticket = key(x["ref"], x["rev"], i, q, task, meta["blocked"])
            a = actions.get(ticket, {})
            direct = [
                dict(ref=m["ref"], at=m["at"], name=m["name"], text=m["text"][:400])
                for m in replies[x["ref"]]
                if x["uid"] and len(x["questions"]) == 1
                and m["uid"] != x["uid"]
                and 0 <= (time8(m["at"]) - time8(x["at"])).total_seconds() < 172800
            ][:4]
            out.append(
                dict(
                    id=ticket,
                    ref=x["ref"],
                    uid=x["uid"],
                    name=x["name"],
                    day=x["day"],
                    at=x["at"],
                    task=task,
                    questionIndex=i + 1,
                    configVersion=config_version,
                    evidence=evidence,
                    near=audit.get("near", []),
                    text=q,
                    direct=direct,
                    history=x["history"],
                    state=state,
                    basis=basis,
                    draft=draft,
                    term=rules.normalize(q),
                    result=a.get("state", "未处理"),
                    note=a.get("note", ""),
                    next={
                        "待人工": "核对原话后补充答案或跟进",
                        "需追问": "先确认具体任务与卡点",
                        "已拟答": "核对依据后由人工答复",
                    }[state],
                )
            )
    return out


def candidates(qs, day):
    buckets = defaultdict(list)
    for q in qs:
        if (
            add(day, -6) <= q["day"] <= day
            and q["uid"]
            and q["term"]
            and q["state"] == "待人工"
            and q["basis"] == "没有唯一可信的已审核答案"
        ):
            buckets[q["task"], q["term"]].append(q)
    return [
        dict(
            question=v[0]["text"],
            task=k[0],
            people=len({x["uid"] for x in v}),
            count=len(v),
            refs=[x["ref"] for x in v],
        )
        for k, v in buckets.items()
        if len({x["uid"] for x in v}) >= 3
    ]


def health(st, now):
    if st.get("来源") != "飞书":
        return "此来源无法证明群消息完整"
    if (
        not st.get("本轮分页完成")
        or st.get("受限话题")
        or st.get("同步状态") != "近期已同步"
        or not st.get("同步至")
    ):
        return "同步未完成、话题受限或数据过期"
    if not -60 <= (now - time8(st["同步至"])).total_seconds() <= 120:
        return "最近完整同步已过期"
    return ""
