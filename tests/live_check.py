"""Synthetic desktop-free Collector + model doubles, no account, external service or chat access."""
import os,sys,threading,json,time
from pathlib import Path
lab=Path(os.environ['LAB_HOME']).resolve()
root=Path(os.environ['LAB_PROJECT']).resolve()
assert sys.flags.isolated and not sys.flags.optimize and lab.parent==root/'lab' and lab==Path.cwd()
sys.path.insert(0,str(root/'src'))
def only(event,args):
    if event.startswith('socket.') or event.startswith('subprocess.'):raise RuntimeError(event)
from collector.runner import Session,Bridge,VisualBackend
from collector.wx_backend.models import MessageType,WeChatMessage
from collector.wx_backend.visual_backend import ocr_image
from collector.history import combine
from live_ops import Live,TZ,datetime,SourceError,mention
from ledger import Ledger
from PIL import Image,ImageDraw,ImageFont
sys.addaudithook(only)
clock=[datetime(2031,2,3,20,0,tzinfo=TZ)]
name='松林自习室'
class Model:
    def __init__(self):self.calls=[]
    def handle(self,x):return dict(model='synthetic',revision='m1')
    def skill(self,rev,rules,req):
        assert rev=='m1'
        self.calls.append(req)
        if 'candidates' in req:
            return dict(id='告0' if '截止' in req['text'] else ('问0' if '在哪里' in req['text'] else '伪造编号'),draft='不要显示虚构内容')
        if 'focus' in rules:return dict(focus='核对记录' if '跟进' in rules else '补充题库')
        return dict(intents=[next((x for x in ['请假','打卡','汇报'] if x in req['text']),'提问')])
ai=Model();ledger=Ledger(lab/'sandbox')
def service():return Live(ledger.path,ai,True,lambda:clock[0])
l=service()
cfg=dict(admin='班主任',group=name,owner='虚构运营',enable=True,modelRevision='m1',daily='23:00',due='21:00',lead=30,
         taskday='2031-02-03',task='练习一',roster='甲\n乙\n丙',confirmed=True,notice='2031-02-03|今日作业截止 21:00。',faq='怎么找课|课程见学习页。',scheduled=True)
g=l.settings(cfg)['gid']
assert not mention('@班主任乙 你好','班主任') and not mention('回复：@班主任','班主任') and mention('＠班主任，打卡','班主任')
try:l.start(dict(gid=g,serial=1,confirmed=True))
except SourceError:pass
else:raise AssertionError()
print('PASS exact @ trigger, quoted content and real capture blocked in fixture')
class Frames:
    def get_messages(self,*args,**kwargs):
        self._current_is_group=True;self._current_title=self.title;self.frame_key=('synthetic',len(feed))
        return [WeChatMessage(str(i),name,n,m,MessageType.TEXT,y=i*50) for i,(n,m) in enumerate(feed)]
    title=name
frame=Frames()
b=Bridge(l.base/g,{name:[]},False,recover=False)
s=Session(l.base/g,name,threading.Event(),print,print,frame)
from unittest.mock import patch
def poll(first=False):
    with patch('collector.core.time.time',return_value=clock[0].timestamp()):return s.step(b,first)
feed=[('甲','@班主任 旧的打卡')]
assert poll(True)==1
frame.title='别的群'
try:poll()
except ValueError:pass
else:raise AssertionError('wrong group')
frame.title=name
feed.extend([('甲','普通消息'),('甲','@班主任乙 不属于本群负责人'),('甲','@班主任 今天打卡'),('乙','@班主任 请假'),('甲','@班主任 截止几点？'),('丙','@班主任 能退款吗？'),('丙','@班主任 在哪里找课？'),('丙','@班主任 汇报进度')])
assert poll()==8 and poll()==0
b.db.close()
# Hold the condition while signalling readiness, so the writer cannot notify
# before the reader actually starts its wait. Exercise both sides of the race.
import threading
ticket=l.handle(dict(action='threads'))['seq']
ready=threading.Event();seen=[]
def observe_feed():
    with l.feed_changed:
        ready.set()
        seen.append(l.handle(dict(action='threadWait',seq=ticket)))
    seen.append(l.handle(dict(action='threadMessages',channel='live',gid=g,serial=1))['total'])
