"""Adversarial pane and prefix checks using generated pixels only."""
from pathlib import Path
import sys
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole23 import *
from collector.runner import probe
cases=[
 ('flat-with-rule',title,True),('low-contrast',title,True),
 ('two-panes',title,False),('different','甲'+title,False),
 ('plus','+'+title,False),('shorter',title[1:],False),('punct',title[:-1]+'？',False)]
def write(name,rec):
    (ev/name).write_text(json.dumps(rec,ensure_ascii=False,indent=2),'utf8')
write('plan.json',cases)
results=[]
for case,name,accept in cases:
    im=render(125,True,alt=name,offset=40)
    d=ImageDraw.Draw(im)
    bx=round(349*1.25)
    if case=='flat-with-rule':
        d.rectangle((0,0,bx-1,im.height-1),fill='#202020')
        d.line((bx-1,0,bx-1,im.height-1),fill='#303030',width=1)
    elif case=='low-contrast':
        d.rectangle((0,0,bx-1,im.height-1),fill='#242424')
    elif case=='two-panes':
        d.rectangle((0,0,299,im.height-1),fill='#444444')
    d.rectangle((bx-61,136,bx-26,850),fill='#202020')
    d.text((bx-23,54),'+',font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',20),fill='#e3e3e3',anchor='lt')
    im.save(ev/(case+'.png'))
    with contextlib.ExitStack() as stack:
        mock(stack,125,[im])
        try:result=probe(title)
        except CaptureIssue as exc:result=dict(ok=False,message=str(exc))
        private=title not in str(result) and name not in str(result) and 'observed' not in result
        good=private and (result['ok']==accept)
        if accept:good=good and result.get('count')==5
        if case=='two-panes':good=good and result.get('message','').startswith('W11')
        results.append(dict(case=case,expected=accept,result=result,private=private,passed=good))
        print(case,result,good,flush=True)
        write('raw.json',results)
assert all(t['passed'] for t in results)
