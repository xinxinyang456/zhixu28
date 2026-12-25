from pathlib import Path
import sys
assert len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
# Each case lists complete frames in time order. Only specific visible additions are eligible.
plan=[
 ('append',['AB','ABC','ABC'], 'C'),
 ('up-expand',['AB','XABC','XABC'],'C'),
 ('partial-head',['ABC','ZBCD'],'D'),
 ('ocr-middle',['ABC','AXCD','ABCD'],'D'),
 ('back-scroll',['ABC','AB','ABC','ABCD'],'D'),
 ('old-above',['ABC','XAB','XABC','XABCD'],'D'),
 ('new-baseline',['AB','XY','XYC'],'C'),
 ('back-after-jump',['AB','XY','AB','ABC'],'C'),
 ('restart',['ABC','XABCD','XABCDE'],'E'),
 ('media-gap',['AIB','AIBC','AIBC'],'C'),
 ('same-text-two-senders',['A','ABC'],'BC'),
 ('intentional-repeat',['A','AB','ABB','ABB'],'BB'),
 ('missed-sender',['ABC','AMC','ABCD'],'D'),
 ('back-with-repeated-anchor',['ABC','XCAB','ABC','ABCD'],'D'),
 ('two-pairs-continuous',['A','AB','ABA','ABAB'],'BAB'),
 ('two-pairs-sliding',['A','AB','BA','BAB'],'BAB'),
 ('prior-tail-revealed',['ABCD','XY','ABC','ABCD','ABCDE'],'E')]
labels={'A':'开始','B':'@小序 每日打卡','C':'@小序 每日打卡','D':'复核','E':'再见','I':'[图片]','M':'@小序 每日打卡'}
def sample(x):
    r=row('帆帆' if x=='C' else '' if x=='M' else '晴川',labels.get(x,x))
    if x=='I':r.update(kind='image',sig=('m',r['sender'],None))
    return r
save('plan',plan);actual=[]
for case,frames,wanted in plan:
    room='合成'+case
    h=Live(Ledger(lab/case).path,model,True,lambda:clock[0])
    gid=h.settings(config(room,general,{}))['gid']
    def connect():return Bridge(h.base/gid,{room:[]},recover=False)
    b=connect();trace=[]
    try:
        for n,f in enumerate(frames):
            restart=case=='restart' and n==1
            if restart:
                b.db.close();b=connect()
            batch=b.poll(room,[sample(x) for x in f],clock[0].timestamp()+n,n==0 or restart)
            h.ingest(gid)
            trace.append(dict(frame=f,saved=batch,report=h.view(dict(gid=gid,day=day))['report']))
        items=[json.loads(x[0]) for x in b.db.execute('select body from events order by rowid')]
        live=[(e['sender'],e['text']) for e in items if e['type']=='message' and e['capture_mode']=='observed']
        expected=[(sample(x)['sender'],sample(x)['content']) for x in wanted]
        saved=[e for e in items if e['type']=='message']
        ok=live==expected and trace[-1]['report']['messages']==len(wanted)
        if case in ('back-scroll','old-above','up-expand','back-after-jump','media-gap','restart'):
            ok=ok and len(saved)<=len(set(''.join(frames)))
        save(case,dict(frames=trace,events=items))
        result=dict(case=case,ok=ok,expected=expected,actual=live,saved=len(saved),counts=[x['saved'] for x in trace])
        actual.append(result);save('raw',actual)
        print(case,ok,'expected/new',len(expected),len(live),'saved',len(saved))
    finally:b.db.close()
print('passed',sum(r['ok'] for r in actual),'of',len(plan))
assert not model.calls and all(r['ok'] for r in actual)
