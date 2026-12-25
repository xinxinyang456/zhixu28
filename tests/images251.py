"""Offline real OCR -> Collector -> Live. Keep display and recognition checks separate."""
from pathlib import Path
import sys,traceback
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
import visual25 as v
from visual25 import *
cases=[
 ('short','打卡',False,True,'晴川',0),
 ('own-short','打卡',True,True,'帆帆',0),
 ('at','@小序 打卡',False,True,'晴川',0),
 ('topic','写作打卡',False,True,'晴川',0),
 ('topic-light','复盘打卡',False,False,'晴川',0),
 ('caption','@小序 写作打卡 阿波罗号',False,True,'晴川',0),
 ('caption-other','写作打卡 阿波罗号',False,True,'晴川',0),
 ('caption-own','@小序 写作打卡 阿波罗号',True,True,'帆帆',0),
 ('bound','@小序 测试打卡',True,True,'帆帆',0),
 ('negate','@小序 今天不打卡',False,True,'',1),
 ('negative-short','还没打卡',False,True,'',0),
 ('question','@小序 打卡吗',False,True,'',1),
 ('question-plain','打卡？',False,True,'',0),
 ('near','@小序同学 打卡',False,True,'',0)]
def img(case,n,body,quote,mine,scale=125,dark=True,empty=False):
    im=render(scale,dark,0,room)
    if empty:return im
    d=ImageDraw.Draw(im);k=scale/100
    def rect(x,y,w,h,c):d.rectangle([round(i*k) for i in (x,y,x+w-1,y+h-1)],fill=c)
    f=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',round(16*k))
    sm=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',round(14*k))
    w=int(d.textlength(body,font=f)/k+26)
    x=985-76-w if mine else 375
    rect(985-58 if mine else 329,330,36,36,'#3179bd')
    if not mine:d.text((round(377*k),round(330*k)),n,font=sm,fill='#a0a0a0',anchor='lt')
    y=330 if mine else 354
    rect(x,y,w,40,'#35d28d' if mine else ('#303030' if dark else '#ffffff'))
    d.text((round((x+12)*k),round((y+10)*k)),body,font=f,fill='#101010' if mine or not dark else '#ededed',anchor='lt')
    return im
def run_visual(admin):
    original=v.config
    def site(name,task,extra):
        return dict(original(name,task,extra),admin=admin)
    sample=[(i,b.replace('小序',admin),*rest) for i,b,*rest in cases]
    save('plan',sample)
    out=[]
    with patch.object(v,'picture',img),patch.object(v,'config',site):
        for case,body,mine,dark,who,pending in sample:
            try:
                name='本人' if mine else '晴川'
                a=v.test((case,name,body,'',mine,bool(who)),125,'测试打卡',dark)
                a['literal']=a['actual']==body
                a['ok']=a['saved']==1 and a['speaker']==name and a['members']==([who] if who else []) and a['manual']==pending
            except Exception:
                a=dict(id=case,ok=False,literal=False,error=traceback.format_exc())
            print(a,flush=True)
            out.append(a);save('raw',out)
    print('business passed',sum(x['ok'] for x in out),'of',len(out),'literal',sum(x['literal'] for x in out),'calls',len(model.calls))
    assert not model.calls and all(x['ok'] for x in out)
if __name__=='__main__':run_visual('小序')
