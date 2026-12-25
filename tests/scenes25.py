"""Only isolated synthetic images; one task per root and one change after priming."""
from pathlib import Path
import sys
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from visual25 import *
import traceback

# ID, task, literal text, side, theme, expected member, pending count.
cases=[
('journal-in',journal,'@小序 每日复盘',False,True,'晴川',0),
('journal-self',journal,'@小序 每日复盘',True,True,'帆帆',0),
('diet-in',diet,'@小序 饮食打卡',False,True,'晴川',0),
('diet-self',diet,'@小序 饮食打卡',True,True,'帆帆',0),
('diet-daily-in',diet,'@小序 每日饮食打卡',False,True,'晴川',0),
('diet-daily-self',diet,'@小序 每日饮食打卡',True,True,'帆帆',0),
('day-light',general,'@小序 每日打卡',False,False,'晴川',0),
('literal-joined',diet,'@小序饮食打卡',True,True,'',1),
('other-admin',general,'@小序同学 每日打卡',True,True,'',0),
('task-by-name','每日速写','@小序 速写打卡',False,True,'晴川',0),
('new-daily','早读','@小序 每日早读打卡',True,True,'帆帆',0),
('question',diet,'@小序 饮食打卡？',False,True,'',1),
]
save('plan',cases)
out=[]
for case,task,text,mine,dark,target,pending in cases:
    try:
        result=test((case,'本人' if mine else '晴川',text,'',mine,bool(target)),125,task,dark)
        result['ok']=(result['saved']==1 and result['actual']==text and result['speaker']==('本人' if mine else '晴川')
                      and result['members']==([target] if target else []) and result['manual']==pending)
    except Exception:
        result=dict(id=case,ok=False,error=traceback.format_exc())
    out.append(result);save('raw',out);print(result,flush=True)
print('passed',sum(x['ok'] for x in out),'of',len(out),'model calls',len(model.calls))
assert not model.calls and all(x['ok'] for x in out)
