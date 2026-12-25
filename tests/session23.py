import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole23 import *
from types import SimpleNamespace
from live_ops import Live,mention,now8
from ledger import Ledger
import team_link
from team_processor import exchange
from collector.runner import LayoutRetry
from collector.wx_backend import visual_win32 as win

cfg=dict(admin='小序',group=title,owner='虚构账户',enable=False,daily='23:00',due='21:00',lead=20,
         taskday=str(now8().date()),task='虚构练习',roster='小白\n小青',confirmed=True,faq='几点开课|晚上七点')
ledger=Ledger(lab/'business')
def service():return Live(ledger.path,None,True)
host=service()
g=host.settings(cfg)['gid']
base=host.base/g
def read(live,gid=g,v=1):
    return live.handle(dict(action='threadMessages',channel='live',gid=gid,serial=v))
def trace(n,data):
    (ev/(n+'.json')).write_text(json.dumps(data,ensure_ascii=False,indent=2,default=str),'utf8')

# Actual Session.run, original VisualBackend, generated windows. The Win32 interface is substituted.
def run_sequence(wrong=False):
    dpi=125
    seq=[render(dpi,True,alt='别的小组！'),render(dpi,True),render(dpi,True,1),render(dpi,True,1)]
    snap=[seq[0]]
    class Stop:
        done=False
        def wait(self,delay):
            if delay<.5 or delay==2:self.done=len(notes)>=5 or 'W2' in notes[-1]
            return self.done
        def is_set(self):return self.done
    notes=[];actions=[]
    def note(s):
        notes.append(s)
        if s.startswith('监听中'):
            i=sum(x.startswith('监听中') for x in notes)
            if i>=3:stop.done=True
            else:snap[0]=seq[1+i]
    stop=Stop()
    rect=[(0,0,1040,800)]
    def place(h,*r):
        actions.append(list(r));rect[0]=tuple(r)
        if not wrong:snap[0]=seq[1]
        return True
    with contextlib.ExitStack() as stack:
        mock(stack,dpi,snap)
        fake=SimpleNamespace(IsIconic=lambda h:False,IsZoomed=lambda h:False,
                              SetForegroundWindow=lambda h:actions.append('foreground'))
        for name,val in dict(u32=fake,is_wechat_window=lambda h:h==1,find_wechat_window=lambda:1,
                window_pid=lambda h:11,monitor_work_area=lambda h:(0,0,2200,950),
                window_rect=lambda h:rect[0],position_window=place).items():
            stack.enter_context(patch.object(win,name,val))
        try:
            Session(lab/'wrong' if wrong else base,title,stop,note,None).run(align_on_error=True)
            assert not wrong
        except CaptureIssue as ex:
            assert wrong and str(ex).startswith('W13') and ex.diagnostic['diff']=='第 1 个字符起不同' and not hasattr(ex,'header')
            notes.append(str(ex))
    trace('wrong' if wrong else 'retry',dict(actions=actions,notes=notes))
    assert actions==['foreground',[0,0,1100,950],[0,0,1040,800]]
    if wrong:assert not (lab/'wrong/state.db').exists()
    else:assert '本次采集 2 条' in notes[-1]
run_sequence(True)
print('PASS W13 permanent mismatch rejects before source commit, simulated geometry restored')
run_sequence()
host.ingest(g)
v=read(host);trace('first',v)
assert v['total']==2 and sum(t['tagged'] for t in v['items'])==1
task=next(t for t in v['items'] if t['tagged'])
assert task['status']=='自动登记' and task['team']['label']=='正在交接'
assert task['automatic'] and task['member']==task['sender']=='小白'
def check_attendance(stage):
    dayview=host.view(dict(gid=g,day=cfg['taskday']))
    trace(stage,dayview['report'])
    assert dayview['report']['checkins']==dayview['report']['automatic']==['小白']
    assert [e['id'] for e in dayview['events'] if e.get('automatic')]==[task['id']]
    assert not dayview['report']['send']
check_attendance('attendance-before')
print('PASS temporary W13 -> exact header -> first frame -> one new @ -> replay -> Live queue')
with patch.object(exchange,'atomic_json',side_effect=OSError('controlled outbox interruption')):
    team_link.cycle(host)
partial=read(host);trace('partial',partial)
assert any(t.get('team') and t['team']['label']=='交接重试中' for t in partial['items'])
path=team_link.workspace(host,g,1)
def totals():
    with contextlib.closing(sqlite3.connect(path/'processor.sqlite')) as db:
        return [db.execute('select count(*) from '+n).fetchone()[0] for n in ('events','export_queue')]
assert totals()==[1,1]
check_attendance('attendance-interrupted')
host=service();host.ingest(g);team_link.cycle(host);team_link.cycle(host)
after=read(host);trace('after',after)
ret=next(t for t in after['items'] if t['tagged'])
assert ret['team']['label']=='处理记录' and ret['team']['ref']==task['id']
assert ret['status']=='自动登记' and '待核验' in str(ret['team']) and totals()==[1,0]
assert ret['id']==task['id'] and ret['automatic'] and ret['member']==task['member']
check_attendance('attendance-restart')
assert len(list((path/'outbox').glob('*.json')))==1
print('PASS outbox fault, reopen, exact receipt and one rule result, no live status overwrite')
new=host.settings({**cfg,'owner':'第二个虚构账号'})['gid']
assert read(host,new)['total']==0
host.settings({**cfg,'gid':g,'serial':1,'faq':''})
assert any(t.get('team') and t['team']['label']=='旧版处理记录' for t in read(host,g,2)['items'])
print('PASS same group label another account, config revision does not reuse old recommendations')
# Teammate's official fictitious example with config. No actual files behind attachments.
examples=root/'tests/team'
work=lab/'examples'
(work/'inbox').mkdir(parents=True)
config=json.loads((examples/'config.json').read_text('utf8'))
batch=json.loads((examples/'examples/001.json').read_text('utf8'))
engine=exchange.Engine(config,str(work/'fixture.db'))
with contextlib.closing(engine.db):
    for j in range(2):
        exchange.atomic_json(work/'inbox'/('%03d.json'%j),batch)
        exchange.scan(engine,work)
    obs=[json.loads(p.read_text('utf8')) for p in (work/'outbox').glob('*.json')]
    trace('example',obs)
    assert len(obs)==3 and {i['id'] for i in obs}=={i['id'] for i in batch}
    assert '待核验' in str(obs) and '已拟答' in str(obs) and '已准假' in str(obs)
    exchange.atomic_json(work/'inbox'/'004.json',dict(type='sync',id='bad'))
    assert '暂停' in exchange.scan(engine,work)
    assert engine.db.execute('select count(*) from events').fetchone()[0]==3
print('PASS team demo, three outputs, duplicate delivery, unread material, control refused')
