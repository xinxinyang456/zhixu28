"""Read-only multi-frame OCR history. Pages stay separate from live commands."""
import time,uuid,unicodedata
from pathlib import Path
from .core import write
from .groups import Groups

def normalize(s):
    return ''.join(unicodedata.normalize('NFKC',s or '').split())

def sig(r):
    return (r['side'],normalize(r['sender']),r['kind'],normalize(r['text']),r.get('fingerprint'))

def combine(older,newer,shift=0,prior=None):
    a,b=list(map(sig,older)),list(map(sig,newer[:len(older)]))
    for n in range(min(len(a),len(b)),0,-1):
        if a[-n:]==b[:n]:
            if shift and prior:
                if n>len(prior) or any(abs(x['y']-y['y']-shift)>12 for x,y in zip(older[-n:],prior[:n])):
                    continue
            return older[:-n]+newer,n
    return older+newer,0

def frame(w,g,folder,page):
    w._current_title=None
    w._current_is_group=False
    w.own_rows=[];w.own_quotes={}
    w.frame_blocks=[]
    w.history_lines=[]
    w.frame_pixels=None
    msgs=w.get_messages(None,assume_switched=True,include_media=True)
    if not w._current_is_group or unicodedata.normalize('NFKC',w._current_title or '').strip()!=unicodedata.normalize('NFKC',g).strip():
        raise ValueError('群标题或人数无法复核，已停止')
    rows=[]
    for item in Groups()._group_items(g,msgs,{'other_blocks':w.frame_blocks}):
        block=item['block']
        row=dict(side='other',sender=item['sender'] if item['sender']!=g else None,
                 text=item['content'],kind=item['kind'],quote=item.get('quote',''),y=item['msg'].y or 0,page=page)
        if item['kind'] in ('image','emoji'):
            row['fingerprint']=block.get('fingerprint')
        rows.append(row)
    for y,body in w.own_rows:
        rows.append(dict(side='self',sender='本人',text=body,kind='self',quote=w.own_quotes.get(y,''),y=y,page=page))
    rows.sort(key=lambda x:x['y'])
    return rows,w.history_lines

def roll(task,steps):
    from .wx_backend.visual_win32 import window_rect,u32
    import ctypes,ctypes.wintypes as wt
    w=task.wx
    if not task.guard(task.g): raise ValueError('已切换窗口或群名不匹配，停止滚动')
    x,y,width,height=window_rect(w._hwnd)
    l,t,r,b=w._message_region
    px=x+int(width*(l+r)/2)
    py=y+int(height*(t+b)/2)
    if not (-32768<=px<=32767 and -32768<=py<=32767):raise ValueError('屏幕坐标超出范围')
    # Deliver the wheel only to this verified WeChat window. Never click or type.
    result=ctypes.c_size_t()
    send=ctypes.windll.user32.SendMessageTimeoutW
    send.argtypes=[wt.HWND,wt.UINT,wt.WPARAM,wt.LPARAM,wt.UINT,wt.UINT,ctypes.POINTER(ctypes.c_size_t)]
    if task.stop.is_set() or u32.GetForegroundWindow()!=w._hwnd: raise ValueError('滚动已取消')
    steps=max(1,steps)
    if not send(w._hwnd,0x020A,((steps*120)&65535)<<16,(px&65535)|((py&65535)<<16),2,1200,ctypes.byref(result)):
        raise ValueError('微信没有响应滚动操作')

def archive(task,data,limit):
    w,g=task.wx,task.g
    if not task.focus(g):raise ValueError('请确认目标群名及人数标识可见')
    folder=data/'history'/(time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:5])
    folder.mkdir(parents=True)
    rows=[]
    gaps=[]
    stride=1
    index=0
    started=time.monotonic()
    repeats=0
    previous=None
    prior=[]
    reused=0
    reason='达到读取上限'
    try:
        for page in range(1,limit+1):
            if task.stop.is_set():reason='手动停止';break
            if page>1:
                roll(task,stride if repeats==0 else 0)
                if task.stop.wait(.27 if not repeats else 1.2):reason='手动停止';break
            w.motion_shift=0
            w.reused_lines=0
            chunk,lines=frame(w,g,folder,page)
            index=page
            state=(list(map(sig,chunk)),lines)
            reused+=w.reused_lines
            if previous==state and not w.motion_shift:
                repeats+=1
                if repeats>=3:
                    reason='连续三次画面无变化，可能到顶、加载延迟或滚动未生效'
                    break
                continue
            repeats=0
            # Keep the checked merged output only.
            previous=state
            merged,overlap=combine(chunk,rows,w.motion_shift,prior)
            prior=chunk
            if not chunk or (rows and not overlap):gaps.append(page)
            stride=2 if len(chunk)>=4 and (not rows or overlap>=2) else 1
            rows=merged
            task.pulse.emit(f'补读历史 · 第 {page} 屏 · {time.monotonic()-started:.1f} 秒 · 已识别 {len(rows)} 条 · 待核对 {len(gaps)} 屏 · 复用 {reused} 行')
            if chunk:task.report.emit('第 '+str(page)+' 屏最早一条 · '+(chunk[0]['sender'] or '昵称未知')+' · '+chunk[0]['text'][:70])
    except Exception as e:
        reason=str(e)
    finally:
        write(folder/'history.json',dict(group=g,source='ocr_history',complete=False,pages=index,
             reused_lines=reused,elapsed_seconds=round(time.monotonic()-started,2),stop_reason=reason,check_pages=gaps,rows=rows))
        task.saved.emit(str(folder))
