"""Synthetic isolation only. A daily clock change must not renew any approvals."""
from pathlib import Path
import sys,json,sqlite3
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import Bridge,Ledger,Live,config,clock,day,row,save,lab,query,SourceError,model
from brain import valid

save('expected',dict(
    initial=dict(mention=2,manual=1,answered=1),
    daily='Same queues across views, thread, badge and reader. Old request fails. New request may copy.',
    unchanged='No additional serial or log on identical settings form.',
    history='No event, review or saved report rewrite. Existing approvals stay closed.',
    reject=['legacy clock change','missing marker','other group marker','missing log','FAQ A-B-A',
            'notice','task','admin','withdrawn library','reapproved library'],
    rollback='Failed log insert cannot leave an approval marker for the next edit.'))
checks=[]
def check(name,ok):
    print('PASS' if ok else 'FAIL',name)
    checks.append(dict(case=name,passed=bool(ok)))
    save('result',checks)
def refused(callback):
    try:callback()
    except SourceError:return True
    return False
def group(name,**extra):
    global h,g,c
    h=Live(Ledger(lab/name).path,model,True,lambda:clock[0])
    c=dict(config('合成'+name,'晨读',{}),faq='借书地点 | 南楼\n还书地点 | 北楼\n取卡地点 | 西楼',**extra)
    if c.get('link'):
        c['faq']=c['faq'].split('\n',1)[1]
        linked(8,True)
    g=h.settings(c)['gid']
    b=Bridge(h.base/g,{c['group']:[]},recover=False)
    try:
        rows=[row('帆帆','开场')];t=clock[0].timestamp()
        b.poll(c['group'],rows,t,True)
        for s in ('借书地点','还书地点','取卡地点','几点开门'):
            rows.append(row('晴川','@小序 '+s+'？'))
        assert b.poll(c['group'],rows,t+1)==4
    finally:b.db.close()
    h.ingest(g)
    reply(event('取卡地点'),1,'close')
    with h.db(True) as db:
        db.execute('insert into live_reports values(?,?,?,?,?)',(g,day,'daily',clock[0].isoformat(),'{"serial":1}'))
def view(**kw):return h.view(dict(gid=g,day=day,**kw))
def event(q='借书地点'):return next(e for e in view()['events'] if q in e['body'])
def reply(e,n,op='copy'):
    return h.handle(dict(action='reply',gid=g,day=day,id=e['id'],serial=n,edit=e['edit'],
        queue='mention',operation=op,operator='合成教师'))
def form(**kw):
    v=view()
    return h.settings(dict(dict(v['cfg'],section='settings',gid=g,serial=v['serial']),**kw))
def frozen():
    with h.db() as db:
        return [[tuple(r) for r in db.execute('select * from '+table+' order by rowid')]
                for table in ('live_events','live_review','live_reports')]
def verify(label,valid):
    v=view();n=v['serial'];inbox=v['report']['inbox']
    ro=query(h.dbpath,'live',g,day,now=clock[0])
    thread=h.handle(dict(action='threadMessages',gid=g,channel='live',serial=n))
    badge=h.handle(dict(action='badge'))['manual']
    group_badge=h.handle(dict(action='threads'))['items'][0]['manualQuestions']
    save(label,dict(web=v,reader=ro,thread=thread,badge=badge,catalog=group_badge))
    count=1 if valid else 3
    check(label+' queues',len(inbox['mention'])==3-count and len(inbox['manual'])==count
        and len(inbox['answered'])==1 and not inbox['checks']
        and all({e['id'] for e in view(filter=k)['events']}==set(inbox[k]) for k in ('mention','manual','answered')))
    check(label+' reader',ro['report']==v['report'] and not ro['auto_send'] and not ro['report']['send'])
    check(label+' badges',badge==group_badge==thread['manualQuestions']==count)
    check(label+' thread',sum(bool(e['draft']) for e in thread['items'])==3-count)
    e=event()
    check(label+' eligibility',(e['queue']=='mention' and not e.get('obsolete')) if valid else
          (e['queue']=='manual' and e.get('obsolete')))
    if valid:check(label+' fresh copy',not refused(lambda:reply(e,n)) and reply(e,n)==dict(text=e['draft'],sent=False))
    else:check(label+' reject copy',refused(lambda:reply(e,n)) and refused(lambda:reply(e,n,'close')))
