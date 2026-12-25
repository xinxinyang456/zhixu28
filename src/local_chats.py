"""只读微信数据源。已有 SQLite 聊天档案、兼容的明文快照和用户选择的 JSON。"""
import json,os,threading,time,uuid,re
from pathlib import Path
from datetime import datetime
import archive,wx,transfer,wx_import as wi
from appcore import background,fs,error_text

def candidates():
    docs=Path.home()/"Documents"
    items=[archive.DEFAULT,docs/"社群档案"/"微信"/"archive.sqlite"]
    if (docs/"Codex").is_dir():
        items.extend((docs/"Codex").glob("*/" + "*/outputs/微信聊天档案/archive.sqlite"))
    return sorted({p for p in items if p.is_file() and not p.is_symlink()},key=lambda p:p.stat().st_mtime,reverse=True)

def filepick(folder=False):
    # 只有本人点击界面中的选择按钮才会打开系统选择框。
    import tkinter as tk
    from tkinter import filedialog
    parent=tk.Tk()
    parent.withdraw()
    try:
        parent.attributes('-topmost',True)
        if folder=="search":return filedialog.askdirectory(parent=parent,title="选择存放导出文件的文件夹（只查找本层和下三层）",mustexist=True)
        if folder:return filedialog.askdirectory(parent=parent,title="选择群聊 JSON 增量目录" if folder=="inbox" else "选择已有的微信明文快照目录",mustexist=True)
        return filedialog.askopenfilename(parent=parent,title="选择已有的聊天档案",filetypes=[("聊天档案","*.sqlite *.sqlite3 *.json"),("SQLite 聊天档案","*.sqlite *.sqlite3"),("微信聊天 JSON","*.json")])
    finally:parent.destroy()

class JsonArchive:
    """一个 JSON 对应一份档案。完整验证后替换快照，保留同秒重复发言。"""
    fingerprint=staticmethod(archive.fingerprint)
    def __init__(self):
        self.rows={}
    def list_chats(self,path):
        try:
            data=json.loads(path.read_text("utf-8-sig"))
            if data.get("schema_version")!="wechat-local-chat-v1":
                raise fs.SourceError("请选择 wechat-local-chat-v1 格式的 JSON 文件。")
            groups=data["chats"]
            if not isinstance(groups,list) or len(groups)!=int(data['chat_count']) or sum(len(c["messages"]) for c in groups)!=int(data['message_count']):
                raise ValueError()
            chats=[]
            for j,c in enumerate(groups):
                if c["chat_type"]!="group":continue
                name=str(c["display_name"])
                identity=('id:'+str(c['chat_id'])) if c.get('chat_id') else ('name:'+name)
                uid='json-'+uuid.uuid5(uuid.NAMESPACE_URL,identity).hex
                if uid in self.rows:raise ValueError('同名群缺少唯一编号')
                msgs=[]
                if int(c["message_count"])!=len(c['messages']):raise ValueError()
                for n,m in enumerate(c["messages"]):
                    stamp=datetime.fromisoformat(m["timestamp"])
                    if stamp.tzinfo is None:raise ValueError()
                    typ=str(m.get("type") or "text")
                    msgs.append(dict(id=str(m.get('message_id') or n+1),seq=n,local_id=m.get('local_id'),
                        ts=int(stamp.timestamp()),ts_ms=int(stamp.timestamp()*1000),sender=str(m.get("sender") or "未知"),
                        sender_id=str(m.get("sender_id") or ""),text=str(m.get("content") or ""),
                        manual_time=m.get("manual_time") is True,type={"text":"文字","image":"图片","file":"文件","voice":"语音","video":"视频","system":"系统","pat":"拍一拍"}.get(typ,typ),
                        status="原始导出",attachments=m.get("attachments") or [],reply=str(m.get("reply_to") or "")))
                msgs.sort(key=lambda m:(m["ts_ms"],m["seq"]))
                self.rows[uid]=msgs
                chats.append(dict(id=uid,name=name,kind="group",source_id=str(c.get("chat_id") or ""),count=len(msgs),latest=msgs[-1]["ts"] if msgs else 0))
            return chats
        except (ValueError,IndexError,KeyError,TypeError,AttributeError,OverflowError):
            raise fs.SourceError("JSON 文件不完整。请使用完整的 wechat-local-chat-v1 群聊导出。") from None
    def iter_messages(self,p,uid):
        yield from self.rows[uid]
    def messages(self,p,uid,limit=80,offset=0,query="",category=""):
        source=self.rows[uid]
        if category:source=[m for m in source if archive.category_match(m,category)]
        if query:
            q=query.casefold()
            source=[r for r in source if q in r["text"].casefold() or q in r["sender"].casefold()]
        end=max(0,len(source)-offset)
        return dict(total=len(source),items=source[max(0,end-limit):end][::-1])

