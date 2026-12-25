"""26 member directory exercise. All inputs are generated, offline and group-scoped."""
import sys,os,copy,base64,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
from datetime import timedelta

name='合成读书营'
def base(n=name,**kw):
    return {**config(n,'每周练习',{}),'roster':'','confirmed':False,**kw}
h=Live(Ledger(lab/'business').path,model,True,lambda:clock[0])
book='姓名,群昵称,成员编号\n'+''.join(f'成员{i:04},窗边{i:04},STU{i:05}\n' for i in range(1,521))
save('plan',dict(large=520,expected='数量相符，不证明全员',rename='同一个本地成员、不同昵称、旧称不再自动记',old='保留旧任务、人工、自动、游标',blocked='同名或弱身份等待人工，两群及过期请求隔离',bodies=['写作打卡 春雷','打卡','复盘打卡','@小序 打卡','打卡？']))
save('input',dict(group=name,table=book))
results=[]
def check(case,expect,actual):
    ok=actual==expect
    results.append(dict(id=case,expected=expect,actual=actual,ok=ok))
    save('raw',results)
    print('PASS' if ok else 'FAIL',case)
    if not ok:raise AssertionError((case,expect,actual))
def preview(conf,imp):return h.handle(dict(conf,action='directoryPreview',directoryImport=imp))
def listed(conf):return h.handle(dict(conf,action='directoryList'))
def commit(c,imp,p):
    a=h.handle(dict(c,action='save',directoryImport={**imp,'digest':p['digest']}))
    return {**c,**a}
def install(c,x):
    p=preview(c,x)
    return commit(c,x,p)
def denied(fn):
    try:fn()
    except SourceError:return True
    return False
def count(table):
    with h.db() as db:return db.execute('select count(*) from '+table).fetchone()[0]
def state(c,tag):
    v=h.view(dict(gid=c['gid'],day=day))
    r=query(h.dbpath,'live',c['gid'],day,now=clock[0])
    assert r['report']==v['report'] and not r['auto_send'] and not r['report']['send']
    save(tag,dict(view=v,reader=r))
    return v

c=base()
x=dict(text=book,total=520)
try:p=preview(c,x)
except SourceError as exc:
    save('raw',[dict(id='bulk-preview',expected=520,actual=str(exc),ok=False)])
    raise
check('bulk-preview',[520,520,0,'equal'],[p['summary'][k] for k in ('rows','linked','manual','countState')])
check('silent-last','成员0520',p['rows'][-1]['label'])
check('read-only-preview',0,count('live_groups'))
check('id-not-returned',False,'STU00001' in json.dumps(p))
check('different-count','mismatch',preview(c,dict(x,total=521))['summary']['countState'])
check('unknown-count','unknown',preview(c,dict(text=book))['summary']['countState'])
check('tamper-blocked',True,denied(lambda:commit(c,dict(x,text=book.replace('成员0001','替换目标')),p)))
c=commit(c,x,p)
check('directory-only',['','每周练习',False],[state(c,'directory')['cfg'][k] for k in ('roster','task','confirmed')])
check('before-talk',520,listed(c)['summary']['rows'])
check('reapply-no-new-directory-rev',1,install(c,x)['serial'] and count('live_directory'))
c['serial']+=1
check('unchanged-identity',p['rows'][0]['ref'],listed(c)['rows'][0]['ref'])
c.update(confirmed=True,roster='\n'.join(a['label'] for a in p['rows']),selfMember='成员0520')
c.update(h.settings(c))
check('adopt-all-explicitly',520,state(c,'adopt')['report']['roster'])
frames={}
def speak(c,who,txt='打卡',kind='text'):
    key=c['gid'];room=c['group']
    b=Bridge(h.base/key,{room:[]},recover=False)
    try:
        b.config_serial=c['serial']
        f=frames.setdefault(key,[row('无关发言者','首屏')])
        clock[0]+=timedelta(seconds=1)
        if len(f)==1:assert b.poll(room,f,clock[0].timestamp(),True)==1
        f.append(row(who,txt,kind))
        clock[0]+=timedelta(seconds=1)
        assert b.poll(room,f,clock[0].timestamp())==1
        assert b.poll(room,f,clock[0].timestamp()+.01)==0
    finally:b.db.close()
    h.ingest(key);h.ingest(key)
    v=h.view(dict(gid=key,day=day))
    return v['events'][0]
