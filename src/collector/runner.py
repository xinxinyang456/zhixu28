"""Read-only Collector session. One visible group, no switching, no send queue."""
import time,unicodedata
from pathlib import Path
from .groups import Groups
from .core import Bridge
from .history import archive
from .wx_backend.visual_backend import VisualBackend,parse_title,u32

def norm(s):
    return unicodedata.normalize("NFKC",s or "").strip()

class CaptureIssue(ValueError):
    """Only fixed messages may reach the status line."""

def open_window(w):
    w.keep_geometry=True
    try:
        w.connect()
    except Exception as exc:
        reason={'未找到微信主窗口（请确认微信已登录并打开）':'W01 · 未找到微信主窗口，请先登录',
                '请展开微信主窗口':'W02 · 微信已最小化，请展开',
                'PrintWindow 截图失败':'W03 · 读不到微信画面，请检查窗口是否可见'}
        raise CaptureIssue(reason.get(str(exc),'W04 · 打开微信画面失败（'+type(exc).__name__+'）')) from exc

def mismatch_info(w,g,name):
    """Post-rejection diagnostics only. No raw OCR, target, image or hashes."""
    expected,actual=norm(g),norm(name)
    delta=len(actual)-len(expected)
    at=next((i for i,(a,b) in enumerate(zip(expected,actual),1) if a!=b),
            min(len(expected),len(actual))+1)
    if expected and delta>0 and actual.endswith(expected):
        diff=f'开头多 {delta} 个字符'
    elif actual and delta<0 and expected.endswith(actual):
        diff=f'开头少 {-delta} 个字符'
    else:
        diff=f'第 {at} 个字符起不同'
    method={'panel':'分栏线','gap':'留白','anchor':'固定位置'}.get(getattr(w,'boundary_method',None),'未判定')
    scale=getattr(w,'boundary_scale',None)
    return dict(diff=diff,expectedLen=len(expected),observedLen=len(actual),
                layout=method+(f' · {int(scale)}%' if scale else ''))

def check_title(w,g):
    try:
        title=w.read_title(foreground=False)
    except Exception as exc:
        raise CaptureIssue('W10 · 标题识别组件异常（'+type(exc).__name__+'）') from exc
    if getattr(w,'boundary_method',None)=='ambiguous':
        raise CaptureIssue('W11 · 多条分栏线，无法确认标题区域。请收起侧栏，完整显示聊天区')
    if not title:raise CaptureIssue('W11 · 未读到标题，请展开微信并保留标题可见')
    name,group,count=parse_title(title)
    if not group:raise CaptureIssue('W12 · 未读到完整群名和人数，请加宽聊天区域')
    if norm(g)!=norm(name):
        err=CaptureIssue('W13 · 识别到的群名不一致，请核对群名和标点')
        err.diagnostic=mismatch_info(w,g,name)
        err.count=count
        raise err
    return count

def probe(group):
    w=VisualBackend()
    try:
        open_window(w)
        try:return dict(ok=True,count=check_title(w,group))
        except CaptureIssue as exc:
            if not hasattr(exc,'diagnostic'):raise
            return dict(ok=False,message=str(exc),diagnostic=exc.diagnostic,count=exc.count)
    finally:w.close()

class LayoutRetry:
    """One-shot adaptation of Collector V3.4 geometry. No clicks or chat selection."""
    def __init__(self):
        self.state=None

    def align(self,w):
        from .wx_backend import visual_win32 as win
        from .wx_backend.visual_regions import target_window_size
        h=w._hwnd
        if not h or not win.is_wechat_window(h) or win.find_wechat_window()!=h:return
        if win.u32.IsIconic(h):return
        win.u32.SetForegroundWindow(h)
        w._boundary_key=None
        w.checked_pixels=None
        if win.u32.IsZoomed(h):return
        area=win.monitor_work_area(h)
        before=win.window_rect(h)
        if not before or not area:return
        width,height=target_window_size(area)
        x=max(area[0],min(before[0],area[2]-width))
        y=area[1]
        if win.position_window(h,x,y,width,height):
            self.state=(h,win.window_pid(h),before,win.window_rect(h))

    def restore(self):
        if self.state:
            from .wx_backend import visual_win32 as win
            h,pid,old,calibrated=self.state
            self.state=None
            if pid and calibrated and win.window_pid(h)==pid and win.is_wechat_window(h) and not win.u32.IsIconic(h) and not win.u32.IsZoomed(h) and win.window_rect(h)==calibrated:
                win.position_window(h,*old)

class Signal:
    def __init__(self,fn):self.emit=fn