class JsonInbox(JsonArchive):
    """一个目录对应同一账号的多次群聊导出。只读本层，完整校验后再发布新视图。"""
    @staticmethod
    def fingerprint(path):
        if not path.is_dir():raise fs.SourceError("增量目录已移动。")
        return tuple(sorted((p.name,archive.fingerprint(p)) for p in path.glob('*.json')
                            if not p.is_symlink() and p.is_file() and not p.name.startswith(('.', '~'))))

    def list_chats(self,path):
        import hashlib
        batches=self.fingerprint(path)
        groups={};labels={}
        for file,_ in batches:
            part=JsonArchive()
            try:rows=part.list_chats(path/file)
            except fs.SourceError:
                raise fs.SourceError("请在目录内只放完整的 wechat-local-chat-v1 文件，待检查文件为 "+file[:100]) from None
            seen=set()
            for chat in rows:
                name=chat["name"]
                identity=("id:"+chat["source_id"]) if chat["source_id"] else "name:"+name
                if identity in seen:raise fs.SourceError("同一文件中的同名群需要不同的 chat_id 才能合并。")
                seen.add(identity)
                uid=uuid.uuid5(uuid.NAMESPACE_URL,identity).hex
                labels[uid]=name
                target=groups.setdefault(uid,{})
                times={}
                for msg in part.rows[chat["id"]]:
                    fields=(msg['ts_ms'],msg['sender_id'] or msg['sender'],msg['type'],msg['text'],msg.get('local_id'),msg.get('attachments'))
                    signature=json.dumps(fields,ensure_ascii=False,sort_keys=True)
                    times[signature]=times.get(signature,0)+1
                    mid=hashlib.sha256((uid+signature+'#'+str(times[signature])).encode('utf8')).hexdigest()
                    if mid not in target:target[mid]=dict(msg,id=mid,seq=len(target))
        out=[]
        for uid,items in groups.items():
            msgs=sorted(items.values(),key=lambda m:(m["ts_ms"],m["seq"]))
            self.rows[uid]=msgs
            out.append(dict(id=uid,name=labels[uid],kind="group",count=len(msgs),latest=msgs[-1]['ts'] if msgs else 0))
        return out

def read_error(e):
    if isinstance(e,ValueError):return str(e)[:150]
    return error_text(e)

