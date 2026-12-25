"""Frozen examples for 25.1. Synthetic local frames only, model and network disabled."""
from pathlib import Path
import sys,traceback,sqlite3
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
from datetime import timedelta

NAME='合成练习营'
START=datetime(2033,6,5,18,30,tzinfo=TZ)
BASE=dict(roster='清风\n晴川\n小林\n帆帆\n小序',selfMember='帆帆',aliases='一组清泉|晴川')
def spec(tag,body,expected='',*,author='清风',manual=0,kind='text',task='测试打卡',**props):
    return dict(id=tag,body=body,member=expected,sender=author,task=task,manual=manual,kind=kind,props=props)
def own(tag,body,name='帆帆',**kw):
    return spec(tag,body,name,author='本人',kind='self',**kw)
def yes(tag,body,**kw):
    return spec(tag,body,'清风',**kw)
def addressed(tag,body,**kw):
    return spec(tag,'@小序 '+body,manual=1,**kw)
cases=[
    yes('bare','打卡'),yes('at-only','@小序 打卡'),yes('reading','读书打卡'),yes('writing','写作打卡'),
    yes('different','@小序 复盘打卡'),yes('new-topic','星空观察打卡'),yes('daily','每日打卡'),
    yes('caption','@小序 写作打卡 阿波罗号'),yes('caption-no-at','写作打卡 阿波罗号'),
    yes('caption-colon','复盘打卡：今天完成了第一版'),yes('caption-line','写作打卡\n《虚构的海》'),yes('plain-caption','打卡 第三天'),
    yes('own-topic','@小序 测试打卡'),yes('wide','＠小序\u2005晨跑打卡，3 公里。'),
    yes('emoji','打卡✅'),yes('img-title','绘画打卡《荷塘》'),yes('custom-task','打卡',task='D1 / 周三 · 自选题（第2组）'),
    yes('journal-legacy','@小序 每日复盘',task='每日复盘'),yes('finished','今天打卡完成！'),
    own('mine','@小序 测试打卡'),own('mine-plain','打卡'),own('mine-content','@小序 写作打卡 阿波罗号'),
    spec('alias','复盘打卡 笔记','晴川',author='一组清泉'),
    spec('two-word-topic','阅读 打卡 书名《风》','小林',author='小林'),
    spec('reply-to-someone','打卡','清风',kind='quote',quote='小林：今天轮到我了'),
    spec('reply-caption','@小序 写作打卡 阿波罗号','清风',kind='quote',quote='帆帆：打卡了吗？'),
    spec('just-quote','好的',kind='quote',quote='晴川：@小序 打卡'),
    spec('quiet','收到'),spec('unknown','打卡',author='未入册',manual=1),
    spec('cannot-guess','写作打卡',author='',manual=1),
    spec('collision','打卡',author='晴川',manual=1),spec('admin-target','@小序 打卡',author='小序',manual=1),
    spec('bound-mine-on-left','打卡',author='帆帆',manual=1),
    own('unbound','打卡','',manual=1,settings={'selfMember':''}),
    spec('not-active','打卡',manual=1,settings={'confirmed':False}),
    spec('wrong-date','打卡',manual=1,settings={'taskday':'2033-06-04'}),
    spec('partial','打卡',manual=1,partial=True),
    spec('stale','打卡',manual=1,serial=0),
    spec('wrong-target','@别人 写作打卡 阿波罗号'),
    spec('lookalike','@小序同学 打卡'),spec('glued','@小序打卡',manual=1),
    spec('wrong-then-main','@小林 @小序 打卡',manual=1),
    spec('first-screen','@小序 写作打卡 阿波罗号',initial=True),
    spec('initial-plain','打卡',initial=True),own('initial-self','@小序 测试打卡','',initial=True),
    spec('bare-question','打卡？'),spec('short-question','打卡吗'),addressed('ask','请问怎么打卡'),
    addressed('deadline','写作打卡 几点截止'),addressed('content-question','写作打卡 阿波罗号可以吗？'),
    addressed('completed-question','今天打卡了吗'),addressed('yes-no','要不要打卡'),addressed('is-there','需要打卡么'),
    spec('ask-where','在哪里打卡'),addressed('question-post','打卡 怎么提交'),addressed('ask-how','打卡是否成功'),
    spec('negative','不打卡'),spec('not-yet','今天还没打卡'),addressed('not-done','我还没有写作打卡'),
    addressed('failed','复盘打卡失败'),addressed('late','打卡 未完成'),addressed('cant','今天不能打卡'),
    addressed('no-need','今天不用打卡'),addressed('revoke','撤销打卡'),addressed('forget','忘记打卡了'),
    addressed('conflict','打卡 其实没打卡'),addressed('leave','今天请假，不打卡'),addressed('not-submission','打卡 这次没交作业'),
    spec('remind','提醒大家打卡'),spec('future','我明天打卡'),spec('past','昨天打卡'),
    spec('question-template','打卡规则'),spec('label','打卡时间为今晚'),spec('send-instruction','请在这里打卡'),
    spec('share','转发：打卡'),spec('help-other','帮同学打卡'),spec('example','示例：写作打卡 阿波罗号'),
    spec('example-quote','“打卡”'),spec('discussion','打卡是一种好习惯'),spec('post-mention','打卡 @其他人'),
    spec('emoji-message','打卡',kind='emoji'),spec('file','打卡',kind='file'),
]
def setup(case):
    clock[0]=START
    c=config(NAME,case['task'],dict(BASE,**case['props'].get('settings',{})))
    h=Live(Ledger(lab/case['id']).path,model,True,lambda:clock[0])
    g=h.handle(dict(c,action='save'))['gid']
    source=Bridge(h.base/g,{NAME:[]},recover=False)
    source.config_serial=case['props'].get('serial',1)
    return h,g,source
