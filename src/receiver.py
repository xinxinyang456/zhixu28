"""处理端可以直接导入的读取示例。不调用模型或发送消息；不读取 context.json 来累计材料。"""
from pathlib import Path
import json
import argparse
import hashlib


def read_batch(folder, after=0, group_id=None):
    """after 是同一数据目录上次已消费的序号。业务处理成功后，调用者自己提交消费位置。"""
    base = Path(folder)
    def load(name):
        return json.loads((base/name).read_text(encoding="utf-8"))
    status = load("status.json")
    if not status.get("批次") or status.get("本轮分页完成") is not True:
        raise ValueError("同步中或已暂停，暂不消费")
    if group_id is not None and status["群ID"] != group_id:
        raise ValueError("群 ID 与绑定不符")
    raw=(base/'handoff.json').read_bytes()
    if status.get("交接摘要") and hashlib.sha256(raw).hexdigest()!=status["交接摘要"]:
        raise ValueError("交接文件与发布记录不一致，等下一轮重建")
    data = json.loads(raw)
    if data.get("协议版本") != "2.0" or status.get("协议版本") != "2.0":
        raise ValueError("请核对上游协议版本")
    if status["批次"] != data["批次"] or load("status.json") != status:
        raise ValueError("文件发布中，稍后重读")
    events = data["接入事件"]
    if not 0 <= after <= len(events):
        raise ValueError("消费位置不属于这份历史")
    known = set()
    for i,event in enumerate(events,1):
        if event["序号"] != i or event["投递编号"] in known or event["群ID"] != status["群ID"]:
            raise ValueError("序号不连续、重复或群 ID 不匹配")
        known.add(event["投递编号"])
    return status, events[after:]


def latest(events):
    """全量回放的当前视图。使用增量时，下游需要自己保存旧状态。"""
    by_key = {}
    for event in events:
        key = tuple(event[k] for k in ("平台","群ID","原消息引用"))
        if key not in by_key or event["修订"] > by_key[key]["修订"]:
            by_key[key] = event
    return [e for e in by_key.values() if not e["撤回"]]


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder",nargs="?",default=Path(__file__).parent/"example")
    args = p.parse_args()
    status, batch = read_batch(args.folder)
    print("处理端试读",status["来源"],"投递",len(batch),"条，当前有效",len(latest(batch)),"条。")
    _, remaining = read_batch(args.folder,len(batch))
    print("消费到末尾后再次读取，新增",len(remaining),"条。")
