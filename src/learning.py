"""任务进度、求助跟进与按日回放。"""

from collections import defaultdict, Counter
from brain import time8, day8, add, health, candidates, key
from processor.rules import verify


def review_key(task, uid, definition, binding, after=None):
    base = key("learning-review-v2", task, uid, definition, binding)
    return base if after is None else key("learning-renewed-v1", base, after)


def progress(facts, c, st, now, day, actions, resolved):
    tasks = c["tasks"]
    active = {
        i: t
        for i, t in tasks.items()
        if day8(t["start"]) <= day <= day8(t["end"]) and time8(t["start"]) <= now
    }
    stop = health(st, now)
    if day != str(now.date()):
        stop = "历史或未来日期仅供核对"
    if not tasks:
        stop = "未配置真实任务和应交名单"
    elif not active:
        stop = "当天没有已开始的任务"
    entries = defaultdict(list)
    uncertain = defaultdict(list)
    risks = []
    rows = []
    stats = []
    for x in facts:
        if x["day"] > day or time8(x["at"]) > now:
            continue
        uid = x["uid"]
        tid = x["task"]
        if x["help"] and x["day"] == day and x["ref"] not in resolved:
            risks.append(
                dict(
                    name=x["name"],
                    uid=uid,
                    task=tid,
                    reason="主动求助",
                    evidence=x["text"][:140],
                    ref=x["ref"],
                    at=x["at"],
                    next="先定位卡点，核实是否已解决",
                )
            )
        if not (x["check"] or x["leave"] is not None or "材料" in x["labels"]):
            continue
        if tid and uid in tasks[tid]["due"] and (x["check"] or x["leave"] is not None):
            entries[tid, uid].append(x)
        else:
            for k, t in active.items():
                if k in x.get("reviewTasks",active) and time8(t["start"]) <= time8(x["at"]) <= time8(t["end"]) and (
                    not tid or k == tid
                ):
                    uncertain[k, uid].append(x)
    for k, t in sorted(active.items(), key=lambda p: p[1]["start"]):
        start = time8(t["start"])
        end = time8(t["end"])
        remind = time8(t["remind"])
        gate = stop
        if not gate and (st.get("接入于") is None or time8(st["接入于"]) > start):
            gate = "接入时间晚于任务开始，历史仅供回放"
        if not gate and time8(st["同步至"]) < remind:
            gate = "等待覆盖提醒时点的完整同步"
        if not gate and now >= end and time8(st["同步至"]) < end:
            gate = "最近一次同步尚未覆盖截止时间"
        closed = (
            key(k, t) in st.get("已核对任务", set())
            and end <= now
            and day == day8(t["end"])
            and not health(st, now)
            and time8(st["同步至"]) >= end
        )
        if closed:
            gate = ""
        roster_pending = (
            st.get("协议版本") == "2.0" and c.get("roster_confirmed") is not True
        )
        if roster_pending:
            gate = "应交名单尚未确认完整"
        if uncertain[k, ""]:
            gate = "存在无法确认身份的材料或请假"
        sample = []
        for uid in t["due"]:
            items = entries[k, uid]
            subs = [v for v in items if v["check"]]
            leaves = [v for v in items if v["leave"] is not None]
            unknown = uncertain[k, uid]
            refs = [v["ref"] for v in items + unknown]
            blocks = [reason for x in subs for reason in x["flags"]]
            leave = ""
            msg = ""
            draft = ""
            state = ""
            basis = ""
            if leaves:
                policy = t.get("leave", {})
                x = leaves[-1]
                reason = x["leave"].strip()
                ok = (
                    policy.get("auto") is True
                    and (not policy.get("reason_required", True) or bool(reason))
                    and time8(x["at"]) <= time8(policy["until"])
                    and not x["flags"]
                    and not any(
                        w in x["text"]
                        for w in (
                            "明天",
                            "取消",
                            "撤销",
                            "后天",
                            "昨天",
                            "代请",
                            "多天",
                        )
                    )
                )
                leave = "已准假" if ok else "待审批"
            if subs:
                files = [
                    {
                        "type": "文档" if a["类型"] == "文件" else a["类型"],
                        "content": a.get("正文", ""),
                        "read": a["已读取"],
                    }
                    for x in subs
                    for a in x["files"]
                ]
                state, basis = verify(
                    {"read": True, "attachments": files},
                    "\n".join(x["body"] for x in subs),
                    t,
                )
                if (
                    state == "需补充材料"
                    and len(subs) > 1
                    and t.get("combine_materials", True)
                ):
                    parts = [x["body"] for x in subs if "文字" in t["accept"]]
                    parts.extend(
                        a["content"] for a in files if a["type"] in t["accept"]
                    )
                    merged, _ = verify(
                        {"read": True}, "\n".join(parts), {**t, "accept": ["文字"]}
                    )
                    if merged == "已通过":
                        state, basis = merged, "多条材料合并后达到字数和关键词要求"
                if blocks:
                    state, basis = "待核验", "、".join(dict.fromkeys(blocks))
                elif subs[-1]["more"] and state != "已通过":
                    state, basis = "待核验", "对方标注还有后续材料"
                if leaves:
                    state, basis, leave = (
                        "待核验",
                        "同时有请假与提交，请核对适用范围",
                        "待审批",
                    )
            elif leave:
                state, basis = (
                    leave,
                    "符合任务的准假规则"
                    if leave == "已准假"
                    else "请核对请假时间、原因和范围",
                )
            if unknown:
                state, basis = "待核验", "有疑似材料或任务归属不清"
            if roster_pending and refs:
                state, basis, leave = "待核验", gate, "待审批" if leaves else ""
            if not state:
                if gate:
                    state, basis = "暂不判断", gate
                elif now < remind:
                    state, basis = "待提交", "未到提醒时间"
                elif now < end:
                    state, basis = "待提交", "已到提醒时点，尚未截止"
                    if day == str(now.date()):
                        draft = (
                            "你好，"
                            + t["name"]
                            + " 还没看到你的提交。请在 "
                            + end.strftime("%m月%d日 %H:%M")
                            + " 前提交，有困难可以告诉我。"
                        )
                elif closed:
                    state, basis = "未交", "截至任务截止时间，完整同步范围内未见提交或请假"
                else:
                    state, basis = "暂不判断", "等待核对截止覆盖"
            # A still-current message can lose its assignment after another event.
            # Never reuse a legacy approval that cannot prove the same evidence class.
            binding = [
                dict(ref=x["ref"], revision=x["rev"], assigned=assigned,
                     task=x["task"], reason=x["reason"], context=x.get("taskContext"),
                     candidates=x.get("reviewTasks"), flags=x["flags"],
                     submission=x["check"], leave=x["leave"] is not None)
                for assigned, group in ((True, items), (False, unknown)) for x in group
            ]
            base = review_key(k, uid, t, binding)
            after = st.get("失效审核", {}).get(base)
            review_id = base if after is None else review_key(k, uid, t, binding, after)
            review = actions.get(review_id, {})
            if refs and not roster_pending and review.get("state") in (
                "已通过",
                "需补充材料",
                "已准假",
                "待核验",
            ):
                state = review["state"]
                basis = "人工复核 · " + review["note"]
                leave = "已准假" if state == "已准假" else ""
            msg = {
                "已通过": "无须跟进",
                "已准假": "本任务免交",
                "需补充材料": t.get("help_prompt") or "说明缺少的材料，协助补交",
                "待核验": "核对原件或任务归属",
                "待审批": "先核对请假申请",
                "未交": "确认最新进度后再联系",
                "暂不判断": "先补齐配置或同步依据",
                "待提交": "等待提交",
            }.get(state, "核实进度")
            reason = st.get("旧审原因", {}).get(after)
            missing = st.get("缺少依据")
            if not reason and after is None and missing and refs:
                # The 06 ID is only a candidate link. It can never authorize a decision.
                legacy = key(k, uid, [(x["ref"], x["rev"]) for x in items + unknown], t)
                if legacy in missing:
                    reason = "旧审核缺少版本化依据，无法证明连续有效"
            required = bool(reason and refs and not review)
            if required:
                if after is not None or state != "需补充材料":
                    state = "待核验"
                basis = reason + "，待重新人工审核"
                msg, leave, draft = "重新人工审核当前材料", "", ""
            row = dict(
                id=review_id,
                **({"reviewRequired": True, "reviewReason": reason} if required else {}),
                closedVerified=closed and not gate,
                task=k,
                uid=uid,
                name=c["members"][uid],
                state=state,
                basis=basis,
                refs=refs,
                binding=binding,
                submitted=bool(subs),
                reviewHeld=bool(roster_pending and (review or after is not None)),
                **({"afterReview": after} if after is not None else {}),
                leave=leave,
                next=msg,
                draft=draft,
                at=max((x["at"] for x in items + unknown), default=""),
                materials=[
                    dict(
                        ref=x["ref"],
                        at=x["at"],
                        text=x["body"][:300],
                        files=[a.get("文件名") or a["类型"] for a in x["files"]],
                    )
                    for x in subs
                ],
            )
            rows.append(row)
            sample.append(row)
            if state in ("待核验", "待审批", "需补充材料", "未交"):
                risks.append(
                    dict(
                        name=row["name"],
                        uid=uid,
                        task=k,
                        reason=state,
                        evidence=basis,
                        ref=refs[-1] if refs else "",
                        at=row["at"] or t["remind"],
                        next=msg,
                    )
                )
        counts = Counter(r["state"] for r in sample)
        due = len(sample) - counts["已准假"]
        stats.append(
            dict(
                task=k,
                name=t["name"],
                enrolled=len(sample),
                due=due,
                passed=counts["已通过"],
                submitted=sum(x["submitted"] for x in sample),
                leave=counts["已准假"],
                status=dict(counts),
                rate=round(counts["已通过"] * 100 / due, 1)
                if due and not gate and not counts["暂不判断"]
                else None,
                closedVerified=closed and not gate,
                deadline=t["end"],
                gate=gate,
            )
        )
    if stats and all(t["gate"] for t in stats):
        stop = stop or stats[0]["gate"]
    return rows, risks, stats, stop


