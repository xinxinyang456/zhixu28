"""Synthetic daily facts. Use tests/isolated251.ps1 with a new test id."""
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import Ledger,Live,clock,config,day,lab,model,save
from live_ops import entry,snapshot

h=Live(Ledger(lab/'data').path,model,True,lambda:clock[0])
cfg=config('合成日报测试群','每日打卡',dict(roster='甲\n乙\n丙'))
g=h.settings(cfg)['gid']
other=h.settings(dict(cfg,owner='合成第二账号'))['gid']
checks=[]
def verify(name,passed):
    checks.append(dict(test=name,passed=bool(passed)))
    save('checks',checks)
    print('PASS' if passed else 'FAIL',name)
    assert passed,name

with h.db(True) as db:
    def add(eid,sender,body,status='待人工',mode='新消息',kind='text',gid=g,date=day,**fields):
        db.execute('insert into live_events values(?,?,?,?,?,?,?,?,?,?,0)',
                   (gid,eid,date,date+'T18:00:00+08:00',sender,body,kind,mode,status,
                    json.dumps(dict(admin='小序',cfg=1,**fields),ensure_ascii=False)))
    add('1','甲','打卡','已登记',member='甲',mark='打卡')
    add('2','甲','复盘打卡','自动登记',member='甲',mark='打卡',automatic=True)
    add('3','甲','@小序 请假','已登记',member='甲',mark='请假')
    add('4','丁','打卡','已登记',member='丁',mark='打卡')
    add('5','乙','@小序 请假',intents=['请假'],attendance=dict(member='丙'))
    add('6','丙','@小序 收到',missing=True)
    add('7','乙','@小序 明天上课吗？',missing=True)
    add('8','丙','@小序 明天上课吗?','已处理',mode='档案补录',intents=['提问'],decision='已处理')
    add('9','甲','@小序 如何借书','拟答',intents=['提问'],draft='不可摘录的答案',faqVersion=None)
    add('10','甲','[引用 乙：明天上课吗？] @小序 收到',kind='quote',missing=True)
    add('11','本人','@小序 本人问题？',kind='self',status='仅归档')
    add('12','外部','@小序 其他群？',gid=other,missing=True)
    add('13','外部','@小序 其他日期？',date='2033-06-04',missing=True)
    add('14','外部','@小序 历史？',mode='首屏',missing=True)
    add('15','','采集断点',mode='缺口',status='仅归档')
    report=snapshot(db,g,day,clock[0])
    c=json.loads(db.execute('select cfg from live_groups where gid=?',(g,)).fetchone()[0])
    events=[entry(r) for r in db.execute("select * from live_events where gid=? and day=? and mode in ('新消息','档案补录') order by stamp,rowid",(g,day))]
save('snapshot',report)
from live_daily import describe

inputs=json.dumps([c,report,events],ensure_ascii=False)
r=describe(c,report,events)
save('facts',r)
verify('repeatable JSON without mutation',r==json.loads(json.dumps(describe(c,report,events))) and inputs==json.dumps([c,report,events],ensure_ascii=False))
verify('roster, overlap, outside and denominator',[r[k] for k in ('base','checked','leave','outside','overlap','rate')]==[3,1,1,1,1,33.3])
verify('unknown is not zero',all(r[k] is None for k in ('headcount','missing','coveragePct','gapMinutes','errorCount','checkState')))
verify('questions by event, excerpts by text',r['questions']==3 and len(r['topics'])==2 and {t['id'] for t in r['topics']} in ({'7','9'},{'8','9'}))
verify('no invented content',all(t['text'] in next(e['body'] for e in events if t['id']==e['id']) for t in r['topics']))
verify('only actual senders with active tickets',0<len(r['attention'])<=3 and all(a['label']==next(e['sender'] for e in events if a['id']==e['id']) and a['id'] in report['inbox']['manual']+report['inbox']['checks'] for a in r['attention']))
verify('no cross-account, quotes or draft disclosure',not any(s in json.dumps(r,ensure_ascii=False) for s in ('其他群','其他日期','历史','本人问题','不可摘录的答案','引用')))
for change in (dict(confirmed=False),dict(taskday='2033-06-04'),dict(task='新任务')):
    d=describe(dict(c,**change),dict(report,task='',roster=None),events)
    verify('unconfirmed or wrong day/task '+str(change),d['base'] is d['rate'] is d['outside'] is None and d['checked']==2)
