"""Local-only cases. From a new project root: python -I -B -X utf8 tests/checkin25.py fresh-run"""
from pathlib import Path
import sys
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole23 import *
from live_ops import Live,datetime,TZ,SourceError
from ledger import Ledger
from reader import query
from collector.groups import Groups
from collector.wx_backend.models import WeChatMessage,MessageType
clock=[datetime(2033,6,5,18,30,tzinfo=TZ)]
day='2033-06-05'
class NoModel:
    calls=[]
    def handle(self,d):self.calls.append(d);raise AssertionError('model config not permitted')
    def skill(self,*a,**kw):self.calls.append('call');raise AssertionError('model not permitted')
model=NoModel()
def save(name,data):
    (ev/(name+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),'utf8')
def case(id,task,sender,text,expect='',*,pending=False,kind='text',**extra):
    return dict(id=id,task=task,sender=sender,text=text,expect=expect,pending=pending,kind=kind,extra=extra)
diet='每日饮食打卡';journal='每日复盘';general='每日打卡'
cases=[
 case('diet-long',diet,'晴川','@小序 每日饮食打卡','晴川'),
 case('diet-short',diet,'帆帆','@小序 饮食打卡','帆帆'),
 case('daily',general,'晴川','@小序 每日打卡','晴川'),
 case('reflection',journal,'帆帆','@小序 每日复盘','帆帆'),
 case('own-bound',diet,'本人','@小序 饮食打卡','晴川',kind='self',selfMember='晴川'),
 case('own-unbound',general,'本人','@小序 每日打卡',kind='self',pending=True,roster='晴川'),
 case('alias',journal,'帆船组长','＠小序，每日复盘。','帆帆',aliases='帆船组长|帆帆'),
 case('other-alias',journal,'帆船组长','@小序 每日复盘',pending=True),
 case('no-sender',diet,'','@小序 饮食打卡',pending=True),
 case('ambiguous-self-label',diet,'本人','@小序 饮食打卡',pending=True,selfMember='晴川'),
 case('no-roster-check',diet,'晴川','@小序 饮食打卡',pending=True,confirmed=False),
 case('stale-day',diet,'晴川','@小序 饮食打卡',pending=True,taskday='2033-06-04'),
 # 25.1 changed these two acceptance criteria: topic is not a task ID; @ is optional.
 case('task-conflict',journal,'晴川','@小序 饮食打卡','晴川'),
 case('near-admin',diet,'晴川','@小序同学 饮食打卡'),
 case('no-space',diet,'晴川','@小序饮食打卡',pending=True),
 case('negation',diet,'晴川','@小序 今天不做饮食打卡',pending=True),
 case('question',diet,'晴川','@小序 饮食打卡？',pending=True),
 case('untagged',diet,'晴川','饮食打卡','晴川'),
 case('self-question',diet,'本人','@小序 截止几点？',kind='self',selfMember='帆帆'),
 case('quote-only',journal,'晴川','[引用 夏季：@小序 每日复盘] 收到',kind='quote',quote='夏季：@小序 每日复盘',main='收到'),
 case('reply',journal,'晴川','[引用 夏季：今天的任务] @小序 每日复盘','晴川',kind='quote',quote='夏季：今天的任务',main='@小序 每日复盘'),
 case('old',general,'晴川','@小序 每日打卡',old=True),
 case('not-admin-as-actor',diet,'小序','@小序 饮食打卡',pending=True),
]
def config(name,task,extra):
    return dict(dict(group=name,admin='小序',owner='演练账号',daily='23:00',due='21:00',lead=15,
       taskday=day,task=task,roster='晴川\n帆帆\n小序',confirmed=True,enable=False),
       **{k:v for k,v in extra.items() if k in ('roster','taskday','confirmed','selfMember','aliases')})
def row(sender,txt,kind='text'):
    return dict(kind=kind,sender=sender,content=txt,sig=('self' if kind=='self' else 't',sender,Groups._norm_group_text(txt)))
def data(h,g,serial=1):
    report=h.view(dict(gid=g,day=day))
    ro=query(h.dbpath,'live',g,day,now=clock[0])
    assert ro['report']==report['report'] and not ro['auto_send']
    ui=h.handle(dict(action='threadMessages',gid=g,channel='live',serial=serial))
    assert len(ro['items'])==ro['total'] and len(ui['items'])==ui['total']
    return dict(report=report['report'],items=ro['items'],version=ro['version'],thread=ui)
def run_case(c):
    name='合成'+c['id']
    h=Live(Ledger(lab/c['id']).path,model,True,lambda:clock[0])
    extra=c['extra'];gid=h.settings(config(name,c['task'],extra))['gid']
    b=Bridge(h.base/gid,{name:[]},recover=False)
    item=row(c['sender'],c['text'],c['kind'])
    entries=[row('帆帆','开始今天的任务')]
    if extra.get('old'):entries.append(item)
    try:
        t=clock[0].timestamp()
        b.poll(name,entries,t,True)
        if not extra.get('old'):entries.append(item)
        b.poll(name,entries,t+1)
        assert b.poll(name,entries,t+2)==0
    finally:b.db.close()
    h.ingest(gid);h.ingest(gid)
    result=data(h,gid)
    save(c['id'],result)
    entry=result['thread']['items'][0];r=result['report']
    reason=[]
    if r['checkins']!=([c['expect']] if c['expect'] else []):reason.append('recorded member')
    if c['pending']!=(r['manual']==[entry['id']]) or (not c['pending'] and r['manual']):reason.append('manual queue')
    if c['expect'] and entry.get('member')!=c['expect']:reason.append('thread attribution')
    if extra.get('quote') and (entry.get('quote')!=extra['quote'] or entry['body']!=extra['main']):reason.append('quote separation')
    if c['kind']=='self':
        with h.db() as db:assert db.execute('select count(*) from live_team').fetchone()[0]==0
    h=Live(h.dbpath,model,True,lambda:clock[0]);h.ingest(gid)
    assert result==data(h,gid)
    return dict(id=c['id'],status=entry['status'],registered=r['checkins'],pending=len(r['manual']),ok=not reason,diff=reason)
if __name__=='__main__':
    save('plan',cases)
    actual=[]
    for c in cases:
        try:r=run_case(c)
        except Exception as exc:r=dict(id=c['id'],ok=False,error=repr(exc))
        actual.append(r);save('raw',actual)
        if not r['ok']:print(r,flush=True)
    print('passed',sum(r['ok'] for r in actual),'of',len(cases),'model calls',len(model.calls))
    assert not model.calls and all(t['ok'] for t in actual)