group('clock')
verify('initial',True)
old=event();original=frozen()
check('advance once',form(daily='21:27')['serial']==2)
verify('changed',True)
check('old requests blocked',all(refused(lambda:reply(old,1,op)) for op in ('copy','close','transfer'))
      and refused(lambda:form(serial=1,daily='21:28')))
form(daily='23:00')
verify('clock_back',True)
unchanged=form()
with h.db() as db:
    check('same settings',unchanged['serial']==3 and db.execute('select count(*) from live_config_log').fetchone()[0]==3)
check('unchanged history',frozen()==original)
for name,changes in [('admin',dict(admin='小禾')),('notice',dict(notice=day+' | 改期')),('task',dict(task='晚读'))]:
    group(name);form(daily='21:00',**changes);form(daily='20:00')
    verify(name,False)
group('knowledge')
for n,faq in enumerate(('借书地点 | 临时地点',c['faq']),1):
    h.save_knowledge(dict(c,gid=g,serial=n,faq=faq,link=''))
form(daily='21:00')
verify('knowledge_aba',False)
group('legacy')
h.settings(dict(c,gid=g,serial=1,daily='21:00'))
verify('legacy',False)
other=dict(c,group='合成隔离')
other_gid=h.settings(other)['gid']
h.settings(dict(other,gid=other_gid,section='settings',serial=1,daily='21:00'))
verify('different_group',False)
form(daily='22:00')
verify('legacy_then_clock',False)
group('gap')
form(daily='21:00');form(daily='20:00')
with h.db(True) as db:
    if db.execute("select 1 from sqlite_master where type='table' and name='live_daily_changes'").fetchone():
        db.execute('delete from live_daily_changes where gid=? and serial=2',(g,))
verify('missing_marker',False)
group('log_gap')
form(daily='21:00')
with h.db(True) as db:
    db.execute('delete from live_config_log where gid=? and serial=1',(g,))
verify('missing_log',False)
group('rollback')
form(daily='21:00')
with h.db(True) as db:
    db.execute("""create trigger fixture_stop before insert on live_config_log
        when new.serial=3 begin select raise(abort,'fixture failure'); end""")
try:form(daily='20:00')
except sqlite3.IntegrityError:pass
else:raise AssertionError('synthetic log failure not raised')
with h.db(True) as db:
    db.execute('drop trigger fixture_stop')
    present=db.execute("select 1 from sqlite_master where type='table' and name='live_daily_changes'").fetchone()
    check('clock markers only',present and [r[1] for r in db.execute('pragma table_info(live_daily_changes)')]==['gid','serial']
          and [tuple(r) for r in db.execute('select * from live_daily_changes')]==[(g,2)])
check('serial rolled back',view()['serial']==2)
form(task='晚读')
verify('no_rollback_leak',False)
def linked(version,approved):
    entry=dict(id='K026',approved=approved,questions=['借书地点'],answer='南楼')
    faq=valid(dict(members={},tasks={},faq=[entry]))
    with h.db(True) as db:
        db.execute("insert or ignore into streams values('linked','gen',0,'b',?,1,'','')",(json.dumps({'群':'合成题库'}),))
        db.execute("insert or replace into configs values('linked',?,?)",(version,json.dumps(faq)))
group('approved',link='linked')
form(daily='21:00');verify('approved',True)
linked(9,False);verify('revoked',False)
linked(10,True);form(daily='20:00');verify('reapproved',False)
check('no model',not model.calls)
print('TOTAL',len(checks),'failed',sum(not x['passed'] for x in checks))
assert all(x['passed'] for x in checks)