def schedule(facts, qs, c, st, now, actions):
    byday = defaultdict(list)
    qday = defaultdict(list)
    for x in facts:
        byday[x["day"]].append(x)
    for x in qs:
        qday[x["day"]].append(x)
    today = str(now.date())
    days = set(byday) | {today, add(today, -1)}
    for t in c["tasks"].values():
        start = day8(t["start"])
        end = day8(t["end"])
        if add(start, 366) < end:
            raise ValueError("任务跨度不能超过一年")
        while start <= end and start <= today:
            days.add(start)
            start = add(start, 1)
    streak = defaultdict(list)
    open_refs = {x["ref"] for x in qs if x["result"] != "已解决"}
    resolved = {x["ref"] for x in qs if x["result"] == "已解决"} - open_refs
    reports = {}
    for day in sorted(days):
        facts0 = byday[day]
        q = qday[day]
        human = [x for x in facts0 if "系统" not in x["labels"]]
        topics = Counter(t for x in human for t in x["topics"])
        top = [
            dict(name=t, count=n, ref=next(x["ref"] for x in human if t in x["topics"]))
            for t, n in topics.most_common(5)
        ]
        rows, risks, stats, gate = progress(facts, c, st, now, day, actions, resolved)
        periods = defaultdict(list)
        for r in rows:
            if (
                day8(c["tasks"][r["task"]]["end"]) != day
                or time8(c["tasks"][r["task"]]["end"]) > now
            ):
                continue
            task = c["tasks"][r["task"]]
            periods[(r["uid"], task.get("series") or task["name"])].append(r)
        for period, items in periods.items():
            r = items[-1]
            if all(x["state"] == "未交" and x["closedVerified"] for x in items):
                streak[period].append((day, [x["task"] for x in items]))
                if len(streak[period]) >= 2:
                    risks.append(
                        dict(
                            name=r["name"],
                            uid=r["uid"],
                            task=r["task"],
                            reason="连续缺交",
                            evidence="、".join(
                                d + " " + ",".join(ids)
                                for d, ids in streak[period][-3:]
                            ),
                            periods=streak[period][-3:],
                            ref="",
                            at=c["tasks"][r["task"]]["end"],
                            next="逐项核对记录，了解执行困难",
                        )
                    )
            else:
                streak[period].clear()
        counts = Counter(x["state"] for x in q)
        results = Counter(x["result"] for x in q)
        unread = [x["ref"] for x in human if "材料需核验" in x["flags"]]
        unresolved = [x["id"] for x in q if x["result"] != "已解决"]
        unknown = [
            x["id"] for x in q if x["result"] == "未处理" and x["state"] == "待人工"
        ]
        faq = candidates(qs, day)
        actions_next = []
        if unknown:
            actions_next.append(f"复核 {len(unknown)} 条待人工问题")
        if faq:
            actions_next.append(f"审核 {len(faq)} 个近七天常见问题")
        if unread:
            actions_next.append(f"核对 {len(unread)} 条带未确认材料的消息")
        if risks:
            actions_next.append(f"查看 {len(risks)} 条学情线索，先处理主动求助")
        if not c["tasks"]:
            actions_next.append("核对名单和任务时间后再判断出勤")
        if not human:
            summary = "该日缓存中没有有效发言，无法推断全员进度。"
        else:
            summary = (
                f"可见发言 {len(human)} 条。"
                + (
                    "讨论较多的主题有"
                    + "、".join(f"{t['name']}（{t['count']} 条）" for t in top[:3])
                    + "。"
                    if top
                    else "未匹配到预设主题。"
                )
                + f"识别出 {len(q)} 个问题，其中 {len(unknown)} 个待人工。"
            )
        pending = [
            x["ref"]
            for x in human
            if x["flags"]
            and (x["check"] or x["leave"] is not None or "材料" in x["labels"])
            and (not x["task"] or x["uid"] not in c["tasks"][x["task"]]["due"])
        ]
        reports[day] = dict(
            day=day,
            group=st["群"],
            source=st["来源"],
            history=day != today or (bool(human) and all(x["history"] for x in human)),
            summary=summary,
            topics=top,
            messages=len(human),
            system=len(facts0) - len(human),
            people=len({x["uid"] for x in human if x["uid"]}),
            unidentified=sum(not x["uid"] for x in human),
            questions=len(q),
            drafts=counts["已拟答"],
            clarify=counts["需追问"],
            manual=len(unknown),
            replied=results["已回复"],
            resolved=results["已解决"],
            unresolved=unresolved,
            manual_ids=unknown,
            faq=faq,
            unread=unread,
            pending=pending,
            submissions=sum(x["check"] for x in human),
            leaves=sum(x["leave"] is not None for x in human),
            gate=gate,
            stats=stats,
            risks=risks,
            rows=rows,
            next=actions_next,
            reminders=sum(bool(x["draft"]) for x in rows),
            coverage=st.get("范围", ""),
            sync=st.get("同步状态", ""),
            asOf=st.get("同步至"),
            batch=st["批次"],
        )
    return reports
