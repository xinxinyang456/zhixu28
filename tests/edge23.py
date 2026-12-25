from pathlib import Path
import sys,os,json,time,contextlib
root=Path.cwd().resolve()
assert sys.flags.isolated and not sys.flags.optimize and (root/'src/collector/runner.py').is_file()
run=sys.argv[1]
assert run.isascii() and run.replace('-','').isalnum()
lab=root/'lab'/run
ev=root/'evidence'/run
for q in (ev,lab):
 assert q.resolve()==q
 q.mkdir(parents=True)
os.chdir(lab)
for key in ('APPDATA','LOCALAPPDATA','HOME','USERPROFILE','TEMP','TMP','XDG_CACHE_HOME','XDG_CONFIG_HOME'):
 os.environ[key]=str(lab)
def guard(event,args):
 if event.startswith(('socket.','subprocess.')) and event!='socket.gethostname':raise RuntimeError(event)
sys.addaudithook(guard)
source=root/('lab/before22' if run.endswith('before') else '.')/'src'
assert (source/'collector/runner.py').is_file()
sys.path.insert(0,str(source))
print('PID',os.getpid(),sys.executable,lab)

from unittest.mock import patch
from PIL import Image,ImageDraw,ImageFont
import collector.wx_backend.visual_backend as vis
from collector.runner import Session,check_title,open_window,Bridge,CaptureIssue
import threading,sqlite3
def deny(*a,**k):raise AssertionError('desktop blocked')
title=sys.argv[2] if len(sys.argv)==3 else '一起自习吧！'
def render(scale,dark,variant=0,alt=None,offset=0):
    k=scale/100
    bg='#202020' if dark else '#ededed'
    ink='#e4e4e4' if dark else '#111111'
    im=Image.new('RGB',(round(985*k),round(815*k)),bg)
    d=ImageDraw.Draw(im)
    def rect(x,y,w,h,color):
        d.rectangle(tuple(round(t*k) for t in [x,y,x+w-1,y+h-1]),fill=color)
    def text(x,y,t,sz=16,bold=False,color=ink):
        ft=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh'+('bd' if bold else '')+'.ttc',round(sz*k))
        d.text((round(x*k),round(y*k)),t,font=ft,fill=color,anchor='lt')
    bx=309+offset
    rect(0,0,bx,815,'#303030' if dark else '#d6d6d6')
    rect(bx,70,680,1,'#373737' if dark else '#ddd')
    text(bx+17,43,(title if alt is None else alt)+' (5)',16)
    for j,body in enumerate(['今天上课','@小序 今天打卡','已经完成'][:1+variant]):
        y=180+j*110
        rect(bx+20,y,36,36,'#2d8dbc')
        text(bx+68,y,'小白',14,color='#999999')
        rect(bx+66,y+24,196,40,'#303030' if dark else '#ffffff')
        text(bx+78,y+35,body)
    return im
def mock(stack,dpi,snap):
    for name,val in dict(find_wechat_window=lambda:1,monitor_dpi_scale=lambda _:dpi,capture_window=lambda _:snap[0],position_window=deny,pull_window_into_view=deny).items():
        stack.enter_context(patch.object(vis,name,val))
    stack.enter_context(patch.object(vis.VisualBackend,'_ensure_not_iconic',return_value=False))
    stack.enter_context(patch.object(vis.VisualBackend,'_foreground',return_value=False))
    stack.enter_context(patch.object(vis,'u32',None))
from group_setup import read_header
cases=[]
for size in [15,16,18]:
 for x in [-3,0,5,13,20]:
    scale=125
    k=1.25
    img=render(scale,True)
    d=ImageDraw.Draw(img)
    d.rectangle([380,12,1010,90], fill='#202020')
    d.text((round((309+x)*k),56),title+' (5)',font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',round(size*k)),fill='#e3e3e3',anchor='lt')
    snap=[img]
    with contextlib.ExitStack() as stack:
        mock(stack,scale,snap)
        w=vis.VisualBackend()
        try:
            open_window(w)
            observed=w.read_title()
            name,grp,count=vis.parse_title(observed)
            rec=dict(left=x,size=size,count=count,observed=observed,expected=title,result='OK' if name==__import__('unicodedata').normalize('NFKC',title) and count==5 else 'W13' if grp else 'unreadable')
            cases.append(rec)
            print(rec,flush=True)
        finally:w.close()
    (ev/'raw.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2),'utf8')
assert all(r['result']=='OK' for r in cases)
