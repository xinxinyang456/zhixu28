"""已选群后台轮询。按账号、平台和群拆流。"""

import threading
from datetime import datetime
from pathlib import Path
import agent, packets
from ledger import Ledger
from brain import TZ
from source_error import SourceError


class Workbench:
    def __init__(self, home, wx=None):
        self.root = Path(home) / "Zhixu"
        self.feed = agent.Feed(home, self.root / "intake")
        self.db = Ledger(self.root,feed=self.feed)
        self.lock = threading.RLock()
        self.last = ""
        self.errors = []
        self.started = False

    def run(self):
        with self.lock:
            errors = []
            available = {}
            ok = []
            try:
                ix = self.feed.sync()
                for sid, st in ix["消息流"].items():
                    if st.get("本轮分页完成"):
                        available[sid] = self.feed.dest / sid
                    else:
                        self.db.rejected(
                            sid, "source", st.get("异常类型", "SourceError")
                        )
                        errors.append(
                            "群来源暂不可用 · " + st.get("异常类型", "SourceError")
                        )
            except Exception as exc:
                errors.append("群来源检查失败 · " + type(exc).__name__)
            for sid, folder in available.items():
                try:
                    self.db.ingest(folder, expected=sid)
                    ok.append(sid)
                except Exception as exc:
                    self.db.rejected(sid, "ingest", exc)
                    errors.append("群数据校验失败 · " + type(exc).__name__)
            self.db.activate(ok)
            self.db.heartbeat(len(errors))
            self.last = datetime.now(TZ).isoformat(timespec="seconds")
            self.errors = errors
            self.started = True
            return self.summary()

    def summary(self):
        return dict(
            groups=self.db.list() if self.started else [],
            last=self.last,
            errors=self.errors,
            bound=[],
            today=str(datetime.now(TZ).date()),
        )

    def loop(self, stop):
        while not stop.is_set():
            try:
                self.run()
            except Exception as exc:
                self.started = False
                self.errors = ["业务库暂不可用 · " + type(exc).__name__]
            if stop.wait(10):
                break

    def handle(self, d):
        op = d.get("action", "list")
        try:
            if op == "bind":raise ValueError("此来源已停用")
            if op == "refresh":
                return self.run()
            if op == "list":
                return self.summary()
            with self.lock:
                if not self.started:
                    raise ValueError("正在核对消息来源")
                sid = d["sid"]
                if op in ("review", "config", "faq"):
                    self.db.change(sid, d)
                elif op != "view":
                    raise ValueError("无此操作")
                return self.db.view(
                    sid,
                    d.get("day", ""),
                    d.get("ref", ""),
                    expected=d.get("expected") if op == "view" else None,
                    now=datetime.now(TZ),
                )
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            raise SourceError(
                str(exc) if type(exc) == ValueError else "参数无效，请核对后重试"
            ) from None
