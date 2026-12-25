"""Offline: no actual windows, accounts, settings or network. Never supply a real name."""
import sys
from pathlib import Path
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole23 import *
from collector.runner import probe
from group_setup import read_header
target='春芽讨论室'
tests=[
 ('gap-dark',125,True,0,'gap','',True),
 ('gap-light',100,False,0,'gap','',True),
 ('gap-hidpi',150,True,20,'gap','',True),
 ('drag',125,True,45,'drag','',True),
 ('no-avatars',125,True,44,'empty','',True),
 ('divider',125,True,0,'divider','',True),
 ('clean',125,True,0,'clean','',True),
 ('real-prefix',125,True,0,'gap','A',False),
 ('real-plus',125,True,0,'clean','+',False),
 ('real-stroke',125,True,0,'clean','一',False),
 ('real-suffix',125,True,0,'gap','suffix',False),
 ('direct-chat',125,True,0,'clean','direct',False),
 ('second-layout',125,True,45,'drag','A',False)]
def frame(scale,dark,offset,kind,extra,variant):
    k=scale/100
    bx=309+offset
    label=target+'甲' if extra=='suffix' else target if extra=='direct' else extra+target
    im=render(scale,dark,-1 if kind=='empty' else variant,label,offset)
    d=ImageDraw.Draw(im)
    ink='#e4e4e4' if dark else '#111111'
    bg='#202020' if dark else '#ededed'
    font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',round(16*k))
    def fill(x1,y1,x2,y2,c):
        d.rectangle(tuple(round(z*k) for z in (x1,y1,x2,y2)),fill=c)
    if kind=='gap':fill(bx-46,114,bx-15,664,bg)
    if kind in ('gap','drag','empty'):
        d.text((round((bx-19)*k),round(43*k)),'+',font=font,fill=ink,anchor='lt')
    if kind=='divider':
        fill(bx-2,1,bx-1,813,'#444444')
    if extra=='direct':
        fill(bx+1,34,bx+300,67,bg)
        d.text((round((bx+17)*k),round(43*k)),target,font=font,fill=ink,anchor='lt')
    return im
plan=[dict(id=i,dpi=z,dark=d,offset=x,layout=kind,extra=p,accept=ok,
           expected=('probe 5, header 5, session 1/1/0, then W22 and 2 persisted' if kind!='empty' else 'probe 5, header 5') if ok else 'reject before collection')
      for i,z,d,x,kind,p,ok in tests]
def write(name,data):
    (ev/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),'utf8')
write('plan.json',plan)
cases=[]
for t in plan:
    name=t['id']; dpi=t['dpi']; kind=t['layout']
    def make(v=0,p=t['extra']):return frame(dpi,t['dark'],t['offset'],kind,p,v)
    image=make()
    image.save(ev/(name+'.png'))
    snap=[image]
    rec=dict(t);cases.append(rec)
    with contextlib.ExitStack() as stack:
        mock(stack,dpi,snap)
        w=vis.VisualBackend()
        try:
            try: rec['probe']=probe(target)['ok']
            except CaptureIssue as e:rec['probe']=False;rec['reject']=str(e)[:3]
            if kind=='drag':snap[0]=render(dpi,t['dark'],0,target)
            open_window(w)
            if kind=='drag':
                rec['before']=check_title(w,target)
                snap[0]=image
            rec['syntheticRead']=w.read_title(foreground=False)
            rec['boundary']=w._boundary_x
            rec['realEdge']=round((309+t['offset'])*dpi/100)
            try:rec['count']=check_title(w,target)
            except CaptureIssue as e:rec['reject']=str(e)[:3]
            if not t['accept']:
                rec['ok']=not rec['probe'] and 'count' not in rec and rec.get('reject') in ('W11','W12','W13')
            elif rec.get('count')==5:
                rec['setup']=read_header(image,w._boundary_x,dpi/125,vis.ocr_image)['group']==target if w._boundary_x else False
                rec['ok']=rec['probe'] and rec['setup']
                if kind!='empty':
                    s=Session(lab/name,target,threading.Event(),lambda x:None,None,w)
                    b=Bridge(s.folder,{target:[]},False,recover=False)
                    stack.callback(b.db.close)
                    w.fast_live=True
                    rec['first']=s.step(b,True)
                    snap[0]=make(1)
                    rec['new']=s.step(b,False)
                    rec['same']=s.step(b,False)
                    snap[0]=make(2,'A')
                    try:s.step(b,False)
                    except CaptureIssue as e:rec['switch']=str(e)[:3]
                    rec['saved']=b.db.execute("select count(*) from events where json_extract(body,'$.type')='message'").fetchone()[0]
                    rec['ok']=rec['ok'] and [rec[k] for k in ('first','new','same','saved')]==[1,1,0,2] and rec.get('switch')=='W22'
            else:rec['ok']=False
        except Exception as exc:rec.update(ok=False,error=repr(exc))
        finally:w.close()
    write('raw.json',cases)
    print(name,rec.get('boundary'),rec.get('realEdge'),rec.get('syntheticRead'),rec.get('reject'),rec.get('error'),rec['ok'],flush=True)
print('passed',sum(r['ok'] for r in cases),'of',len(cases))
assert all(r['ok'] for r in cases)
