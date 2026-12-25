"""来自用户明确共享的单独群窗口。每次会话独立记账，只保存核对后的文字。"""
import json,os,secrets,sqlite3,threading,time,uuid
from contextlib import closing
from pathlib import Path
from feishu import SourceError
from window_text import recognize,normal,delta
import transfer

class Visible:
    def __init__(self,root):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/'visible.sqlite3'
        self.outdir=self.root/'导出记录'
        self.lastdir=self.outdir
        self.serial=1
        self.key='capture_'+uuid.uuid4().hex
        self.lock=threading.RLock()
        self.sessions={}
        self.last=0
        with closing(self.db()) as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS rooms(cid TEXT PRIMARY KEY,name TEXT,started INTEGER, gaps INTEGER DEFAULT 0);
            CREATE TABLE IF NOT EXISTS records(seq INTEGER PRIMARY KEY AUTOINCREMENT,cid TEXT,ts INTEGER,sender TEXT,body TEXT,confidence REAL);
            CREATE INDEX IF NOT EXISTS records_room ON records(cid,seq);
            """)
    def db(self):
        db=sqlite3.connect(self.path,timeout=10)
        db.row_factory=sqlite3.Row
        return db

    def expire(self):
        for cid,session in list(self.sessions.items()):
            if time.monotonic()-session['last']>75:
                self.sessions.pop(cid,None)
                self.serial+=1

    def rows(self):
        with closing(self.db()) as db:
            return [dict(id=r['cid'],name=r['name'],count=r['amount'],latest=r['stamp'],kind='group',
                    pending=False,listed=True,complete=True,alias='窗口文字',gaps=r['gaps'],started=r['started'])
                for r in db.execute("""SELECT rooms.*,count(records.seq) amount,coalesce(max(records.ts),rooms.started) stamp
                    FROM rooms LEFT JOIN records ON rooms.cid=records.cid GROUP BY rooms.cid ORDER BY rooms.rowid DESC""")]

    def snapshot(self):
        self.expire()
        return dict(stage='ready',key=self.key,name='微信窗口',user='',wx=True,visible=True,items=self.rows(),watch=list(self.sessions),
            last=self.last,serial=self.serial,source='本机窗口识别',latest=0,problem='',busy=False,exporting=False,
            export={},outdir=str(self.outdir),msg='仅保存选定窗口的文字')

    @staticmethod
    def record(r):
        return dict(id='visible-'+str(r['seq']),seq=r['seq'],ts=r['ts'],sender=r['sender'],text=r['body'],score=r['confidence'],
            type='识别文字',status='本机窗口识别，时间为采集时间，昵称和正文需核对',sender_id='',reply='',attachments=[])
    def history(self,cid):
        with closing(self.db()) as db:
            for r in db.execute("SELECT * FROM records WHERE cid=? ORDER BY seq",(cid,)):
                yield self.record(r)
    def read(self,cid,d):
        q=str(d.get('q') or '')[:160]
        cond="cid=? AND (instr(lower(sender),lower(?)) OR instr(lower(body),lower(?)))"
        args=(cid,q,q)
        with closing(self.db()) as db:
            total=db.execute('SELECT count(*) FROM records WHERE '+cond,args).fetchone()[0]
            page=db.execute('SELECT * FROM records WHERE '+cond+' ORDER BY seq DESC LIMIT 80 OFFSET ?',args+(max(0,int(d.get('offset',0))),))
            return dict(total=total,items=[self.record(r) for r in page])

    def append(self,cid,sess,items,initial=False):
        now=int(time.time())
        add,gap=delta(sess['prev'],items)
        if initial or add:
            with closing(self.db()) as db,db:
                if initial:db.execute("INSERT INTO rooms(cid,name,started) VALUES(?,?,?)",(cid,sess['title'],now))
                if gap:db.execute('UPDATE rooms SET gaps=gaps+1 WHERE cid=?',(cid,))
                db.executemany("INSERT INTO records(cid,ts,sender,body,confidence) VALUES(?,?,?,?,?)",
                    [(cid,now,i['sender'],i['text'],i['score']) for i in add])
            self.serial+=1
        if items:sess['prev']=items
        sess['last']=time.monotonic()
        self.last=now
        return dict(id=cid,title=sess['title'],count=len(add),gap=gap)

    def call(self,route,d):
        if route=='preview':
            return recognize(d.get('frame'))
        cid=d.get('id')
        if route in ('capture','startCapture'):
            title=str(d.get('title') or '').strip()
            if route=='startCapture' and (not title or len(title)>100):raise SourceError('请先核对群标题。')
            if route=='capture':
                with self.lock:
                    self.expire()
                    if cid not in self.sessions:raise SourceError('共享已停止，请重新选择窗口。')
                    title=self.sessions[cid]['title']
            try:
                view=recognize(d.get('frame'))
                if normal(view['title'])!=normal(title):
                    raise SourceError("群名发生变化或识别不一致，已停止保存。请重新选择原群窗口。")
                with self.lock:
                    if route=='startCapture':
                        if len(self.sessions)>=3:raise SourceError("请先停止一个窗口，最多同时识别三个群窗口。")
                        if any(normal(x['title'])==normal(title) for x in self.sessions.values()):
                            raise SourceError("同名窗口已在识别，已阻止重复记录。")
                        cid=uuid.uuid4().hex
                        sess={'title':title,'prev':[]}
                        saved=self.append(cid,sess,view['items'],True)
                        self.sessions[cid]=sess
                        return saved
                    if cid not in self.sessions:raise SourceError('共享已结束。')
                    return self.append(cid,self.sessions[cid],view['items'])
            except Exception:
                if route=='capture':
                    with self.lock:
                        if self.sessions.pop(cid,None):self.serial+=1
                raise
        with self.lock:
            self.expire()
            if route=='stopCapture':
                if self.sessions.pop(cid,None):self.serial+=1
                return {}
            if route=='heartbeat':
                if cid not in self.sessions:raise SourceError("共享已失效，请重新接入。")
                self.sessions[cid]['last']=time.monotonic()
                return {}
            if route in ('status','start'):return self.snapshot()
            if d.get('key')!=self.key:raise SourceError('页面已过期，请重新打开。')
            if route=='messages':return self.read(cid,d)
            if route=='open':
                self.lastdir.mkdir(exist_ok=True,parents=True)
                os.startfile(str(self.lastdir))
                return {}
            if route=='export':
                ids=d.get('ids')
                if not isinstance(ids,list) or not ids:raise SourceError('请选择群。')
                chosen=[r for r in self.rows() if r['id'] in ids]
                if len(chosen)!=len(set(ids)):raise SourceError('请重新选择会话。')
                result=transfer.write_export(self.outdir,'微信窗口识别',chosen,self.history,'both')
                self.lastdir=Path(result['folder'])
                state=self.snapshot()
                state['export']=dict(state='done',**result)
                return state
            raise SourceError('不支持此操作。')
