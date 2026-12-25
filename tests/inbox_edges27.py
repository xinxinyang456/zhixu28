"""Scope, approval, stale answers, simultaneous registration and QA. No network."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import Bridge,Ledger,Live,config,clock,day,row,save,lab,query,SourceError
from brain import valid
class Stub:
    def __init__(self):self.calls=[]
    def handle(self,payload):
        assert payload['action']=='read'
        return dict(revision='isolated',model='demo')
    def skill(self,rev,prompt,args):
        self.calls.append(args)
        assert rev=='isolated'
        if '失效' in args['text']:raise RuntimeError('synthetic failure')
        if 'candidates' in args:
            return dict(id='问0' if '借书' in args['text'] else '问1' if '交通' in args['text'] else 'invented',draft='禁止输出')
        return dict(intents=['请假','提问'] if '请假' in args['text'] else ['提问'])
stub=Stub()
h=Live(Ledger(lab/'db').path,stub,True,lambda:clock[0])
checks=[]
def check(label,ok):
    print('PASS' if ok else 'FAIL',label)
    checks.append(dict(case=label,passed=bool(ok)))
    save('result',checks)
def refused(callback):
    try:callback()
    except SourceError:return True
    return False
def group(name,**kwargs):
    global g,c
    c=dict(config(name,'晨读',{}),faq='借书地点 | 图书馆\n交通路线 | 北门\n交通路线？ | 东门')
    c.update(kwargs);g=h.settings(c)['gid']
def post(entries):
    b=Bridge(h.base/g,{c['group']:[]},recover=False)
    try:
        rows=[row('帆帆','开场')];t=clock[0].timestamp()
        b.poll(c['group'],rows,t,True)
        for i,s in enumerate(entries):rows.append(row(['晴川','帆帆'][i%2],'@小序 '+s))
        assert b.poll(c['group'],rows,t+1)==len(entries)
    finally:b.db.close()
    h.ingest(g)
    while h.process():pass
def state(label=''):
    v=h.view(dict(gid=g,day=day))
    if label:
        r=query(h.dbpath,'live',g,day,now=clock[0])
        assert v['report']==r['report'] and not r['auto_send'] and not r['report']['send']
        save(label,dict(web=v,reader=r))
    return {e['body'][4:]:e for e in v['events'] if e['mode']=='新消息'}
def reply(e,op,via='manual'):
    return h.handle(dict(action='reply',gid=g,serial=1,day=day,id=e['id'],edit=e['edit'],queue=via,
        operation=op,operator='合成讲师',reply='请核对凭证。',note='保留活动依据'))
def mark(e,kind):
    return h.handle(dict(action='review',gid=g,serial=1,day=day,id=e['id'],edit=e['edit'],registrationOnly=True,
        operator='合成教师',member=e['sender'],decision=kind,note='已核身份'))
a,b,d='我请假，如何延期？','我请假，还能补课吗？','我请假，在哪里借书？'
cases=[a,b,d,'借书地点？','交通怎么走？','网络失效怎么办？','交通路线？']
save('expected',dict(inputs=cases,plain='Exact local answer first. No model use for exact or conflicting exact. Failures and conflicting candidates stay pending.',
    mixed='Either order. Marking a leave must not resolve a question, and closing a question must not approve leave. Pending and draft are mutually exclusive.',
    stale='Revoked or stale approved entry must not be copied. Same serial from wrong group or stale edit rejected. Local drafts must not lock an unrelated task.'))
group('虚构混合营',enable=True,modelRevision='isolated')
post(cases);s=state('mixed')
check('no model on unique or conflicting exact',not any(x['text'][4:] in (cases[3],cases[6]) for x in stub.calls))
check('no prose from model',s[d]['draft']=='图书馆' and '禁止输出' not in str(s))
check('contradictory candidate from model',s[cases[4]]['queue']=='manual' and not s[cases[4]].get('draft'))
check('model failure',s[cases[5]]['queue']=='manual')
check('two work types, not two answers',s[a]['needsCheck'] and s[a]['queue']=='manual' and s[d]['needsCheck'] and s[d]['queue']=='mention')
reply(s[a],'close')
a1=state()[a]
check('question first',a1['queue']=='answered' and a1['needsCheck'] and not a1.get('mark'))
check('old mark rejected',refused(lambda:mark(s[a],'请假')))
mark(a1,'请假');a2=state()[a]
check('both done',a2['mark']=='请假' and not a2['needsCheck'] and a2['queue']=='answered')
mark(s[b],'请假');b1=state()[b]
check('register first',b1['mark']=='请假' and not b1['needsCheck'] and b1['queue']=='manual')
check('stale question rejected',refused(lambda:reply(s[b],'close')))
reply(b1,'save');reply(state()[b],'close')
b2=state()[b];check('no loss after QA',b2['mark']=='请假' and b2['queue']=='answered' and b2['note']=='已核身份')
mark(s[d],'忽略')
s=state('both')
check('ignore record only',s[d]['queue']=='mention' and not s[d]['needsCheck'] and not s[d].get('mark'))
check('active draft can still be copied',reply(s[d],'copy','mention')['text']=='图书馆')
check('ignored registration not counted',not h.view(dict(gid=g,day=day))['report']['detected']['请假'])
# This fixture supplies a local already-materialized shared FAQ; no external sources.
def linked(v,approved):
    faq=valid(dict(members={},tasks={},faq=[dict(id='K026',approved=approved,questions=['借阅证在哪里','从哪领借阅证'],answer='一楼服务台'),
                                     dict(id='K027',approved=False,questions=['自习室开放吗'],answer='草稿内容')]))
    with h.db(True) as db:
        db.execute("insert or ignore into streams values('linked','gen',0,'b',?,1,'','')",(json.dumps({'群':'合成题库'}),))
        db.execute("insert or replace into configs values('linked',?,?)",(v,json.dumps(faq)))
linked(8,True);group('合成共享库',link='linked')
post(['从哪领借阅证？','自习室开放吗','在别处领借阅证吗？'])
s=state('faq8');e=s['从哪领借阅证？']
check('approved alternative wording',e.get('draft')=='一楼服务台' and e.get('faqVersion')==8 and 'K026' in e['basis'])
check('unapproved blocked',not s['自习室开放吗'].get('draft'))
linked(9,False);s=state('faq9')
check('withdrawn moves to queue',s['从哪领借阅证？']['queue']=='manual' and s['从哪领借阅证？']['obsolete'])
check('cannot copy old',refused(lambda:reply(e,'copy','mention')))
check('old action rejected',refused(lambda:reply(e,'close','mention')))
linked(10,True)
check('no resurrection after ABA',state()['从哪领借阅证？']['queue']=='manual')
check('same count on thread',h.handle(dict(action='threadMessages',gid=g,channel='live',serial=1))['manualQuestions']==3)
group('虚构问答营')
post(['何时补课？']);z=state()['何时补课？'];reply(z,'save')
check('no session lock from reply alone',not refused(lambda:h.settings(dict(c,gid=g,serial=1,task='每日写作'))))
group('虚构登记营')
post(['晨读打卡','何时补课？'])
e=state()['晨读打卡']
h.handle(dict(action='review',gid=g,serial=1,id=e['id'],edit=e['edit'],operator='演练',decision='打卡',member='晴川'))
check('keep lock from manual registration',refused(lambda:h.settings(dict(c,gid=g,serial=1,task='每日写作'))))
save('double',stub.calls)
print('TOTAL',len(checks),'failed',sum(not i['passed'] for i in checks))
assert all(i['passed'] for i in checks)
