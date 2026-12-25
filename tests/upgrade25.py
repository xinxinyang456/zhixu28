"""Two isolated processes, the actual verified 24 source & a synthetic snapshot clone."""
import sys,os,shutil,sqlite3,hashlib,json,zipfile,re
from pathlib import Path
from datetime import datetime,timedelta
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==3
root=Path.cwd().resolve()
run,stage=sys.argv[1:]
assert re.fullmatch(r'[a-z0-9-]+',run) and stage in ('make','check')
lab=root/'lab'/run
out=root/'evidence'/run
prior=lab/'old24'
current=lab/'upgrade25'
assert all(p.resolve()==p for p in [lab,out,prior,current,root/'src'])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(n,v):
    with (out/(n+'.json')).open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
def hashes(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
def read(label):return json.loads((out/(label+'.json')).read_text('utf8'))
if stage=='make':
    lab.mkdir(parents=True);out.mkdir(parents=True)
    save('expect',dict(old='24 marked self only archived and one explicit decision; do not backdate new marks',
        after='Keep saved roster and evidence, hold old frames; two new senders exactly once in 25 after binding and restart'))
    zip24=root.parent/'知序24-社群运营控制台'/'知序24-社群运营控制台-开发源码包.zip'
    assert sha(zip24)=='c0e8f526b21a8118f1bb2c71882a449f34513f8bcfe4997926260ca58a14895c'
    with zipfile.ZipFile(zip24) as z:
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
cfg=dict(group=room,admin='小序',owner='合成设备',roster='明月\n晴川\n夏木',taskday=day,task='每日复盘',daily='23:00',lead=30,due='21:00',confirmed=True,enable=False)
print(stage,os.getpid(),sys.executable,home,source)
h=Live(Ledger(home).path,Block(),True,lambda:now)
def state(g):
    with h.db() as db:
        return {table:[list(r) for r in db.execute('select * from '+table+' order by rowid')]
                for table in ('live_groups','live_config_log','live_review','live_events','live_team')}
base=[row('夏木','准备开始')];first=base+[row('本人','@小序 每日复盘','self'),row('夏木','@小序 今日复盘已提交')]
def opened(g):return Bridge(h.base/g,{room:[]},recover=False)
if stage=='make':
    g=h.settings(cfg)['gid']
    b=opened(g)
    try:
        assert b.poll(room,base,now.timestamp(),True)==1
        assert b.poll(room,first,now.timestamp()+1)==2
        assert b.db.execute("select count(*) from sqlite_master where name='capture_frames'").fetchone()[0]==0
    finally:b.db.close()
    h.ingest(g)
    old=query(h.dbpath,'live',g,day,now=now)
    assert not old['report']['checkins'] and len(old['report']['manual'])==1
    assert any(e['kind']=='self' and e['status']=='仅归档' for e in old['items'])
    h.review(dict(id=old['report']['manual'][0],edit=0,gid=g,serial=1,member='夏木',decision='打卡',operator='演练记录员',note='人工已核'))
    save('old',dict(gid=g,raw=state(g),reader=query(h.dbpath,'live',g,day,now=now)))
    save('sealed',hashes(prior))
    print('PASS generated using unmodified 24. Sealed after close.')
else:
    old=read('old');g=old['gid'];dbpath=h.dbpath
    h.ingest(g)
    assert state(g)==old['raw']
    b=opened(g)
    try:
        assert not b.poll(room,first,now.timestamp()+2,True)
        assert b.db.execute("select count(*) from sqlite_master where name='capture_frames'").fetchone()[0]==1
    finally:b.db.close()
    h.ingest(g)
    assert state(g)==old['raw']
    now+=timedelta(seconds=3)
    assert h.settings(dict(cfg,gid=g,serial=1,selfMember='晴川'))['serial']==2
    b=opened(g);b.config_serial=2
    try:
        plus=first+[row('本人','@小序 每日复盘','self'),row('明月','@小序 每日复盘')]
        assert b.poll(room,plus,now.timestamp()+1)==2
        assert not b.poll(room,plus,now.timestamp()+2)
    finally:b.db.close()
    h.ingest(g);now+=timedelta(seconds=3)
    before=query(dbpath,'live',g,day,now=now)
    h=Live(dbpath,Block(),True,lambda:now);h.ingest(g)
    after=query(dbpath,'live',g,day,now=now)
    assert before==after and not after['auto_send']
    assert set(after['report']['checkins'])=={'晴川','明月','夏木'}
    assert set(after['report']['automatic'])=={'晴川','明月'}
    raw=state(g)
    for table in ['live_config_log','live_review','live_events','live_team']:
        past=old['raw'][table]
        assert raw[table][:len(past)]==past
    assert hashes(prior)==read('sealed')
    save('after',dict(raw=raw,reader=after,originalSame=True))
    print('PASS preserved 24 config, original evidence and manual registration. Baseline replay 0, two distinct new marks, unchanged after restart.')