class Session:
    def __init__(self,folder,group,stop,note,saved,backend=None,*,config_serial=None):
        self.config_serial=config_serial
        self.folder=Path(folder)
        self.folder.mkdir(parents=True,exist_ok=True)
        self.g=group
        self.stop=stop
        self.pulse=Signal(note)
        self.report=Signal(lambda _:None)
        self.saved=Signal(saved)
        self.wx=backend if backend is not None else VisualBackend()

    def focus(self,g):
        name,isgroup,_=parse_title(self.wx.read_title(foreground=False))
        return isgroup and norm(name)==norm(g) and not self.stop.is_set()

    def guard(self,g):
        return u32.GetForegroundWindow()==self.wx._hwnd and self.focus(g)

    def step(self,b,first):
        w=self.wx
        w._current_title=None
        w._current_is_group=False
        w.frame_blocks=[]
        w.own_preview=[];w.own_rows=[];w.own_quotes={};w.own_partial=set()
        msgs=w.get_messages(None,assume_switched=True,include_media=True)
        if self.stop.is_set():return 0
        if msgs is None:
            if not getattr(w,'accepted_frame',None) or w.frame_key!=w.accepted_frame:
                raise ValueError('画面不可读')
            return 0
        if not w._current_is_group:
            raise CaptureIssue('W21 · 当前帧群名或人数不清晰')
        if norm(w._current_title)!=norm(self.g):
            raise CaptureIssue('W22 · 当前窗口不匹配目标群')
        rows=Groups()._group_items(self.g,msgs,{'other_blocks':w.frame_blocks})
        for r in rows:
            if r['kind']=='file':r['name']=r['msg'].content
        for r in rows:r['top']=r['msg'].y or 0
        for y,body in w.own_rows:
            rows.append(dict(kind='self',content=body,sender='本人',top=y,quote=w.own_quotes.get(y,''),partial=y in w.own_partial,sig=('self','本人',Groups._norm_group_text(body))))
        rows.sort(key=lambda item:item['top'])
        if not rows and getattr(w,'keep_geometry',False):
            raise CaptureIssue('W23 · 群名匹配，暂未识别到消息，请显示最新文字')
        n=b.poll(self.g,rows,initial=first)
        w.accepted_frame=w.frame_key
        w.accepted_at=time.perf_counter()
        return n

    def run(self,pages=0,*,align_on_error=False):
        w=self.wx
        layout=LayoutRetry()
        try:
            open_window(w)
            for attempt in range(3):
                if self.stop.is_set():return
                try:
                    count=check_title(w,self.g)
                    break
                except CaptureIssue as exc:
                    if attempt==2 or str(exc).startswith('W10'):raise
                    if attempt==0 and align_on_error and not self.stop.is_set():
                        self.pulse.emit('首次标题识别未通过 · 正在校准窗口并重读')
                        layout.align(w)
                    else:self.pulse.emit(str(exc)+' · 正在重试 '+str(attempt+1)+'/2')
                    if self.stop.wait(.75 if align_on_error else .5):return
            if self.stop.is_set():return
            self.pulse.emit('群名已核对 · '+str(count)+' 人 · 正在读取首屏')
            if pages:
                self.pulse.emit('准备补读 · 请在 4 秒内切回目标微信群，保留前台')
                if self.stop.wait(4):return
                w.history_mode=True
                archive(self,self.folder,pages)
                return
            try:
                b=Bridge(self.folder,{self.g:[]},False,recover=False)
                b.config_serial=self.config_serial
            except Exception as exc:
                raise CaptureIssue('W30 · 无法打开采集库（'+type(exc).__name__+'）') from exc
            try:
                b.gap(self.g,'启动，停机期间覆盖未知')
                w.fast_live=True
                first=True;ok=None;count=0;observed=0
                while not self.stop.is_set():
                    try:
                        b.last_observed=0
                        count+=self.step(b,first)
                        observed+=b.last_observed
                        first=False;ok=True
                        self.pulse.emit('监听中 · 群标题已核对 · 本次采集 '+str(count)+' 条 · 新消息 '+str(observed)+' 条')
                    except Exception as exc:
                        if ok is not False:b.gap(self.g,'画面或群标题无法核对，可能漏读')
                        # Resuming a different or unreadable view must not replay old @s.
                        ok=False;first=True;w.accepted_frame=None
                        why=str(exc) if isinstance(exc,CaptureIssue) else 'W24 · 读取消息失败（'+type(exc).__name__+'）'
                        self.pulse.emit('暂停读取 · '+why+' · 自动重试')
                    self.stop.wait(.35 if ok else 2)
            finally:b.db.close()
        finally:
            try:layout.restore()
            finally:w.close()
