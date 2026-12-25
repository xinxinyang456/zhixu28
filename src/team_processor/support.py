"""从当前业务状态生成负责人跟进单。只读查询，不能触发对成员的发送。"""

from datetime import datetime, timedelta
import json, re
from collections import defaultdict


def evidence(db, ref, kind):
    entry = db.execute("SELECT input,output FROM events WHERE id=?", (ref,)).fetchone()
    if not entry:
        return {}, ""
    e, out = map(json.loads, entry)
    reason = next(
        (r["原因"] for r in reversed(out["日课小人"]) if r["类别"] == kind), ""
    )
    return e, reason


def material_gaps(rows, t):
    body = "\n".join(body for _, body, _, _ in rows if body)
    candidates = [("文字", body)] if body else []
    candidates.extend(
        (a["type"], a.get("content", ""))
        for _, _, materials, _ in rows
        for a in materials
    )
    valid = [(kind, text) for kind, text in candidates if kind in t["accept"]]
    if len(rows) > 1 and t.get("combine_materials", True) and len(valid) > 1:
        valid = [("合并正文", "\n".join(x for _, x in valid))]
    gaps = []
    if not valid:
        return ["尚无符合要求的材料，可选" + "、".join(t["accept"]) + "。"]
    for kind, text in valid:
        n = len(re.sub(r"[\W_]", "", text))
        if n < t["min_chars"]:
            gaps.append(
                f"{kind}有 {n} 字，要求至少 {t['min_chars']} 字，还差 {t['min_chars']-n} 字。"
            )
        for w in t["required"]:
            if w not in text:
                gaps.append(f"{kind}缺少要求的“{w}”。")
    return gaps


