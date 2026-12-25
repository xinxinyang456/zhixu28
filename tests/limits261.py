"""Synthetic renewal guardrails. No direct connection to any client."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
import member_directory as md,member_window as mw
import subprocess
from unittest.mock import patch
h=Live(Ledger(lab/'work').path,model,True,lambda:clock[0])
def room(name):
    return dict(config(name,'虚构任务',{}),roster='',confirmed=False)
def pre(c,req):
    return h.handle(dict(c,action='directoryPreview',directoryImport=req))
def commit(c,req,p=None):
    req=dict(req,digest=(p or pre(c,req))['digest'])
    return {**c,**h.handle(dict(c,action='directorySave' if c.get('gid') else 'save',directoryImport=req))}
def now(c):
    with h.db() as db:
        cfg=json.loads(db.execute('select cfg from live_groups where gid=?',(c['gid'],)).fetchone()[0])
        return md.current(db,c['gid'],cfg)
def choices(p):
    return {str(r['row']):r['renewLabel'] for r in p['rows'] if r.get('renewLabel')}
def aliases(xs):return dict(text='群昵称\n'+'\n'.join(xs))
def reject(fn):
    try:fn()
    except SourceError:return True
    return False
rows=[]
def ck(k,want,got):
    rows.append(dict(case=k,expected=want,actual=got,ok=want==got))
    print('OK' if want==got else 'FAIL',k)
    save('cases',rows)

book={'text':'姓名,群昵称,学号\n甲号,天蓝,001\n乙号,水红,002\n丙号,雪白,003\n丁号,小序,004'}
proposed=aliases(['小序','水红','雪白','天蓝'])
save('plan',dict(case='Last reviewed rows only. No automatic link without a stable ID.',old=book,incoming=proposed,manual=3,admin=1,auto=0))
c=commit(room('合成复核甲'),book)
old=now(c)
p=pre(c,proposed)
save('proposal',p)
ck('admin-not-in-review',{'2':'乙号','3':'丙号','4':'甲号'},choices(p))
ck('offer-no-reference',False,any(x['ref'] or x['label'] or x['auto'] for x in p['rows'] if x.get('renewLabel')))
ck('new-appearance',{},choices(pre(c,aliases(['新甲','新乙']))))
ck('forbid-admin-change',{},choices(pre(dict(c,admin='候选甲'),proposed)))
ck('cannot-match-in-different-group',{},choices(pre(room('合成复核乙'),proposed)))
ck('duplicate-rows',{'1':'丙号'},choices(pre(c,aliases(['雪白','天蓝','天蓝']))))
ck('normalized-duplicate',{},choices(pre(c,aliases(['天蓝','天蓝 ','天蓝']))))
ck('conflicting-name',{},choices(pre(c,{'text':'姓名,群昵称\n乙号,天蓝'})))
ck('new-id-conflict',{},choices(pre(c,{'text':'群昵称,成员编号\n天蓝,001'})))
ck('new-handle-weak',{},choices(pre(c,{'text':'群昵称,微信号\n天蓝,any'})))
ck('stable-id-keeps-automatic',3,pre(c,dict(text=book['text'].replace('天蓝','浅蓝')))['summary']['auto'])
ck('defer-row',{'3':'丙号','4':'甲号'},choices(pre(c,dict(proposed,decisions={'2':'?'}))))
ck('selected-new-nick-blocks-double-claim',{},choices(pre(c,dict(aliases(['天蓝','新名']),decisions={'2':'甲号'}))))
ck('manual-edit-not-batch',{},choices(pre(c,dict(aliases(['新名']),sourceTag=pre(c,aliases(['新名']))['sourceTag'],changes={'1':'天蓝'}))))
ck('cross-source-tag',True,reject(lambda:pre(c,dict(aliases(['雪白']),sourceTag=p['sourceTag'],decisions=choices(p)))))
ck('explicit-conflicting-pairs',True,reject(lambda:pre(c,dict(proposed,decisions={'2':'乙号','3':'乙号'}))))
ck('idempotent-original-before-save',old,now(c))
saved=commit(c,proposed,p)
snap=now(saved);save('saved-without-confirm',snap)
ck('no-active-identity-unconfirmed',{},md.index(snap)['matched'])
ck('no-hidden-enrollment',0,snap['summary']['auto'])
ck('same-preview-after-save',True,pre(saved,dict(stored=True))['unchanged'])
h=Live(h.dbpath,model,True,lambda:clock[0])
ck('saved-review-still-actionable',choices(p),choices(pre(saved,dict(stored=True))))
ck('old-preview-rejected',True,reject(lambda:commit(c,proposed,p)))
confirmed=commit(saved,dict(stored=True,decisions=choices(p)))
check=now(confirmed)
ck('explicit-review-enables-only-three',{'水红':'乙号','雪白':'丙号','天蓝':'甲号'},md.index(check)['matched'])
ck('trusted-identity-not-lost',old['people'],check['people'])
ck('id-restored-after-manual-link','甲号',pre(confirmed,dict(text=book['text'].replace('天蓝','天空')))['rows'][0]['label'])
active=commit(confirmed,dict(text=book['text'].replace('天蓝','天空')))
ck('historic-not-new',{},choices(pre(active,aliases(['天蓝']))))
less=commit(active,dict(text=book['text'].split('\n')[0]+'\n乙号,水红,002'))
ck('missing-person-not-revived',{},choices(pre(less,aliases(['天空']))))
deferred=commit(less,aliases(['水红']))
ck('not-rolling-stale-approvals',{},choices(pre(deferred,aliases(['新来的','水红']))))
other=commit(room('合成同名'),dict(text='姓名,群昵称,学号\n同名,绿一,101\n同名,绿二,102',decisions={'1':'+','2':'+'}))
ck('two-identical-real-names-no-renewal',{},choices(pre(other,aliases(['绿二','绿一']))))
ck('weak-no-model',[],model.calls)
n=sum(not x['ok'] for x in rows)
print(len(rows),'cases',n,'failures')
if n:sys.exit(1)
