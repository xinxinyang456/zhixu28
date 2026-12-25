"""Use only the output of a successful synthetic MemberVirtual WPF fixture.
Run tests/panel261.ps1 -Id example then tests/isolated251.ps1 -Id example-link -Test panel_chain261.
"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
import member_window as mw,member_directory as md
import subprocess,hashlib
from unittest.mock import patch
from datetime import timedelta
assert run.endswith('-link') and run[:-5]
prefix=run[:-5]
f=root/'lab'/prefix/'fixture-names.b64'
meta=root/'evidence'/prefix/'panel.json'
assert f.resolve()==f and meta.resolve()==meta
stats=json.loads(meta.read_text('utf-8-sig'))
assert stats['exit']==0 and Path(stats['dir']).resolve()==f.parent and Path(stats['file']).name=='panel-test.exe'
packet=f.read_bytes()
save('origin',dict(name=f,pid=stats['pid'],sha=hashlib.sha256(packet).hexdigest(),expected='520 raw names, 2 duplicates left for review, 518 unique confirmed, sender 520 registered once'))
h=Live(Ledger(lab/'work').path,model,True,lambda:clock[0])
d={**config('合成窗口样本','合成阅读',{}),'roster':'','confirmed':False}
cases=[]
def ck(k,w,g):
    cases.append(dict(case=k,expected=w,actual=g,ok=g==w))
    save('cases',cases)
    assert w==g,k
def collect(n):
    # The real entry rejects the fixture PID; simulate only transport and window selectors here.
    with patch('pathlib.Path.is_file',return_value=True),patch('pathlib.Path.is_symlink',return_value=False),patch('subprocess.run',return_value=subprocess.CompletedProcess([],0,stdout=packet)) as fake:
        tmp=mw.collect(d['group'],lambda:(8,66),lambda _:{'group':d['group'],'count':n},mw.read_names)
        assert fake.call_count==1 and fake.call_args.args[0][1:]==['8','66',str(n)]
        return tmp
try:collect(6)
except SourceError:ck('reject-count-lower-than-real',True,True)
else:ck('reject-count-lower-than-real',True,False)
rec=collect(520)
x=dict(text=rec['text'],total=rec['count'])
def pre(req):return h.handle(dict(d,action='directoryPreview',directoryImport=req))
p=pre(x)
ck('all-520',520,p['summary']['rows'])
ck('first-two-preserved',['Sample0000']*2,[r['nick'] for r in p['rows'][:2]])
ck('last-unicode','合成小舟',p['rows'][-1]['nick'])
ck('provider-not-trusted-account',0,p['summary']['auto'])
ck('unique-eligible',518,sum(r['canBatch'] for r in p['rows']))
y=dict(x,decisions={str(r['row']):'+' for r in p['rows'] if r['canBatch']},sourceTag=p['sourceTag'])
u=pre(y)
ck('duplicates-not-resolved',2,u['summary']['manual'])
ck('only-verified',518,u['summary']['auto'])
save('preview',u)
d.update(h.handle(dict(d,action='save',directoryImport=dict(y,digest=u['digest']))))
v=h.view(dict(gid=d['gid'],day=day))
ck('not-a-task',False,v['cfg']['confirmed'])
# Set a separate one-person assignment by hand. The incomplete directory is NOT bulk-enrolled.
d.update(confirmed=True,roster='合成小舟')
d.update(h.settings(d))
g=d['gid'];label=d['group']
b=Bridge(h.base/g,{label:[]},recover=False)
try:
    b.config_serial=d['serial']
    data=[row('合成小舟','首屏')]
    assert b.poll(label,data,clock[0].timestamp(),True)==1
    for name in ('Sample0000','合成小舟'):
        clock[0]+=timedelta(seconds=1)
        data.append(row(name,'打卡'))
        assert b.poll(label,data,clock[0].timestamp())==1
        assert b.poll(label,data,clock[0].timestamp()+.1)==0
finally:b.db.close()
h.ingest(g);h.ingest(g)
v=h.view(dict(gid=g,day=day))
q=query(h.dbpath,'live',g,day,now=clock[0])
save('result',dict(view=v,reader=q))
ck('only-confirmed-person',['合成小舟'],v['report']['checkins'])
ck('ambiguous-no-link','待人工',next(e['status'] for e in v['events'] if e['sender']=='Sample0000'))
ck('read-only',v['report'],q['report'])
ck('group-disabled',False,q['report']['send'])
ck('zero-model',[],model.calls)
print(len(cases),'passed')
