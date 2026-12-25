"""Two isolated processes, the actual verified 26.1 source & a synthetic snapshot clone."""
import sys,os,shutil,sqlite3,hashlib,json,zipfile,re
from pathlib import Path
from datetime import datetime,timedelta
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==3
root=Path.cwd().resolve()
run,stage=sys.argv[1:]
assert re.fullmatch(r'[a-z0-9-]+',run) and stage in ('make','check')
lab=root/'lab'/run
out=root/'evidence'/run
prior=lab/'old261'
current=lab/'upgrade27'
assert all(p.resolve()==p for p in [lab,out,prior,current,root/'src'])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(n,v):
    with (out/(n+'.json')).open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
def hashes(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
def read(label):return json.loads((out/(label+'.json')).read_text('utf8'))
if stage=='make':
    lab.mkdir(parents=True);out.mkdir(parents=True)
    save('expect',dict(before='One marked, two pending registrations, one pending question. Store an old report and invalidate the automatic self mark by unbinding.',
        after='No event, group, saved report, configuration, or review rewritten. Check-ins have no QA entry, two checks, one manual question. No model or real accounts.'))
    zip26=root.parent/'知序26.1-社群运营控制台'/'知序26.1-社群运营控制台-开发源码包.zip'
    assert sha(zip26)=='dd97e45fddf707dbd56d57850c7709214d3f774a9db6b595792d3763c2543586'
    with zipfile.ZipFile(zip26) as z:
        manifest=json.loads(z.read('SHA256-dev.json'))
        for n,h in manifest.items():
            if not n.startswith('src/'):continue
            p=lab/n
            assert p.resolve().is_relative_to(lab/'src')
            z.extract(n,lab)
            assert sha(p)==h
    source=lab/'src';home=prior
else:
    source=root/'src';home=current
    assert hashes(prior)==read('sealed')
    assert not current.exists()
    shutil.copytree(prior,current)
    assert hashes(current)==read('sealed')
tmp=lab/('home-'+stage);tmp.mkdir()
for key in ('APPDATA','LOCALAPPDATA','HOME','USERPROFILE','TEMP','TMP','XDG_CACHE_HOME','XDG_CONFIG_HOME'):
    os.environ[key]=str(tmp)
os.chdir(tmp)
def guard(event,args):
    if event.startswith(('socket.','subprocess.')) and event!='socket.gethostname':raise RuntimeError(event)
    if event=='sqlite3.connect' and str(lab) not in str(args[0]) and lab.as_uri() not in str(args[0]) and str(args[0])!=':memory:':
        raise RuntimeError('Outside synthetic root')
sys.addaudithook(guard)
sys.path.insert(0,str(source))
from ledger import Ledger
from reader import query
from live_ops import Live,TZ
from collector.core import Bridge
class Block:
    def __getattr__(self,k):raise AssertionError('No model')
now=datetime(2033,6,5,18,0,tzinfo=TZ)
day=str(now.date())
room='虚构远山营'
print(stage,os.getpid(),sys.executable,home,source)
c=dict(group=room,admin='小序',owner='演练一组',roster='晴川\n苏子',selfMember='晴川',taskday=day,task='读书打卡',daily='23:00',lead=30,due='21:00',confirmed=True,enable=False)
def tables():
    with h.db() as db:
        return {k:[list(row) for row in db.execute('select * from '+k+' order by rowid')] for k in ('live_groups','live_config_log','live_reports','live_events','live_review','live_team')}
def snapshot(g):
    result=h.view(dict(gid=g,day=day))
    r=query(h.dbpath,'live',g,day,now=now)
    assert r['report']==result['report'] and not r['auto_send']
    return result
def check(g):
    r=snapshot(g)
    f=lambda k:[e['body'] for e in h.view(dict(gid=g,day=day,filter=k))['events']]
    assert f('mention')==f('answered')==[]
    assert sorted(f('checks'))==sorted(['写作打卡','打卡'])
    assert f('manual')==['@小序 怎么调班？']
    assert r['report']['checkins']==['苏子'] and len(r['report']['manual'])==3
    t=h.handle(dict(action='threadMessages',gid=g,channel='live',serial=2))
    assert t['manual']==3 and t['manualQuestions']==1
    assert len(r['report']['unknown'])==1 and len(r['report']['inbox']['checks'])==2
    assert r['cfg']['task']=='读书打卡' and r['cfg']['selfMember']==''
    assert r['saved']==read('old')['saved'] and 'inbox' not in r['saved']['report']['data']
    return r
h=Live(Ledger(home).path,Block(),True,lambda:now)
if stage=='make':
    gid=h.settings(c)['gid']
    def line(name,t,kind='text'):return dict(sender=name,kind=kind,content=t,sig=(kind,name,t))
    b=Bridge(h.base/gid,{room:[]},recover=False)
    rows=[line('苏子','开场')]
    try:
        b.poll(room,rows,now.timestamp(),True)
        rows.extend([line('本人','写作打卡','self'),line('小桥','打卡'),line('夏日','@小序 写作打卡'),line('溪流','@小序 怎么调班？')])
        assert b.poll(room,rows,now.timestamp()+1)==4
    finally:b.db.close()
    now+=timedelta(seconds=3)
    h.ingest(gid)
    start=snapshot(gid)
    assert start['report']['automatic']==['晴川']
    e=next(i for i in start['events'] if i['sender']=='夏日')
    h.review(dict(gid=gid,serial=1,id=e['id'],edit=e['edit'],operator='合成负责人',decision='打卡',member='苏子',note='合成旧登记'))
    h.settings(dict(c,gid=gid,serial=1,selfMember=''))
    now=now.replace(hour=23,minute=2);h.schedule()
    old=snapshot(gid)
    assert old['report']['checkins']==['苏子'] and len(old['report']['manual'])==3 and old['saved']['report']
    assert len(h.view(dict(gid=gid,day=day,filter='mention'))['events'])==4
    assert len(h.view(dict(gid=gid,day=day,filter='manual'))['events'])==3
    save('old',old);save('tables',tables());save('meta',dict(group=gid,previousSource=str(source)))
    save('sealed',hashes(prior))
    print('PASS actual 26.1 snapshot frozen; 4 broad items including marks, 3 broad manual')
else:
    now=now.replace(hour=23,minute=2);gid=read('meta')['group']
    for i in range(2):
        h=Live(h.dbpath,Block(),True,lambda:now);h.ingest(gid);h.schedule()
        result=check(gid);save('after'+str(i),result)
        assert tables()==read('tables') and hashes(prior)==read('sealed')
    assert read('after0')==read('after1')
    print('PASS two boots, one pending question, two pending registrations, one registered member, source hashes and all six table snapshots unchanged')
