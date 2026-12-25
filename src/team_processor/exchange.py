"""本地可信抓取程序交接目录。只收 message / bundle，不接收控制事件。"""

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .engine import Engine, dt, dump

LIMIT = 16 * 1024 * 1024


def atomic_json(path, data):
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def required(value, reason):
    if not value:
        raise ValueError(reason)


def check_part(m):
    required(isinstance(m, dict), "原消息必须是对象")
    for k in ("id", "time"):
        required(isinstance(m.get(k), str) and m[k].strip(), f"缺少 {k}")
    dt(m["time"])
    required(type(m.get("read")) is bool, "read 需要 true 或 false")
    for k in ("sender", "nickname", "task", "text", "supplement_to"):
        required(isinstance(m.get(k, ""), str), f"{k} 需要字符串")
    for k in ("more", "supplement", "submission"):
        required(type(m.get(k, False)) is bool, f"{k} 需要布尔值")
    quote = m.get("quote", {})
    required(
        isinstance(quote, dict)
        and all(isinstance(quote.get(k, ""), str) for k in ("id", "task", "group")),
        "引用格式错误",
    )
    files = m.get("attachments", [])
    required(isinstance(files, list), "附件应为数组")
    for f in files:
        required(
            isinstance(f, dict)
            and f.get("type") in ("图片", "文档", "转发")
            and type(f.get("read")) is bool,
            "附件类型或读取状态错误",
        )
        required(
            all(
                isinstance(f.get(k, ""), str)
                for k in ("content", "name", "url", "data_url")
            ),
            "附件字段格式错误",
        )


def validate(event, config):
    required(
        isinstance(event, dict) and event.get("type") in ("message", "bundle"),
        "仅接收消息或材料包",
    )
    required(event.get("group") == config["group"], "群标识不符")
    required(event.get("sender") or event.get("nickname"), "缺少成员编号或昵称")
    if "task" in event:
        required(
            isinstance(event["task"], str) and event["task"] in config["tasks"],
            "未知任务",
        )
    if event["type"] == "bundle":
        parts = event.get("parts")
        required(
            isinstance(parts, list) and parts and event.get("task"),
            "材料包需明确任务和原件",
        )
        check_part({**event, "read": True})
        for part in parts:
            check_part(part)
            required(
                part.get("group", event["group"]) == event["group"],
                "材料包包含其他群的消息",
            )
    else:
        check_part(event)


def parse(path, engine):
    required(not path.is_symlink() and path.is_file(), "只支持普通文件")
    required(path.stat().st_size <= LIMIT, "单文件上限 16 MiB")
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    rows = data if isinstance(data, list) else [data]
    required(0 < len(rows) <= 1000, "每批需要 1 至 1000 条消息")
    seen = {}
    fresh = []
    for index, m in enumerate(rows, 1):
        try:
            validate(m, engine.c)
            encoded = dump(m)
            encoded.encode("utf8")
            if m["id"] in seen and seen[m["id"]] == encoded:
                continue
            old = engine.db.execute(
                "select input from events where id=?", (m["id"],)
            ).fetchone()
            required(
                seen.setdefault(m["id"], encoded) == encoded
                and (not old or old[0] == encoded),
                "编号冲突，原记录已保留",
            )
            if not old:
                fresh.append(m)
        except ValueError as exc:
            raise ValueError(f"第 {index} 条：{exc}") from exc
    return sorted(fresh, key=lambda m: dt(m["time"]))


def flush(db, root):
    """业务结果和待导出标记同事务提交。恢复时复用同一输出路径和发送编号。"""
    while True:
        row = db.execute("""select q.ref,e.output from export_queue q join events e
        on e.id=q.ref order by q.rowid limit 1""").fetchone()
        if not row:
            return
        ref, output = row
        filename = hashlib.sha256(ref.encode()).hexdigest() + ".json"
        dest = root / "outbox" / filename
        payload = dict(id=ref, **json.loads(output))
        if not dest.exists():
            atomic_json(dest, payload)
        elif json.loads(dest.read_text(encoding="utf8")) != payload:
            raise OSError("交接结果冲突")
        with db:
            db.execute("delete from export_queue where ref=?", (ref,))


def scan(engine, root):
    root = Path(root)
    db = engine.db
    for name in ("inbox", "done", "outbox", "errors"):
        (root / name).mkdir(parents=True, exist_ok=True)
    pending = sorted((root / "inbox").glob("*.json"))
    if pending:
        with db:
            db.execute("insert or replace into meta values('exchange_busy','1')")
    flush(db, root)
    for path in pending:
        # 在导入期间暂停旧名单的催办。完整性只能由可信同步事件重新确认。
        try:
            rows = parse(path, engine)
            if rows:
                with db:
                    db.execute("delete from meta where k='sync'")
            for event in rows:
                engine.run(event, enqueue=True)
            flush(db, root)
        except (ValueError, RecursionError, OverflowError) as exc:
            with db:
                db.execute("delete from meta where k='sync'")
            reason = str(exc) if isinstance(exc, ValueError) else "数据嵌套或时间越界"
            atomic_json(
                root / "errors" / (path.name + ".error.json"),
                dict(file=path.name, error=reason),
            )
            return f"暂停在 {path.name}，请检查 errors 中的原因并替换原文件"
        # 不覆盖同名历史批次，也不删除原文。
        target = root / "done" / path.name
        if target.exists():
            target = target.with_name(f"{os.urandom(8).hex()}-{path.name}")
        path.rename(target)
        (root / "errors" / (path.name + ".error.json")).unlink(missing_ok=True)
    with db:
        db.execute("delete from meta where k='exchange_busy'")
    return "已检查交接目录，待发内容仅写入 outbox"


def start(config, db_path, root, state):
    from apscheduler.schedulers.background import BackgroundScheduler
    import logging

    root = Path(root)
    state.update(status="准备检查交接目录", checked=None)

    def poll():
        try:
            if (
                not (root / "inbox").exists()
                or any((root / "inbox").glob("*.json"))
                or state["status"].startswith(("读取失败", "准备检查", "暂停在"))
            ):
                engine = Engine(config, db_path)
                try:
                    state["status"] = scan(engine, root)
                finally:
                    engine.db.close()
        except Exception as exc:
            state["status"] = "读取失败，将自动重试。请检查磁盘、权限和数据库"
            logging.error("交接失败 %s", type(exc).__name__)
        state["checked"] = datetime.now().astimezone().isoformat(timespec="seconds")

    scheduler = BackgroundScheduler(timezone="UTC")
    scheduler.add_job(
        poll,
        "interval",
        seconds=3,
        coalesce=True,
        max_instances=1,
        next_run_time=datetime.now(timezone.utc),
    )
    scheduler.start()
    return scheduler
