"""Read the explicitly paired, already-readable local group. Never issue desktop commands."""
import hashlib,json,threading,time
from collections import defaultdict,deque
from datetime import datetime,timedelta,timezone
from source_error import SourceError

TZ=timezone(timedelta(hours=8))
DDL="""
CREATE TABLE IF NOT EXISTS live_links(gid TEXT PRIMARY KEY,source TEXT NOT NULL,ver INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS live_checks(gid TEXT,day TEXT,stamp TEXT,data TEXT,PRIMARY KEY(gid,day));
"""
def key(*xs):
    return hashlib.sha256(json.dumps(xs,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()[:32]

def link(db,g):
    row=db.execute("SELECT source,ver FROM live_links WHERE gid=?",(g,)).fetchone()
    return tuple(row) if row else ('',0)

def summary(db,g,day):
    if not db.execute("select 1 from sqlite_master where name='live_checks'").fetchone():return None
    r=db.execute("SELECT stamp,data FROM live_checks WHERE gid=? AND day=?",(g,day)).fetchone()
    return dict(at=r[0],**json.loads(r[1])) if r else None

class History:
    def __init__(self,host,wx):
        self.host=host
        self.wx=wx
        self.gate=threading.RLock()
        self.done={}

    def source(self,label):
        w=self.wx
        if not w:return None
        with w.lock:
            if not w.path or w.problem or not w.adapter:return None
            # No guessing between homonyms, no other chat content is requested.
            matches=[c for c in w.rows.values() if c['kind']=='group' and c['name']==label]
            if len(matches)!=1:return None
            c=matches[0]
            return (key(str(w.path),w.inbox,c['id']),c['id'],w.path,w.adapter,w.fp,c['latest'],w.label)

    def info(self,db,g,label):
        src=self.source(label)
        bound,ver=link(db,g)
        return dict(bound=bound,ver=ver,source=src[0] if src else '',
            name=(src[6]+' · '+src[2].name+' · '+src[0][:6]) if src else '',
            latest=datetime.fromtimestamp(src[5],TZ).isoformat() if src and src[5] else '')

    def action(self,d):
        g=d['gid']
        with self.gate:
            with self.host.db(True) as db:
                row=db.execute("select * from live_groups where gid=?",(g,)).fetchone()
                if not row or row['serial']!=d['serial'] or link(db,g)[1]!=d['ver']:
                    raise SourceError('群或绑定已变化，请刷新后重试。')
                if d['action']=='bind':
                    target=d['source']
                    if target:
                        s=self.source(row['label'])
                        if not s or s[0]!=target or d.get('confirmed') is not True:
                            raise SourceError('请重新确认同名群和档案。')
                        if db.execute("select 1 from live_links where source=? and gid<>?",(target,g)).fetchone():
                            raise SourceError('此群档案已绑定其他账号，请核实后再操作。')
                    db.execute("INSERT OR REPLACE INTO live_links VALUES(?,?,?)",(g,target,d['ver']+1))
                    return dict(ok=True)
            return self.run(g,datetime.strptime(d['day'],'%Y-%m-%d').date().isoformat(),False)

    def after_reports(self,now):
        # Revisit yesterday for records arriving after a 23:00 report, including on restart.
        with self.host.db() as db:
            days=list(db.execute("""select r.gid,r.day from live_reports r join live_links l on l.gid=r.gid
                 where r.kind='report' and l.source<>'' and r.day between ? and ? order by r.day""",
                 (str(now.date()-timedelta(days=1)),str(now.date()))))
        for g,day in days:
            with self.gate:self.run(g,day,True)

    def run(self,g,day,auto):
        with self.host.db() as db:
            row=db.execute("select * from live_groups where gid=?",(g,)).fetchone()
            token,ver=link(db,g)
            if not token:
                if auto:return
                raise SourceError('请先绑定一份含该群的可读档案。')
        s=self.source(row['label'])
        code=key(ver,row['cursor'],s[0] if s else None,s[4] if s else None)
        previous=self.done.get((g,day))
        if auto and previous and previous[0]==code and previous[1]>time.monotonic():return
        ok=False
        result=dict(ok=False,source=token[:6],ver=ver,reason='绑定的群档案不可用或来源已切换。请重新检查。')
        try:
            if s and token==s[0]:
                result['reason']='档案变化、记录冲突或读取失败，本次未写入。请刷新后重试。'
                with self.wx.reader:
                    _,cid,path,adapter,fp,latest,_=s
                    if self.source(row['label'])!=s or adapter.fingerprint(path)!=fp:raise ValueError()
                    batch=[]
                    start=int(datetime.fromisoformat(day).replace(tzinfo=TZ).timestamp())
                    for item in adapter.iter_messages(path,cid):
                        if start<=item['ts']<start+86400:batch.append(item)
                    with self.host.db(True) as db:
                        if link(db,g)!=(token,ver) or db.execute('select serial from live_groups where gid=?',(g,)).fetchone()[0]!=row['serial']:
                            raise ValueError()
                        result2=self.merge(db,g,day,token,row,batch)
                        if adapter.fingerprint(path)!=fp or self.source(row['label'])!=s:raise ValueError()
                        result2.update(ok=True,source=token[:6],ver=ver,latest=datetime.fromtimestamp(latest,TZ).isoformat() if latest else '')
                        self.record(db,g,day,result2)
                    ok=True
                    result=result2
        except Exception:
            # No raw text, SQL strings or paths in UI errors. The merge transaction rolled back.
            pass
        if not ok:
            with self.host.db(True) as db:self.record(db,g,day,result)
        self.done[g,day]=(code,float('inf') if ok else time.monotonic()+60)
        return result

    def record(self,db,g,day,result):
        db.execute("INSERT OR REPLACE INTO live_checks VALUES(?,?,?,?)",
            (g,day,self.host.clock().isoformat(),json.dumps(result,ensure_ascii=False)))

    def merge(self,db,g,day,token,row,batch):
        from live_ops import mention
        candidates=defaultdict(deque)
        for t,n,b in db.execute("""select stamp,sender,body from live_events where gid=? and day=?
                and mode in ('新消息','首屏','历史补读') order by stamp""",(g,day)):
            candidates[n,b].append(datetime.fromisoformat(t).timestamp())
        added=likely=skipped=kept=0
        seen=set()
        admin=json.loads(row['cfg'])['admin']
        for x in sorted(batch,key=lambda m:m['ts']):
            if x.get('manual_time') or not x.get('id') or not x['text'].strip():
                skipped+=1
                continue
            eid=key('history',token,x['id'])
            if eid in seen:raise ValueError()
            seen.add(eid)
            stamp=datetime.fromtimestamp(x.get('ts_ms',x['ts']*1000)/1000,TZ).isoformat()
            sender=x['sender'];body=x['text']
            existing=db.execute("select stamp,sender,body,kind from live_events where gid=? and eid=?",(g,eid)).fetchone()
            if existing:
                if tuple(existing)!=(stamp,sender,body,x['type']):raise ValueError()
                kept+=1
                continue
            # Screen timestamps are observation times. A near match is explicitly uncertain.
            q=candidates[sender,body]
            while q and q[0]<x['ts']-120:q.popleft()
            if q and q[0]<=x['ts']+120:
                q.popleft();likely+=1
                continue
            pending=mention(body,admin)
            info=dict(archiveRef=eid,source=token[:6],cfg=row['serial'],admin=admin,
                      reason='历史候选 · 请核对原文与实际发送时间，未触发模型。')
            if pending:info.update(missing=True)
            db.execute("""insert into live_events values(?,?,?,?,?,?,?,'档案补录',?,?,0)""",
                (g,eid,day,stamp,sender,body,x['type'],'待人工' if pending else '仅归档',json.dumps(info,ensure_ascii=False)))
            added+=1
        return dict(read=len(batch),added=added,kept=kept,likely=likely,skipped=skipped)
