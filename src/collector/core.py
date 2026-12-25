import hashlib, json, re, shutil, sqlite3, time, uuid
from pathlib import Path
from datetime import datetime

def dump(v):
    return json.dumps(v, ensure_ascii=False, indent=2)

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def write(path, v):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(dump(v), encoding='utf8')
    tmp.replace(path)

def key(v):
    return hashlib.sha256(dump(v).encode()).hexdigest()

def split_reply(body,kind,quote=''):
    """Keep quoted evidence out of the command, sender and answer text."""
    if quote:return body,quote
    if kind=='quote':
        m=re.match(r'^\[引用 (.+?)\]\s+(.+)$',body,re.S)
        if m:return m[2].strip(),m[1].strip()
    m=re.search(r'\n\s*(?:引用|回复)[：:]\s*(.+)$',body,re.S)
    if m:return body[:m.start()].strip(),m[1].strip()
    return body,''

def parse(row, members):
    raw = row['raw']
    sender = next((m for m in sorted(members,key=len,reverse=True)
                   if raw.startswith(m) and raw[len(m):len(m)+1].isspace()), None)
    body = raw[len(sender)+1:] if sender else raw
    body,reference=split_reply(body,row.get('kind'),row.get('quote',''))
    quote=re.match(r'([^：:\n]+)[：:]\s*(.+)',reference,re.S)
    return dict(raw=raw, sender=sender, text=body,quote=reference,
                mention_candidates=re.findall(r'@([^\s@]+)',body),
                quote_hint=list(quote.groups()) if quote else None)

class Bridge:
    def __init__(self, root, groups, live=False, recover=True):
        self.root, self.groups, self.live = Path(root), groups, live
        for sub in ['events','commands','receipts','done','attachments']:
            (self.root/sub).mkdir(parents=True,exist_ok=True)
        self.db = sqlite3.connect(self.root/'state.db')
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS cursors(g PRIMARY KEY, ids, stamp);
        CREATE TABLE IF NOT EXISTS capture_frames(g PRIMARY KEY, frames NOT NULL);
        CREATE TABLE IF NOT EXISTS events(id PRIMARY KEY,g,stamp,body,exported DEFAULT 0);
        CREATE INDEX IF NOT EXISTS recent ON events(g,stamp);
        CREATE TABLE IF NOT EXISTS jobs(id PRIMARY KEY,request,status,detail);

        """)
        if recover:
            with self.db:
                self.db.execute("UPDATE jobs SET status='unknown',detail='发送中断，人工核实' WHERE status='sending';")
        self.flush()

    def flush(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            for i,b in self.db.execute('SELECT id,body FROM events WHERE exported=0').fetchall():
                write(self.root/'events'/f'{i}.json', json.loads(b))
                self.db.execute('UPDATE events SET exported=1 WHERE id=?',(i,))

    def event(self,g,t,**data):
        i=uuid.uuid4().hex
        obj=dict(id=i,group=g,observed_at=datetime.fromtimestamp(t).astimezone().isoformat(),**data)
        self.db.execute('INSERT INTO events VALUES(?,?,?,?,0)',(i,g,t,dump(obj)))
        return i

    def gap(self,g,reason):
        with self.db:
            last=self.db.execute('SELECT stamp FROM cursors WHERE g=?',(g,)).fetchone()
            self.event(g,time.time(),type='gap',reason=reason,last_poll_epoch=last[0] if last else None)
        self.flush()

    def poll(self,g,rows,t=None,initial=False):
        t=time.time() if t is None else t
        from .groups import Groups
        from collections import Counter
        self.last_observed=0
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prev=self.db.execute('SELECT ids,stamp FROM cursors WHERE g=?',(g,)).fetchone()
            old=json.loads(prev[0]) if prev else []
            stored=self.db.execute('SELECT frames FROM capture_frames WHERE g=?',(g,)).fetchone()
            known=json.loads(stored[0]) if stored else []
            ids=[r['sig'] for r in rows]
            earlier=[key(s) for s in old]
            current=[key(s) for s in ids]
            trustworthy=[r['kind'] not in ('image','emoji') or bool(r['sig'][-1]) for r in rows]
            start,match=Groups.frame_delta(earlier,current,known,trustworthy)
            fresh=rows[start:]
            if match=='baseline':
                initial=True
                previous=Counter(earlier)
                for seen in known:previous |= Counter(seen)
                visible=Counter()
                fresh=[]
                for item,sig in zip(rows,current):
                    visible[sig]+=1
                    if visible[sig]>previous[sig]:fresh.append(item)
            if not prev or match=='baseline':
                self.event(g,t,type='gap',reason='初次建立基线或画面没有可靠重叠，仅存首屏，覆盖未知',
                           last_poll_epoch=prev[1] if prev else None)
            for r in fresh:
                sender=r['sender'] if r['sender']!=g else None
                r.update(raw=r['content'],uid=key(r['sig']))
                m=parse(r,[])
                m['sender']=sender
                if r.get('crop') is not None:
                    target=self.root/'attachments'/(uuid.uuid4().hex+'.png')
                    r['crop'].save(target)
                    r['preview']=str(target.resolve())
                recent=[json.loads(x[0]) for x in self.db.execute(
                    'SELECT body FROM events WHERE g=? AND stamp>=? ORDER BY rowid DESC LIMIT 200',(g,t-86400))]
                recent=[x for x in recent if x['type']=='message']
                ctx=[x for x in recent if m['sender'] and x['sender']==m['sender']
                     and 0<=t-x['epoch']<=60][:5]
                q=m['quote_hint']
                matches=[x for x in recent if q and [x['sender'],x['text']]==q]
                quoted=matches[0]['id'] if len(matches)==1 else None
                if quoted and matches[0] not in ctx:
                    ctx.append(matches[0])
                fields=['id','sender','text','observed_at','attachments']
                attachment=[]
                if r['kind'] in ('file','image','forward','video','other','emoji'):
                    attachment=[dict(kind=r['kind'],name=r.get('name'),status='metadata_only',
                                     reference=dict(group=g,ui_id=r['uid'],label=r['raw']))]
                if attachment and r.get('preview'):
                    attachment[0].update(status='preview_only',path=r['preview'])
                possible_echo=False
                self.event(g,t,type='message',capture_mode='visible_history' if initial else 'observed',source='local_ocr',epoch=t,kind=r['kind'],platform_time=None,
                           capture_schema=25,**({'config_serial':self.config_serial} if getattr(self,'config_serial',None) is not None else {}),
                           read_status='partial' if attachment or not m['sender'] or r.get('partial') else 'ocr_unverified',
                           quote_status=('candidate' if quoted else 'unverified') if m['quote'] else '',
                           attachments=attachment,quoted_candidate=quoted,possible_echo=possible_echo,
                           context=[{f:x[f] for f in fields} for x in reversed(ctx)],**m)
            if match=='hold':ids=old
            elif current:
                recent=[current]+[f for f in known if f!=current]
                self.db.execute('REPLACE INTO capture_frames VALUES(?,?)',(g,dump(recent[:12])))
            self.db.execute('REPLACE INTO cursors VALUES(?,?,?)',(g,dump(ids),t))
        self.last_observed=0 if initial else len(fresh)
        self.flush()
        return len(fresh)

