"""Two isolated processes, the actual verified 25 source & a synthetic snapshot clone."""
import sys,os,shutil,sqlite3,hashlib,json,zipfile,re
from pathlib import Path
from datetime import datetime,timedelta
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==3
root=Path.cwd().resolve()
run,stage=sys.argv[1:]
assert re.fullmatch(r'[a-z0-9-]+',run) and stage in ('make','check')
lab=root/'lab'/run
out=root/'evidence'/run
prior=lab/'old25'
current=lab/'upgrade251'
assert all(p.resolve()==p for p in [lab,out,prior,current,root/'src'])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(n,v):
    with (out/(n+'.json')).open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
def hashes(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
def read(label):return json.loads((out/(label+'.json')).read_text('utf8'))
if stage=='make':
    lab.mkdir(parents=True);out.mkdir(parents=True)
    save('expect',dict(old='Freeze two original 25 groups. One keeps active bindings; one stopped capture, cleared roster, unbound self, retained task and manual registration.',
        after='Keep historical rows and receipt IDs byte-for-byte. No processing of archived or old bare messages. The active group accepts one new bare message after restart. The other group remains untouched.'))
    zip25=root.parent/'知序25-社群运营控制台'/'知序25-社群运营控制台-开发源码包.zip'
    assert sha(zip25)=='84aa06b30e6c62a049fdd64b83d22c9d221310a36192b64198f75d55514a13ab'
    with zipfile.ZipFile(zip25) as z:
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
room='合成蜡笔营'
def row(n,s,k='text'):
    return dict(sender=n,kind=k,content=s,sig=('self' if k=='self' else 't',n,''.join(s.split())))
cfg=dict(group=room,admin='小序',owner='演练一',roster='明月\n晴川\n夏木',selfMember='晴川',taskday=day,task='测试打卡',
         daily='23:00',lead=30,due='21:00',confirmed=True,enable=False)
base=[row('明月','开始演练')]
paused=base+[row('夏木','@小序 写作打卡 阿波罗号')]
current_frame=paused+[row('本人','@小序 测试打卡','self'),row('夏木','打卡'),row('明月','@小序 已提交请核对')]
def status(g):
    with h.db() as db:
        return {name:[list(r) for r in db.execute('select * from '+name+' where gid=? order by rowid',(g,))]
           for name in ['live_groups','live_config_log','live_events','live_review','live_reports','live_team']}
def read_live(g):return query(h.dbpath,'live',g,day,now=now)
def open_collector(g):
    b=Bridge(h.base/g,{room:[]},recover=False);b.config_serial=1
    return b
def restart():
    global h
    h=Live(h.dbpath,Block(),True,lambda:now)
def rejected(d):
    from source_error import SourceError
    try:h.settings(d)
    except SourceError as err:
        assert '当日已有登记' in str(err)
        return str(err)
    raise AssertionError('the existing day guard should reject this change')
print(stage,os.getpid(),sys.executable,home,source)
h=Live(Ledger(home).path,Block(),True,lambda:now)
if stage=='make':
    dataset={}
    for variant,owner in [('active','演练一'),('cleared','演练二')]:
        conf=dict(cfg,owner=owner)
        g=h.settings(conf)['gid']
        b=open_collector(g)
        try:assert b.poll(room,base,now.timestamp(),True)==1
        finally:b.db.close()
        b=open_collector(g)
        try:
            assert b.poll(room,paused,now.timestamp()+1,True)==1
            assert b.poll(room,current_frame,now.timestamp()+2)==3
        finally:b.db.close()
        now+=timedelta(seconds=3)
        h.ingest(g);h.ingest(g);s=read_live(g)
        assert s['report']['automatic']==['晴川'] and len(s['report']['manual'])==1
        assert [m['mode'] for m in s['items'] if '阿波罗号' in m['body']]==['首屏']
        assert [m['status'] for m in s['items'] if m['body']=='打卡']==['仅归档']
        h.review(dict(id=s['report']['manual'][0],operator='合成负责人',note='合成登记',gid=g,
                      edit=0,serial=1,member='明月',decision='打卡'))
        if variant=='cleared':
            empty=dict(conf,roster='',confirmed=False,selfMember='',aliases='',gid=g,serial=1)
            assert h.settings(empty)['serial']==2
            blocked=rejected(dict(empty,task='',serial=2))
            state=read_live(g)
            assert state['report']['checkins']==['明月']
        dataset[variant]=dict(gid=g,raw=status(g),reader=read_live(g))
    save('old',dict(dataset=dataset,blocked=blocked))
    save('sealed',hashes(prior))
    print('PASS 25 source, 2 independent groups; old manually confirmed record, paused first screen and active auto record sealed after close.')
else:
    old=read('old')['dataset']
    for k,d in old.items():
        g=d['gid']
        h.ingest(g)
        assert status(g)==d['raw'] and read_live(g)==d['reader']
    restart()
    for k,d in old.items():assert status(d['gid'])==d['raw'] and read_live(d['gid'])==d['reader']
    c=old['cleared'];cg=c['gid']
    oldcfg=json.loads(c['raw']['live_groups'][0][2])
    assert oldcfg['task']=='测试打卡' and not oldcfg['selfMember'] and not oldcfg['roster'] and not oldcfg['confirmed']
    blocked=rejected(dict(oldcfg,task='',serial=2,gid=cg))
    assert status(cg)==c['raw'] and read_live(cg)==c['reader']
    g=old['active']['gid']
    b=open_collector(g)
    try:
        assert not b.poll(room,current_frame,now.timestamp()+10,True)
        h.ingest(g);assert status(g)==old['active']['raw']
        latest=current_frame+[row('夏木','打卡')]
        assert b.poll(room,latest,now.timestamp()+12)==1
        assert not b.poll(room,latest,now.timestamp()+13)
    finally:b.db.close()
    now+=timedelta(seconds=17)
    h.ingest(g);h.ingest(g)
    got=read_live(g)
    assert not got['auto_send'] and not got['report']['send']
    assert set(got['report']['automatic'])=={'夏木','晴川'} and set(got['report']['checkins'])=={'夏木','晴川','明月'}
    assert [m['status'] for m in got['items'] if m['body']=='打卡']==['自动登记','仅归档']
    for name,rows in old['active']['raw'].items():
        if name=='live_groups':continue
        assert status(g)[name][:len(rows)]==rows
    restart();h.ingest(g)
    assert got==read_live(g)
    assert status(cg)==c['raw'] and c['reader']==read_live(cg)
    assert hashes(prior)==read('sealed')
    save('after',dict(active=got,cleared=read_live(cg),activeRaw=status(g),clearedRaw=status(cg),
                    originalSame=True,blocked=blocked))
    print('PASS 25.1 copy unchanged on open, all prior decisions preserved, existing task guard, direct check-in on new event only, no writes into original snapshot.')
