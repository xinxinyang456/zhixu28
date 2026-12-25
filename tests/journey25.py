"""Synthetic only. Model transport, WeChat and delivery are not available in this fixture."""
from pathlib import Path
import sys
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
import traceback,sqlite3
from datetime import timedelta
from live_ops import qdb

plan=[
 ('pair','Two different speakers post the same mention. One member posts twice. Two unique registrations, no admin.'),
 ('binding','Self mapping changes. Retain old evidence but require review. Returning the value cannot revive the decision.'),
 ('alias','Other speaker alias removed. Retain the unrelated self and direct matches.'),
 ('task','Different task on same day. Old automatic check-ins must not count for the new task.'),
 ('confirmed','Unconfirmed period invalidates automatic marks on that day; new manual decision survives reboot.'),
 ('unbound','One member on roster is not a mapping. Pending until reviewed, reject administrator and stale edits.'),
 ('guards','Administrator, group placeholder, multiple alias targets or duplicate roster cannot silently bind.'),
 ('lookup','Clicking the mentioned administrator must not bring up check-ins from other members. Mapped self and aliases resolve to their own event IDs.'),
 ('alias-collision','An explicitly mapped member cannot accept a second different display name by fallback.'),
 ('foreign','Same name group with a different account has a different roster. No cross counting.'),
 ('untrusted','Unknown speaker, ambiguous mention, clipped and stale inputs do not auto-register.'),
 ('old','A 24-era message is not reinterpreted as an automatic check-in; keep current mode explicit.'),
 ('rollback','Partial collector transaction aborts. Same frame retried once updates cursor and evidence only once.'),
 ('active-lock','An active capture must not accept identity changes.'),
 ('recovery','Restart, unchanged setup, follow-up and daily draft use the same unique records, zero outbound.'),
 ('manual-correction','Human correction supersedes automatic attribution. Ignoring a registration removes it from the count.'),
 ('reply','A command in a quoted line cannot trigger or populate a member. Search keeps main text separate.'),
]
save('plan',plan)
start=datetime(2033,6,5,18,30,tzinfo=TZ)
def refuses(fn):
    try:fn()
    except SourceError:return True
    return False
