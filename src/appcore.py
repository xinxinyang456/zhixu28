"""群同步服务。每个组织独立配置、独立缓存、按 ID 订阅。"""
import threading
import time
import os
import json
import sqlite3
import uuid
import re
from pathlib import Path
import feishu as fs
import lark_source as ls
import transfer
import onboarding
import attachment_store

def background(fn):
    threading.Thread(target=fn,daemon=True).start()

def error_text(e):
    if isinstance(e,fs.SourceError):return str(e)[:220]
    if isinstance(e,PermissionError):return "本机数据目录不可写或被占用。"
    if isinstance(e,sqlite3.Error):return "本机缓存暂不可读，请稍后重试。"
    return "操作未完成，请检查网络和本机文件权限。"

def approved_local():
    # 仅读取官方 CLI 返回的授权状态。仅连接已经具备读取权限的身份。
    home=Path(os.environ.get("LARKSUITE_CLI_CONFIG_DIR") or Path.home()/".lark-cli")
    found={}
    for p in (home,home/'hermes'):
        if not p.is_absolute() or not (p/'config.json').is_file():continue
        try:
            with fs.workspace(p):
                owner,_=ls._identity()
            found[uuid.uuid5(uuid.NAMESPACE_URL,"lark/readonly/"+owner).hex]=p
        except Exception:continue
    return found

