"""Adversarial synthetic updates. Require an explicit decision before modifying trusted metadata."""
import sys,base64,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
from unittest.mock import patch
import member_window as mw,member_directory as md,live_attendance as att
h=Live(Ledger(lab/'business').path,model,True,lambda:clock[0])
out=[]
def expect(case,want,call):
    try:got=call()
    except SourceError:got='拒绝'
    out.append(dict(case=case,expected=want,actual=got,ok=got==want))
    save('results',out)
    print('PASS' if got==want else 'FAIL',case)
def initial(group):return {**config(group,'测试打卡',{}),'roster':'','confirmed':False}
def pre(g,x):return h.handle(dict(g,action='directoryPreview',directoryImport=x))
def adopt(g,x):
    p=pre(g,x)
    r=h.handle(dict(g,action='save' if not g.get('gid') else 'directorySave',directoryImport=dict(x,digest=p['digest'])))
    return dict(g,**r)
def current(g):
    v=h.view(dict(gid=g['gid'],day=day))
    with h.db() as db:return md.current(db,g['gid'],v['cfg'])
cols='姓名,群昵称,学号,微信号\n'
table=dict(text=cols+'一号,樱花,001,one\n二号,白云,002,two\n三号,河流,003,three\n')
def change(text,old=table):return dict(text=cols+text+'\n'+old['text'].split('\n',2)[2])
test=initial('合成身份案例')
save('expected',dict(table=table,group=test['group'],rules=['conflicting new name, former nickname and duplicate IDs must not overwrite trusted nickname history, must not auto-match','correction requires explicit review, new matches use the original reference','same-group cross-account isolation','mismatched stable IDs and changed namespaces do not merge','duplicate nicknames cannot be force-merged by manual approvals','test helper protocol using a substitute only']))
g=adopt(test,table)
orig=current(g)
save('before',orig)
expect('new-stable-id-name-reuse',False,lambda:pre(g,change('一号,樱花,999,one'))['rows'][0]['auto'])
expect('new-ID-cannot-transfer-to-old-label','拒绝',lambda:pre(g,dict(change('一号,新星,999,one'),decisions={'1':'一号'})))
expect('scope-same-room-different-owner',True,lambda:pre(dict(test,owner='另一个合成账号'),table)['rows'][0]['ref']!=orig['rows'][0]['ref'])
expect('cross-namespace',False,lambda:pre(g,dict(text=table['text'].replace('学号','工号')))['rows'][0]['auto'])
expect('duplicate-stable',0,lambda:sum(x['auto'] for x in pre(g,change('一号,北极星,002,one'))['rows'][:2]))
expect('duplicate-stable-reassign','拒绝',lambda:pre(g,dict(change('一号,北极星,002,one'),decisions={'1':'二号'})))
expect('casefold-weak-account',False,lambda:pre(g,change('一号,北极星,001,TWO'))['rows'][0]['auto'])
expect('new-nick-equal-other-active',False,lambda:pre(g,change('一号,白云,001,one'))['rows'][0]['auto'])
expect('stale-owner','拒绝',lambda:pre(dict(g,owner='另一账号'),table))
expect('ineligible-manual-target','拒绝',lambda:pre(g,dict(table,decisions={'2':'外群名'})))
expect('explicit-cross-stable','拒绝',lambda:pre(g,dict(table,decisions={'2':'一号'})))
disputed=change('编号存疑,重填者,001,one')
g=adopt(g,disputed)
review=current(g)
save('pending',review)
expect('conflicting-real-name-held',False,lambda:review['rows'][0]['auto'])
expect('proposed-link-not-a-fact',orig['people']['一号'],lambda:review['people']['一号'])
expect('no-autolink-pending',False,lambda:'重填者' in md.index(review)['matched'])
expect('old-nick-not-live-while-uncertain',False,lambda:'樱花' in md.index(review)['matched'])
g=adopt(g,dict(stored=True,decisions={'1':'一号'}))
after=current(g)
save('after',after)
expect('explicit-resolution',['重填者','一号',True],lambda:[after['people']['一号']['nick'],md.index(after)['matched']['重填者'],after['rows'][0]['ref']==orig['rows'][0]['ref']])
expect('reactivate-older-nick-for-somebody-else',False,lambda:pre(g,dict(stored=True,changes={'2':'樱花'}))['rows'][1]['auto'])
expect('pending-same-id-transfer-after-restart','拒绝',lambda:pre(g,dict(stored=True,decisions={'1':'二号'})))
dupe=adopt(initial('两人同名群'),dict(text='群昵称\n昵称一样\n昵称一样\n'))
dupe=adopt(dupe,dict(stored=True,decisions={'1':'+','2':'+'}))
dx=current(dupe)
expect('same-nick-two-local-refs',2,lambda:len({r['ref'] for r in dx['rows']}))
expect('same-nick-no-silent-merge',{},lambda:md.index(dx)['matched'])
expect('same-nick-still-manual',2,lambda:dx['summary']['manual'])
# Simulate the native helper without starting any child process.
fake=base64.b64encode('甲'.encode())+b'\r\n'+base64.b64encode('乙'.encode())+b'\r\n'
def call(code,body):
    with patch('pathlib.Path.is_file',return_value=True),patch('pathlib.Path.is_symlink',return_value=False),patch('subprocess.run',return_value=subprocess.CompletedProcess([],code,stdout=body)) as run:
        value=mw.read_names(12,14,2)
        assert run.call_args.args[0][1:]==['12','14','2']
        assert not run.call_args.kwargs.get('shell')
        return value
expect('panel-wire', ['甲','乙'],lambda:call(0,fake))
expect('broken-wire','拒绝',lambda:call(0,b'!@'))
expect('unavailable-panel','拒绝',lambda:call(13,b''))
expect('incomplete-panel','拒绝',lambda:call(15,fake))
expect('no-external-model',[],lambda:model.calls)
print(len(out),'tests',sum(not x['ok'] for x in out),'failures')
if any(not x['ok'] for x in out):sys.exit(1)