m1=speak(c,'窗边0001','写作打卡 春雷')
check('initial-id-link',['成员0001',True],[m1.get('member'),m1.get('automatic')])
check('self-binding','成员0520',speak(c,'本人','打卡','self').get('member'))
check('same-text-late-member','成员0519',speak(c,'窗边0519').get('member'))
pre=state(c,'before-rename')
before=copy.deepcopy(c)
ren=dict(x,text=book.replace('窗边0001','新星一号'))
p2=preview(c,ren)
check('same-stable-number',[p['rows'][0]['ref'],'成员0001'],[p2['rows'][0][k] for k in ('ref','label')])
c=commit(c,ren,p2)
check('stale-preview',True,denied(lambda:commit(before,ren,p2)))
check('stale-read',True,denied(lambda:listed(before)))
check('history-kept',pre['events'],state(c,'after-rename')['events'])
check('new-nickname','成员0001',speak(c,'新星一号','@小序 打卡').get('member'))
check('old-nickname','待人工',speak(c,'窗边0001','复盘打卡')['status'])
check('no-fallback-to-name','待人工',speak(c,'成员0001')['status'])
check('one-person-one-count',['成员0001','成员0519','成员0520'],state(c,'post')['report']['checkins'])
check('weak-id-not-used',False,'STU00001' in str(state(c,'no-identifiers')))
unrelated=base('合成新群',owner='另一个本机账号')
un=preview(unrelated,x)
check('group-scoped-ref',False,p['rows'][0]['ref']==un['rows'][0]['ref'])
check('wrong-group-preview',True,denied(lambda:commit(unrelated,x,p)))
check('old-role-no-relabel','待人工',speak(c,'小序','@小序 打卡')['status'])
other=base('合成换号群')
d=dict(text='姓名,群昵称,成员编号,微信号\n甲,同名,A01,WX_A\n乙,同名,A02,WX_B\n丙,星1,A03,\n丙,星2,A04,\n丁,弱关联,,WX_D\n戊,短号,,\n己,撞号甲,A07,\n庚,撞号乙,A07,\n辛,,A09,\n壬,小序,A10,\n癸,书生,A11,\n')
p3=preview(other,d);save('collisions',p3)
check('preserve-every-row',11,len(p3['rows']))
check('no-silent-merge',True,all(not r['auto'] for r in p3['rows'][:10]) and p3['rows'][-1]['auto'])
check('do-not-store-or-return-raw-accounts',False,any(id in str(p3) for id in ['WX_D','WX_A','A01']))
other=commit(other,d,p3)
check('directory-is-not-roster',None,state(other,'people')['report']['roster'])
check('confirms-required',True,all(r['reason'] for r in listed(other)['rows'][:10]))
w=base('合成弱标识')
q=dict(text='姓名,群昵称,微信号\n学生甲,旧名,we-test-000\n学生乙,小舟,\n')
check('without-id-all-pending',2,preview(w,q)['summary']['manual'])
w=install(w,{**q,'decisions':{'1':'+','2':'+'}})
check('human-create',['学生甲','学生乙'],[y['label'] for y in listed(w)['rows']])
w.update(confirmed=True,roster='学生甲\n学生乙')
w.update(h.settings(w))
check('manually-bound','学生甲',speak(w,'旧名')['member'])
qnew=dict(text=q['text'].replace('旧名','新名'))
check('name-change-with-weak-id',False,preview(w,qnew)['rows'][0]['auto'])
w=install(w,qnew)
event=speak(w,'新名')
check('unproven-change-not-guessed','待人工',event['status'])
w=install(w,dict(stored=True,decisions={'1':'学生甲','2':'学生乙'}))
check('no-review-replay','待人工',state(w,'manual-link')['events'][0]['status'])
check('after-explicit-link','学生甲',speak(w,'新名','复盘打卡')['member'])
check('earlier-not-replaced',['学生甲'],state(w,'confirmed')['report']['checkins'])
check('no-wechat-storage',False,'we-test-000' in str(listed(w)))
w2=install(w,dict(stored=True,changes={'1':'再改名'}))
check('manual-rename','学生甲',speak(w2,'再改名')['member'])
check('reassigned-old-nick-blocked',False,preview(w2,dict(stored=True,changes={'2':'旧名'}))['rows'][1]['auto'])
check('reused-name-kept','待人工',speak(w2,'新名')['status'])
check('old-link-not-live','待人工',speak(w2,'旧名')['status'])
check('raw-id-not-in-book',False,any('we-test-000' in row[0] or 'STU00001' in row[0] for row in sqlite3.connect(h.dbpath).execute('select document from live_directory')))
h2=Live(h.dbpath,model,True,lambda:clock[0])
for i,conf in enumerate([c,other,w2]):
    check(f'restart-{i}',True,listed(conf)==h2.handle(dict(conf,action='directoryList')))
check('restart-still-three',3,len(h2.view(dict(gid=c['gid'],day=day))['report']['checkins']))
check('no-model',[],model.calls)
check('no-send',False,any(list((h.base/g/'commands').iterdir()) for g in frames))
print('OK',len(results))
