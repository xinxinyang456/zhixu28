"""Shared presentation guard for cached reports. Mutates only a fresh JSON copy."""

from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json, re, sqlite3

TZ = timezone(timedelta(hours=8))


def pending_publication(path, st):
    """Do not combine a committed report with a newer intake or changed coverage."""
    if st.get("协议版本")!="2.0" or st.get("来源") not in ("飞书","微信窗口识别"):
        return False
    sid=st.get("流ID")
    if not isinstance(sid,str) or not re.fullmatch("[0-9a-f]{24}",sid):
        return True
    root=Path(path).resolve().parent/"intake"
    folder=root/sid
    try:
        index=json.loads((root/"index.json").read_text("utf8"))["消息流"][sid]
        published=json.loads((folder/"status.json").read_text("utf8"))
        keys=("协议版本","流ID","群ID","来源","库版本","批次","最新序号","交接摘要",
              "本轮分页完成","同步状态","受限话题","同步至")
        if (index!=published or published.get("本轮分页完成") is not True or
                any(st.get(k)!=published.get(k) for k in keys)):
            return True
        from sources import readonly
        from packets import getstate
        with readonly(folder/"events.sqlite") as db:
            high=db.execute("SELECT coalesce(max(seq),0) FROM outbox").fetchone()[0]
            return high!=st["最新序号"] or getstate(db,"generation")!=st["库版本"]
    except (ValueError,TypeError,AttributeError,KeyError,OSError,sqlite3.Error):
        return True


def protect(report, st, now, pending=False):
    try:
        lag = (now - datetime.fromisoformat(st["同步至"])).total_seconds()
        fresh = (
            st["来源"] == "飞书"
            and st.get("本轮分页完成") is True
            and not st.get("受限话题")
            and st.get("同步状态") == "近期已同步"
            and -60 <= lag <= 120
            and report["day"] == str(now.astimezone(TZ).date())
        )
    except (TypeError, ValueError, KeyError):
        fresh = False
    reason = "当前快照不足以判断未交，请等待完整同步"
    if pending:
        reason="接入与业务快照尚未一致，请等待同步"
        report["gate"]=reason
        fresh=False
    suspended = set()
    for stat in report["stats"]:
        expired = (
            stat.get("deadline") and datetime.fromisoformat(stat["deadline"]) <= now
        )
        if pending:
            stat["closedVerified"]=False
        if stat.get("closedVerified"):
            continue
        if not fresh or expired or stat.get("gate"):
            suspended.add(stat["task"])
            stat["gate"] = stat.get("gate") or reason
            stat["rate"] = None
    for r in report["rows"]:
        if r["task"] in suspended:
            if pending:
                r["closedVerified"]=False
            r["draft"] = ""
            if r["state"] in ("未交", "待提交"):
                r.update(state="暂不判断", basis=reason, next="先补齐同步依据")
    for stat in report["stats"]:
        if stat["task"] in suspended:
            stat["status"] = dict(
                Counter(r["state"] for r in report["rows"] if r["task"] == stat["task"])
            )
    report["risks"] = [
        r
        for r in report["risks"]
        if not (r.get("task") in suspended and r["reason"] in ("未交", "连续缺交"))
    ]
    if not fresh or (suspended and len(suspended) == len(report["stats"])):
        report["gate"] = report.get("gate") or reason
    report["reminders"] = sum(bool(r["draft"]) for r in report["rows"])
    if suspended:
        report["next"] = [a for a in report["next"] if "条学情线索" not in a]
        if report["risks"]:
            report["next"].append(f"查看 {len(report['risks'])} 条学情线索")
