"""Offline end-to-end live report check. Run with isolated251.ps1 and a new Id."""
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import Bridge,Ledger,Live,clock,config,day,lab,model,query,row,save

def start():
    return Live(Ledger(lab/'data').path,model,fixture=True,clock=lambda:clock[0])

h=start()
name='合成日报班'
cfg=dict(config(name,'每日打卡',dict(roster='小甲\n小乙\n小丙')),
         faq='如何领取教材？|合成资料区',daily='19:00')
gid=h.settings(cfg)['gid']
other=h.settings(dict(cfg,owner='合成另一账号',daily='18:40'))['gid']
checks=[]
def verify(test,ok):
    checks.append(dict(test=test,passed=bool(ok)))
    save('checks',checks)
    print('PASS' if ok else 'FAIL',test)
    assert ok,test

def view(group=gid,**opts):
    return h.handle(dict(action='view',gid=group,day=day,**opts))

def compare(stage,group=gid):
    live=view(group)
    read=query(h.dbpath,'live',group,day,now=clock[0],limit=1)
    saved={k:v['data'] for k,v in live['saved'].items()}
    save(stage,dict(report=live['report'],saved=live['saved'],version=read['version']))
    verify(stage+' live + read-only',read['report']==live['report'] and read['saved']==saved
           and read['auto_send'] is False and live['report']['send'] is False)
    return read

def frozen_rows():
    with h.db() as db:
        return [tuple(r) for r in db.execute(
            'select gid,day,kind,stamp,snapshot from live_reports order by gid,day,kind')]

# Use normal bridge ingestion. The first screen has a question and is out of scope.
bridge=Bridge(h.base/gid,{name:[]},recover=False)
try:
    t=clock[0].timestamp()
    rows=[row('小甲','@小序 旧问题会进入日报吗？')]
    bridge.poll(name,rows,t,True)
    rows.extend([row('小甲','打卡'),row('小甲','复盘打卡'),row('小乙','@小序 请假'),
                 row('小甲','@小序 如何领取教材？'),row('小丙','@小序 今天几点上课？')])
    bridge.poll(name,rows,t+1)
    verify('repeated poll',bridge.poll(name,rows,t+2)==0)
finally:
    bridge.db.close()
h.ingest(gid)
h.ingest(gid)
pending=view(filter='checks')['events']
verify('leave waiting for decision',len(pending)==1 and pending[0]['sender']=='小乙')
leave=pending[0]
h.handle(dict(action='review',gid=gid,day=day,serial=1,id=leave['id'],edit=leave['edit'],
              member='小乙',decision='请假',registrationOnly=True,operator='合成老师',note='假条核对'))
before=compare('registered')
d=before['report']['daily']
verify('unique attendance and separate leave',[d[k] for k in ('base','checked','leave','rate','missing')]==[3,1,1,33.3,None])
verify('questions and real speakers',d['questions']==2 and len(d['topics'])==2 and
       [a['label'] for a in d['attention']]==['小丙'] and all('旧问题' not in a['text'] for a in d['topics']))
verify('full snapshot despite filter',view(search='无匹配合成关键词')['report']==before['report'])
verify('same name, separate account',view(other)['report']['daily']['checked']==0 and not view(other)['events'])

# Shift just the daily clock. The approved answer and attendance must survive.
changed=dict(cfg,gid=gid,serial=1,section='settings',daily='18:40')
serial=h.settings(changed)['serial']
verify('clock change retains FAQ and facts',serial==2 and len(view(filter='mention')['events'])==1
       and view()['report']['daily']==d)
clock[0]=clock[0].replace(minute=39,second=59)
h.schedule()
verify('not before requested minute',not frozen_rows())
clock[0]=clock[0].replace(minute=40,second=0)
# Seed only the other account with a synthetic pre-28 draft. Retain formatting
# so that a parse/rewrite of old JSON cannot pass the byte comparison.
legacy=dict(view(other)['report'],focus='本机汇总')
legacy.pop('daily')
raw=json.dumps(legacy,ensure_ascii=False,indent=2)
with h.db(True) as db:
    db.execute('insert into live_reports values(?,?,?,?,?)',(other,day,'report',clock[0].isoformat(),raw))
h.schedule()
timed=compare('timed')
stored=timed['saved']['report']
verify('scheduled facts frozen at the requested minute',stored==dict(timed['report'],focus='本机汇总')
       and view()['saved']['report']['at']==clock[0].isoformat() and stored['send'] is False)
frozen=frozen_rows()
verify('one per account, no rewrite',len(frozen)==2 and any(r[0]==other and r[-1]==raw for r in frozen))
h=start()
clock[0]=clock[0].replace(minute=45)
h.schedule()
rebooted=compare('restarted')
verify('restart retains version and saved bytes',timed['version']==rebooted['version'] and frozen_rows()==frozen)
h.settings(dict(changed,serial=serial,roster='小乙\n小丙'))
h.schedule()
latest=compare('roster-changed')
verify('changed cohort recomputed only for live view',latest['report']['daily']['base']==2
       and latest['report']['daily']['checked']==0 and latest['report']['daily']['leave']==1
       and latest['report']['inbox']['checks'] and latest['saved']['report']==stored)
try:
    query(h.dbpath,'live',gid,day,version=timed['version'],now=clock[0])
except ValueError:
    stale=True
else:
    stale=False
verify('old reader version rejected',stale and latest['version']!=timed['version'])
h=start()
h.schedule()
old=compare('legacy',other)
verify('legacy draft untouched after repeated schedule and reboot',old['saved']['report']==legacy
       and 'daily' in old['report'] and 'daily' not in old['saved']['report'] and frozen_rows()==frozen)
verify('no model or live session',not model.calls and h.fixture and not h.running())
print('Passed',len(checks),'report flow checks')
