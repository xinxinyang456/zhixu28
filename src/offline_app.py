"""Offline-only synthetic fixture host. Never load the desktop client or its configuration."""
import sys, os, re, time, json, sqlite3, threading
from contextlib import closing
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace
from urllib.parse import urlsplit
from urllib.request import url2pathname

ROOT = Path(os.environ['LAB_HOME']).resolve(strict=True)
PROJECT = Path(os.environ['LAB_PROJECT']).resolve(strict=True)
SRC = Path(__file__).resolve().parent
if not getattr(sys,'frozen',False):
    sys.path.insert(0,str(SRC))
if (not re.fullmatch(r'(ui|packaged)-[0-9a-f]{10}',ROOT.name)
        or ROOT.parent != PROJECT/'lab' or Path.cwd().resolve()!=ROOT):
    raise SystemExit('Lab session required')
for env in ('HOME','TEMP','TMP','USERPROFILE','APPDATA','LOCALAPPDATA','XDG_CACHE_HOME',
            'XDG_CONFIG_HOME','LARKSUITE_CLI_CONFIG_DIR','PYINSTALLER_CONFIG_DIR'):
    if not Path(os.environ[env]).resolve().is_relative_to(ROOT):
        raise SystemExit('Unsafe paths')
HOME=ROOT/'sandbox'
trusted=[SRC] if getattr(sys,'frozen',False) else [SRC,Path(sys.prefix),Path(sys.base_prefix)]
databases=set()