for state,rows,total,want in [('unknown',4,None,None),('mismatch',4,6,None),('equal',4,6,None),('equal',4,4,4)]:
    d=describe(dict(c,directory=dict(countState=state,rows=rows,total=total)),report,events)
    verify('headcount '+str((state,rows,total)),d['headcount']==want)
for ok,want in [(True,'核对成功'),(False,'核对失败')]:
    d=describe(c,dict(report,check=dict(ok=ok,at=clock[0].isoformat())),events)
    verify('last check only '+want,d['checkState']==want and d['errorCount'] is d['coveragePct'] is None)
def sample(items,**queues):
    inbox={k:queues.get(k,[]) for k in report['inbox']}
    sample_report=dict(report,checkins=[],leave=[],inbox=inbox)
    return describe(c,sample_report,items)

blank=sample([])
verify('no data, no inferred absences',blank['questions'] is blank['missing'] is None and not blank['attention'] and not blank['topics'])
registration=sample([events[4]],checks=['5'])
verify('registration is not a question',registration['questions']==0 and registration['attention']==[dict(label='乙',reason='待核对登记',id='5')])
ambiguous=sample([events[5]],manual=['6'])
verify('unclassified is not a confirmed question',ambiguous['questions'] is None and not ambiguous['topics'])
mixed=dict(events[6],intents=['请假','提问'],attendance=dict(member='甲'),admin='小序')
both=sample([mixed],manual=['7'],checks=['7'])
verify('mixed event counted once',both['questions']==1 and len(both['attention'])==1 and both['attention'][0]['label']=='乙')
closed=sample([dict(mixed,qaReview=dict(state='已处理'))],answered=['7'],checks=['7'])
verify('closed question leaves registration open',closed['questions']==1 and closed['attention'][0]['reason']=='待核对登记')
skipped=sample([dict(mixed,qaReview=dict(state='无需回复'))],answered=['7'])
verify('dismissed question',not skipped['topics'] and not skipped['attention'] and not skipped['questions'])
bad=[dict(events[6],id=str(i),sender=s) for i,s in enumerate(('本人','昵称待核','系统','小序','昵称…','@甲','合成日报测试群',''))]
verify('no inferred identity',not sample(bad,manual=[e['id'] for e in bad])['attention'])
many=[dict(events[6],id=str(i),sender='合成'+str(i),body='@小序 第'+str(i)+'章'+('练习'*50)+'？') for i in range(9)]
limited=sample(many,manual=[e['id'] for e in many])
verify('cap excerpts and displays only',limited['questions']==9 and len(limited['topics'])==len(limited['attention'])==3 and max(len(t['text']) for t in limited['topics'])<=80)
misleading=[dict(events[6],id=str(i),kind=k,body=b) for i,(k,b) in enumerate([
    ('text','@小序 这是什么颜色的说明书已上传'),('file','@小序 附件？'),('text','@小序 ？'),('text','@小序 就这么'),('text','@小序 https://example.invalid/?')])]
verify('ignore files, punctuation, fragments and links',not sample(misleading,manual=[e['id'] for e in misleading])['topics'])
quoted=[dict(events[6],id=str(i),mode='档案补录',kind='文字',body='@小序 '+prefix+'甲几点开课？') for i,prefix in enumerate(('引用：','> ','[引用 ','回复:'))]
verify('unparsed quoted lines are not questions',not sample(quoted,manual=[e['id'] for e in quoted])['topics'])
held=dict(events[6],body='@小序 还未开放',cfg=0,draft='过期拟答')
verify('obsolete draft does not prove a question',not sample([held],manual=['7'])['topics'])
late=dict(events[6],time='2033-06-06T00:00:00+08:00')
verify('out-of-day utterance excluded',not sample([late],manual=['7'])['topics'] and not sample([late],manual=['7'])['attention'])
verify('no model calls',not model.calls)
print('Passed',len(checks),'daily checks')
