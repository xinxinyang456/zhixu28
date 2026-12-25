"""Read-only continuity check for approvals written before the review policy marker.

Receipt and history serials have different domains. Pair their ordered operations
within the stream, never by a timestamp alone. Replay only committed prefixes.
"""
import json
from brain import add, day8, time8, understand
from learning import progress, review_key
from receiver import latest

UNKNOWN = "旧审核的历史链不足以证明连续有效"
DAYS = "旧审核未记录所选日报日期，不同日期的材料连续性不一致"
CHANGED = "旧审核后的任务定义或应交名单曾改变"
UNCONFIRMED = "旧审核后曾撤销名单确认"
INTERRUPTED = "旧审核后的任务归属或材料组合曾中断"


def _timeline(db, sid, generation, pending):
    mutations = list(db.execute(
        "SELECT serial,at,kind,object_id,raw FROM history WHERE sid=? ORDER BY serial", (sid,)
    ))
    if pending:
        # The enclosing change() has written its history but not its receipt yet.
        mutations.pop()
    batches = {h: b for h, b in db.execute(
        "SELECT high,batch FROM batches WHERE sid=? AND generation=?", (sid, generation)
    )}
    result, pos, version, high, config = [], 0, 0, -1, None
    for when, stage, gen, batch, n, sig in db.execute(
        """SELECT checked,stage,generation,batch,high,version FROM receipts
           WHERE sid=? AND outcome='committed' ORDER BY serial""", (sid,)
    ):
        serial = None
        if stage != "intake":
            serial, at, kind, obj, raw = mutations[pos]
            pos += 1
            expected = "review/" + gen if stage == "review" else stage
            if kind != expected or at != when:
                raise ValueError("operation mismatch")
            if stage in ("config", "faq"):
                version += 1
                if obj != str(version):
                    raise ValueError("missing configuration")
                config = json.loads(raw)
        if gen != generation:
            continue
        if n < high or batches.get(n) != batch or not sig:
            raise ValueError("unproven receipt boundary")
        high = n
        result.append((serial, time8(when), version, config, n, batch, sig))
    if pos != len(mutations):
        raise ValueError("receipt gap")
    return result


def _check(oid, d, st, timeline, prefix):
    e = d["evidence"]
    tid, uid = e["task"], e["uid"]
    base = review_key(tid, uid, e["definition"], e["binding"], e.get("afterReview"))
    if e["objectId"] != oid or base != oid or e["generation"] != st["库版本"]:
        return UNKNOWN
    start = next((j for j, r in enumerate(timeline) if r[0] == d["serial"]), None)
    if not start or timeline[start-1][6] != e["version"]:
        return UNKNOWN
    _, _, v, _, n, b, _ = timeline[start]
    if (v, n, b) != (e["configVersion"], e["high"], e["batch"]) or not e["origins"]:
        return UNKNOWN
    if len(e["origins"]) != len(e["binding"]):
        return UNKNOWN
    initial = prefix(n)
    if len(initial) < len(e["origins"]):
        return UNKNOWN
    byref = {m["原消息引用"]: m for m in initial}
    for o, binding in zip(e["origins"], e["binding"]):
        m = byref[o["ref"]]
        if (binding["ref"], binding["revision"]) != (o["ref"], o["revision"]) or (
            o["seq"], o["event"], o["revision"]
        ) != (m["序号"], m["投递编号"], m["修订"]):
            return UNKNOWN

    # The 07 review stores the row ID, but never the selected report day.
    # Track every day that could have backed this exact row at approval.
    possible = None
    broken = set()
    for _, now, _, config, n, _, _ in timeline[start:]:
        if config.get("roster_confirmed") is not True and st.get("协议版本") == "2.0":
            return UNCONFIRMED
        task = config["tasks"].get(tid)
        if not task or task != e["definition"] or uid not in task["due"]:
            return CHANGED
        days = possible
        if days is None:
            day = day8(task["start"])
            end = min(day8(task["end"]), str(now.date()))
            days = set()
            while day <= end:
                if len(days) > 366:
                    return UNKNOWN
                days.add(day)
                day = add(day, 1)
        # No historical coverage/rate is inferred. Only compare the binding
        # built by the existing business rules at each committed version.
        facts = understand(prefix(n), config)
        matched = set()
        for day in days:
            rows = progress(facts, config, st, now, day, {}, set())[0]
            if any(r["task"] == tid and r["uid"] == uid and r["binding"] == e["binding"] for r in rows):
                matched.add(day)
        if possible is None:
            possible = matched
            if not possible:
                return UNKNOWN
        broken.update(possible - matched)
    if not broken:
        return None
    return INTERRUPTED if broken == possible else DAYS


def inspect(db, st, events, decisions, pending):
    """Collect only reasons for withholding an old decision. No history writes."""
    missing = set()
    candidates = {}
    for oid, d in decisions.items():
        if d.get("state") in ("未处理", "已回复", "已解决"):
            continue
        if not d.get("evidence"):
            missing.add(oid)
        elif d["evidence"].get("reviewPolicy") != 9:
            candidates[oid] = d
    if not candidates:
        return {}, missing
    # Prefix endpoints are defined by accepted batches, not by each message.
    def prefix(n):
        if not 0 <= n <= len(events):
            raise ValueError("invalid batch")
        return latest(events[:n])
    incomplete = (ValueError, TypeError, IndexError, KeyError, AttributeError, OverflowError)
    try:
        timeline = _timeline(db, st["流ID"], st["库版本"], pending)
    except incomplete:
        timeline = []
    reasons = {}
    for oid, d in candidates.items():
        try:
            reason = _check(oid, d, st, timeline, prefix)
        except incomplete:
            reason = UNKNOWN
        if reason:
            reasons[d["serial"]] = reason
    return reasons, missing