def guard(event,args):
    if event=='sqlite3.connect':
        v=str(args[0])
        if v.startswith('file:'):
            uri=urlsplit(v)
            if uri.netloc: raise PermissionError('network path')
            v=url2pathname(uri.path)
        fp=Path(v).resolve()
        if not fp.is_relative_to(HOME): raise PermissionError('non-fixture database')
        databases.add(str(fp.relative_to(ROOT)))
    if event=='open' and isinstance(args[0],(str,bytes)):
        fp=Path(os.fsdecode(args[0])).resolve()
        if fp.is_relative_to(ROOT):return
        # A frozen onedir build reads the bundled PYZ archive from its own executable.
        readonly=not (args[2] & (os.O_RDWR|os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if readonly and any(fp.is_relative_to(p) for p in trusted):return
        if readonly and getattr(sys,'frozen',False) and fp==Path(sys.executable).resolve():return
        raise PermissionError('non-fixture file')
    if event=='socket.bind' and args[1][0]=='127.0.0.1':return
    if event in ('socket.connect','socket.bind','socket.sendto','subprocess.Popen','os.startfile','os.system'):
        raise PermissionError('offline only')
    if event=='import' and args[0] in ('main','hub','feishu','appcore','visible','wx'):
        raise PermissionError('live client disabled')

sys.addaudithook(guard)
from offline_http import Server
import agent, ledger, workbench, reader
from brain import TZ,time8

DAY='2031-02-03'
A,B='a'*32,'b'*32
GROUP='training'
BASE=HOME/'Manager'/'Feishu'
INDEX=BASE/'organizations.json'
CLOCK=HOME/'clock.json'
def stamp(at):
    return time8(DAY+'T'+at+'+08:00')

class Clock(datetime):
    at='07:00:00'
    @classmethod
    def now(cls,tz=None):
        return stamp(cls.at).astimezone(tz or TZ)

ledger.datetime=workbench.datetime=Clock
agent.time=SimpleNamespace(time=lambda:Clock.now().timestamp(),sleep=time.sleep)
def path(key):
    if key not in (A,B): raise ValueError('未知模拟组织')
    return BASE/key/'cache'/'feishu-cache.sqlite3'

def initialize():
    if BASE.exists():raise ValueError('已经初始化')
    for org in (A,B):
        file=path(org)
        file.parent.mkdir(parents=True)
        with closing(sqlite3.connect(file)) as db,db:
            db.executescript("""
              CREATE TABLE chats(cid TEXT PRIMARY KEY,name TEXT,kind TEXT,listed INTEGER,checkpoint INTEGER);
              CREATE TABLE jobs(cid TEXT);
              CREATE TABLE topics(cid TEXT,blocked INTEGER);
              CREATE TABLE messages(cid TEXT,mid TEXT,ts INTEGER,payload TEXT,PRIMARY KEY(cid,mid));
              INSERT INTO topics VALUES('training',0);
            """)
            db.execute("INSERT INTO chats VALUES('training','合成演练群','group',1,?)",(int(Clock.now().timestamp()),))
    agent.write(INDEX,dict(active=A,orgs={A:dict(watch=[]),B:dict(watch=[])}))

def apply(key,stage):
    times={'start':'08:00:00','import':'19:01:00','gap':'22:00:10','full':'22:01:00','blocked':'22:02:00',
           'edit':'22:03:00','withdraw':'22:04:00','other':'22:05:00'}
    if stage=='repeat':return
    if stage not in times or (key==B)!=(stage=='other'):raise ValueError('请核对演练组织')
    Clock.at=times[stage]
    checkpoint=int(stamp('21:59:50' if stage=='gap' else Clock.at).timestamp())
    with closing(sqlite3.connect(path(key))) as db,db:
        db.execute('UPDATE chats SET checkpoint=?',(checkpoint,))
        db.execute('UPDATE topics SET blocked=?',(int(stage=='blocked'),))
        def message(mid,uid,at,text,deleted=False):
            ts=int(stamp(at).timestamp())
            row=dict(id=mid,ts=ts,type='文字',sender='模拟学员'+uid,sender_id=uid,text=text,deleted=deleted)
            db.execute("""INSERT INTO messages VALUES('training',?,?,?)
                ON CONFLICT(cid,mid) DO UPDATE SET payload=excluded.payload""",(mid,ts,json.dumps(row)))
        if stage=='import':
            message('m1','u1','10:00:00','D1 打卡：心得今天我整理了读书记录。\n几点截止？')
            message('m2','u2','10:01:00','D1 可以延期到下周吗？')
            message('m3','u2','11:00:00','D1 请假：出差')
        if stage=='edit': message('m1','u1','10:00:00','D1 几点截止？')
        if stage=='withdraw': message('m2','u2','10:01:00','',True)
        if stage=='other': message('m1','u1','10:00:00','D1 几点截止？')

class Lab:
    def __init__(self):
        self.lock=threading.RLock()
        self.stop=False
        self.serial=0
        self.clocks=agent.load(CLOCK,{A:'07:00:00',B:'07:00:00'})
        self.ix=agent.load(INDEX,None)
        self.key=self.ix['active'] if self.ix else A
        Clock.at=self.clocks[self.key]
        self.w=workbench.Workbench(HOME)
        self.refresh()
    def refresh(self):
        self.serial+=1
        info=self.w.run()
        if info['errors']:raise ValueError(str(info['errors']))
    def watch(self):
        return self.ix['orgs'][self.key]['watch'] if self.ix else []
    def rows(self):
        if not self.watch():return []
        with closing(sqlite3.connect(path(self.key))) as db:
            return [json.loads(v) for v, in db.execute("SELECT payload FROM messages WHERE json_extract(payload,'$.deleted')=0 ORDER BY ts DESC")]
    def status(self):
        items=[]
        rows=self.rows()
        if self.ix:
            items.append(dict(id=GROUP,name='合成演练群',kind='group',listed=True,count=len(rows),
                              complete=bool(self.watch()),latest=rows[0]['ts'] if rows else 0,pending=False))
        orgs=[dict(key=A,name='模拟组织甲',user=''),dict(key=B,name='模拟组织乙',user='')]
        return dict(offline=True,key=self.key,orgs=orgs if self.ix else [],name=orgs[self.key==B]['name'] if self.ix else '离线未初始化',
                    stage='ready',serial=self.serial,items=items,watch=self.watch(),export={},fsReady=False,
                    wxReady=False,msg='离线模拟',last=int(Clock.now().timestamp()),busy=False,problem='')
    def call(self,route,d):
        with self.lock:
            if route=='boot':return dict(percent=100,label='离线模拟',initial='fs',setup=False)
            if route=='offlineStop':
                self.stop=True
                return dict(databases=sorted(databases))
            if route=='status':return self.status()
            if d.get('key')!=self.key:raise ValueError('模拟组织已变化')
            if route=='messages':
                rows=self.rows()
                return dict(items=rows,total=len(rows))
            if route=='ops' and d.get('action') in ('list','refresh','view','config','faq','review'):
                return self.w.handle(d)
            if route=='read':
                return reader.query(self.w.db.path,d['role'],d.get('sid',''),DAY,ref=d.get('ref',''),
                                   version=d.get('version'),revision=d.get('revision'),now=Clock.now())
            if route=='demo':
                if d['stage']=='init':
                    initialize()
                    self.ix=agent.load(INDEX)
                else:
                    if not self.watch():raise ValueError('请先开启模拟群同步')
                    apply(self.key,d['stage'])
                    self.clocks[self.key]=Clock.at
                    agent.write(CLOCK,self.clocks)
            elif route=='watch' and d['ids']==[GROUP] and self.ix:
                self.ix['orgs'][self.key]['watch']=[GROUP] if d['on'] else []
                agent.write(INDEX,self.ix)
            elif route=='switch' and d['value'] in (A,B) and self.ix:
                self.key=self.ix['active']=d['value']
                Clock.at=self.clocks[self.key]
                agent.write(INDEX,self.ix)
            else: raise ValueError('仅支持离线演练')
            self.refresh()
            return self.status()

if __name__=='__main__':
    lab=Lab()
    with Server(lab) as srv:
        print(json.dumps(dict(url=srv.url,isolated=True,frozen=bool(getattr(sys,'frozen',False)))),flush=True)
        while not lab.stop and time.monotonic()-srv.last<150:
            srv.handle_request()
