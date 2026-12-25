"""Immutable intake validation and short evidence references. No message bodies in audit."""

from collections import defaultdict
import json
from packets import digest, dump

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches(
 sid TEXT, generation TEXT, batch TEXT, high INTEGER NOT NULL, accepted TEXT NOT NULL,
 PRIMARY KEY(sid,generation,batch), UNIQUE(sid,generation,high));
CREATE TABLE IF NOT EXISTS receipts(
 serial INTEGER PRIMARY KEY, sid TEXT, checked TEXT, stage TEXT, outcome TEXT,
 generation TEXT, batch TEXT, high INTEGER, version TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS receipts_by_stream ON receipts(sid,serial);
"""


def validate(db, st, events, old):
    sid, gen, batch = st["流ID"], st["库版本"], st["批次"]
    if (
        not all(
            isinstance(x, str) and x.strip()
            for x in (sid, gen, batch, st["群ID"], st["来源"])
        )
        or type(st["最新序号"]) is not int
        or not isinstance(events, list)
        or st.get("本轮分页完成") is not True
        or st["最新序号"] != len(events)
    ):
        raise ValueError("批次标识或数量不一致")
    if old:
        prior = json.loads(old["status"])
        if prior["群ID"] != st["群ID"] or prior["来源"] != st["来源"]:
            raise ValueError("同一流的来源发生变化")
    same = old is not None and old["generation"] == gen
    high = old["high"] if same else 0
    if (
        not same
        and db.execute(
            "SELECT 1 FROM batches WHERE sid=? AND generation=?", (sid, gen)
        ).fetchone()
    ):
        raise ValueError("拒绝切回已封存的代次")
    if high > len(events):
        raise ValueError("消费位置回退")
    if same and (old["batch"] == batch) != (len(events) == high):
        raise ValueError("批次与游标不一致")
    if db.execute(
        "SELECT 1 FROM batches WHERE sid=? AND batch=? AND (generation<>? OR high<>?)",
        (sid, batch, gen, len(events)),
    ).fetchone():
        raise ValueError("已用批次不可重绑")
    wire = st.get("协议版本")
    if wire is not None and (wire != "2.0" or digest([sid, gen, len(events)]) != batch):
        raise ValueError("交接批次编号不匹配")
    # The producer delivers a full log. Compare the entire committed prefix, not just the tail.
    saved = db.execute(
        "SELECT seq,raw FROM events WHERE sid=? AND generation=? ORDER BY seq",
        (sid, gen),
    )
    seen = set()
    for i, m in enumerate(events, 1):
        if (
            type(m.get("序号")) is not int
            or m["序号"] != i
            or m["流ID"] != sid
            or m["群ID"] != st["群ID"]
            or m["平台"] != st["来源"]
            or type(m["修订"]) is not int
            or m["修订"] < 1
            or type(m["撤回"]) is not bool
            or not all(
                isinstance(m.get(k), str) and m[k].strip()
                for k in ("原消息引用", "投递编号")
            )
            or m["投递编号"] in seen
        ):
            raise ValueError("投递顺序、标识或来源不一致")
        seen.add(m["投递编号"])
        if i <= high:
            row = next(saved, None)
            if not row or row[0] != i or row[1] != dump(m):
                raise ValueError("已提交事件被改写，必须追加修订")
        elif wire == "2.0":
            payload = {
                k: v for k, v in m.items() if k not in ("序号", "投递编号", "修订")
            }
            if (
                digest([[sid, gen], m["原消息引用"], m["修订"], payload])
                != m["投递编号"]
            ):
                raise ValueError("事件编号和内容不符")
    if next(saved, None) is not None:
        raise ValueError("已保存游标与事件数不一致")
    return high


def receipt(db, sid, ts, stage, outcome, detail=""):
    row = db.execute(
        "SELECT generation,batch,high,signature FROM streams WHERE sid=?", (sid,)
    ).fetchone()
    state = tuple(row) if row else (None, None, 0, None)
    db.execute(
        "INSERT INTO receipts(sid,checked,stage,outcome,generation,batch,high,version,detail) VALUES(?,?,?,?,?,?,?,?,?)",
        (sid, ts.isoformat(), stage, outcome, *state, detail),
    )


def attach(facts, qs, reports, current, st, version, config_version, actions):
    """Build all references before SQL projection. A dangling one aborts the transaction."""
    stream = st["流ID"]
    ids = {
        m["原消息引用"]: dict(
            ref=m["原消息引用"], revision=m["修订"], seq=m["序号"], event=m["投递编号"]
        )
        for m in current
    }
    scope = dict(
        stream=stream,
        generation=st["库版本"],
        batch=st["批次"],
        version=version,
        high=st["最新序号"],
        configVersion=config_version,
    )
    days = defaultdict(list)
    for f in facts:
        f["origin"] = ids[f["ref"]]
        days[f["day"]].append(f["origin"])
    by_day = defaultdict(list)
    for q in qs:
        q["origin"] = ids[q["ref"]]
        for other in q["direct"]:
            other["origin"] = ids[other["ref"]]
        q["reviewSerial"] = actions.get(q["id"], {}).get("serial")
        by_day[q["day"]].append(
            dict(id=q["id"], origin=q["origin"], reviewSerial=q["reviewSerial"])
        )
    for day, r in reports.items():
        if (
            len(days[day]) != r["messages"] + r["system"]
            or len(by_day[day]) != r["questions"]
        ):
            raise ValueError("投影计数与来源不符")
        r["trace"] = {**scope, "events": days[day], "questions": by_day[day]}
        for a in r["faq"]:
            a["origins"] = [ids[k] for k in a["refs"]]
        for a in r["topics"]:
            a["origin"] = ids[a["ref"]]
        for row in r["rows"]:
            row["origins"] = [ids[k] for k in row["refs"]]
            row["reviewSerial"] = None if row.get("reviewHeld") else actions.get(row["id"], {}).get("serial")
        for risk in r["risks"]:
            if risk["ref"]:
                risk["origin"] = ids[risk["ref"]]
            else:
                risk["coverage"] = {
                    "task": risk["task"],
                    "through": r["asOf"],
                    "high": scope["high"],
                }