listener=threading.Thread(target=observe_feed)
listener.start()
assert ready.wait(3)
l.ingest(g);l.ingest(g)
listener.join(5)
assert not listener.is_alive() and seen==[{'seq':ticket+1},9],seen
assert l.handle(dict(action='threadWait',seq=ticket))==seen[0]
assert l.handle(dict(action='threads'))['seq']==ticket+1
print('PASS after-commit wake, stale wait, visible messages, replay emits no second signal')
assert not ai.calls
while l.process():pass
def view():return l.view(dict(gid=g,day='2031-02-03'))
v=view()
def event(term):return next(e for e in view()['events'] if term in e['body'])
# A declaration is processed locally even in a group with the in-memory model enabled.
assert len(ai.calls)==8 and v['report']['messages']==8 and len(v['report']['manual'])==1
assert all('今天打卡' not in str(x) for x in ai.calls)
assert event('今天打卡')['automatic'] and v['report']['automatic']==['甲']
assert event('截止')['draft']=='今日作业截止 21:00。' and event('在哪里')['draft']=='课程见学习页。'
assert event('退款')['missing'] and not event('退款').get('draft') and event('旧的')['status']=='仅归档'
assert all('普通消息' not in str(x) and '旧的打卡' not in str(x) for x in ai.calls)
print('PASS real Bridge.poll, first frame, wrong group, replay, 6 mentions (1 local, 5 model doubles), grounded FAQ and notice, invalid ID to human')
def thread_check():
    a=l.handle(dict(action='threads'))
    assert len(a['items'])==1 and a['items'][0]['gid']==g and a['items'][0]['manual']==1
    d=dict(action='threadMessages',channel='live',gid=g,serial=1)
    snap=l.handle(d)
    assert snap['total']==9 and snap['manual']==1 and sum(m['tagged'] for m in snap['items'])==6
    assert [m['draft'] for m in snap['items'] if '截止' in m['body']]==['今日作业截止 21:00。']
    assert l.handle({**d,'q':'退款'})['total']==1
    for args in [dict(serial=2),dict(gid='missing'),dict(channel='history')]:
        try:l.handle({**d,**args})
        except SourceError:pass
        else:raise AssertionError('stale thread')
    assert 'items' not in l.handle(dict(action='threads',version=a['version']))
thread_check()
print('PASS native group conversation without history, stale/unknown refused, 6 exact @ statuses, queue count and grounded draft')
def mark(term,what,member='',note=''):
    v=event(term)
    l.review(dict(gid=g,id=v['id'],decision=what,member=member,operator='合成老师',note=note,edit=v['edit'],serial=1))
