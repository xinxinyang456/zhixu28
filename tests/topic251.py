"""Subject boundaries: labels, proxy requests and non-declarative replies."""
import sys,json
from pathlib import Path
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin251 import *
plan=[
 yes('code','代码打卡'),yes('algebra','代数打卡 第三章'),
 yes('topic-spaces','@小序 英语听力打卡：第 2 天'),
 yes('hashed','#写作打卡# 阿波罗号'),yes('bare-full','@小序\u2005打卡！'),
 spec('for-others','代打卡'),spec('proxy','代同学打卡'),spec('another-person','我替别人打卡'),
 spec('not-a-claim','打卡 不打了'),spec('negative-title','写作打卡 没成功'),spec('cancel','复盘打卡 取消'),
 spec('ask-first','打卡 可以吗？'),spec('ask-end','打卡了没有'),spec('nomatch','@其他组 复盘打卡'),
]
save('plan',plan)
actual=[]
for c in plan:
    try:actual.append(run(c))
    except Exception:actual.append(dict(id=c['id'],ok=False,error=traceback.format_exc()))
    save('raw',actual)
print('passed',sum(a['ok'] for a in actual),'of',len(actual),[a['id'] for a in actual if not a['ok']])
assert not model.calls and all(a['ok'] for a in actual)
