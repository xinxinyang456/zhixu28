"""Durable local handoff to the team's processor. No send/delivery/control channel."""
from pathlib import Path
import hashlib,json,os,re,sqlite3,time,unicodedata
from contextlib import closing
from team_processor import exchange

DDL="""
CREATE TABLE IF NOT EXISTS live_team(
 gid TEXT NOT NULL,eid TEXT NOT NULL,serial INTEGER NOT NULL,payload TEXT NOT NULL,
 receipt TEXT, failure TEXT, PRIMARY KEY(gid,eid)
);
CREATE INDEX IF NOT EXISTS live_team_pending ON live_team(gid,serial) WHERE receipt IS NULL;
"""
def digest(s):return hashlib.sha256(s.encode('utf8')).hexdigest()
def norm(s):return unicodedata.normalize('NFKC',s).strip()

def enqueue(db,row,e,c,stamp):
    # Called only inside the transaction that saves an eligible new @ and advances the cursor.
    name=norm(e.get('sender') or '') or '昵称待核'
    body=e.get('text') or ''
    text=re.sub(r'^@'+re.escape(norm(c['admin']))+r'(?=$|[\s,。.!?、:;\u2005\u200b])[\s,。.!?、:;\u2005\u200b]*','',norm(body))
    data=dict(type='message',id=e['id'],group=row['label'],time=stamp,nickname=name,
              read=bool(e.get('kind')=='text' and e.get('read_status')!='partial' and e.get('sender') and len(body)<=3500),
              text=text,original=body,source='local_ocr',verified=False)
    if e.get('attachments'):
        data['read']=False
        data['attachments']=[dict(type={'image':'图片','forward':'转发'}.get(a.get('kind'),'文档'),
              name=a.get('name') or '未读材料',read=False) for a in e['attachments']]
    db.execute('insert or ignore into live_team(gid,eid,serial,payload) values(?,?,?,?)',
               (row['gid'],e['id'],row['serial'],exchange.dump(data)))

def config(c):
    members={digest(n):n for n in c['roster'].splitlines()} if c['confirmed'] else {}
    faq=[]
    for i,line in enumerate(s for s in c['faq'].splitlines() if s.strip()):
        q,a=line.split('|',1)
        faq.append(dict(id='local-'+str(i),questions=[q.strip()],approved=True,answer=a.strip()))
    # Live's task form has no official acceptance/leave rules or start timestamp.
    # Do not invent these or feed timed sync confirmations into the processor.
    return dict(group=c['group'],members=members,tasks={},faq=faq)

def workspace(host,g,serial):
    if not re.fullmatch('[a-f0-9]{32}',g) or type(serial)!=int or serial<1:raise ValueError('scope')
    base=host.base/g/'team'/str(serial)
    if base.resolve()!=base.absolute():raise ValueError('location')
    base.mkdir(parents=True,exist_ok=True)
    for n in ('inbox','done','errors','outbox','processor.sqlite'):
        p=base/n
        if p.resolve()!=p.absolute():raise ValueError('location')
    return base

def write_batch(path,items):
    # One writer per directory. Only create an absent filename.
    if path.exists():
        if json.loads(path.read_text('utf8'))!=items:raise ValueError('batch mismatch')
        return
    temp=path.with_suffix('.tmp')
    with temp.open('w',encoding='utf8') as f:
        json.dump(items,f,ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    temp.rename(path)

def drain(host,g,serial):
    import msvcrt
    folder=workspace(host,g,serial)
    with (folder/'exchange.lock').open('a+b') as handle:
        handle.seek(0)
        try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:return False
        with host.db() as db:
            cfg=db.execute('select cfg from live_config_log where gid=? and serial=?',(g,serial)).fetchone()
            rows=db.execute('select rowid,eid,payload from live_team where gid=? and serial=? and receipt is null order by rowid limit 50',(g,serial)).fetchall()
        if not rows:return False
        if not cfg:raise ValueError('configuration missing')
        conf=config(json.loads(cfg[0]))
        inbox=folder/'inbox'
        inbox.mkdir(exist_ok=True)
        engine=exchange.Engine(conf,str(folder/'processor.sqlite'))
        with closing(engine.db):
            for n,eid,payload in rows:
                path=inbox/('%020d.json'%n)
                done=folder/'done'/path.name
                if done.exists():
                    if json.loads(done.read_text('utf8'))!=json.loads(payload):raise ValueError('archive mismatch')
                    continue
                write_batch(path,json.loads(payload))
            result=exchange.scan(engine,folder)
            receipts=[]
            for n,eid,payload in rows:
                p=folder/'outbox'/(digest(eid)+'.json')
                if not p.exists():break
                record=engine.db.execute('select input,output from events where id=?',(eid,)).fetchone()
                value=json.loads(p.read_text('utf8'))
                if not record or payload!=record[0] or value!=dict(id=eid,**json.loads(record[1])):
                    raise ValueError('receipt mismatch')
                receipts.append((exchange.dump(value),g,eid,serial))
            if receipts:
                with host.db(True) as db:
                    db.executemany('update live_team set receipt=?,failure=null where gid=? and eid=? and serial=? and receipt is null',receipts)
                host.publish_feed()
            if result.startswith('暂停') or len(rows)!=len(receipts):raise ValueError('incomplete')
    return True

def cycle(host):
    with host.db() as db:
        targets=db.execute('select distinct gid,serial from live_team where receipt is null').fetchall()
    for g,serial in targets:
        try:drain(host,g,serial)
        except Exception as exc:
            with host.db(True) as db:
                db.execute('update live_team set failure=? where gid=? and serial=? and receipt is null',(type(exc).__name__,g,serial))
            host.publish_feed()

def worker(host,stop):
    while not stop.is_set():
        try:cycle(host)
        except sqlite3.Error:pass
        host.team_ready.wait(2)
        host.team_ready.clear()

def status(db,g,eid,serial):
    row=db.execute('select receipt,serial,failure from live_team where gid=? and eid=?',(g,eid)).fetchone()
    if not row:return None
    if row[1]!=serial:return dict(label='旧版处理记录',lines=['群设置已更新，旧记录不作为当前结论。'])
    if not row[0]:return dict(label='交接重试中' if row[2] else '正在交接',lines=['处理记录尚未返回，不影响原消息保存。'])
    receipt=json.loads(row[0])
    lines=[v['类别']+' · '+v['处理结果']+'　'+v['原因'] for v in receipt['日课小人'] if v['类别']!='人工事项']
    return dict(label='处理记录', lines=lines or ['已接收，暂无新增分类。'], serial=serial, ref=eid,
                drafts=len(receipt['抓取小人']),ops=len(receipt['运营人员']))
