"""Two isolated processes, the actual verified 25.1 source & a synthetic snapshot clone."""
import sys,os,shutil,sqlite3,hashlib,json,zipfile,re
from pathlib import Path
from datetime import datetime,timedelta
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==3
root=Path.cwd().resolve()
run,stage=sys.argv[1:]
assert re.fullmatch(r'[a-z0-9-]+',run) and stage in ('make','check')
lab=root/'lab'/run
out=root/'evidence'/run
prior=lab/'old251'
current=lab/'upgrade26'
assert all(p.resolve()==p for p in [lab,out,prior,current,root/'src'])
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(n,v):
    with (out/(n+'.json')).open('x',encoding='utf8') as f:json.dump(v,f,ensure_ascii=False,indent=2)
def hashes(folder):
    return {p.relative_to(folder).as_posix():sha(p) for p in sorted(folder.rglob('*')) if p.is_file()}
def read(label):return json.loads((out/(label+'.json')).read_text('utf8'))
if stage=='make':
    lab.mkdir(parents=True);out.mkdir(parents=True)
    save('expect',dict(old='Freeze two original 25.1 groups. One keeps active bindings; one stopped capture, cleared roster, unbound self, retained task and manual registration.',
        after='Keep historical rows and receipt IDs byte-for-byte. No rewriting of groups or evidence. Explicit directory-only save, failure rollback and stale serial checks, no extra messages.'))
    zip25=root.parent/'知序25.1-社群运营控制台'/'知序25.1-社群运营控制台-开发源码包.zip'
    assert sha(zip25)=='a64eb09f5d7ea2135ab8f0c1eb805301544cfa1042697fe4d34e3afb7162a6f3'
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
current_frame=paused+[row('本人','@小序 测试打卡','self'),row('夏木','收到'),row('明月','@小序 已提交请核对')]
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
        assert [m['status'] for m in s['items'] if m['body']=='收到']==['仅归档']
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
    print('PASS 25.1 source, 2 independent groups; old manually confirmed record, paused first screen and active auto record sealed after close.')
else:
    import copy
    old=read('old')['dataset']
    basekeys=('live_events','live_review','live_reports','live_team')
    snapshots=[]
    def verify(k,expected):
        g=old[k]['gid']
        pre=old[k]['raw'];post=status(g)
        assert all(pre[t]==post[t] for t in basekeys)
        assert pre['live_config_log']==post['live_config_log'][:len(pre['live_config_log'])]
        cfg=json.loads(post['live_groups'][0][2])
        meta=cfg.pop('directory',None)
        assert cfg==json.loads(pre['live_groups'][0][2])
        api=read_live(g);prior=copy.deepcopy(old[k]['reader'])
        prior['report']['serial']=api['report']['serial']
        assert api['report']==prior['report'] and api['items']==prior['items']
        with h.db() as db:count=db.execute('select count(*) from live_directory where gid=?',(g,)).fetchone()[0]
        assert count==expected and (meta['revision'] if meta else 0)==expected
        assert api['report']['serial']==old[k]['reader']['report']['serial']+expected
        snapshots.append(dict(stage=k,directory=count,api=api,status=post))
    for k in old:
        h.ingest(old[k]['gid']);verify(k,0)
    print('PASS cold start did not modify original events, reviews, groups or config history.')
    for k in ('active','cleared'):
        g=old[k]['gid']
        v=h.view(dict(gid=g,day=day))
        c=v['cfg']
        payload=dict(gid=g,serial=v['serial'],**{key:c[key] for key in ('group','owner','admin')})
        req=dict(text='姓名,群昵称,成员编号\n明月,合成月,A1\n晴川,合成川,A2\n夏木,合成木,A3\n',total=3)
        def preview(q):
            return h.handle(dict(payload,action='directoryPreview',directoryImport=q))
        p=preview(req)
        assert p['summary']['manual']==3
        req.update(decisions={'1':'明月','2':'晴川','3':'夏木'},sourceTag=p['sourceTag'])
        draft=preview(req)
        assert draft['summary']['auto']==3
        req['digest']=draft['digest']
        commit=dict(payload,action='directorySave',directoryImport=req)
        if k=='active':
            # Test-only SQLite injection in the clone, after the directory INSERT and before commit.
            with h.db(True) as db:db.execute("create trigger synthetic_abort before insert on live_config_log begin select raise(abort,'synthetic rollback'); end;")
            try:h.handle(commit)
            except sqlite3.IntegrityError as exc:
                assert 'synthetic rollback' in str(exc)
                print('PASS expected SQLite failure',exc)
                save('rollback',dict(type=type(exc).__name__,error=str(exc),after=status(g)))
            else:raise AssertionError('fault was not reached')
            verify(k,0)
            with h.db(True) as db:db.execute('drop trigger synthetic_abort')
            restart()
            verify(k,0)
        res=h.handle(commit)
        assert res['serial']==payload['serial']+1
        verify(k,1)
        from source_error import SourceError
        try:h.handle(commit)
        except SourceError:print('PASS stale save refused',k)
        else:raise AssertionError('stale save')
        payload.update(serial=res['serial'])
        req2=dict(text=req['text'],total=3)
        repeated=preview(req2)
        assert repeated['unchanged']
        same=h.handle(dict(payload,action='directorySave',directoryImport=dict(req2,digest=repeated['digest'])))
        assert same['unchanged'] and same['serial']==res['serial']
        verify(k,1)
        if k=='cleared':
            blocked=rejected(dict(c,task='',serial=res['serial'],gid=g))
            assert blocked==read('old')['blocked']
        print('PASS directory-only save preserved settings, old registrations and evidence',k)
    restart()
    for k in old:verify(k,1)
    assert hashes(prior)==read('sealed')
    save('steps',snapshots)
    save('done',dict(path=str(current),isolatedSourcePreserved=True,checks=len(snapshots),send=False,models=False))
    print('PASS restart, two groups, source seal intact.',len(snapshots))