class Core:
    def __init__(self,base,discover=False):
        self.base=Path(base)
        self.base.mkdir(parents=True,exist_ok=True)
        self.conf=self.base/"organizations.json"
        self.lock=threading.RLock()
        self.stop=threading.Event()
        self.busy=False
        self.exporting=False
        self.serial=0
        self.organizations={}
        self.existing=approved_local() if discover else {}
        active=""
        if self.conf.is_file():
            try:
                config=json.loads(self.conf.read_text('utf-8'))
                for key,meta in config['orgs'].items():
                    if re.fullmatch(r'[0-9a-f]{32}',key):
                        self.organizations[key]=meta
                active=config["active"]
            except Exception:raise fs.SourceError("组织记录文件无法打开。请保留本机数据以便恢复。")
        for k in list(self.organizations):
            if self.organizations[k].get("local") and k not in self.existing:
                self.organizations[k]["hidden"]=True
        for k in self.existing:
            row=self.organizations.setdefault(k,{"watch":[],"name":"本机已授权的飞书","user":""})
            row.update(created=True,local=True,hidden=False)
        if active not in self.organizations or self.organizations[active].get('hidden'):
            active=next(iter(self.existing),None)
        self.select(active or None)
        background(self.loop)

    def working(self):
        return self.exporting or self.busy

    def save(self):
        tmp=self.conf.with_suffix("."+uuid.uuid4().hex+".tmp")
        tmp.write_text(json.dumps({"orgs":self.organizations,"active":self.key},ensure_ascii=False),"utf-8")
        os.replace(tmp,self.conf)

    def select(self,key):
        with self.lock:
            if self.working():raise fs.SourceError("请等当前操作结束后再切换。")
            if key is None:
                key=next((k for k,row in self.organizations.items() if not row.get("created")),None)
            if not key:
                key=uuid.uuid4().hex
                self.organizations[key]={"name":"新组织","user":"","created":False,"watch":[]}
            if key not in self.organizations or self.organizations[key].get("hidden"):raise fs.SourceError("未找到该组织。")
            self.key=key
            self.meta=self.organizations[key]
            self.folder=self.base/key
            self.cli_dir=self.existing.get(key,self.folder/'cli')
            self.outdir=self.folder/'导出记录'
            self.lastdir=self.outdir
            self.source=ls.LarkSource(self.folder/'cache')
            self.rows={};self.portal="";self.msg="";self.problem="";self.last=0
            self.failures=0;self.serial+=1;self.result={};self.next_list=0;self.next_sync=0
            self.urgent=False
            self.save()
            if self.key in self.existing or (self.cli_dir/'config.json').is_file():
                self.stage="check"
                self.begin("connect")
            else:self.stage="create"

    def loop(self):
        while not self.stop.wait(1):
            with self.lock:
                if self.busy or self.stage!="ready":continue
                t=time.monotonic()
                if t>=self.next_list:self.begin("connect")
                elif self.meta.get("watch") and (self.urgent or t>=self.next_sync):self.begin("sync")

    def display_url(self,url):
        with self.lock:
            self.portal=url
            self.msg="请在飞书官方页面确认，完成后回到这里。"

    def begin(self,mode):
        with self.lock:
            if self.busy:raise fs.SourceError("操作进行中，请等当前步骤完成。")
            self.busy=True
            self.problem="";self.portal=""
            self.msg={"register":"正在获取组织接入页面","authorize":"正在获取授权页面","connect":"正在核对授权和群列表","sync":"正在同步群消息"}[mode]
            self.phase=mode
        def run():
            try:
                with fs.workspace(self.cli_dir):
                    if mode=="register":
                        self.stage="create"
                        if not (self.cli_dir/'config.json').is_file():
                            onboarding.create_app(self.display_url)
                        self.portal=""
                    if mode=="authorize":
                        self.stage="authorize"
                        onboarding.user_login(self.display_url)
                        self.portal=""
                    if mode!="sync":
                        self.msg="正在读取群列表"
                        self.connect()
                    if self.stage=="ready":
                        self.sync()
            except Exception as exc:
                with self.lock:
                    if self.stage=="check":self.stage="retry"
                    self.problem=error_text(exc)
                    self.msg="未完成"
                    self.failures+=1
                    self.next_list=time.monotonic()+min(300,15*2**min(self.failures,4))
                    self.next_sync=self.next_list
            finally:
                with self.lock:
                    self.busy=False
                    self.portal=""
                    self.phase=""
                    self.serial+=1
        background(run)

    def connect(self):
        if self.key in self.existing:
            owner,_=ls._identity()
            if uuid.uuid5(uuid.NAMESPACE_URL,"lark/readonly/"+owner).hex!=self.key:
                raise fs.SourceError("本机飞书授权身份已切换。请重新启动程序。")
        name,user=onboarding.app_info()
        info=self.source.status()
        with self.lock:
            self.meta.update(name=name,user=user,created=True)
            self.save()
            if not info["ready"]:
                self.stage="retry" if self.key in self.existing else "authorize"
                self.msg=info["message"]
                self.rows={}
                return
        if self.stage!="ready":self.stage="check"
        self.source.list_chats()
        with self.lock:
            self.refresh_cache()
            self.stage="ready"
            self.next_list=time.monotonic()+300
            self.msg="已获取可见群聊"

    def refresh_cache(self):
        rows=self.source.cached_chats()
        with self.lock:
            self.rows={r['id']:r for r in rows if r["kind"]=="group"}
            self.serial+=1

    def sync(self):
        with self.lock:
            ids=list(self.meta["watch"])
            self.urgent=False
        errors=[]
        for num,uid in enumerate(ids,1):
            if self.stop.is_set():return
            with self.lock:
                if uid not in self.meta['watch']:continue
                row=self.rows.get(uid)
            if not row or not row.get("listed"):
                errors.append("有已选群不在当前可见列表中。请核对组织身份。")
                continue
            last_tick=time.monotonic()
            def progress(msg):
                nonlocal last_tick
                self.msg=f"{num}/{len(ids)} · "+str(msg)[:100]
                if time.monotonic()-last_tick>3:
                    self.refresh_cache()
                    last_tick=time.monotonic()
            try:
                progress("正在检查历史消息和话题")
                r=self.source.sync(uid,0,0,progress)
                if r.get("skipped_topics"):
                    errors.append("部分话题无权读取，已暂停该群导出。")
            except Exception as e:errors.append(error_text(e))
            self.refresh_cache()
        with self.lock:
            self.problem=errors[0] if errors else ""
            self.msg="部分群待重试" if errors else ("同步完成" if ids else "已连接")
            if not errors:
                self.last=int(time.time())
            self.failures=self.failures+1 if errors else 0
            self.next_sync=time.monotonic()+min(300,5*2**min(6,self.failures))

    def snapshot(self):
        with self.lock:
            return {"key":self.key,"name":self.meta["name"],"user":self.meta["user"],
                    "stage":self.stage,"busy":self.busy,"phase":getattr(self,"phase",""),
                    "portal":bool(self.portal),"msg":self.msg,"problem":self.problem,
                    "watch":list(self.meta["watch"]),"last":self.last,
                    "orgs":[{"key":k,"name":v["name"],"user":v.get('user','')} for k,v in self.organizations.items() if not v.get("hidden") and (v["created"] or k==self.key)],
                    "serial":self.serial,"items":list(self.rows.values()) if self.stage=="ready" else [],
                    "export":dict(self.result),"exporting":self.exporting,"outdir":str(self.outdir)}

    def export(self,ids):
        if self.exporting:raise fs.SourceError("上一个导出尚未完成。")
        chats=[self.rows[i] for i in ids]
        if any(not c.get('complete') or c.get('pending') for c in chats):
            raise fs.SourceError("所选群有历史消息或话题尚未同步完成。")
        self.exporting=True
        self.result={"state":"working"}
        def work():
            try:
                with fs.workspace(self.cli_dir):
                    data=transfer.write_export(self.outdir,"飞书",chats,self.source.iter_messages,"both")
                with self.lock:
                    self.lastdir=Path(data["folder"])
                    self.result=dict(state="done",**data)
            except Exception as exc:self.result=dict(state="error",error=error_text(exc))
            finally:self.exporting=False
        background(work)

    def call(self,route,d):
        if route=="status":return self.snapshot()
        with self.lock:
            if d.get("key")!=self.key:raise fs.SourceError("当前组织已切换，请刷新页面。")
            if route=="portal":return {"url":self.portal}
            if route=="switch":
                self.select(d.get("value") or None)
                return self.snapshot()
            if route=="open":
                self.lastdir.mkdir(exist_ok=True,parents=True)
                os.startfile(str(self.lastdir))
                return {}
            if route=="start":
                mode={"create":"register","authorize":"authorize","ready":"connect","retry":"connect"}.get(self.stage)
                if self.key in self.existing:mode="connect"
                if not mode:raise fs.SourceError("正在检查连接。")
                self.begin(mode)
                return self.snapshot()
            if self.stage!="ready":raise fs.SourceError("请先完成组织接入。")
            if route in ("messages","resource"):
                cid=d.get("id")
                if cid not in self.rows:raise fs.SourceError("请选择可见群。")
                source=self.source
                if route=="resource":
                    if not self.rows[cid].get("listed"):raise fs.SourceError("该群已不在当前可见列表。")
                    folder=self.folder
                    cli=self.cli_dir
            elif route in ("watch","export"):
                ids=d.get("ids")
                if not isinstance(ids,list) or not ids or any(k not in self.rows for k in ids):
                    raise fs.SourceError("所选群已变化，请重新选择。")
                ids=list(dict.fromkeys(ids))
                if route=="export":self.export(ids)
                else:
                    watch=self.meta["watch"]
                    if d.get("on"):
                        if any(not self.rows[i].get('listed') for i in ids):raise fs.SourceError("所选群不在可见列表。")
                        self.meta["watch"]=list(dict.fromkeys(watch+ids))
                        self.urgent=True
                    else:
                        self.meta["watch"]=[i for i in watch if i not in ids]
                    self.save()
                    self.serial+=1
                    if d.get("on") and not self.busy:self.begin("sync")
                return self.snapshot()
            else:raise fs.SourceError("未知请求。")
        if route=="resource":
            with fs.workspace(cli):
                return attachment_store.resource(source,folder,cid,d.get('mid'),d.get('index'),d.get("action","preview"))
        return source.messages(cid,limit=80,offset=max(0,int(d.get("offset",0))),query=str(d.get("q",""))[:160],category=d.get('category',''))
