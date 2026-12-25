"""Check only the synthetic group created by portable-window.cjs, after host exit."""
import json
import os
from pathlib import Path
import sys

root = Path(__file__).resolve().parents[1]
lab = Path.cwd().resolve()
assert sys.flags.isolated and not sys.flags.optimize and os.environ["LAB_MODE"] == "source"
assert lab == Path(os.environ["LAB_HOME"]).resolve() and lab.parent == root / "lab"
assert lab.name.startswith("source-")
db = lab / "test-storage" / "sandbox" / "Zhixu" / "business.sqlite"
assert db.resolve(strict=True) == db and db.is_file()
sys.path.insert(0, str(root / "src"))
from reader import query

day = "2031-02-03"
group, = query(db)["streams"]
assert group["group"] == "读书营（隔离测试）" and group["high"] == 1
sid, ver = group["stream"], group["version"]
assert ver and day in group["days"]


def read(role, **extra):
    data = query(db, role, sid, day, version=ver, **extra)
    assert data["stream"] == sid and data["version"] == ver and data["batch"] == group["batch"]
    assert data["auto_send"] is False and not data["pendingPublication"]
    return data


fact, = read("understand")["items"]
q, = read("qa")["items"]
assert fact["ref"] == q["ref"] == q["origin"]["ref"] == "m1" and q["origin"]["revision"] == 1
assert q["state"] == "待人工" and q["result"] == "未处理" and not q["draft"]
report = read("report")["report"]
assert report["manual_ids"] == report["unresolved"] == [q["id"]]
assert read("followup")["total"] == 0  # no confirmed roster or task in this fixture
event = read("evidence", ref="m1", revision=1)["event"]
assert event["文字"] == "合成问题，作业几点截止？" and not event["撤回"]
try:
    query(db, "qa", sid, day, version="intentionally-stale")
except ValueError as err:
    assert "版本已变化" in str(err)
else:
    raise AssertionError("stale request accepted")
print(json.dumps(dict(pid=os.getpid(), database=str(db), day=day, stream=sid, version=ver,
                      batch=group["batch"], origin=q["origin"], question=q["id"], state=q["state"],
                      result=q["result"], manual_ids=report["manual_ids"], unresolved=report["unresolved"],
                      staleRejected=True, followupRows=0, auto_send=False), ensure_ascii=False))
