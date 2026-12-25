"""Input and readback for the Playwright exercise only. Never runs against a user profile."""
import sys,os,json,sqlite3
from pathlib import Path
root=Path(__file__).resolve().parent.parent
lab=Path(os.environ['LAB_HOME']).resolve()
ev=Path(os.environ['LAB_LOG']).resolve()
assert sys.flags.isolated and not sys.flags.optimize and lab==Path.cwd().resolve() and lab.parent==root/'lab' and ev.parent==root/'evidence' and os.environ['LAB_MODE'] in ('source','exe')
assert lab==Path(os.environ['HOME']).resolve() and Path(os.environ['LOCALAPPDATA']).resolve().is_relative_to(lab)
base=lab/'fresh/test-storage/sandbox/Zhixu'
assert not (lab/'fresh/empty-fixture.json').exists() and base==base.resolve()
def local_only(event,args):
    if event.startswith(('socket.','subprocess.')) and event!='socket.gethostname':raise RuntimeError(event)
sys.addaudithook(local_only)
sys.path.insert(0,str(root/'src'))
from live_ops import Live,now8
from ledger import Ledger
from collector.core import Bridge
from reader import query
path=base/'business.sqlite'
op=sys.argv[1]
if op in ('init','tapinit'):
    assert not path.exists()
    h=Live(Ledger(base).path,None,True)
    if op=='tapinit':
        at=now8().replace(hour=0,minute=0,second=0,microsecond=0)
        h.clock=lambda:at
    day=str(now8().date())
    cfg=dict(admin='值班老师',owner='演练团队',group='合成晨读营',task='写作打卡',taskday=day,roster='小岚\n星河\n夏木',confirmed=True,due='23:59',daily='23:59',lead=0,
             faq='在哪里领取讲义？ | 打开课程页，在「本周资料」中领取讲义。\n如何提交作业 | 在课程页打开「我的作业」，选择本次任务后提交。',enable=False)
    g2=h.settings(dict(cfg,owner='另一演练团队'))['gid']
    gid=h.settings(cfg)['gid']
    b=Bridge(h.base/gid,{cfg['group']:[]},recover=False)
    rows=[]
    def add(n,t):rows.append(dict(sender=n,kind='text',content=t,sig=('t',n,t)))
    add('夏木','@值班老师 之前的问题？')
    t=(at.replace(hour=12) if op=='tapinit' else now8()).timestamp()
    b.poll(cfg['group'],rows,t,True)
    for n,s in [('小岚','写作打卡'),('小麦','@值班老师 写作打卡'),('小岚','@值班老师 在哪里领取讲义？'),('星河','@值班老师 如何提交作业？'),('夏木','@值班老师 周末可以补课吗？'),('星河','@值班老师 如何申请调班？')]:add(n,s)
    assert b.poll(cfg['group'],rows,t+.01)==6
    assert b.poll(cfg['group'],rows,t+.02)==0
    b.db.close()
    if op=='tapinit':at=at.replace(hour=12,minute=1)
    h.ingest(gid);h.ingest(gid)
    if op=='tapinit':
        at=at.replace(hour=23,minute=59)
        h.schedule()
    data=dict(gid=gid,other=g2,day=day,source=rows,db=str(path),pid=os.getpid())
    (ev/'synthetic-input.json').write_text(json.dumps(data,indent=2,ensure_ascii=False),'utf8')
    print(json.dumps(data,ensure_ascii=False))
else:
    assert path.is_file()
    cfg=json.loads((ev/'synthetic-input.json').read_text('utf8'))
    gid=cfg['gid']
    result=query(path,'live',gid,cfg['day'])
    assert not result['auto_send'] and not result['report']['send']
    with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as con:
        con.row_factory=sqlite3.Row
        rows=[dict(r) for r in con.execute('select * from live_events where gid=? order by stamp,rowid',(gid,))]
        edits=[dict(r) for r in con.execute('select * from live_review where gid=?',(gid,))]
        for r in rows:r['result']=json.loads(r['result'])
    assert len(rows)==result['total'] and not list((base/'Collector'/gid/'commands').glob('*'))
    print(json.dumps(dict(rows=rows,review=edits,reader=result,pid=os.getpid()),ensure_ascii=False))
