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
sys.path.insert(0,str(root/'src'))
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
if __name__=='__main__':
    cases=[]
    def save():
        (ev/'raw.json').write_text(json.dumps(cases,ensure_ascii=False,indent=2),'utf-8')
    for scale,dark,offset in [(100,True,0),(125,True,0),(150,True,0),(125,False,0),(125,True,55),(125,True,-30)]:
        snap=[render(scale,dark,offset=offset)]
        rec=dict(dpi=scale,dark=dark,offset=offset,expected='confirmed title, count=5, first screen=1, next @=1, replay=0, different group rejected')
        cases.append(rec)
        t=time.monotonic()
        with contextlib.ExitStack() as stack:
            mock(stack,scale,snap)
            w=vis.VisualBackend()
            try:
                open_window(w)
                rec['boundary']=w._boundary_x
                rec['observed']=w.read_title(foreground=False)
                rec['count']=check_title(w,title)
                s=Session(lab/str(len(cases)),title,threading.Event(),lambda x:None,None,w)
                b=Bridge(s.folder,{title:[]},False,recover=False)
                stack.callback(b.db.close)
                w.fast_live=True
                rec['first']=s.step(b,True)
                snap[0]=render(scale,dark,1,offset=offset)
                rec['new']=s.step(b,False)
                rec['replay']=s.step(b,False)
                rec['texts']=[json.loads(r[0]).get('text') for r in b.db.execute("select body from events where json_extract(body,'$.type')='message'")]
                snap[0]=render(scale,dark,2,'一起写作吧！',offset)
                try:s.step(b,False)
                except CaptureIssue as e:rec['wrong']=str(e)[:3]
                rec['ok']=rec['first']==1 and rec['new']==1 and rec['replay']==0 and rec['count']==5 and rec.get('wrong')=='W22' and len(rec['texts'])==2 and __import__('live_ops').mention(rec['texts'][1],'小序')
            except Exception as exc:rec.update(ok=False,error=repr(exc))
            finally:w.close()
        rec['seconds']=round(time.monotonic()-t,3)
        save()
        print(rec,flush=True)
    assert all(r['ok'] for r in cases)
