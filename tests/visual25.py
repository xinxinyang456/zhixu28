"""Full frame OCR through Session and Live, generated pixels, no Win32 or actual source."""
from pathlib import Path
import sys
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
from unittest.mock import patch
room='春芽读书会'
# Controls. Bubble contents which equal common interface captions must survive.
plan=[
 ('side-label','晴川','开学了','',False,False),
 ('orphan','晴川','', '',False,False),
 ('green-control','','','',True,False),
 ('button-as-text','晴川','发送','',False,False),
 ('long-speaker','清风读书小组第九小队','今天阅读','',False,False),
 ('left-quote','晴川','收到','请查收',False,False),
 ('right-quote','本人','收到','请查收',True,False),
 ('quote-mention','晴川','收到','@小序 每日打卡',False,False),
 ('left-member','晴川','@小序 每日打卡','',False,True),
 ('right-member','本人','@小序 每日打卡','',True,True)]
def picture(case,n,body,quote,mine,scale=125,dark=True,empty=False):
    im=render(scale,dark,0,room);d=ImageDraw.Draw(im);k=scale/100
    if empty:return im
    def rect(x,y,w,h,c):d.rectangle([round(i*k) for i in (x,y,x+w-1,y+h-1)],fill=c)
    def label(x,y,t,size=16,ink='#ededed'):
        ft=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',round(size*k))
        d.text((round(x*k),round(y*k)),t,font=ft,fill=ink,anchor='lt')
    right=985-76
    y=330
    if case=='green-control':
        rect(600,y,126,38,'#35d28d');label(613,y+8,'发送',ink='#101010')
        return im
    rect(985-58 if mine else 329,y,36,36,'#3179bd')
    if not mine:label(377,y,n,14,'#a0a0a0')
    if case=='orphan':
        label(630,y+61,'打开设置');label(610,y+112,'返回底部')
        return im
    w=194 if len(body)>4 else 80
    x=right-w if mine else 375
    b=y if mine else y+24
    rect(x,b,w,40,'#35d28d' if mine else ('#303030' if dark else '#ffffff'))
    label(x+12,b+10,body,16,'#101010' if mine or not dark else '#ededed')
    if case=='side-label':
        label(708,b+10,'返回底部',14)
    if quote:
        ax=(right-240 if mine else x)
        rect(ax+6,b+48,2,26,'#353536' if dark else '#e1e1e1')
        label(ax+18,b+52,'青山：'+quote,14,'#a8a8a8' if dark else '#757575')
    return im
def test(record,scale=125,task=general,dark=True):
    case,n,body,q,mine,check=record
    snap=[picture(case,n,body,q,mine,scale,dark=dark,empty=True)]
    h=Live(Ledger(lab/case).path,model,True,lambda:clock[0])
    g=h.settings(config(room,task,dict(selfMember='帆帆')))['gid']
    with contextlib.ExitStack() as stack:
        mock(stack,scale,snap)
        w=vis.VisualBackend();stack.callback(w.close)
        open_window(w);assert check_title(w,room)==5
        w.fast_live=True
        s=Session(h.base/g,room,threading.Event(),lambda *_:None,None,w)
        b=Bridge(s.folder,{room:[]},recover=False)
        stack.callback(b.db.close)
        with patch('collector.core.time.time',return_value=clock[0].timestamp()):
            assert s.step(b,True)==1
            snap[0]=picture(case,n,body,q,mine,scale,dark=dark)
            snap[0].save(ev/(case+'.png'))
            new=s.step(b,False)
            visual=dict(left=w.frame_blocks,right=w.own_rows)
            assert s.step(b,False)==0
        h.ingest(g)
        state=data(h,g);save(case,dict(visual=visual,view=state))
        got=state['thread']['items'][0]
        result=dict(id=case,saved=new,actual=got['body'],speaker=got['sender'],quote=got.get('quote',''),manual=state['thread']['manual'],members=state['report']['checkins'])
        ok=(new==0 if not body else new==1 and got['body']==body and got['sender']==n)
        if q:ok=ok and q in result['quote']
        result['ok']=ok and not result['manual'] and result['members']==(['帆帆' if mine else n] if check else [])
        return result
if __name__=='__main__':
    save('plan',plan)
    out=[]
    for rec in plan:
        try:a=test(rec)
        except Exception as e:
            if not out:__import__('traceback').print_exc()
            a=dict(id=rec[0],error=repr(e),ok=False)
        out.append(a);save('raw',out)
        print(a,flush=True)
    print('passed',sum(r['ok'] for r in out),'of',len(out))
    assert not model.calls and all(x['ok'] for x in out)