def snapshot(history, c, now, task=None):
    db = history.db
    sync = db.execute(
        "SELECT v FROM meta WHERE k='sync' AND NOT EXISTS (SELECT 1 FROM meta WHERE k='exchange_busy')"
    ).fetchone()
    observed = sync[0] if sync and sync[0] else None
    fresh = bool(
        observed
        and timedelta(0)
        <= now - datetime.fromisoformat(observed)
        <= timedelta(minutes=c.get("sync_minutes", 15))
    )
    report = dict(
        群=c["group"],
        统计时间=now.isoformat(),
        最近完整同步=observed,
        同步有效=fresh,
        范围=task or "全部任务",
        说明=(
            "按当前记录分配帮助，建议话术仅供私聊前核对。"
            if fresh
            else "数据未同步或已过期，暂停判断与联系。请先核对提交、请假、答疑记录并同步。"
        ),
        跟进单=[],
    )
    if task and task not in c["tasks"]:
        raise ValueError("找不到任务")
    if not fresh:
        return report
    # 业务表由 Engine 初始化。读取同一个事务里的记录。
    questions = defaultdict(list)
    for (raw,) in db.execute("SELECT record FROM questions"):
        q = json.loads(raw)
        if not q["是否已解决"]:
            questions[q["任务"], q["成员"]].append(q)
    for tid, t in c["tasks"].items():
        if task and task != tid:
            continue
        end = datetime.fromisoformat(t["end"])
        due_time = end.strftime("%m月%d日 %H:%M")
        after = now > end
        check = now >= datetime.fromisoformat(t["remind"])
        state = defaultdict(dict)
        for uid, kind, result, ref in db.execute(
            "SELECT member,kind,result,ref FROM status WHERE task=?", (tid,)
        ):
            state[uid][kind] = (result, ref)
        for uid in dict.fromkeys(t["due"]):
            work, ref = state[uid].get("打卡", ("", None))
            leave, lref = state[uid].get("请假", ("", None))
            qs = questions[tid, uid]
            name = c["members"][uid]
            gaps = []
            actions = []
            goals = []
            refs = []
            facts = []
            scripts = []
            category = None
            if work:
                facts.append("打卡" + work + "。")
            if leave:
                facts.append("请假" + leave + "。")
            if ref:
                refs.append(ref)
            if lref:
                refs.append(lref)
            if leave in ("待审批", "需补充材料", "待核验"):
                category = "负责人处理"
                e, why = evidence(db, lref, "请假")
                until = t["leave"]["until"]
                if e.get("time") and datetime.fromisoformat(
                    e["time"]
                ) > datetime.fromisoformat(until):
                    facts.append(
                        f"申请时间 {e['time'][11:16]}，自动准假截止 {until[11:16]}。"
                    )
                gaps.append(
                    "请假还没有审批结论，暂缓催交。"
                    if leave != "需补充材料"
                    else "请假缺少规则要求的说明。"
                )
                actions.append(
                    "私下确认请假时段和需要的支持，按规则审批。若未获批，和成员约定可行的提交安排。"
                )
                scripts.append(
                    "请假申请收到了。你需要调整哪段时间？我先帮你核对规则，再确认后续安排。"
                )
                goals.append("登记审批结果，并告知成员是否需要补交。")
            elif leave != "已准假" and work == "需补充材料":
                category = "明确需补充"
                e, reason = evidence(db, ref, "打卡")
                rows = (
                    history.history(uid, tid)
                    if e.get("type") in ("message", "bundle")
                    else []
                )
                if rows:
                    refs.extend(raw["id"] for raw, *_ in rows)
                    facts.append(
                        f"本版共收到 {len(rows)} 条材料，末条时间 {rows[-1][0]['time'][11:16]}。"
                    )
                    texts = [body for _, body, _, _ in rows if body]
                    if texts:
                        facts.append("提交摘录“" + " ".join(texts)[:60] + "”。")
                    gaps.extend(material_gaps(rows, t))
                if not gaps:
                    gaps.append(reason or "需核实具体补交要求。")
                criteria = f"至少 {t['min_chars']} 字" + (
                    "，包含“" + "、".join(t["required"]) + "”" if t["required"] else ""
                )
                prompt = t.get("help_prompt", f"请用自己的话补充关键内容，{criteria}。")
                actions.extend(
                    [
                        "先核实是否漏传正文，或误发了完成通知。若已写好，帮成员找到原文并补发。",
                        prompt,
                    ]
                )
                scripts.append(
                    "你的消息收到了。如果已经写好，直接回复原消息补上正文就行。如果还没想好，"
                    + prompt
                )
                goals.append("重新核验补交材料，满足" + criteria + "，登记通过。")
            elif leave != "已准假" and (
                work == "待核验" or (work == "已收到" and check)
            ):
                category = "负责人处理"
                e, why = evidence(db, ref, "打卡")
                if work == "已收到":
                    gaps.append("已收到部分材料，还不能确认是否交齐。")
                    actions.append(
                        "检查同一任务的后续消息和结束标记，确认漏收后再询问成员。"
                    )
                elif "未能读取" in why or "未完整读取" in why:
                    gaps.append(why + "。内容是否达标暂时未知。")
                    actions.append(
                        "先从原消息打开附件并重新提取正文。只有仍打不开时，才请对方补发清晰截图或文字。"
                    )
                    scripts.append(
                        "你发的材料已收到，我这边暂时打不开。方便时能否把正文贴过来？无需重写。"
                    )
                else:
                    gaps.append(
                        (why or "材料或提交人需要核实") + "。尚不能判定内容不合格。"
                    )
                    actions.append(
                        "核对原消息编号、成员、任务和材料内容，逐项核验后登记结果。"
                    )
                goals.append("确认材料归属和可读性，给出通过或具体补充要求。")
            elif leave != "已准假" and check and work in ("", "已拒绝"):
                category = "核实提交"
                gaps.append(
                    ("已过截止时间，" if after else "尚未截止，")
                    + "当前未查到有效提交，原因未知。"
                )
                if "催办" in state[uid]:
                    refs.append(state[uid]["催办"][1])
                    raw = db.execute(
                        "SELECT output FROM events WHERE id=?", (refs[-1],)
                    ).fetchone()
                    sent = (
                        next(
                            (
                                m
                                for m in json.loads(raw[0])["抓取小人"]
                                if m.get("任务") == tid
                                and m["接收人"] == uid
                                and m["类别"] == "催办"
                            ),
                            None,
                        )
                        if raw
                        else None
                    )
                    delivery = (
                        db.execute(
                            "SELECT status FROM delivery WHERE send_id=?",
                            (sent["发送编号"],),
                        ).fetchone()
                        if sent
                        else None
                    )
                    facts.append(
                        "提醒回执为" + delivery[0] + "。"
                        if delivery
                        else "已生成提醒，送达情况未知。"
                    )
                actions.append(
                    "先查漏记、重复账号和提醒送达情况。若确实未交，私聊确认是没找到入口、要求不清，还是时间安排困难。"
                )
                actions.append(
                    "找不到入口就发提交位置；不清楚要求就一起完成第一步；时间有冲突就核对请假或补交规则。"
                )
                if qs:
                    actions.insert(
                        0, "先回应已有提问，再核对作业。尽量一次沟通，避免重复提醒。"
                    )
                if not qs:
                    scripts.append(
                        "我这里还没查到这次的作业。你已经发过了吗？如果还在准备，哪一步需要我帮忙？"
                    )
                goals.append(
                    "找到原提交并补登，或确认提交计划、请假结果及下一次核对时间。"
                )
            for q in qs:
                category = category or "负责人处理"
                refs.append(q["原消息引用"])
                facts.append(f"提问“{q['提问'][:80]}”。")
                if q["是否已回复"]:
                    gaps.append("已有回复，尚未确认问题解决。")
                    actions.append("核对已发答案，询问哪一步仍不清楚。")
                    scripts.append("上次的回复帮你解决了吗？还有哪一步需要一起看？")
                elif q["处理结果"] == "需追问":
                    gaps.append("问题指向不明确，尚无追问送达记录。")
                    actions.append(
                        "先核对追问是否发出。请对方指出具体材料或操作步骤，再给针对性答复。"
                    )
                    scripts.append(
                        "你说的“这个”指哪份材料或哪一步？可以引用原消息，我帮你一起看。"
                    )
                else:
                    gaps.append("未确认问题已获答复。")
                    actions.append(
                        "先查发送记录，再核对适用的截止和补交规则，说明能否延期及办理步骤。"
                        if "延期" in q["提问"]
                        else "先查发送记录，核对已审核答案或请运营确认后答复。"
                    )
                    scripts.append(
                        "我会帮你核实延期规则。你想申请延期的是哪一期任务？"
                        if "延期" in q["提问"]
                        else "我先核实你问的细节，再把具体操作告诉你。"
                    )
                goals.append("确认答复送达，并由成员确认是否解决。")
            if not category:
                continue
            if work == "已通过" or leave == "已准假":
                facts.append("无需催交本次作业。")
            report["跟进单"].append(
                dict(
                    成员=uid,
                    昵称=name,
                    任务=tid,
                    任务名称=t["name"],
                    分类=category,
                    截止时间=t["end"],
                    已知进展=facts,
                    具体缺口=gaps,
                    建议帮助=actions,
                    参考私聊=list(dict.fromkeys(scripts)),
                    复查时间=(
                        "尽快核实并约定下一次复查"
                        if after
                        else f"建议在 {due_time} 前复查"
                    ),
                    完成标准=list(dict.fromkeys(goals)),
                    原消息引用=list(dict.fromkeys(refs)),
                    答疑编号=[q["答疑编号"] for q in qs],
                )
            )
    report["跟进单"].sort(
        key=lambda x: ("明确需补充", "核实提交", "负责人处理").index(x["分类"])
    )
    return report
