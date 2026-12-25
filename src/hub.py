from pathlib import Path
import os,threading,time
import appcore
from visible import Visible
from appcore import fs,background,error_text
from workbench import Workbench
from ai_config import Settings

class Hub:
    def __init__(self,root,fixture=None,live=False):
        self.base=Path(root)
        self.stop=threading.Event()
        self.wx=None;self.fs=None;self.window=None;self.problems={}
        self.phase=0;self.label="正在准备本机目录"
        self.errors={};self.ops=None
        self.fixture=fixture
        self.ai=Settings(self.base,fixture is not None)
        self.real=live or fixture is None
        self.liveops=None
        background(self.bootstrap)

    def bootstrap(self):
        self.phase=10;self.label="准备微信窗口捕捉"
        try:self.window=Visible(self.base/"Window")
        except Exception as e:self.errors["window"]=error_text(e)
        # The retired archive is not discovered, opened or migrated.
        self.phase=50;self.label="检查本机飞书授权"
        try:
            path=self.base/"Feishu"
            if self.real and not self.fixture and (self.base.parent/"Feishu-v5"/"organizations.json").is_file():
                path=self.base.parent/"Feishu-v5"
            self.fs=appcore.Core(path,discover=self.real)
        except Exception as e:self.errors["fs"]=error_text(e)
        self.phase=85;self.label="核对会话列表"
        for _ in range(40):
            if not self.fs or self.fs.stage!='check':break
            if self.stop.wait(0.1):break
        try:
            self.ops=Workbench(self.base.parent if not self.fixture else self.base/"sandbox",self.wx)
            background(lambda:self.ops.loop(self.stop))
        except Exception as e:self.errors['ops']=error_text(e)
        if self.ops:
            try:
                from live_ops import Live
                self.liveops=Live(self.ops.db.path,self.ai,self.fixture is not None,wx=self.wx)
                background(lambda:self.liveops.loop(self.stop))
                background(lambda:self.liveops.jobs(self.stop))
                import team_link
                background(lambda:team_link.worker(self.liveops,self.stop))
            except Exception:self.errors["live"]="实时助手暂时不可用，请检查本机业务库。"
        self.phase=100;self.label="已完成本机检查"

    def working(self):
        return self.phase<100 or (self.wx and (self.wx.busy or self.wx.exporting)) or (self.fs and self.fs.working())

    def shutdown(self):
        self.stop.set()
        if self.liveops:self.liveops.finish()
        for module in (self.fs,self.wx):
            if module:module.stop.set()

    def call(self,route,d):
        if d.get('source')=='wx':raise fs.SourceError('该来源已停用。')
        if route=='live':
            if d.get('action') in ('bind','reconcile','groups','addGroups') or d.get('cid') or d.get('setupSource') or d.get('channel')=='history':
                raise fs.SourceError('该来源已停用。')
            if not self.liveops:raise fs.SourceError(self.errors.get("live","等待本机初始化"))
            return self.liveops.handle(d)
        if route=='ai':return self.ai.handle(d)
        if route=='ops':
            if not self.ops:raise fs.SourceError(self.errors.get('ops','业务库正在准备中'))
            return self.ops.handle(d)
        if route=="boot":
            fs_ready=bool(self.fs and self.fs.stage in ("ready","check"))
            saved_window=bool(self.window and self.window.rows())
            return dict(percent=self.phase,label=self.label,initial="fs" if fs_ready or not saved_window else "window",
                    setup=not (fs_ready or saved_window))
        k=d.get("source")
        if k not in ('fs','window'):raise fs.SourceError("请选择消息来源。")
        module=self.fs if k=="fs" else self.window
        if not module:raise fs.SourceError(self.errors.get(k,"所选来源正在准备中。"))

        v=module.call(route,d)
        if route=="status" and d.get("version")==v.get("serial") and v.get('key')==d.get("key") and d.get("stage")==v.get("stage"):
            v.pop('items',None)
        if 'stage' in v:
            v['fsReady']=bool(self.fs and self.fs.stage=="ready")

        return v