class WeChat:
    def __init__(self,root,fixture=None):
        self.base=root;root.mkdir(parents=True,exist_ok=True)
        self.conf=root/"source.json"
        self.fixture=bool(fixture)
        self.pasted=root.resolve()/"群消息粘贴.json"
        self.found={}
        self.prior=None
        self.lock=threading.RLock()
        self.reader=threading.Lock()
        self.busy=False;self.exporting=False;self.result={}
        self.stop=threading.Event()
        self.serial=1;self.last=0;self.problem="";self.path=None;self.rows={};self.fp=None
        self.key="wx_"+uuid.uuid4().hex
        self.adapter=None;self.label="微信档案";self.since=0;self.inbox=False
        self.outdir=root/"导出记录";self.lastdir=self.outdir
        try:
            if fixture:
                if Path(fixture).is_file():self.load(Path(fixture))
                elif Path(fixture).name!="empty-fixture.json":raise fs.SourceError("测试档案不存在。")
            elif self.conf.is_file():
                saved=json.loads(self.conf.read_text("utf-8"))
                self.inbox=saved.get("inbox") is True
                self.prior=saved.get("prior")
                self.path=Path(saved['file'])
                self.load(self.path)
            else:
                paths=candidates()
                if len(paths)==1:self.load(paths[0])
                elif len(paths)>1:self.problem="检测到多份聊天档案，请选择要读取的档案。"
                elif wx.DEFAULT.is_dir():self.load(wx.DEFAULT)
        except Exception as e:self.problem=read_error(e)
        background(self.loop)
    def loop(self):
        while not self.stop.wait(2):
            if self.path is None or self.busy:continue
            try:
                with self.reader:
                    if self.adapter is None or self.adapter.fingerprint(self.path)!=self.fp or self.problem:
                        self._load(self.path)
                    self.last=int(time.time())
            except Exception as e:
                with self.lock:self.problem=read_error(e)
    def load(self,p,save=False,inbox=None):
        with self.reader:self._load(p,save,inbox)
    def _load(self,p,save=False,inbox=None):
        if inbox is None:inbox=self.inbox and self.path is not None and self.path.resolve()==p.resolve()
        if str(p).startswith(('\\\\','//')):raise fs.SourceError("请选择本机文件。")
        if not inbox and p.is_dir() and (p/"archive.sqlite").is_file():p=p/"archive.sqlite"
        p=p.resolve()
        if not p.exists():raise fs.SourceError("原档案已移动或不可读，请重新选择。")
        if inbox:model,label=JsonInbox(),"微信增量目录"
        elif p.is_dir():model,label=wx,'微信明文目录'
        elif p.name.lower() in wi.SKIP:raise fs.SourceError("这是校验清单或配置文件，不含群消息。请选择聊天档案，或直接粘贴群消息。")
        elif p.suffix.lower()==".json":model,label=JsonArchive(),("微信粘贴档案" if p==self.pasted else "微信 JSON")
        else:model,label=archive,"微信聊天档案"
        fingerprint=model.fingerprint(p)
        chats=model.list_chats(p)
        if p==self.pasted:
            for values in model.rows.values():
                for msg in values:
                    msg["pasted"]=True
                    msg["status"]="手动粘贴 · "+("含手填日期或时间" if msg.get("manual_time") else "时间来自粘贴内容")
        if not chats and not inbox:raise fs.SourceError("未找到可读取的会话，请检查档案格式。")
        if model.fingerprint(p)!=fingerprint:raise fs.SourceError("档案正在变化，稍后重试。")
        with self.lock:
            if save:
                prior=self.prior
                if self.path and self.path!=p and self.adapter and self.path!=self.pasted:
                    prior=dict(file=str(self.path),inbox=self.inbox)
                if p!=self.pasted:prior=None
                wi.publish(self.conf,wi.data_bytes(dict(file=str(p),inbox=bool(inbox),prior=prior)))
                self.prior=prior
            if self.path!=p or not self.adapter or inbox!=self.inbox:self.key="wx_"+uuid.uuid4().hex
            self.inbox=inbox
            self.path=p;self.adapter=model;self.fp=fingerprint;self.label=label
            self.rows={c["id"]:{**c,"listed":1,"complete":True,"pending":False} for c in chats}
            self.serial+=1;self.last=int(time.time());self.problem=""
    def snapshot(self):
        with self.lock:
            return dict(key=self.key,stage="ready",wx=True,user="",name=self.label,
             source=str(self.path or ""),pasted=self.path==self.pasted,hasPaste=self.pasted.is_file(),
             canReturn=bool(self.prior and self.path==self.pasted and not self.fixture),inbox=self.inbox,problem=self.problem,msg="检查档案中" if self.busy else "监测档案文件",
             last=self.last,serial=self.serial,items=list(self.rows.values()),watch=[],
             busy=self.busy,exporting=self.exporting,export=dict(self.result),outdir=str(self.outdir),
             latest=max((r['latest'] for r in self.rows.values()),default=0))
    def call(self,route,d):
        if route=="status":return self.snapshot()
        with self.lock:
            if d.get("key")!=self.key:raise fs.SourceError("档案已切换，请刷新后操作。")
            adapter,p=self.adapter,self.path
            if route=="open":
                self.lastdir.mkdir(parents=True,exist_ok=True)
                os.startfile(str(self.lastdir));return {}
            if route=="messages":
                if d.get("id") not in self.rows:raise fs.SourceError("会话不存在。")
            elif route=="export":
                ids=d.get('ids')
                if self.exporting or self.busy:raise fs.SourceError("请等待当前操作结束。")
                if self.problem:raise fs.SourceError("请先确认档案可读。")
                if not ids or not isinstance(ids,list) or any(i not in self.rows for i in ids):
                    raise fs.SourceError("请勾选会话。")
                sel=[self.rows[x] for x in dict.fromkeys(ids)]
                self.exporting=True;self.result={"state":"working"}
                snap=self.fp
                def run():
                    try:
                        def read(i):
                            if adapter.fingerprint(p)!=snap:raise fs.SourceError("档案已变化，请刷新后重新导出。")
                            yield from adapter.iter_messages(p,i)
                            if adapter.fingerprint(p)!=snap:raise fs.SourceError("导出时档案已变化，请重试。")
                        res=transfer.write_export(self.outdir,"微信",sel,read)
                        self.lastdir=Path(res["folder"])
                        self.result=dict(state="done",**res)
                    except Exception as exc:self.result=dict(state="error",error=read_error(exc))
                    finally:self.exporting=False
                background(run)
                return self.snapshot()
            elif route in ("pick","start","findLocal","useLocal","pasteGroups","pastePreview","pasteSave","pasteOpen","priorSource"):
                if self.busy or self.exporting:raise fs.SourceError("请等待当前操作结束。")
                self.busy=True
            else:raise fs.SourceError("未知操作。")
        if route=="messages":
            try:return adapter.messages(p,d['id'],80,max(0,int(d.get('offset',0))),str(d.get('q',''))[:160],category=d.get("category",""))
            except Exception as e:raise fs.SourceError(read_error(e)) from None
        try:
            if route=="findLocal":
                custom=d.get("choose") is True
                if custom:
                    if self.fixture:raise fs.SourceError("测试环境不选择本机文件夹。")
                    picked=filepick("search")
                    if not picked:return dict(cancelled=True)
                    roots=[Path(picked)]
                else:roots=[self.base/"samples"] if self.fixture else wi.places()
                # Include nested desktop archive output paths overlooked by a
                # shallow Documents search. Never run a shortcut or source program.
                extra=[] if custom or self.fixture else candidates()
                self.found,result=wi.discover(roots,custom,extra)
                return result
            if route=="useLocal":
                choice=self.found.get(d.get("token",""))
                if not choice or not wi.local(choice[0]):raise fs.SourceError("候选位置已变化，请重新查找。")
                self.load(choice[0],True,False)
                self.found={}
            elif route=="priorSource":
                if self.fixture or not self.prior or self.path!=self.pasted:raise fs.SourceError("请重新选择档案。")
                self.load(Path(self.prior["file"]),True,self.prior.get("inbox") is True)
            elif route=="pasteOpen":
                wi.load_store(self.pasted)
                self.load(self.pasted,True,False)
            elif route=="pasteGroups":
                return dict(groups=[dict(gid=c["chat_id"],name=c["display_name"],count=c["message_count"]) for c in wi.load_store(self.pasted)["chats"]])
            elif route=="pastePreview":
                return wi.plan(self.pasted,d)[2]
            elif route=="pasteSave":
                with self.reader,wi.guard(self.base):
                    data,gid,summary=wi.plan(self.pasted,d)
                    if d.get("proof")!=summary["proof"]:raise fs.SourceError("内容或档案已变化，请重新预览再确认。")
                    if summary["added"]:
                        wi.publish(self.pasted,wi.data_bytes(data))
                    try:self._load(self.pasted,True,False)
                    except Exception as e:raise fs.SourceError("粘贴档案已保留，切换失败。请点“打开粘贴档案”重试。") from e
                    cid='json-'+uuid.uuid5(uuid.NAMESPACE_URL,'id:'+gid).hex
                return dict(cid=cid,added=summary["added"],skipped=summary["skipped"])
            elif route=="pick":
                inbox=d.get("folder")=="inbox"
                value=filepick("inbox" if inbox else d.get("folder") is True)
                if value:self.load(Path(value),True,inbox)
            elif p:self.load(p)
            else:
                paths=[] if self.fixture else candidates()
                if len(paths)==1:self.load(paths[0])
                else:raise fs.SourceError("请先选择已有档案。")
        except Exception as e:
            if route=="start":self.problem=read_error(e)
            raise fs.SourceError(read_error(e)) from None
        finally:self.busy=False
        return self.snapshot()
