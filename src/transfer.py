"""统一流式导出，独立目录发布，CSV 可用 Excel 打开，JSONL 保留消息原文。"""
import csv
import json
import os
import re
import tempfile
import uuid
from contextlib import ExitStack
from pathlib import Path
from datetime import datetime, timedelta, timezone

ZONE = timezone(timedelta(hours=8))
HEADERS = ("来源","会话类型","会话名称","会话ID","时间","发送者","发送者ID","消息类型","正文","消息ID","引用消息ID","状态","附件")


def formatted(t):
    return datetime.fromtimestamp(t,ZONE).isoformat(timespec="seconds") if t else ""


def col(value,ident=False):
    if isinstance(value,(list,dict)):
        value=json.dumps(value,ensure_ascii=False)
    value="" if value is None else str(value)
    if value.lstrip().startswith(("=","+","-","@")) or value.startswith(("\r","\t","\n")) or (ident and value.isdecimal() and len(value)>14):
        return "'"+value
    return value


def safe_name(value):
    return (re.sub(r'[\x00-\x1f<>:"/\\|?*]',"_",value)[:44].strip(" .") or "未命名")


def write_export(folder,source,chosen,reader,fmt="both",progress=None):
    parent=Path(folder)
    parent.mkdir(exist_ok=True,parents=True)
    if fmt not in ("both","csv","jsonl") or not chosen:
        raise ValueError("请选择会话与文件格式")
    stamp=datetime.now(ZONE).strftime("%Y%m%d-%H%M%S")
    dest=parent/(stamp+"-"+source+"-"+str(len(chosen))+"个会话-"+uuid.uuid4().hex[:5])
    summary=[]
    with tempfile.TemporaryDirectory(dir=parent,prefix=".preparing-") as temp:
        work=Path(temp)/"results"
        work.mkdir()
        for num,c in enumerate(chosen,1):
            prefix=f"{num:03d}_"+safe_name(c["name"])
            n=0
            first=last=""
            kind="群聊" if c["kind"]=="group" else "联系人"
            with ExitStack() as stack:
                writer=js=None
                if fmt in ("csv","both"):
                    writer=csv.writer(stack.enter_context((work/(prefix+".csv")).open("w",encoding="utf-8-sig",newline="")))
                    writer.writerow(HEADERS)
                if fmt in ("jsonl","both"):
                    js=stack.enter_context((work/(prefix+".jsonl")).open("w",encoding="utf-8",newline="\n"))
                for m in reader(c["id"]):
                    last=formatted(m["ts"])
                    if not first:first=last
                    values=(source,kind,c["name"],c["id"],last,m["sender"],m.get("sender_id"),m["type"],
                            m["text"],str(m["id"]),m.get("reply"),m.get("status"),m.get("attachments",[]))
                    if writer:
                        writer.writerow([col(x,i in (3,6,9,10)) for i,x in enumerate(values)])
                    if js:
                        record=dict(zip(HEADERS,values))
                        for k in ("seq","ts","ts_ms","thread","thread_id","deleted","updated","score"):
                            if k in m:record[k]=m[k]
                        js.write(json.dumps(record,ensure_ascii=False,separators=(",",":"))+"\n")
                    n+=1
                    if progress and n%3000==0:progress(num,len(chosen),n)
            if progress:progress(num,len(chosen),n)
            summary.append({"文件":prefix,"会话类型":kind,"会话名称":c["name"],"条数":n,"首条":first,"末条":last})
        total=sum(item["条数"] for item in summary)
        info={"来源":source,"北京时间":datetime.now(ZONE).isoformat(timespec="seconds"),
              "会话数":len(chosen),"消息总数":total,"格式":fmt,"明细":summary,
              "说明":"每个会话按时间升序。仅导出可读取的内容，附件原件未下载。"+(" SQLite 微信档案的行号只在当前快照内有效。" if source=="微信" else " 卡片按可读文字和引用展开。")}
        if source=='微信窗口识别':
            info['说明']='本机窗口识别，时间为采集时间，昵称不是账号 ID。只含识别到的可见文字，可能存在缺漏、错字和重复。'
        (work/"导出清单.json").write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf-8")
        os.replace(work,dest)
    return {"folder":str(dest),"count":len(chosen),"total":total}
