"""Synthetic panel input, no native window calls. Run tests/isolated251.ps1 -Test member_read28."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
import group_setup, member_window as mw
from live_ops import uid

host=Live(Ledger(lab/'work').path,model,True,lambda:clock[0])
c=config('合成名单Ａ！','合成打卡',{})
def preview(d):
    return host.handle(dict(c,action='directoryPreview',directoryImport=d))
initial=dict(text='群昵称\n晴川\n帆帆\n小序',total=3)
c.update(host.handle(dict(c,action='save',directoryImport=dict(initial,digest=preview(initial)['digest']))))
def snapshot():
    with host.db() as db:
        return {table:[tuple(r) for r in db.execute('select * from '+table+' order by rowid')]
                for table in ('live_groups','live_directory','live_events','live_config_log')}
before=snapshot()
checks=[]
def check(case,value):
    checks.append(dict(case=case,ok=bool(value)))
    save('checks',checks)
    assert value,case
def rejected(fn):
    try:fn()
    except SourceError:return True
    return False
check('button-offline',rejected(lambda:host.handle(dict(c,action='directoryRead',requestedBy='memberButton'))))
names=['合成%04d'%i for i in range(520)]
names[3]=names[2]
def packet(data,group=None,after=None):
    def header(label):
        return group_setup.title_from_reads([label+'（520）']*4)
    heads=iter([header(group or c['group']),header(after or group or c['group'])])
    return mw.collect(c['group'],lambda:(11,99),lambda h:next(heads),lambda *args:data)
for case,fn in [('collapsed',lambda:packet(names[:6])),
                ('missing',lambda:packet(names[:-1])),
                ('extra',lambda:packet(names+['合成多出'])),
                ('other-group',lambda:packet(names,group='合成名单B！')),
                ('group-switched',lambda:packet(names,after='合成名单B！')),
                ('blank',lambda:packet(['']+names[1:])),
                ('unknown-character',lambda:packet(['无\u200b名']+names[1:]))]:
    check(case,rejected(fn) and snapshot()==before)
raw=packet(names)
p=preview(dict(text=raw['text'],total=raw['count']))
check('full-order',[r['nick'] for r in p['rows']]==names)
check('count-is-not-proof',p['summary']['countState']=='equal' and not p['summary']['complete'])
check('unverified-no-auto',p['summary']['auto']==0)
check('old-directory-no-first-import-batch',not any(r['canBatch'] for r in p['rows']))
check('duplicate-pair-blocked',all('群昵称重名' in r['reason'] for r in p['rows'][2:4]))
check('existing-directory-and-task-preserved',snapshot()==before)
# Record ambiguous input as a diagnostic, not as a successful proof of group identity.
similar='合成名单A!'
save('normalization',dict(expected=c['group'],syntheticTitle=similar,
    sameStorageKey=uid(c['owner'],c['group'])==uid(c['owner'],similar),
    votes=group_setup.title_from_reads([similar+' (520)']*4),
    accepted=not rejected(lambda:packet(names,group=similar))))
check('no-model',not model.calls)


# Only exercise the gate. The mocked collect never invokes any window callback.
from types import SimpleNamespace
from unittest.mock import patch
gate=SimpleNamespace(fixture=False,lock=host.lock,db=host.db,running=lambda:False)
def attempt(conf,**changes):
    args=dict(conf,requestedBy='memberButton')
    args.update(changes)
    with patch.object(mw,'collect',return_value='simulation') as stub:
        try:
            result=mw.read(gate,args,uid(args['owner'],args['group']),args['owner'],args['group'],args['admin'])
        except SourceError as err:
            assert not stub.called
            return str(err)
        assert stub.call_count==1
        return result
check('only-one-configured',attempt(c)=='simulation')
check('legacy-click',attempt(c,requestedBy='',verified=True)=='simulation')
check('no-read-without-button',attempt(c,requestedBy='')!='simulation')
check('stale-read',attempt(c,serial=c['serial']+1)!='simulation')
other=dict(config(similar,'合成打卡',{}),owner='演练账号乙')
other.update(host.settings(other))
check('other-owner-no-collision',attempt(c)==attempt(other)=='simulation')
second=config(similar,'合成打卡',{})
second.update(host.settings(second))
record=dict(first=attempt(c),second=attempt(second),other=attempt(other))
save('gate',record)
check('same-owner-ambiguous-title-blocked-both-ways',
      all('无法区分' in record[k] for k in ('first','second')) and record['other']=='simulation')
check('no-external-call',not model.calls)
print(len(checks),'total passed')