mark('今天打卡','打卡','甲');mark('请假','请假','乙');mark('退款','已处理',note='建议增加退款规则')
assert l.handle(dict(action='threadMessages',channel='live',gid=g,serial=1))['manual']==0
l.schedule();assert not view()['report']['ready']
clock[0]=clock[0].replace(hour=20,minute=30);l.schedule()
assert view()['report']['verify']==['丙'] and 'follow' in view()['saved']
clock[0]=clock[0].replace(hour=23,minute=0);l.schedule()
report=view()['saved']['report']['data']
assert report['checkins']==['甲'] and report['leave']==['乙'] and report['unknown'][0]['note']=='建议增加退款规则'
assert not report['send']
num=len(ai.calls);l=service();l.ingest(g);l.schedule()
assert len(ai.calls)==num and view()['saved']['report']['data']==report
print('PASS timed follow-up, checked attendance, leave, unresolved to review, notes, 23:00 daily draft and restart')
g2=l.settings(dict(cfg,owner='第二位',daily='00:00'))['gid']
assert not l.view(dict(gid=g2))['events']
clock[0]=datetime(2031,2,4,0,0,tzinfo=TZ);l.schedule()
assert 'report' in l.view(dict(gid=g2,day='2031-02-03'))['saved']
print('PASS independent profile and 00:00 previous-day draft')
def hist(t):return dict(side='other',sender='甲',kind='text',text=t)
assert combine([hist('A'),hist('B')],[hist('B'),hist('C')])[1]==1
img=Image.new('RGB',(720,160),'white')
ImageDraw.Draw(img).text((20,30),'TEST 12345',font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/arial.ttf',48),fill='black')
with patch('socket.gethostname',return_value='synthetic-host'):items=ocr_image(img)
assert items and any('12345' in k['text'] for k in items),items
print('PASS Collector history overlap and offline synthetic OCR smoke')

# Exercise an actual VisualBackend on an in-memory frame. Only pixel source and OCR tokens replaced.
from unittest.mock import patch
from collector.wx_backend.visual_backend import _norm_cjk
assert _norm_cjk('@小序 今天打卡')=='@小序 今天打卡'
visual=VisualBackend()
visual.fast_live=True
picture=Image.new('RGB',(1300,1610),'white')
with patch.object(visual,'enforce_window_geometry',return_value=False),patch.object(visual,'_refresh',return_value=picture),patch('collector.wx_backend.visual_backend.ocr_image',return_value=[dict(text=name+'(32)',x=30,y=10,w=180,h=23),dict(text='sample',x=260,y=400,w=100,h=24)]):
    visual.get_messages(None,assume_switched=True,include_media=True)
    assert visual._current_title==name and visual._current_is_group
print('PASS native Collector visual grouping path on isolated pixels and synthetic title')
from collector.history import archive
captured=[]
s.saved.emit=captured.append
s.focus=lambda n:n==name
s.pulse.emit=lambda msg:None
archive(s,l.base/g,1)
assert len(captured)==1
arch=json.loads((Path(captured[0])/'history.json').read_text(encoding='utf8'))
assert not arch['complete'] and len(arch['rows'])==len(feed)
print('PASS synthetic one-screen backfill is incomplete, separate from live inbox')
clock[0]=datetime(2031,2,4,20,33,tzinfo=TZ)
names=['虚构学员%03d'%i for i in range(1,501)]
g3=l.settings(dict(cfg,owner='第三位',taskday='2031-02-04',roster='\n'.join(names)))['gid']
bb=Bridge(l.base/g3,{name:[]},False,recover=False)
eids=[]
with bb.db:
    for member in names[:450]:
        eids.append(bb.event(name,clock[0].timestamp(),type='message',capture_mode='observed',sender=member,kind='text',text='@班主任 今天打卡'))
bb.db.close()
l.ingest(g3);l.ingest(g3);l.ingest(g3)
while l.process():pass
before=l.view(dict(gid=g3))['report']
# These injected legacy rows lack capture_schema/read_status. Never invent a trusted assignment.
assert not before['checkins'] and not before['detected']['打卡']
assert before['unassigned']==before['pending']==len(before['manual'])==450
for i,eid in enumerate(eids):
    l.review(dict(gid=g3,serial=1,id=eid,edit=0,operator='虚构老师',member=names[i],decision='打卡'))
l.schedule()
large=l.view(dict(gid=g3))['report']
assert len(large['checkins'])==450 and large['verify']==names[450:] and large['roster']==500
print('PASS 500 synthetic roster, 450 check-in candidates reviewed, 50 remaining for verification')

# Full synthetic path replay across 23:00, 00:00, late files, unreadable data and interruptions.
from local_chats import WeChat
from reader import query
testday='2032-02-29'
clock[0]=datetime(2032,2,29,21,30,tzinfo=TZ)
evidence=Path(os.environ['LAB_LOG'])
snapfile=lab/'synthetic.json'
def local(i,body,who='甲',stamp='21:30:00',day=testday,manual=False):
    return dict(message_id=i,sender=who,type='text',content=body,timestamp=day+'T'+stamp+'+08:00',manual_time=manual)
rows=[local('n1','同文'),local('n2','同文'),local('n3','@班主任 昨天的练习','丙','22:50:00'),local('n4','时间手填',manual=True),
      local('n5','次日','丙','00:00:00','2032-03-01')]
def write_source(path):
    def chat(key,title,msgs):
        return dict(chat_type='group',chat_id=key,display_name=title,message_count=len(msgs),messages=msgs)
    path.write_text(json.dumps(dict(schema_version='wechat-local-chat-v1',chat_count=2,message_count=len(rows)+1,
        chats=[chat('only','合成夜读',rows),chat('unrelated','合成日读',[local('z','不应导入')])]),ensure_ascii=False),encoding='utf8')
write_source(snapfile)
w=WeChat(lab/'test-wx',snapfile)
w.stop.set()
def fresh():return Live(ledger.path,ai,True,lambda:clock[0],wx=w)
l=fresh()
keycfg=dict(cfg,group='合成夜读',taskday=testday,owner='合成账号',scheduled=False)
g=l.settings(keycfg)['gid']
def read():
    value=l.view(dict(gid=g,day=testday))
    q=query(ledger.path,'live',g,testday,now=clock[0])
    assert q['report']==value['report'] and q['total']==len(value['events'])
    assert {a['id'] for a in q['items']}=={e['id'] for e in value['events']}
    assert not q['auto_send'] and not any(e['body'] in ('次日','不应导入','时间手填') for e in q['items'])
    with (evidence/'history.jsonl').open('a',encoding='utf8') as out:
        out.write(json.dumps(q,ensure_ascii=False)+'\n')
    return value
def linkup(gid):
    a=l.view(dict(gid=gid,day=testday))['history']
    l.handle(dict(action='bind',gid=gid,serial=1,ver=a['ver'],source=a['source'],confirmed=True))
linkup(g)
other=l.settings(dict(keycfg,owner='合成另一账号'))['gid']
try:linkup(other)
except SourceError:pass
else:raise AssertionError('duplicate account binding')
bb=Bridge(l.base/g,{'合成夜读':[]},False,recover=False)
with bb.db:bb.event('合成夜读',clock[0].timestamp(),type='message',capture_mode='observed',sender='甲',kind='text',text='同文')
bb.db.close()
l.ingest(g);l.schedule()
assert read()['report']['check'] is None and not read()['saved'].get('report')
clock[0]=clock[0].replace(hour=23,minute=0)
l.schedule()
out=read()
saved=out['saved']['report']['data']
assert saved['supplemented']==0 and saved['messages']==1
x=out['report']['check']
assert x['ok'] and (x['read'],x['added'],x['likely'],x['skipped'])==(4,2,1,1),x
assert len(out['events'])==3 and len(out['report']['manual'])==1 and not l.process()
assert '未知' in out['report']['coverage']
assert not l.view(dict(gid=other,day=testday))['events']
print('PASS report first, one-to-one near match, manual-time skip, cross-day, group and account isolation')
l=fresh();l.schedule();out=read()
assert out['report']['check']['kept']==2 and len(out['events'])==3
assert out['saved']['report']['data']==saved
eid=out['report']['manual'][0]
l.review(dict(gid=g,serial=1,id=eid,edit=0,operator='模拟登记',decision='打卡',member='丙'))
assert read()['report']['checkins']==['丙']
l.review(dict(gid=g,serial=1,id=eid,edit=1,operator='模拟登记',decision='已处理'))
assert not read()['report']['manual']
print('PASS restart, no re-answer, read-only equality, manual confirmation and preserved original draft')
clock[0]=datetime(2032,3,1,0,10,tzinfo=TZ)
rows.append(local('n6','延迟到达','乙','23:55:00'))
write_source(snapfile);w.load(snapfile);l.schedule()
assert read()['report']['check']['added']==1 and len(read()['events'])==4
bad=lab/'other.json';write_source(bad);w.load(bad);l.schedule()
assert not read()['report']['check']['ok'] and len(read()['events'])==4
w.load(snapfile)
rows.insert(0,local('n7','需要原子回滚','乙','18:05:00'))
rows[3]['content']='冲突修订'
write_source(snapfile);w.load(snapfile);l.schedule()
out=read()
assert not out['report']['check']['ok'] and len(out['events'])==4
rows[3]['content']='@班主任 昨天的练习'
write_source(snapfile);w.load(snapfile);l.schedule()
assert len(read()['events'])==5 and read()['report']['check']['ok']
assert read()['saved']['report']['data']==saved
l.handle(dict(action='bind',source='',gid=g,serial=1,ver=1))
try:l.handle(dict(action='reconcile',gid=g,serial=1,ver=1,day=testday))
except SourceError:pass
else:raise AssertionError('stale request accepted')
print('PASS late previous-day import, source switch refusal, conflicting ID rollback, recovery and stale request refusal')
import sqlite3,hashlib
file=lab/'archive.sqlite'
cx=sqlite3.connect(file)
with cx:
    cx.executescript("""
    create table chats(uid text,name text,kind text,terms text);
    create table messages(uid text,t integer,seq integer,sender text,body text);
    insert into chats values('a','模拟互助班','群聊',''),('b','模拟互助班','联系人','');""")
    cx.executemany('insert into messages values (?,?,?,?,?)',[
        ('a',int(clock[0].timestamp()),1,'甲','档案第一条'),
        ('b',int(clock[0].timestamp()),1,'乙','联系人不应读入')])
cx.close()
w.load(file)
g=l.settings(dict(keycfg,group='模拟互助班',taskday='2032-03-01',daily='00:00'))['gid']
linkup(g)
clock[0]=datetime(2032,3,2,0,0,tzinfo=TZ)
def sqlite_check(n):
    orig=hashlib.sha256(file.read_bytes()).digest()
    l.schedule()
    snap=query(ledger.path,'live',g,'2032-03-01',now=clock[0])
    assert 'report' in snap['saved'] and snap['total']==n and snap['report']['supplemented']==n
    assert snap['report']['check']['ok'] and snap['report']['check']['read']==n
    assert all(i['sender']=='甲' and i['body'].startswith('档案') for i in snap['items'])
    assert hashlib.sha256(file.read_bytes()).digest()==orig
    with (evidence/'history.jsonl').open('a',encoding='utf8') as out:
        out.write(json.dumps(snap,ensure_ascii=False)+'\n')
sqlite_check(1)
cx=sqlite3.connect(file)
with cx:
    cx.execute('insert into messages values(?,?,?,?,?)',('a',int(clock[0].timestamp())-1,2,'甲','档案第二条'))
cx.close()
w.load(file);sqlite_check(2)
l=fresh();sqlite_check(2)
print('PASS readable SQLite post-midnight supplement, same-name direct chat excluded, late append, restart and source hashes')

import group_setup as setup
from types import SimpleNamespace
def rejects(fn):
    try:fn()
    except SourceError:return
    raise AssertionError('expected refusal')
def draft(s,n='',**kw):
    return l.handle(dict(action='plan',prompt=s,notice=n,today=str(clock[0].date()),**kw))
z=draft('今天交读书笔记，晚上 10 点截止，提前 30 分钟提醒，沿用上次名单')
assert (z['task'],z['due'],z['lead'],z['selection'])==('读书笔记','22:00',30,'prior'),z
z=draft('明晚十点半前打卡，提前半小时提醒，用发言人')
assert (z['due'],z['lead'],z['selection'])==('22:30',30,'speakers') and z['taskday']!=str(clock[0].date()),z
z=draft('今天打卡，名单：甲、乙，提前30分钟提醒','群公告 21:00 截止')
assert (z['names'],z['due'],z['lead'])==(['甲','乙'],'21:00',30),z
for s,n in [('今天打卡，10点前交',''),('今天提交打卡，22:00 截止','群公告 21:00 截止'),('今天打卡，几点截止？',''),('取消21:00打卡',''),('今天打卡，日报23:00','')]:
    z=draft(s,n)
    assert not z['due'],z
assert not draft('打卡，今天22点截','明天21点前交')['taskday']
assert draft('打卡，提前30分钟，提前10分钟')['lead'] is None
assert draft('沿用上次名单，排除小甲')['selection']=='check'
rejects(lambda:draft('今天打卡',model=True))
with patch.object(l.ai,'skill',return_value={'task':'捏造的活动','due':'23:59','names':['凭空'], 'roster':'named'}) as mm:
    z=draft('今天打卡',model=True,confirmed=True,revision='m1')
    assert not z['due'] and z['task']=='打卡' and not z['names'] and set(mm.call_args.args[2])=={'today','notice','request'}
print('PASS task planner: dated notice, Chinese time, roster, conflicts, ambiguity, ungrounded model, consent')
rejects(lambda:l.handle({'action':'scan'}))
rejects(lambda:setup.title_from_reads(['甲(4)','甲(4)','乙(5)','乙(5)']))
from collector.wx_backend import visual_win32 as win,visual_backend as vis
panel=Image.new('RGB',(1280,840),'white')
ImageDraw.Draw(panel).text((420,35),'STUDY (32)',font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/arial.ttf',28),fill='black')
with patch.object(win,'find_wechat_window',return_value=11),patch.object(win,'capture_window',return_value=panel),patch.object(win,'monitor_dpi_scale',return_value=125),patch.object(win,'u32',SimpleNamespace(IsIconic=lambda h:False)),patch.object(vis,'detect_boundary_x',return_value=390):
    selected=setup.scan(SimpleNamespace(fixture=False))
    assert selected['group']=='STUDY' and selected['count']==32,selected
print('PASS heading OCR on synthetic image, ambiguous reads rejected, no desktop capture')
write_source(snapfile);w.load(snapfile);l=fresh()
groups=l.handle(dict(action='groups'))
picks=[dict(id=q['id'],name=q['name']) for q in groups['groups']]
assert len(picks)==2,picks
batch=dict(action='addGroups',admin='@小安',owner='测试批量账号',wxKey=groups['key'],groups=picks)
before=len(l.index()['groups'])
rejects(lambda:l.handle(dict(batch,groups=[picks[0],dict(picks[1],id='wrong')])))
assert len(l.index()['groups'])==before
rejects(lambda:l.handle(dict(batch,wxKey='stale')))
ids=l.handle(batch)['ids']
assert len(ids)==2
l=fresh()
for pick,sid in zip(picks,ids):
    state=l.view(dict(gid=sid))
    c=state['cfg']
    assert c['admin']=='小安' and not c['enable'] and not c['confirmed'] and not state['running'] and c['setupSource']==state['history']['source']
    req=dict(action='suggest',gid=sid,serial=state['serial'],wxKey=groups['key'],group=c['group'],cid=pick['id'])
    assert l.handle(req)['binding']==c['setupSource']
    rejects(lambda:l.handle(dict(req,wxKey='changed')))
    rejects(lambda:l.handle(dict(req,group='不是此群')))
rejects(lambda:l.handle(batch))
print('PASS batch creation rollback, stale source, group matching, restart, no automatic model or listening')

# Fixed text on fictional pixels. Use the real OCR engine and report measured
# recognition separately. Do not use fuzzy matches for similarly named users.
probes=[]
for body,expected in [('@小序 今天打卡',True),('@小序同学 明天见',False),('@小序，今天打卡',True)]:
    pic=Image.new('RGB',(360,82),'white')
    ImageDraw.Draw(pic).text((14,14),body,font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',33),fill='black')
    start=time.perf_counter()
    tokens=ocr_image(pic)
    observed=' '.join(t['text'] for t in sorted(tokens,key=lambda z:z['x']))
    probes.append(dict(synthetic=body,expected=expected,observed=observed,actual=mention(observed,'小序'),ms=round(1000*(time.perf_counter()-start))))
(evidence/'ocr-at.json').write_text(json.dumps(probes,ensure_ascii=False,indent=2),'utf8')
print(probes)
assert all(x['expected']==x['actual'] for x in probes)
print('PASS OCR on three fixed synthetic text crops, exact @ and longer nickname')

# The same visible group after a gap establishes a new baseline. No desktop calls.
room='合成中断恢复'
separate=Live(Ledger(lab/'recover').path,Model(),True,lambda:clock[0])
ident=separate.settings(dict(cfg,group=room,enable=False))['gid']
class Replay:
    index=0
    def connect(self):pass
    def close(self):pass
    def read_title(self,foreground=False):return room+'(5)'
    def get_messages(self,*args,**kwargs):
        self.index+=1
        if self.index==2:raise RuntimeError('synthetic unreadable screen')
        self._current_title=room;self._current_is_group=True;self.frame_key=('synthetic',self.index)
        text=['@班主任 首屏']
        if self.index>=3:text.append('@班主任 断开期间')
        if self.index>=4:text.append('@班主任 恢复后')
        return [WeChatMessage(str(i),room,'合成成员',t,MessageType.TEXT,y=50*i) for i,t in enumerate(text)]
replay=Replay()
class Stopper:
    # Signal stop only after the last frame has been committed. Session.step
    # checks is_set immediately after capture and intentionally drops a stopped frame.
    ended=False
    def wait(self,n):
        self.ended=replay.index>=4
        return self.ended
    def is_set(self):return self.ended
trace=[]
ss=Session(separate.base/ident,room,Stopper(),trace.append,lambda *a:None,replay)
with patch('collector.core.time.time',return_value=clock[0].timestamp()):ss.run()
separate.ingest(ident);separate.ingest(ident)
res=separate.handle(dict(action='threadMessages',gid=ident,serial=1,channel='live'))
(evidence/'resume-test.json').write_text(json.dumps(dict(trace=trace,reply=res),ensure_ascii=False),'utf8')
assert res['total']==3 and res['manual']==1
assert [m['body'] for m in res['items'] if m['tagged']]==['@班主任 恢复后']
print('PASS session recovery: unreadable frame, safe rebaseline and exactly one subsequent local @ task')

# Fixed pre-repair contract: menu scan and listener must agree on full-width
# punctuation and a count split into small boxes; never guess a different name.
from collector.wx_backend.visual_regions import parse_title
from collector.runner import norm
sample='海棠自习室！'
observations=[]
def check_title(case,expected,observed):
    observations.append(dict(case=case,expected=expected,observed=observed,ok=(observed==expected)))
check_title('fullwidth',True,parse_title(sample+'（ ５ ）')[1])
check_title('single contact',False,parse_title(sample)[1])
check_title('invalid count',False,parse_title(sample+'(0)')[1])
check_title('internal suffix',False,parse_title(sample+'(5)成员')[1])
pieces=[dict(text=t,x=25+70*i,y=10,w=50,h=24) for i,t in enumerate(['海棠自习室','！','（','5','）'])]
probe=VisualBackend()
with patch.object(probe,'_refresh',return_value=picture),patch.object(vis,'ocr_image',return_value=pieces):
    first=probe.read_title()
    check_title('split punctuation',True,parse_title(first)[1] and norm(parse_title(first)[0])==norm(sample))
class TitleTest:
    def read_title(self,foreground=False):return self.current
titleTest=TitleTest()
session=Session(lab/'t21',sample,threading.Event(),trace.append,lambda *a:None,titleTest)
for case,txt,expected in [('exact',sample+'(5)',True),('wide',sample+'（5）',True),('wrong','海棠自习室二！(5)',False),('missing punctuation','海棠自习室(5)',False),('no count',sample,False),('no image',None,False)]:
    titleTest.current=txt
    check_title(case,expected,session.focus(sample))
(evidence/'title-checks.json').write_text(json.dumps(observations,ensure_ascii=False,indent=2),'utf8')
assert all(t['ok'] for t in observations),[t['case'] for t in observations if not t['ok']]
print('PASS split/fullwidth header, wrong chat, missing suffix and invalid count')
from collector.runner import check_title,CaptureIssue,open_window
for current,code in [(None,'W11'),('不含人数','W12'),('别的小组(5)','W13')]:
    titleTest.current=current
    try:check_title(titleTest,sample)
    except CaptureIssue as exc:assert str(exc).startswith(code) and (not current or current not in str(exc))
    else:raise AssertionError('expected refusal '+code)
v21=VisualBackend()
snap21=Image.new('RGB',(1300,1000),'white')
with patch.object(vis,'find_wechat_window',return_value=1),patch.object(vis,'monitor_dpi_scale',return_value=125),patch.object(vis,'capture_window',return_value=snap21),patch.object(vis,'position_window',side_effect=AssertionError('resize')),patch.object(vis,'pull_window_into_view',side_effect=AssertionError('move')),patch.object(v21,'_ensure_not_iconic',return_value=False),patch.object(vis,'ocr_image',return_value=pieces):
    open_window(v21)
    assert check_title(v21,sample)==5
    with patch.object(vis,'ocr_image',side_effect=[[],pieces,pieces,pieces,pieces]):
        assert check_title(v21,sample)==5
    with patch.object(vis,'ocr_image',return_value=[dict(text='另一个群(5)',x=8,y=6,w=110,h=21)]) as x:
        try:check_title(v21,sample)
        except CaptureIssue as exc:assert 'W13' in str(exc)
        else:raise AssertionError('wrong chat')
        assert x.call_count==1
    v21.close()
print('PASS no forced resize, exact count, same-image fallback, refusal without leaking a different name')
class Warm(Replay):
    checks=0
    def read_title(self,foreground=False):
        self.checks+=1
        return None if self.checks==1 else room+'（ 5 ）'
warm=Warm()
class End:
    ended=False
    def wait(self,n):
        self.ended=warm.index>=1
        return self.ended
    def is_set(self):return self.ended
notes=[]
Session(lab/'warm',room,End(),notes.append,lambda *a:None,warm).run()
assert warm.checks==2 and notes[0].startswith('W11') and notes[-1].startswith('监听中')
(evidence/'startup21.json').write_text(json.dumps(notes,ensure_ascii=False),'utf8')
print('PASS blank startup, retry, validated title then committed first frame')
from collector.runner import probe
titleTest.connect=lambda:None
titleTest.close=lambda:None
with patch('collector.runner.VisualBackend',return_value=titleTest):
    titleTest.current='不同的群（5）'
    raw=probe(sample)
    assert raw['ok'] is False and raw['diagnostic']['observedLen']==4 and raw['message'].startswith('W13') and raw['count']==5
    assert '不同的群' not in str(raw) and sample not in str(raw) and 'observed' not in raw
    titleTest.current='+'+sample+' (5)'
    diff=probe(sample)
    assert not diff['ok'] and diff['diagnostic']['diff']=='开头多 1 个字符' and sample not in str(diff)
    titleTest.current=sample+'（5）'
    assert probe(sample)==dict(ok=True,count=5)
print('PASS local W13 title comparison and successful exact match')







