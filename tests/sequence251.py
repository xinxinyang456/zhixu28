"""A paused scene and two genuinely different same-text events. No real source."""
from pathlib import Path
import sys
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin251 import *

first=row('小林','开始练习')
work=row('一组清泉','@小序 写作打卡 阿波罗号')
short=row('清风','打卡')
mine=row('本人','@小序 测试打卡','self')
second=row('小林','打卡')
question=row('清风','@小序 打卡了吗？')
negative=row('小林','今天还没打卡')
quoted=dict(row('小林','明白','quote'),quote='清风：打卡')
# Each expectation is cumulative, including a second distinct bubble by one person.
A=['晴川'];B=A+['清风'];C=B+['小林'];D=C+['帆帆']
sequence=[
    ('start',[first],True,0,[],0,0),
    ('resume-after-pause',[work],True,0,[],0,0),
    ('same-screen',[],False,0,[],0,0),
    ('quote-no-claim',[quoted],False,1,[],0,0),
    ('negative',[negative],False,2,[],0,0),
    ('live-identical-caption',[work],False,3,A,1,0),
    ('capture-again',[],False,3,A,1,0),
    ('other-speaker',[short],False,4,B,2,0),
    ('same-member-new-bubble',[short],False,5,B,3,0),
    ('same-content-other-member',[second],False,6,C,4,0),
    ('bound-self',[mine],False,7,D,5,0),
    ('pending-question',[question],False,8,D,5,1),
    ('restart',[],True,8,D,5,1),
    ('idle',[],False,8,D,5,1),
]
save('plan',sequence)
h,g,b=setup(spec('sequence','',task='测试打卡'))
def reopen():
    global h,b
    b.db.close()
    h=Live(h.dbpath,model,True,lambda:clock[0])
    b=Bridge(h.base/g,{NAME:[]},recover=False);b.config_serial=1
rows=[];log=[]
try:
    for i,(label,append,reset,n,people,marks,pending) in enumerate(sequence):
        if i and reset:reopen()
        rows+=append;clock[0]=START+timedelta(seconds=i+1)
        saved=b.poll(NAME,rows,clock[0].timestamp(),reset)
        assert b.poll(NAME,rows,clock[0].timestamp()+.1)==0
        h.ingest(g);h.ingest(g);s=data(h,g)
        r=s['report'];events=[m for m in s['items'] if m.get('automatic')]
        raw=[dict(eid=x['id'],who=x['member'],body=x['body']) for x in events]
        live=s['thread']['items']
        with h.db() as db:
            cursor=db.execute('select cursor from live_groups where gid=?',(g,)).fetchone()[0]
            records=[r[0] for r in db.execute("select eid from live_events where gid=? and status='自动登记' order by rowid desc",(g,))]
        maxid=b.db.execute('select max(rowid) from events').fetchone()[0]
        actual=dict(messages=r['messages'],checkins=r['checkins'],marks=len(raw),manual=len(r['manual']))
        required=dict(messages=n,checkins=sorted(people),marks=marks,manual=pending)
        same=actual==required and len(live)==len(rows) and records==[m['eid'] for m in raw]
        same=same and r['automatic']==sorted(people) and cursor==maxid and not r['send'] and not model.calls
        if label=='resume-after-pause':
            same=same and live[0]['mode']=='首屏' and not live[0]['automatic']
            assert '阿波罗号' in live[0]['body']
        if label=='live-identical-caption':
            pair=[x for x in live if '阿波罗号' in x['body']]
            same=same and [x['mode'] for x in pair]==['新消息','首屏'] and [x['automatic'] for x in pair]==[True,False]
        if label in ('restart','idle'):same=same and s['version']==log[-1]['version']
        save('step-'+str(i),s)
        log.append(dict(id=label,saved=saved,cursor=cursor,maxid=maxid,version=s['version'],expected=required,actual=actual,marks=raw,ok=same))
        save('raw',log)
    for time,kind in [(START.replace(hour=20,minute=50),'follow'),(START.replace(hour=23,minute=1),'report')]:
        clock[0]=time;h.schedule();h.schedule()
        snap=h.view(dict(gid=g,day=day))['saved'][kind]['data']
        save(kind,snap)
        ok=snap['checkins']==sorted(D) and snap['automatic']==sorted(D) and snap['messages']==8 and not snap['send']
        log.append(dict(id=kind,expected=sorted(D),actual=snap['checkins'],ok=ok));save('raw',log)
    assert not list((h.base/g/'commands').iterdir()) and not model.calls
finally:b.db.close()
print('passed',sum(t['ok'] for t in log),'of',len(log),'no models',not model.calls)
assert all(t['ok'] for t in log)
