"""Frozen 27 user journey. Run via isolated251.ps1 on a new lab."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import Bridge,Ledger,Live,config,clock,day,model,row,save,lab,query,SourceError
import json,os
from datetime import timedelta
def start():
    return Live(Ledger(lab/'data').path,model,True,lambda:clock[0])
h=start()
name='合成航海营'
faq='如何领取教材？ | 到资料区领取。\n借阅期是1.5天吗 | 请按36小时归还。\n课程在哪开 | A区\n课程在哪开？ | B区'
cfg=dict(config(name,'每日打卡',{}),faq=faq)
g=h.settings(cfg)['gid']
g2=h.settings(dict(cfg,owner='第二个合成账号'))['gid']
checks=[]
def verify(k,ok,actual=None):
    checks.append(dict(test=k,passed=bool(ok),observed=actual))
    save('checks',checks)
    print('PASS' if ok else 'FAIL',k)
def must_reject(k,act):
    try:act()
    except SourceError as err:verify(k,True,str(err))
    else:verify(k,False)
def view(t='',gid=g,**opts):
    return h.handle(dict(action='view',gid=gid,day=day,filter=t,**opts))
def subset(t,**kw):return [e['body'] for e in view(t,**kw)['events']]
def event(body):return next(x for x in view()['events'] if x['body']==body)
def decision(e,queue='manual',op='save',**kwargs):
    return dict(dict(action='reply',operation=op,queue=queue,gid=g,id=e['id'],serial=view()['serial'],day=day,edit=e['edit'],operator='合成老师',reply='请向课程组提交申请。',note='补充申请说明'),**kwargs)
def compare(label):
    raw=view(); report=raw['report']
    read=query(h.dbpath,'live',g,day,now=clock[0])
    thread=h.handle(dict(action='threadMessages',channel='live',gid=g,serial=raw['serial']))
    save(label,dict(live=raw,reader=read,thread=thread))
    verify(label+'-report-read-and-draft',report==read['report'] and not read['auto_send'] and not report['send'])
    verify(label+'-counter',len(subset('manual'))==thread.get('manualQuestions',-1)==len(report.get('inbox',{}).get('manual',[])))
    verify(label+'-separate',not set(subset('mention')).intersection(subset('manual')))
    return read
def feed(group,gid,first,inputs):
    b=Bridge(h.base/gid,{group:[]},recover=False)
    try:
        rows=[row('帆帆',first)]
        t=clock[0].timestamp()
        b.poll(group,rows,t,True)
        rows.extend(row(*r) for r in inputs)
        b.poll(group,rows,t+1)
        again=b.poll(group,rows,t+2)
    finally:b.db.close()
    h.ingest(gid);h.ingest(gid)
    return again
known='@小序 如何领取教材'
un='@小序 如何申请调班？'
dk='@小序 写作打卡'
ok='打卡'
light='@小序 请假'
conflict='@小序 课程在哪开？'
decimal='@小序 借阅期是15天吗？'
ask='@小序 如何打卡？'
first='@小序 这是启动前的问题吗？'
inputs=[('晴川',known),('帆帆',un),('晴川',ok),('云朵',dk),('晴川',conflict),('帆帆',decimal),('小暖',light),('帆帆',ask),
        ('本人','@小序 明天上课吗？','self'),('晴川','@小序儿 退费吗？'),('晴川','[引用 帆帆：@小序 旧问题] 收到','quote')]
save('inputs',dict(inputs=inputs,first=first,config=cfg,expect=dict(mention=[known],manual=[ask,decimal,conflict,un],checks=[light,dk])))
again=feed(name,g,first,inputs)
bodies=[e['body'] for e in view()['events'] if e['mode'] in ('新消息','首屏')]
verify('identical capture no duplicate',again==0 and len(bodies)==len(set(bodies))==len(inputs)+1,bodies)
before=compare('before')
for code,want in [('mention',[known]),('manual',[ask,decimal,conflict,un]),('checks',[light,dk])]:
    got=subset(code)
    verify(code+'-only',got==want,got)
k=event(known)
verify('approved exact answer without model',k.get('draft')=='到资料区领取。' and k.get('basis') and not model.calls,k)
verify('registration-kept',before['report']['checkins']==['晴川'] and not any(q['q'] in (light,dk) for q in before['report']['unknown']))
verify('manual search',subset('manual',search='打卡')==[ask],subset('manual',search='打卡'))
verify('same group different owner',not view('manual',g2)['events'] and not view('mention',g2)['events'])
if not all(x['passed'] for x in checks):
    print('FIRST STAGE',len(checks),'failures',sum(not x['passed'] for x in checks));sys.exit(1)
verify('correct check-in and leave suggestions',[(i['body'],i['checkKind']) for i in view('checks')['events']]==[(light,'请假'),(dk,'打卡')])
verify('copy without write',h.handle(decision(k,'mention','copy'))['text']=='到资料区领取。' and event(known)['edit']==0)
item=event(un)
req=decision(item)
must_reject('wrong account',lambda:h.handle(dict(req,gid=g2)))
must_reject('wrong queue',lambda:h.handle(dict(req,queue='mention')))
must_reject('wrong day',lambda:h.handle(dict(req,day='2033-06-04')))
must_reject('check-in cannot be answered',lambda:h.handle(decision(event(dk))))
h.handle(req)
must_reject('old edit',lambda:h.handle(req))
verify('draft remains pending',un in subset('manual') and event(un)['qaReview']['reply']==req['reply'])
v=compare('replied-draft')['version']
h=start()
verify('reboot preserves draft',v==compare('restart')['version'] and event(un)['qaReview']['reply']==req['reply'])
h.handle(decision(event(un),op='close'))
verify('close leaves queue remains in history',un not in subset('manual') and subset('answered')==[un])
verify('manual note in daily draft',any(q['q']==un and q['note']=='补充申请说明' and q['resolved'] for q in view()['report']['unknown']))
h.handle(decision(k,'mention','transfer',reply='',note='与本期不符'))
verify('manual transfer hides original draft',known in subset('manual') and not subset('mention'))
must_reject('no copying rejected answer',lambda:h.handle(decision(k,'mention','copy')))
h.handle(decision(event(known),op='skip',reply=''))
verify('skip is not a reply',event(known)['qaReview']['state']=='无需回复' and known not in subset('manual'))
d=event(dk)
h.handle(dict(action='review',gid=g,serial=1,id=d['id'],edit=d['edit'],member='帆帆',operator='合成老师',decision='打卡',note='补核名单'))
verify('review isolated',subset('checks')==[light] and sorted(view()['report']['checkins'])==['帆帆','晴川'])
compare('handled')
stale=decision(event(ask))
h.settings(dict(cfg,serial=1,gid=g,faq=faq+'\n一周几天|7天'))
must_reject('settings changed',lambda:h.handle(stale))
verify('no model',not model.calls)
clock[0]=clock[0].replace(hour=23,minute=1);h.schedule()
snap=compare('daily')
verify('timed draft consistent',snap['saved']['report']['inbox']==snap['report']['inbox'] and not snap['saved']['report']['send'])
# A blocked case and more than a page of each kind. Records are filtered before LIMIT.
def page_cases():
    group='合成翻页'
    gid=h.settings(dict(cfg,group=group))['gid']
    records=[('小北',f'@小序 未知问题{i}？') for i in range(64)]+[(f'新学员{i}','读书打卡') for i in range(71)]
    feed(group,gid,'前情',records)
    firstpage=view('manual',gid);tail=view('manual',gid,offset=60)
    verify('first page',len(firstpage['events'])==60 and firstpage['more'] and firstpage['events'][0]['body']==records[63][1])
    verify('last page',len(tail['events'])==4 and not tail['more'] and tail['events'][-1]['body']==records[0][1])
    verify('checks page',len(view('checks',gid,offset=60)['events'])==11)
    verify('isolated badges',not view('mention',gid)['events'] and len(view('manual',g)['events'])==3)
page_cases()
print('TOTAL',len(checks),'failures',sum(not x['passed'] for x in checks))
assert all(x['passed'] for x in checks)