def run(c):
    h,g,b=setup(c)
    extra=c['props']
    item=dict(row(c['sender'],c['body'],c['kind']),quote=extra.get('quote',''),partial=extra.get('partial',False))
    rows=[row('小林','今天的笔记')]
    if extra.get('initial'):rows.append(item)
    t=clock[0].timestamp()
    try:
        assert b.poll(NAME,rows,t,True)==len(rows)
        if not extra.get('initial'):
            rows.append(item)
            assert b.poll(NAME,rows,t+1)==1
        assert b.poll(NAME,rows,t+2)==0
        count=b.db.execute('select max(rowid) from events').fetchone()[0]
    finally:b.db.close()
    h.ingest(g);h.ingest(g)
    s=data(h,g)
    r=s['report'];msg=s['thread']['items'][0]
    with h.db() as db:
        records=[dict(x) for x in db.execute("select eid,sender,body,mode,status,result from live_events where gid=? and mode<>'缺口' order by rowid",(g,))]
        cursor=db.execute('select cursor from live_groups where gid=?',(g,)).fetchone()[0]
        team=[t[0] for t in db.execute('select eid from live_team where gid=?',(g,))]
    reboot=Live(h.dbpath,model,True,lambda:clock[0]);reboot.ingest(g)
    again=data(reboot,g)
    save(c['id'],dict(case=c,uiAndRead=s,db=records,cursor=cursor,source=count,team=team,reboot=again['version']))
    stored=json.loads(records[-1]['result'])
    failure=[]
    def check(test,why):
        if not test:failure.append(why)
    who=c['member'];expected=[who] if who else []
    check(r['checkins']==r['automatic']==expected,'members')
    check(r['manual']==([msg['id']] if c['manual'] else []) and s['thread']['manual']==c['manual'],'manual queue')
    check(msg.get('member','')==who and msg['automatic']==bool(who),'thread')
    check(msg['body']==c['body'] and msg['sender']==(c['sender'] or '昵称待核') and msg['quote']==extra.get('quote',''),'text, speaker or quote')
    check(len(records)==2 and cursor==count and records[-1]['eid']==msg['id'] and stored.get('member','')==who,'db')
    check(msg['mode']==('首屏' if extra.get('initial') else '新消息') and r['messages']==int(not extra.get('initial')),'mode')
    if who:
        a=stored.get('attendance',{})
        check(a.get('task')==c['task'] and a.get('member')==who and a.get('day')==day and a.get('serial')==1,'evidence')
        check(a.get('exactMention')==('@' in c['body'] or '＠' in c['body']),'mention flag')
    if c['kind']=='self' or not ('@' in c['body'] or '＠' in c['body']) or extra.get('initial'):
        check(not team and not msg['tagged'],'no team work or @ indicator')
    if c['id']=='caption':check(team==[msg['id']] and msg['tagged'],'preserve real mention')
    if c['id']=='initial-plain' or extra.get('initial'):check(not stored.get('attendance'),'first screen only')
    check(not r['send'] and not list((h.base/g/'commands').iterdir()) and not model.calls,'no model or sends')
    check(again==s,'restart')
    return dict(id=c['id'],ok=not failure,expected=expected,actual=r['checkins'],manual=r['manual'],status=records[-1]['status'],mode=msg['mode'],fail=failure)
if __name__=='__main__':
    assert len(cases)==len(set(c['id'] for c in cases))
    save('plan',cases)
    out=[]
    for c in cases:
        try:a=run(c)
        except Exception:a=dict(id=c['id'],ok=False,error=traceback.format_exc())
        out.append(a);save('raw',out)
        if not a['ok']:print(a['id'],a.get('fail',a.get('error')),flush=True)
    print('passed',sum(x['ok'] for x in out),'of',len(out),'model calls',len(model.calls))
    assert not model.calls and all(x['ok'] for x in out)
