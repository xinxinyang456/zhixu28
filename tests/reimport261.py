"""Frozen expectations for full-list updates. All data is invented, offline."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
import member_window
import member_directory as md
from datetime import timedelta
from copy import deepcopy
h=Live(Ledger(lab/'work').path,model,True,lambda:clock[0])
def room(group):
    return {**config(group,'合成跑步打卡',{}),'roster':'','confirmed':False}
def packet(group,names):
    # Fully synthetic panel transport only. Never load a real desktop window.
    v=member_window.collect(group,lambda:(41,99),lambda _:{'group':group,'count':len(names)},lambda *a:list(names))
    return dict(text=v['text'],total=v['count'])
def pre(c,req):
    return h.handle(dict(c,action='directoryPreview',directoryImport=req))
def current(c):
    return h.handle(dict(c,action='directoryList'))
def commit(c,req,p=None):
    if p is None:p=pre(c,req)
    x=h.handle(dict(c,action='directorySave' if c.get('gid') else 'save',directoryImport=dict(req,digest=p['digest'])))
    return {**c,**x}
def savedstate(c,tag):
    v=h.view(dict(gid=c['gid'],day=day))
    r=query(h.dbpath,'live',c['gid'],day,now=clock[0])
    assert r['report']==v['report'] and not r['auto_send'] and not r['report']['send']
    save(tag,dict(view=v,read=r,directory=current(c)))
    return v
def deny(fn):
    try:fn()
    except SourceError:return True
    return False
frames={}
def speak(c,nick,text):
    g=c['gid'];label=c['group']
    b=Bridge(h.base/g,{label:[]},recover=False)
    try:
        b.config_serial=c['serial']
        f=frames.setdefault(g,[row('合成旁观','早先内容')])
        clock[0]+=timedelta(seconds=1)
        if len(f)==1:assert b.poll(label,f,clock[0].timestamp(),True)==1
        f.append(row(nick,text))
        clock[0]+=timedelta(seconds=1)
        assert b.poll(label,f,clock[0].timestamp())==1
        assert b.poll(label,f,clock[0].timestamp()+.01)==0
    finally:b.db.close()
    h.ingest(g);h.ingest(g)
    return h.view(dict(gid=g,day=day))['events'][0]
def choices(p):return {str(x['row']):x['renewLabel'] for x in p['rows'] if x.get('renewLabel')}
tests=[]
def ck(k,want,got):
    tests.append(dict(case=k,expected=want,actual=got,ok=want==got))
    print('OK' if want==got else 'FAIL',k)
    save('cases',tests)
def done():
    total=sum(not x['ok'] for x in tests)
    print(len(tests),'cases',total,'failures')
    if total:sys.exit(1)
c=room('合成成员甲群')
names=[f'星海{i:04}' for i in range(1,521)]
after=['新昵称甲','新成员丁']+list(reversed(names[2:]))
a=packet(c['group'],names)
b=packet(c['group'],after)
save('input',dict(group=c['group'],before=a,after=b))
save('expectations',dict(same=520,explicitRenew=518,prohibited='do not auto-bind, do not transfer name/identity or remove historical records, no side effects',
    remaining=2,roster=520,uniqueCheckins=2,duplicates=0))
f=pre(c,a)
ck('initial-unproven',520,f['summary']['manual'])
c=commit(c,dict(a,decisions={str(x['row']):'+' for x in f['rows'] if x['canBatch']},sourceTag=f['sourceTag']))
c.update(confirmed=True,roster='\n'.join(names),selfMember=names[150])
c.update(h.settings(c))
first=speak(c,names[0],'打卡')
second=speak(c,names[1],'写作打卡 旧记录')
v=savedstate(c,'initial')
d=current(c);orig={r['nick']:r['ref'] for r in d['rows']}
ck('baseline-checkins',names[:2],v['report']['checkins'])
ck('exact-noop',True,pre(c,a)['unchanged'])
same=pre(c,packet(c['group'],names[::-1]))
ck('reorder-no-inference',0,same['summary']['auto'])
ck('reorder-review-all-exact',520,len(choices(same)))
x=pre(c,b)
save('first-preview',x)
ck('unconfirmed-weak-not-matched',0,x['summary']['auto'])
ck('preview-cancel-no-state-changes',True,current(c)==d)
ck('unchanged-old-names-reviewable',518,len(choices(x)))
ck('no-guess-for-changed-rows',True,all(str(i) not in choices(x) for i in [1,2]))
ck('old-candidates-correct-by-nickname',True,all(choices(x).get(str(i))==nick for i,nick in enumerate(after,1) if i>=3))
ck('missing-old-names',sorted(names[:2]),sorted(x.get('comparison',{}).get('missing',[])))
ck('new-name-notice',2,x.get('comparison',{}).get('added'))
dups=pre(c,packet(c['group'],[names[2],names[2]]+names[3:]))
ck('duplicates-not-group-renewed',[False,False],[bool(r.get('renewLabel')) for r in dups['rows'][:2]])
ck('other-group-no-candidates',{},choices(pre(room('隔离乙群'),packet('隔离乙群',after))))
if len(choices(x))!=518:
    print('BLOCKED: 518 existing decisions cannot be reviewed in one action. Stopped before persisting the second list.')
    done()
reviewed=dict(b,decisions=choices(x),sourceTag=x['sourceTag'])
q=pre(c,reviewed)
save('reviewed',q)
ck('two-left-to-review',[518,2],[q['summary']['auto'],q['summary']['manual']])
ck('stable-518-local-refs',True,all(orig[r['nick']]==r['ref'] for r in q['rows'] if r['auto']))
ck('old-file-cannot-transfer',True,deny(lambda:pre(c,dict(reviewed,text=a['text']))))
ck('reviewed-not-saved',True,current(c)==d)
r=dict(reviewed,decisions={**choices(x),'1':names[0],'2':'+'})
u=pre(c,r);stale=deepcopy(c)
ck('confirmed-rename-person',orig[names[0]],u['rows'][0]['ref'])
ck('new-person-different',False,u['rows'][1]['ref'] in set(orig.values()))
before=h.view(dict(gid=c['gid'],day=day))
c=commit(c,r,u)
now=savedstate(c,'after')
ck('old-preview-blocked',True,deny(lambda:commit(stale,r,u)))
ck('roster-and-settings',True,{**before['cfg'],'directory':None}=={**now['cfg'],'directory':None})
ck('history-unchanged',before['events'],now['events'])
ck('same-ref-for-renamed',first['attendance']['memberRef'],speak(c,'新昵称甲','打卡 复测')['attendance']['memberRef'])
ck('old-sender-never-auto','待人工',speak(c,names[0],'打卡 原名')['status'])
ck('missing-member-deactivated','待人工',speak(c,names[1],'打卡 旧名')['status'])
ck('addition-not-enrolled','待人工',speak(c,'新成员丁','打卡 到群')['status'])
v2=savedstate(c,'after-speech')
ck('checkin-no-double-and-no-history-loss',names[:2],v2['report']['checkins'])
ck('kept-self',names[150],v2['cfg']['selfMember'])
ck('repeat-not-change-version',c['serial'],commit(c,b)['serial'])
h=Live(h.dbpath,model,True,lambda:clock[0])
ck('restart-checkins',v2['report'],savedstate(c,'restart')['report'])
ck('no-model',[],model.calls)
ck('no-send',False,any(list((h.base/g/'commands').iterdir()) for g in frames))
done()