def test(case):
    clock[0]=start
    prefix='合成周记营'
    h=Live(Ledger(lab/case).path,model,True,lambda:clock[0])
    c=config(prefix,journal,dict(selfMember='晴川',aliases='小帆|帆帆',roster='晴川\n帆帆\n小林\n小序'))
    if case=='unbound':c.update(selfMember='',aliases='',roster='晴川')
    g=h.handle(dict(c,action='save'))['gid']
    serial=1
    b=Bridge(h.base/g,{prefix:[]},recover=False);b.config_serial=serial
    cmd='@小序 每日复盘'
    items=[row('小林','测试已开始')]
    own=row('本人',cmd,'self');byalias=row('小帆',cmd);direct=row('小林',cmd)
    log=[]
    def step(label,expected,pending=0):
        h.ingest(g);h.ingest(g)
        s=data(h,g,serial)
        r=s['report']
        log.append(dict(step=label,expected=sorted(expected),manual=pending,actual=s))
        save(case,log)
        assert r['checkins']==sorted(expected) and len(r['manual'])==pending,(label,r['checkins'],len(r['manual']))
        assert r['serial']==serial and '小序' not in r['checkins'] and not r['send']
        assert pending==s['thread']['manual'] and all(not x['mine'] or x['sender']=='本人' for x in s['thread']['items'])
        return s
    def post(*messages):
        nonlocal items
        items=items+list(messages)
        clock[0]+=timedelta(seconds=2)
        assert b.poll(prefix,items,clock[0].timestamp())==len(messages)
        assert not b.poll(prefix,items,clock[0].timestamp()+.1)
    def edit(**args):
        nonlocal c,serial
        update=dict(c,**args)
        clock[0]+=timedelta(seconds=1)
        serial=h.handle(dict(update,action='save',gid=g,serial=serial))['serial']
        c=update
        b.config_serial=serial
    def decide(s,who,action='打卡',ix=0):
        event=s['items'][ix]
        h.handle(dict(action='review',id=event['id'],serial=s['report']['serial'],gid=g,edit=event['edit'],member=who,decision=action,operator='合成运营',note='合成核实'))
    try:
        assert b.poll(prefix,items,start.timestamp(),True)==1
        step('baseline',[])
        if case=='pair':
            post(own,direct,byalias,own)
            s=step('four events, three unique roles',['晴川','小林','帆帆'])
            assert s['report']['messages']==4 and len(s['report']['automatic'])==3
            assert [m['member'] for m in s['thread']['items'][:4]]==['晴川','帆帆','小林','晴川']
            with h.db() as db:
                linked={r[0] for r in db.execute("select eid from live_team where gid=?",(g,))}
                assert linked=={m['id'] for m in s['thread']['items'] if not m['mine'] and m['mode']=='新消息'}
        elif case in ('binding','alias','task','confirmed'):
            post(own,direct,byalias);first=step('before change',['晴川','小林','帆帆'])
            if case=='binding':
                edit(selfMember='');keep=['小林','帆帆']
                step('unbound',keep,1)
                edit(selfMember='晴川');back=step('bound again',keep,1)
                target=next(i for i,x in enumerate(back['items']) if x['kind']=='self')
                assert refuses(lambda:decide(first,'晴川',ix=target))
                decide(back,'晴川',ix=target)
            elif case=='alias':
                edit(aliases='');step('clear alias',['晴川','小林'],1);return
            elif case=='task':
                edit(task=diet);step('different task',[],3);return
            else:
                edit(confirmed=False);step('unconfirmed',[],3)
                edit(confirmed=True);s=step('confirmed again',[],3)
                decide(s,'帆帆')
            h=Live(h.dbpath,model,True,lambda:clock[0])
            if case=='confirmed':step('reboot',['帆帆'],2)
            else:step('reboot',['晴川','小林','帆帆'])
        elif case=='unbound':
            post(own);s=step('unbound',[],1)
            assert s['report']['unassigned']==1 and not s['report']['unknown']
            assert refuses(lambda:decide(s,'小序'))
            decide(s,'晴川');assert refuses(lambda:decide(s,'晴川'))
            step('reviewed',['晴川'])
        elif case=='guards':
            for args in (dict(aliases='小帆|小序'),dict(selfMember='小序'),dict(selfMember=prefix),dict(aliases='小帆|帆帆\n小帆|小林'),
                         dict(aliases='小林|帆帆'),dict(aliases='N|帆帆\nM|帆帆'),dict(roster='帆帆\n帆帆')):
                assert refuses(lambda:edit(**args))
            step('all rejected',[])
        elif case=='lookup':
            post(own,byalias)
            ans=step('actors',['晴川','帆帆'])
            lookup={}
            for member in ('晴川','帆帆','小序'):
                args=dict(gid=g,action='view',day=day)
                original=h.handle(dict(args,search=member))
                exact=h.handle(dict(args,member=member))
                lookup[member]=dict(keyword=[x['id'] for x in original['events']],actor=[x['id'] for x in exact['events']])
            save('lookup-filter',lookup)
            assert len(lookup['小序']['keyword'])>=2 and not lookup['小序']['actor']
            for who in ('晴川','帆帆'):
                assert lookup[who]['actor']==[x['id'] for x in ans['items'] if x.get('member')==who]
        elif case=='alias-collision':
            post(row('帆帆',cmd));step('unconfirmed display name',[],1)
            post(byalias);step('declared alias only',['帆帆'],1)
        elif case=='foreign':
            other=h.settings(dict(c,owner='隔离组织',selfMember='小林'))['gid']
            assert other!=g
            post(own);step('only own',['晴川'])
            assert data(h,other)['report']['checkins']==[]
        elif case=='untrusted':
            b.config_serial=0;post(direct);b.config_serial=serial
            post(dict(own,partial=True),row('','@小序 每日复盘'),row('晴川','@小序每日复盘'))
            step('uncertain',[],4)
        elif case=='old':
            post(own)
            with b.db:
                rowid,body=b.db.execute("select rowid,body from events order by rowid desc limit 1").fetchone()
                ev24=json.loads(body);ev24.pop('capture_schema');ev24.pop('config_serial')
                b.db.execute('update events set body=? where rowid=?',(json.dumps(ev24),rowid))
            step('legacy input',[],1)
        elif case=='rollback':
            def before():return [b.db.execute('select * from '+table).fetchall() for table in ('cursors','events','capture_frames')]
            snap=before();b.db.execute("create temp trigger interrupted BEFORE INSERT ON cursors BEGIN SELECT RAISE(ABORT,'mock interrupt'); END")
            try:b.poll(prefix,items+[own],clock[0].timestamp()+1)
            except sqlite3.IntegrityError as e:assert 'mock interrupt' in str(e)
            else:raise AssertionError('trigger not reached')
            assert before()==snap
            b.db.close();b=Bridge(h.base/g,{prefix:[]},recover=False);b.config_serial=serial
            post(own);step('retry',['晴川'])
        elif case=='active-lock':
            h.active=g;h.running=lambda:True
            assert refuses(lambda:edit(selfMember=''));step('guard',[])
        elif case=='recovery':
            post(own,direct,byalias,own);step('original',['晴川','帆帆','小林'])
            edit(lead=10);edit()
            h=Live(h.dbpath,model,True,lambda:clock[0])
            s=step('same after restart',['晴川','帆帆','小林'])
            for at,mode in [(start.replace(hour=20,minute=51),'follow'),(start.replace(hour=23,minute=1),'report')]:
                clock[0]=at;h.schedule();h.schedule()
                saved=h.view(dict(gid=g,day=day))['saved'][mode]['data'];save(case+'-'+mode,saved)
                assert saved['checkins']==s['report']['checkins'] and not saved['send'] and saved['serial']==serial
            assert saved['coverage'].endswith('未知')
        elif case=='manual-correction':
            post(direct);first=step('direct',['小林'])
            assert refuses(lambda:decide(first,'小序'))
            decide(first,'帆帆');second=step('corrected',['帆帆'])
            assert not second['report']['automatic']
            decide(second,'','忽略');step('ignored',[])
        elif case=='reply':
            post(dict(row('小林','收到','quote'),quote='晴川：'+cmd))
            s=step('only quoted',[])
            assert s['thread']['items'][0]['quote']=='晴川：'+cmd
            result=h.handle(dict(action='threadMessages',gid=g,channel='live',serial=serial,q='每日复盘'))
            assert result['total']==1 and any(m['body']=='收到' and m['quote'] for m in result['items'])
        assert not model.calls
    finally:b.db.close()
out=[]
for case,_ in plan:
    try:test(case);out.append(dict(id=case,ok=True))
    except Exception as e:
        out.append(dict(id=case,ok=False,trace=traceback.format_exc()))
        traceback.print_exc()
    print(case,out[-1]['ok'],flush=True)
    save('raw',out)
print('passed',sum(x['ok'] for x in out),'of',len(out),'models',len(model.calls))
assert not model.calls and all(x['ok'] for x in out)
