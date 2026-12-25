"""Collector -> scoped local archive, gated model work, review and daily drafts."""
import os,json,sqlite3,time,threading,uuid,re,hashlib,unicodedata
from datetime import datetime,date,timedelta,timezone
from contextlib import contextmanager,nullcontext
from pathlib import Path
from source_error import SourceError
from ai_config import valid_model
import history_sync,team_link,live_attendance,member_directory,live_inbox,live_daily
from collector.core import split_reply

TZ=timezone(timedelta(hours=8))
def now8():return datetime.now(TZ)
def dump(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'))
def uid(*a):return hashlib.sha256(dump(a).encode()).hexdigest()[:32]
def text(s,n=120):
    if not isinstance(s,str) or len(s)>n or '\x00' in s:raise SourceError("输入过长或格式错误。")
    return s.strip()
def norm(s):return unicodedata.normalize('NFKC',s or '').strip()
def check_day(s):return date.fromisoformat(s).isoformat()
def hh(s):
    if not isinstance(s,str) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',s):raise SourceError("请用 24 小时制设置时间。")
    return s
def mention(body,admin):
    # Match @运营 and @运营， not @运营二 or quoted content.
    s=norm(re.split(r'(?:^|\n)\s*(?:引用|回复)[：:]|^>\s*',body,maxsplit=1,flags=re.M)[0])
    return bool(admin and re.search(r'(?<![\w@])@'+re.escape(norm(admin))+r'(?=$|[\s,，。.!！?？、:：;；\u2005\u200b])',s))
def pairs(s,ann=False):
    result=[]
    for line in text(s,32000).splitlines():
        if not line.strip():continue
        a,sep,b=line.partition('|')
        if not sep or not a.strip() or not b.strip() or len(line)>1000:raise SourceError("每行用 | 分隔两项，不能留空。")
        if ann:check_day(a.strip())
        result.append([a.strip(),b.strip()])
    if len(result)>100:raise SourceError("请每类保留最多 100 行。")
    return result
def loadskill(name):
    return (Path(__file__).parent/'skills'/name/'SKILL.md').read_text('utf8')
def model(ai,conf,role,payload):
    if not conf.get('revision'):raise SourceError("本群未启用大模型。")
    return ai.skill(conf['revision'],loadskill(role),payload)
def qdb(db,g):return db.execute("select * from live_groups where gid=?",(g,)).fetchone()
def active_faq(db,sid):
    if not sid:return [],None
    row=db.execute('select c.version,c.data from configs c join streams s using(sid) where sid=? and s.active=1',(sid,)).fetchone()
    if not row:return [],None
    faq=[]
    for i,f in enumerate(json.loads(row[1])['faq']):
        if not f['approved'] or f.get('task'):continue
        for j,q in enumerate(f['questions']):
            tag='库'+str(i)+('-'+str(j) if j else '')
            faq.append((tag,q,f['answer'],'已审核 · '+f['id']+' v'+str(row[0])))
    return faq,row[0]
def knowledge(db,c):
    old,ver=active_faq(db,c.get('link'))
    refs=[('问'+str(i),q,a,'本群题库 '+str(i+1)) for i,(q,a) in enumerate(pairs(c['faq']))]
    refs+=[('告'+str(i),d,a,'群公告 '+d) for i,(d,a) in enumerate(pairs(c['notice'],True))]
    return refs+old,ver

SCHEMA="""
CREATE TABLE IF NOT EXISTS live_groups(gid TEXT PRIMARY KEY, label TEXT NOT NULL, cfg TEXT NOT NULL, serial INT NOT NULL, cursor INT DEFAULT 0, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS live_events(gid TEXT,eid TEXT,day TEXT,stamp TEXT,sender TEXT,body TEXT,kind TEXT,mode TEXT,status TEXT,result TEXT,edited INT DEFAULT 0, PRIMARY KEY(gid,eid));
CREATE INDEX IF NOT EXISTS live_when ON live_events(gid,day,stamp);
CREATE INDEX IF NOT EXISTS live_job ON live_events(status,gid);
CREATE TABLE IF NOT EXISTS live_review(gid TEXT,eid TEXT,stamp TEXT,state TEXT,note TEXT,member TEXT,operator TEXT);
CREATE TABLE IF NOT EXISTS live_reports(gid TEXT,day TEXT,kind TEXT,stamp TEXT,snapshot TEXT,PRIMARY KEY(gid,day,kind));
CREATE TABLE IF NOT EXISTS live_config_log(gid TEXT,serial INT,stamp TEXT,cfg TEXT,PRIMARY KEY(gid,serial));
"""
def default():
    return dict(admin='',owner='',group='',revision='',daily='23:00',due='22:00',lead=30,
       task='',roster='',selfMember='',aliases='',confirmed=False,faq='',notice='',link='',scheduled=False,taskday='',enable=False)
def entry(r):
    result=json.loads(r['result'])
    body,quote=split_reply(r['body'],r['kind'],result.pop('quote',''))
    return dict(id=r['eid'],sender=r['sender'],time=r['stamp'],body=body,quote=quote,kind=r['kind'],mode=r['mode'],
        status=r['status'],edit=r['edited'],**result)
def recheck_local(db,g,c,serial):
    """Recheck *only* local registrations for the configured task date.
    Never transfer an endorsement to a new task or name, or revive an old one.
    Manual decisions are separate. Preserve original evidence and saved drafts.
    """
    if not c['taskday']:return
    affected=db.execute("""select * from live_events where gid=? and day=?
        and json_extract(result,'$.automatic')=1""",(g,c['taskday'])).fetchall()
    for r in affected:
        result=json.loads(r['result']);previous=result.get('attendance')
        if not previous:continue
        if previous.get('identity')=='成员目录' and previous.get('memberRef'):
            # Freeze the original speaker link. A new nickname does not reassign
            # or revoke past observations. Task eligibility is still rechecked.
            who,via=previous['member'],'成员目录'
            if (not live_attendance.eligible(who,c) or who==c.get('selfMember')
                    or member_directory.ref(g,who)!=previous['memberRef']):who=''
        else:
            # Legacy marks retain their own mapping evidence on first import.
            prior_rules={k:v for k,v in c.items() if k!='directory'}
            who,via=live_attendance.identity(prior_rules,r['sender'],r['kind']=='self')
        if (c['confirmed'] and who and who==result.get('member')==previous.get('member')
                and via==previous.get('identity') and c['admin']==result.get('admin')
                and c['task']==previous.get('task') and c['taskday']==previous.get('day')):continue
        result['priorRegistration']=previous
        result['attendance']=dict(previous,outcome='核对',member='',identity='',invalidatedAtSerial=serial)
        for k in ('mark','member','decision'):result.pop(k,None)
        result.update(automatic=False,reason='任务、名单或身份依据已变更。原自动登记已暂停，请核对原消息。')
        db.execute("update live_events set status='待人工',result=?,edited=edited+1 where gid=? and eid=?",
                   (dump(result),g,r['eid']))

def snapshot(db,g,day,now):
    row=qdb(db,g)
    if not row:raise SourceError('请先保存群设置。')
    c=json.loads(row['cfg'])
    rows=db.execute("select * from live_events where gid=? and day=? and mode in ('新消息','档案补录') order by stamp,rowid",(g,day)).fetchall()
    cohort={n.strip() for n in c['roster'].splitlines() if n.strip()}
    noticed={'打卡':set(),'请假':set(),'汇报':set()}
    review={};questions=[];notes=[];alerts=[];pending=0;flags=0
    auto=set();manual_marks=set();unassigned=0
    inbox={k:[] for k in live_inbox.QUEUES}
    version=active_faq(db,c.get('link'))[1]
    floor=live_inbox.draft_floor(db,g,row['serial'])
    events=[]
    for r in rows:
        v=entry(r);events.append(v)
        if v['status']=='仅归档':continue
        queue,needs_record=live_inbox.locate(v,row['serial'],version,floor)
        if queue:inbox[queue].append(v['id'])
        if needs_record:inbox['checks'].append(v['id'])
        if needs_record:
            who=v['attendance']['member'] if v.get('attendance') else v['sender']
            for k in noticed:
                if k in v.get('intents',[]) and who:noticed[k].add(who)
            if v.get('attendance') and not who:unassigned+=1
        if v.get('member') and v.get('mark') in ('打卡','请假','汇报'):
            review.setdefault(v['member'],set()).add(v['mark'])
            if v['mark']=='打卡':
                (auto if v.get('automatic') else manual_marks).add(v['member'])
        if v.get('note'):notes.append(dict(id=v['id'],text=v['note']))
        if v.get('decision')=='待人工' or v['status']=='待人工':alerts.append(v['id'])
        qa=v.get('qaReview',{})
        if qa.get('note'):notes.append(dict(id=v['id'],text=qa['note']))
        if queue and (v.get('missing') or qa.get('referred') or queue=='manual') and qa.get('state')!='无需回复' and v.get('decision')!='忽略':
            questions.append(dict(id=v['id'],q=v['body'],prompt=live_inbox.prompt(v['body'],v.get('admin','')),
                                  note=qa.get('note',v.get('note','')),resolved=queue=='answered'))
        if needs_record:pending+=1
        if v['status'] in ('待识别','处理中'):flags+=1
    checked=sorted(n for n,v in review.items() if '打卡' in v)
    leave=sorted(n for n,v in review.items() if '请假' in v)
    reports=sorted(n for n,v in review.items() if '汇报' in v)
    effective=bool(c['task'] and c['confirmed'] and cohort and c['taskday']==day)
    due=datetime.fromisoformat(day+'T'+c['due']).replace(tzinfo=TZ)
    ready=effective and now>=due-timedelta(minutes=c['lead'])
    still=sorted(cohort-set(checked)-set(leave)-noticed['打卡']-noticed['请假']) if ready else []
    gaps=db.execute("select count(*) from live_events where gid=? and day=? and mode='缺口'",(g,day)).fetchone()[0]
    report=dict(group=row['label'],day=day,messages=sum(x['mode']=='新消息' for x in rows),
        supplemented=sum(x['mode']=='档案补录' for x in rows),check=history_sync.summary(db,g,day),detected={k:sorted(v) for k,v in noticed.items()},checkins=checked,leave=leave,progress=reports,
        automatic=sorted(auto-manual_marks),unassigned=unassigned,pending=pending,processing=flags,manual=alerts,inbox=inbox,unknown=questions,notes=notes,coverage='仅可见消息 · 完整性未知',gaps=gaps,
        task=c['task'] if effective else '',due=c['due'],roster=len(cohort) if effective else None,ready=ready,verify=still,
        follow='请先确认本日任务和名单' if not effective else '未到提醒时间' if not ready else '已过截止 · 仅复核' if now>=due else '提醒时间已到 · 请核对记录',
        send=False,serial=row['serial'])
    report['daily']=live_daily.describe(c,report,events)
    return report

class Live:
    def __init__(self,dbpath,settings,fixture=False,clock=now8,wx=None):
        self.dbpath=Path(dbpath);self.base=self.dbpath.parent/'Collector'
        self.fixture=fixture;self.clock=clock;self.ai=settings
        self.heartbeat=0;self.job_error=''
        self.feed_changed=threading.Condition()
        self.feed_seq=0
        self.job_ready=threading.Event()
        self.team_ready=threading.Event()
        self.active='';self.note='尚未启动监听';self.stop=threading.Event();self.worker=None
        self.lock=threading.RLock();self.last_error='';self.next_tick=0
        with self.db() as db:
            db.executescript(SCHEMA+history_sync.DDL+team_link.DDL+member_directory.DDL)
            self.history=history_sync.History(self,wx)
            # A previous process could have failed during model inference. Never replay implicitly.
            db.execute("update live_events set status='待人工',result=? where status='处理中'",(dump(dict(reason='上次处理被中断，请人工核对。',missing=True)),))

    @contextmanager
    def db(self,write=False):
        db=sqlite3.connect(self.dbpath,timeout=8)
        db.row_factory=sqlite3.Row
        try:
            with db:
                db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
                yield db
        finally:db.close()

    def add_groups(self,d):
        wx=self.history.wx
        picks=d.get('groups')
        if not wx or not isinstance(picks,list) or not 1<=len(picks)<=500:
            raise SourceError('请从当前档案选择 1 至 500 个群。')
        ids=[]
        with wx.reader,self.db(True) as batch:
            if wx.key!=d.get('wxKey') or wx.problem:raise SourceError('微信档案已变更，请重选。')
            for pick in picks:
                label=text(pick['name'])
                src=self.history.source(label)
                if not src or src[1]!=pick['id']:raise SourceError('存在重名群或来源已变化，整批未保存。')
                result=self.settings(dict(default(),group=label,owner=d['owner'],admin=d['admin'],
                              setupSource=src[0],wxKey=wx.key),batch)
                ids.append(result['gid'])
        return dict(ids=ids)

    def settings(self,d,batch=None):
        if batch is not None:return self._save_group(d,batch)
        with self.lock:
            if self.running() and self.active==d.get('gid'):
                raise SourceError('请先停止本群采集，再修改群设置与本人身份。')
            result=self._save_group(d)
        self.publish_feed()
        return result

    def save_directory(self,d):
        # A directory-only edit must never re-parse or replace an existing task,
        # model preference, self binding, FAQ, observation, review or saved draft.
        g=text(d.get('gid',''))
        with self.lock,self.db(True) as db:
            if self.running() and self.active==g:raise SourceError('请先停止本群采集，再保存成员表。')
            row=qdb(db,g)
            if not row or row['serial']!=d.get('serial') or not isinstance(d.get('directoryImport'),dict):
                raise SourceError('目标群或版本已变动，请重新打开成员表。')
            old=json.loads(row['cfg'])
            if any(d.get(k)!=old[k] for k in ('group','owner','admin')):
                raise SourceError('账号、群名或管理员已变更，未导入。')
            c=dict(old)
            n=row['serial']+1
            at=self.clock().isoformat()
            member_directory.save(db,g,n,at,old,c,d)
            if c==old:return dict(gid=g,serial=row['serial'],unchanged=True)
            db.execute('update live_groups set cfg=?,serial=? where gid=?',(dump(c),n,g))
            db.execute('insert into live_config_log values(?,?,?,?)',(g,n,at,dump(c)))
        self.publish_feed()
        return dict(gid=g,serial=n,unchanged=False)

    def save_knowledge(self,d):
        """Only edit this group's FAQ and approved-library link. No task rebind."""
        g=text(d.get('gid',''))
        if not g or not {'faq','link','owner','group'}<=d.keys():
            raise SourceError('缺少知识库信息，未保存。')
        with self.lock,self.db(True) as db:
            if self.running() and self.active==g:
                raise SourceError('请先停止本群采集，再保存知识库。')
            row=qdb(db,g)
            if not row or row['serial']!=d.get('serial'):
                raise SourceError('群设置已更新。请保留编辑内容，重新打开知识库后再保存。')
            old=json.loads(row['cfg'])
            if any(old[k]!=d[k] for k in ('group','owner')):
                raise SourceError('当前账号或群已切换，未保存。')
            c=dict(old,faq=text(d['faq'],32000),link=text(d['link']))
            pairs(c['faq'])
            if c['link'] and not active_faq(db,c['link'])[0]:
                raise SourceError('原通用题库已不可用，请重新选择。')
            if c==old:return dict(gid=g,serial=row['serial'],unchanged=True)
            n=row['serial']+1
            db.execute('update live_groups set cfg=?,serial=? where gid=?',(dump(c),n,g))
            db.execute('insert into live_config_log values(?,?,?,?)',(g,n,self.clock().isoformat(),dump(c)))
        self.publish_feed()
        return dict(gid=g,serial=n,unchanged=False)

    def _save_group(self,d,batch=None):
        # The task form never grants model access or edits the FAQ. Old callers
        # still use the full configuration contract, with its revision checks.
        settings_form=d.get('section')=='settings'
        if settings_form:
            d={k:v for k,v in d.items() if k not in ('link','faq','enable','scheduled','revision','modelRevision')}
        c=default();g=d.get('gid','')
        for k in ('owner','admin','group','task','link'):
            c[k]=text(d.get(k,''))
        c['admin']=norm(c['admin']).lstrip('@')
        if not c['owner'] or not c['group'] or not c['admin'] or c['admin'] in ('所有人','全体成员','everyone'):
            raise SourceError("请填写账号备注、完整群名和管理员的群昵称。")
        key=uid(c['owner'],c['group'])
        if g and g!=key:raise SourceError('更换群或账号请新建配置。')
        c['notice']=text(d.get('notice',''),32000);pairs(c['notice'],True)
        c['faq']=text(d.get('faq',''),32000);pairs(c['faq'])
        c['daily']=hh(d['daily']);c['due']=hh(d['due']);c['lead']=int(d['lead'])
        if not 0<=c['lead']<=600:raise SourceError('提前量应在 0 至 600 分钟之间。')
        c['taskday']=check_day(d['taskday']) if d.get('taskday') else ''
        c['roster']=text(d.get('roster',''),120000)
        names=[norm(v) for v in c['roster'].splitlines() if norm(v)]
        if len(names)>3000 or len(names)!=len(set(names)) or any(len(x)>80 for x in names):raise SourceError("名单需一人一行，重名请先区分，最多 3000 人。")
        c['roster']='\n'.join(names)
        c['confirmed']=d.get('confirmed') is True
        if c['confirmed'] and not (names and c['task'] and c['taskday']):raise SourceError('请先填写任务名称、日期和名单。')
        live_attendance.bindings(c,d,names)
        c['enable']=d.get('enable') is True
        if c['enable']:
            public=self.ai.handle({'action':'read'})
            if public['revision']!=d.get('modelRevision') or not valid_model(public['model']):raise SourceError('请先在配置中心保存模型，再重新确认本群设置。')
            c['revision']=public['revision']
        c['scheduled']=c['enable'] and d.get('scheduled') is True
        with (nullcontext(batch) if batch is not None else self.db(True)) as db:
            row=qdb(db,key)
            previous=json.loads(row['cfg']).get('setupSource','') if row else ''
            requested=d.get('setupSource')
            if requested:
                src=self.history.source(c['group'])
                if not src or src[0]!=requested or self.history.wx.key!=d.get('wxKey'):
                    raise SourceError('群档案已切换或存在同名群，未保存。请重新选择。')
                if db.execute("select 1 from live_links where source=? and gid<>?",(requested,key)).fetchone():
                    raise SourceError('这份群档案已由其他账号绑定。')
                bound=history_sync.link(db,key)[0]
                if (bound or previous) and requested!=(bound or previous):raise SourceError('当前档案与原群不一致，请核对历史绑定。')
            c['setupSource']=requested or previous
            if row and (not g or row['serial']!=d.get('serial')):raise SourceError('该群已存在或已更新，请重新选择并刷新。')
            if not row and g:raise SourceError('目标已更换。')
            if c['link'] and active_faq(db,c['link'])[1] is None:raise SourceError('原题库已不可用，请重新选择。')
            if row:
                old=json.loads(row['cfg'])
                if settings_form:
                    for k in ('faq','link','enable','scheduled','revision'):
                        c[k]=old.get(k,c[k])
                    if 'notice' not in d:c['notice']=old.get('notice','')
                # Keep legacy and attendance locks. A standalone question edit
                # is not a registration for the day's task.
                if (old['task']!=c['task'] and old['taskday']==c['taskday'] and old['task'] and db.execute("""
                  select 1 from live_events e where gid=? and day=? and edited>0
                  and (json_type(e.result,'$.qaReview') is null
                       or json_type(e.result,'$.attendance') is not null
                       or json_type(e.result,'$.mark') is not null
                       or exists(select 1 from live_review h where h.gid=e.gid and h.eid=e.eid
                            and h.state not like '答疑·%')) limit 1""",(key,c['taskday'])).fetchone()):
                    raise SourceError('当日已有登记，不能直接换成另一任务。')
            n=(row['serial'] if row else 0)+1
            at=self.clock().isoformat()
            member_directory.save(db,key,n,at,old if row else {},c,d)
            if row and settings_form and c==old:
                return dict(gid=key,serial=row['serial'],unchanged=True)
            if row and settings_form and 'daily' in old and c==dict(old,daily=c['daily']):
                # Only this transaction can certify a clock-only edit. No backfill.
                db.execute("""create table if not exists live_daily_changes(
                    gid text not null,serial integer not null,primary key(gid,serial))""")
                db.execute('insert into live_daily_changes values(?,?)',(key,n))
            elif row:recheck_local(db,key,c,n)
            db.execute("""insert into live_groups(gid,label,cfg,serial,created) values(?,?,?,?,?)
              on conflict(gid) do update set cfg=excluded.cfg,serial=excluded.serial""",(key,c['group'],dump(c),n,at))
            db.execute('insert into live_config_log values(?,?,?,?)',(key,n,at,dump(c)))
        return dict(gid=key,serial=n)

    def publish_feed(self):
        # Process-local UI hint only. Call after the SQLite transaction exits.
        with self.feed_changed:
            self.feed_seq+=1
            self.feed_changed.notify_all()

    def feed_wait(self,seq):
        if type(seq) is not int or seq<0:raise SourceError('会话刷新标记无效。')
        with self.feed_changed:
            self.feed_changed.wait_for(lambda:self.feed_seq!=seq,timeout=1.9)
            return dict(seq=self.feed_seq)

    def ingest(self,g):
        # The Collector writer commits rowid and the event together. No polling of other accounts.
        file=self.base/g/'state.db'
        if not file.is_file():return
        if file.resolve()!=file.absolute():raise SourceError('采集目录异常')
        with self.db() as db:
            row=qdb(db,g)
            if not row:return
        source=sqlite3.connect(file.as_uri()+'?mode=ro',uri=True,timeout=2)
        try:
            source.execute("pragma trusted_schema=off")
            items=source.execute("select rowid,id,g,body from events where rowid>? order by rowid limit 300",(row['cursor'],)).fetchall()
        finally:source.close()
        if not items:return
        with self.db(True) as db:
            row=qdb(db,g);c=json.loads(row['cfg'])
            if c.get('directory'):
                c['_directory']=member_directory.index(member_directory.current(db,g,c))
            last=db.execute('select stamp from live_config_log where gid=? and serial=?',(g,row['serial'])).fetchone()
            settings_at=datetime.fromisoformat(last[0] if last else row['created'])
            library=None
            for pos,eid,group,body in items:
                if pos<=row['cursor']:continue
                e=json.loads(body)
                if e['id']!=eid or group!=row['label'] or group!=e['group'] or not re.fullmatch('[0-9a-f]{32}',eid):raise SourceError('群或事件编号不匹配，已暂停。')
                t=datetime.fromisoformat(e['observed_at'])
                if not t.tzinfo:raise SourceError("采集时间缺少时区")
                stamp=t.astimezone(TZ).isoformat()
                if e['type']=='message':
                    mode='新消息' if e.get('capture_mode')=='observed' else '首屏'
                elif e['type']=='gap':mode='缺口'
                else:mode='附件更新'
                txt=e.get('text') or e.get('reason') or ''
                txt,quote=split_reply(txt,e.get('kind'),e.get('quote',''))
                status='仅归档';result=dict(admin=c['admin'],cfg=row['serial'])
                if quote:result['quote']=quote
                rule=live_attendance.local_record(dict(e,text=txt),c,stamp[:10],row['serial'],settings_at,t) if mode=='新消息' else None
                if rule:
                    result.update(rule)
                    status='自动登记' if rule.get('automatic') else '待人工'
                elif mode=='新消息' and e.get('kind')!='self' and mention(txt,c['admin']) and not e.get('possible_echo'):
                    complete=(e.get('kind')=='text' and bool(e.get('sender')) and len(txt)<=3500
                              and e.get('read_status')!='partial' and not e.get('attachments'))
                    current=(e.get('config_serial',row['serial'])==row['serial'] and t>=settings_at)
                    if library is None:library=knowledge(db,c)
                    refs,ver=library
                    hit,clash=live_inbox.exact(txt,c['admin'],refs) if complete and current else (None,False)
                    record=live_inbox.suggested_record(txt,c['admin'])
                    if hit and not record:
                        i,q,a,origin=hit
                        result.update(intents=['提问'],draft=a,basis=origin,topic=q,faqVersion=ver,
                                      entry=i,originalSource=c['link'],match='本机精确匹配')
                        status='拟答'
                    elif not complete or not current or clash or not c['enable'] or record=='打卡':
                        status='待人工'
                        if record:
                            result.update(intents=[record],reason='请核对实际成员及登记内容。')
                        else:
                            why=('原消息或附件不完整，请核对原文。' if not complete else
                                 '采集时的群设置已变化，请人工核对。' if not current else
                                 '相同问题有不同的已审核答案，请确认适用规则。' if clash else
                                 '已审核答案库未匹配，未启用模型。')
                            result.update(reason=why,missing=True)
                    else:status='待识别'
                created=db.execute('insert or ignore into live_events values(?,?,?,?,?,?,?,?,?,?,0)',(g,eid,stamp[:10],stamp,e.get('sender') or '昵称待核',txt,e.get('kind',''),mode,status,dump(result))).rowcount
                if created and status!='仅归档' and e.get('kind')!='self' and mention(txt,c['admin']):
                    # Existing secondary processor receives the original eligible
                    # inbound mention. Its advice never creates a second mark.
                    team_link.enqueue(db,row,dict(e,text=txt),c,stamp)
            db.execute("update live_groups set cursor=? where gid=?",(items[-1][0],g))
        self.publish_feed()
        self.job_ready.set()
        self.team_ready.set()

    def process(self):
        with self.db(True) as db:
            r=db.execute("select * from live_events where status='待识别' order by rowid limit 1").fetchone()
            if not r:return False
            g=r['gid'];group=qdb(db,g);c=json.loads(group['cfg'])
            refs,ver=knowledge(db,c)
            result=json.loads(r['result'])
            db.execute("update live_events set status='处理中' where gid=? and eid=?",(g,r['eid']))
        state='待人工'
        try:
            if result['cfg']!=group['serial']:raise ValueError()
            body=r['body'];req=dict(text=body,today=r['day'])
            dec=model(self.ai,c,'understand',req)
            intents=dec['intents']
            if type(intents)!=list or not intents or not set(intents)<={'请假','打卡','汇报','提问','待人工'}:raise ValueError()
            if any(x in body for x in ('?','？','请问','几点','什么时间','什么时候','怎么办')) and '提问' not in intents:intents.append('提问')
            result['intents']=list(dict.fromkeys(intents))
            if '待人工' in intents or ('打卡' in intents and '请假' in intents):
                result.update(reason='意图不清或冲突，请核对。',missing=True)
            elif '提问' in intents:
                match=None
                if refs and len(dump(refs))<=38000:
                    dec=model(self.ai,c,'answer',dict(**req,candidates=[dict(id=i,topic=q,answer=a) for i,q,a,_ in refs]))
                    match=next((f for f in refs if f[0]==dec.get('id')),None)
                if match:
                    i,q,a,origin=match
                    # Unlike open-ended LLM prose, publish only an existing approved quotation.
                    clash=len({v[2] for v in refs if live_inbox.key(v[1])==live_inbox.key(q)
                               and v[0].startswith('告')==i.startswith('告')})!=1
                    if i.startswith('告'):
                        askday=date.fromisoformat(r['day'])
                        if '明天' in body:askday+=timedelta(days=1)
                        if ('今天' in body or '明天' in body or '今日' in body) and q!=str(askday):clash=True
                        if '今天' in body and '明天' in body:clash=True
                    if clash:match=None
                if match:
                    state='拟答';result.update(draft=a,basis=origin,topic=q,faqVersion=ver,entry=i,originalSource=c['link'])
                else:result.update(reason='无唯一可信依据，需负责人回答。',missing=True)
            else:state='待核对'
        except Exception:
            result.update(reason='模型不可用、授权已变化或结果不合规，请人工处理。',missing=True)
        with self.db(True) as db:
            if qdb(db,g)['serial']!=group['serial'] or active_faq(db,c['link'])[1]!=ver:
                result=dict(json.loads(r['result']),reason='依据已变更，请重新核对。',missing=True);state='待人工'
            db.execute("update live_events set status=?,result=? where gid=? and eid=? and status='处理中'",(state,dump(result),g,r['eid']))
        self.publish_feed()
        return True

    def reply(self,d):
        """Record a local draft or a human decision. No outgoing channel."""
        g=d['gid'];eid=d['id'];op=d['operation'];queue=d['queue']
        if queue not in ('manual','mention') or op not in ('copy','save','close','skip','transfer','check'):
            raise SourceError('请重新选择要处理的问题。')
        with self.db(op not in ('copy','check')) as db:
            row=qdb(db,g)
            r=db.execute("select * from live_events where gid=? and eid=?",(g,eid)).fetchone()
            if not row or not r or row['serial']!=d.get('serial') or r['day']!=d.get('day') or r['edited']!=d.get('edit'):
                raise SourceError('问题、群设置或处理结果已变化，请返回列表刷新。')
            v=entry(r)
            version=active_faq(db,json.loads(row['cfg']).get('link'))[1]
            current,checks=live_inbox.locate(v,row['serial'],version,live_inbox.draft_floor(db,g,row['serial']))
            if current!=queue:
                raise SourceError('问题已移出当前列表，或答疑依据已更新，请刷新。')
            if op=='copy':
                if queue!='mention' or not v.get('draft'):raise SourceError('当前没有可以复制的有效拟答。')
                return dict(text=v['draft'],sent=False)
            if op=='check':
                if queue!='manual':raise SourceError('请先核对当前待人工问题。')
                return dict(ok=True,sent=False)
            if (op in ('save','skip') and queue!='manual') or (op=='transfer' and queue!='mention'):
                raise SourceError('当前问题不支持此操作。')
            operator=text(d.get('operator',''));note=text(d.get('note',''),600)
            if not operator:raise SourceError('请填写处理人。')
            reply=text(d.get('reply',''),2000) if queue=='manual' else ''
            if op=='save' and not reply:raise SourceError('请先填写人工回复草稿。')
            result=json.loads(r['result'])
            previous=result.get('qaReview',{})
            stamp=self.clock().isoformat()
            state=dict(close='已处理',skip='无需回复',transfer='转人工',save='草稿')[op]
            result['qaReview']=dict(state=state,operator=operator,note=note,reply=reply,at=stamp,
                referred=queue=='manual' or op=='transfer',serial=row['serial'],sent=False,
                reason='负责人认为拟答不适用。' if op=='transfer' else previous.get('reason',''))
            if op in ('save','transfer'):
                status='待人工'
            elif checks:
                status='待核对'
            else:
                status='已处理' if op=='close' else '忽略'
            # Never use an answer as a decision on a simultaneous registration.
            if not checks and not result.get('mark'):
                result['decision']=status
            db.execute("update live_events set status=?,result=?,edited=edited+1 where gid=? and eid=?",
                       (status,dump(result),g,eid))
            db.execute('insert into live_review values(?,?,?,?,?,?,?)',(g,eid,stamp,'答疑·'+state,note,'',operator))
        self.publish_feed()
        return dict(ok=True,sent=False)

    def review(self,d):
        g=d['gid'];eid=d['id']
        with self.db(True) as db:
            row=qdb(db,g);r=db.execute("select * from live_events where gid=? and eid=?",(g,eid)).fetchone()
            if not row or row['serial']!=d.get('serial') or not r or r['edited']!=d['edit'] or r['status'] in ('仅归档','处理中','待识别'):
                raise SourceError("对象或版本已变化，请先刷新。")
            c=json.loads(row['cfg']);v=json.loads(r['result']);action=d['decision']
            if action not in ('打卡','请假','汇报','已处理','待人工','忽略'):raise SourceError('请核对登记类型。')
            floor=live_inbox.draft_floor(db,g,row['serial'])
            queue,needs=live_inbox.locate(entry(r),row['serial'],active_faq(db,c.get('link'))[1],floor)
            if d.get('registrationOnly') and (not needs or r['day']!=d.get('day')
                    or action not in (*live_inbox.MARKS,'忽略')):
                raise SourceError('登记已变化，请返回原列表核对。')
            if v.get('qaReview') and not (needs or v.get('mark') or v.get('registrationDismissed')):
                raise SourceError('该条已有独立答疑处理记录，请在答疑中查看。')
            name=text(d.get('member',''));note=text(d.get('note',''),600)
            operator=text(d.get('operator',''))
            if not operator:raise SourceError('请填写登记人。')
            if action in ('打卡','请假','汇报'):
                if d.get('registrationOnly') and norm(name) in (c['admin'],v.get('admin')):
                    raise SourceError('请核对发言人，不能使用被提及的管理员姓名。')
                if v.get('attendance'):
                    name=norm(name)
                    if name in (c['admin'],v.get('admin')) or not live_attendance.eligible(name,c):
                        raise SourceError('请核实实际发送者，从名单中选择对应成员，不能登记到被提及的管理员。')
                if not name or (c['confirmed'] and name not in c['roster'].splitlines()):raise SourceError('请核对名单中的姓名。')
                v.update(mark=action,member=name)
                v.pop('registrationDismissed',None)
                if v.get('attendance'):
                    v.update(automatic=False,reason='已由负责人核对登记。')
                    v.pop('decision',None)
                if v.get('missing') and not v.get('decision'):v['decision']='待人工'
            else:
                v['decision']=action
                if action=='忽略' or (v.get('attendance') and action=='待人工'):
                    v.pop('mark',None);v.pop('member',None)
                    if v.get('attendance'):v.update(automatic=False,reason='已由负责人改为'+action+'。')
                if action=='待人工' and not v.get('attendance'):v['missing']=True
            v.update(note=note,operator=operator)
            state='待人工' if v.get('decision')=='待人工' else v.get('decision') or '已登记'
            if queue and (needs or v.get('mark') or v.get('registrationDismissed')) and (action in live_inbox.MARKS or d.get('registrationOnly')):
                if action=='忽略':v['registrationDismissed']=True
                v.pop('decision',None)
                state={'mention':'拟答','manual':'待人工','answered':'已处理'}[queue]
            elif not queue and action in live_inbox.MARKS and not v.get('attendance'):
                v.pop('decision',None);state='已登记'
            db.execute('update live_events set status=?,result=?,edited=edited+1 where gid=? and eid=?',(state,dump(v),g,eid))
            db.execute('insert into live_review values(?,?,?,?,?,?,?)',(g,eid,self.clock().isoformat(),action,note,name,operator))
        self.publish_feed()
        return dict(ok=True)

    def schedule(self):
        now=self.clock();today=str(now.date())
        with self.db() as db:groups=db.execute("select * from live_groups").fetchall()
        for row in groups:
            c=json.loads(row['cfg']);g=row['gid']
            for kind in ('follow','report'):
                if kind=='report':
                    day=now.date()
                    if now.strftime('%H:%M')<c['daily']:day-=timedelta(days=1)
                    when=datetime.fromisoformat(str(day)+'T'+c['daily']).replace(tzinfo=TZ)
                    if c['daily']=='00:00':day-=timedelta(days=1)
                    if when<datetime.fromisoformat(row['created']) or str(day)<row['created'][:10]:continue
                    day=str(day)
                else:
                    if not c['taskday'] or not c['confirmed'] or c['taskday']!=today:continue
                    day=today
                    end=datetime.fromisoformat(day+'T'+c['due']).replace(tzinfo=TZ)
                    if not end-timedelta(minutes=c['lead'])<=now<end:continue
                with self.db() as db:
                    if db.execute('select 1 from live_reports where gid=? and day=? and kind=?',(g,day,kind)).fetchone():continue
                    snap=snapshot(db,g,day,now)
                if snap['serial']!=row['serial'] or snap['processing']:continue
                snap['focus']='本机汇总'
                if c['scheduled']:
                    try:
                        stats=dict(checkins=len(snap['checkins']),leave=len(snap['leave']),manual=len(snap['inbox']['manual']),pending=snap['pending'],review=len(snap['verify']))
                        focus=model(self.ai,c,kind,stats)['focus']
                        if focus not in ({'核对记录','提醒截止'} if kind=='follow' else {'补充题库','核对登记','检查覆盖'}):raise ValueError()
                        snap['focus']=focus
                    except Exception:snap['focus']='模型不可用，已保留本机汇总'
                with self.db(True) as db:
                    if qdb(db,g)['serial']!=row['serial']:continue
                    fresh=snapshot(db,g,day,now)
                    if fresh!={k:v for k,v in snap.items() if k!='focus'}:continue
                    db.execute("insert or ignore into live_reports values(?,?,?,?,?)",(g,day,kind,now.isoformat(),dump(snap)))

        if self.history.wx is not None:self.history.after_reports(now)

    def index(self):
        with self.db() as db:
            gs=[dict(gid=r['gid'],name=r['label'],owner=json.loads(r['cfg'])['owner'],admin=json.loads(r['cfg'])['admin']) for r in db.execute('select * from live_groups order by rowid desc')]
            faq=[dict(sid=r['sid'],name=json.loads(r['status'])['群']+' · '+r['sid'][:6]) for r in db.execute('select s.sid,s.status from streams s join configs c on s.sid=c.sid where s.active=1') if active_faq(db,r['sid'])[0]]
        return dict(groups=gs,faq=faq,fixture=self.fixture,today=str(self.clock().date()),active=self.active,running=self.running(),note=self.note)

    def view(self,d):
        g=d['gid'];day=check_day(d.get('day') or str(self.clock().date()))
        with self.db() as db:
            row=qdb(db,g)
            if not row:raise SourceError('请先选择群。')
            c=json.loads(row['cfg'])
            report=snapshot(db,g,day,self.clock())
            filter=d.get('filter','');offset=max(0,int(d.get('offset',0)))
            condition="gid=? and day=?"
            args=[g,day]
            if filter in live_inbox.QUEUES:
                # The list and its counts use the same ID set, before search/paging.
                condition+=" and eid in (select value from json_each(?))"
                args.append(dump(report['inbox'][filter]))
            elif filter=='history':condition+=" and mode in ('历史补读','首屏','档案补录')"
            elif filter=='supplement':condition+=" and mode='档案补录'"
            member=text(d.get('member',''),80)
            if member:
                # Exact attribution only. The admin field, the mention target and
                # quoted speakers are never provenance of the current utterance.
                condition+=""" and coalesce(nullif(json_extract(result,'$.member'),''),
                    json_extract(result,'$.attendance.member'),
                    case when kind<>'self' and mode<>'缺口' then sender end)=?"""
                args.append(member)
            term=text(d.get('search',''),120)
            if term:
                condition+=" and (instr(sender,?)>0 or instr(body,?)>0 or instr(result,?)>0)"
                args.extend([term]*3)
            rows=db.execute('select * from live_events where '+condition+' order by stamp desc,rowid desc limit 61 offset ?',(*args,offset)).fetchall()
            events=[entry(r) for r in rows[:60]]
            oldver=active_faq(db,c['link'])[1]
            floor=live_inbox.draft_floor(db,g,row['serial'])
            for e in events:
                route,check=live_inbox.locate(e,row['serial'],oldver,floor)
                e.update(queue=route,needsCheck=check)
                if check:
                    hints=[k for k in live_inbox.MARKS if k in e.get('intents',())]
                    # Old entries may predate intent fields. A UI hint is not an approval.
                    e['checkKind']=(hints[0] if len(hints)==1 else '' if hints else
                                    live_inbox.suggested_record(e['body'],e.get('admin','')))
                if live_inbox.stale(e,row['serial'],oldver,floor):e['obsolete']=True
                if route=='manual':
                    e['queueReason']=live_inbox.routing_note(e,row['serial'],oldver,floor)
                    if e.get('draft'):e['obsolete']=True
            snapshots={r['kind']:dict(at=r['stamp'],data=json.loads(r['snapshot'])) for r in db.execute('select * from live_reports where gid=? and day=?',(g,day))}
            days=[x[0] for x in db.execute('select distinct day from live_events where gid=? order by day desc limit 120',(g,))]
            trend=[]
            if d.get('overview'):
                start=str(date.fromisoformat(day)-timedelta(days=6))
                totals={a:(b,n) for a,b,n in db.execute("""select day,sum(mode='新消息'),sum(mode='档案补录')
                      from live_events where gid=? and day between ? and ? group by day""",(g,start,day))}
                for i in range(7):
                    ds=str(date.fromisoformat(start)+timedelta(days=i))
                    trend.append([ds,*totals.get(ds,(0,0))])
            return dict(cfg=c,trend=trend,history=self.history.info(db,g,row['label']),serial=row['serial'],day=day,days=days,report=report,saved=snapshots,events=events,more=len(rows)>60,active=self.active,running=self.running(),note=self.note,error=self.last_error or self.job_error)

    def running(self):return bool(self.worker and self.worker.is_alive())
    def finish(self):self.stop.set()
    def start(self,d):
        if self.fixture:raise SourceError('隔离测试禁止连接真实微信。')
        with self.lock:
            if self.running():raise SourceError('请先停止当前监听。')
            with self.db() as db:row=qdb(db,d['gid'])
            pages=int(d.get('pages') or 0)
            if not 0<=pages<=60:raise SourceError('最多补读 60 屏。')
            direct=not pages and d.get('requestedBy')=='startButton'
            if not row or row['serial']!=d.get('serial') or not (direct or d.get('confirmed') is True):
                raise SourceError('请重新核对群。')
            self.heartbeat=time.monotonic()
            self.active=g=row['gid'];self.stop=threading.Event();self.note='正在核对群标题…'
            self.last_probe=None
            may_align=d.get('alignOnError') is True and not pages
            self.last_frame=0
            def note(t):
                self.note=t
                if t.startswith('监听中'):self.last_frame=int(time.time())
            def saved(folder):
                box=json.loads((Path(folder)/'history.json').read_text('utf8'))
                if box['group']!=row['label']:raise ValueError()
                now=self.clock().isoformat()
                with self.db(True) as db:
                    for i,e in enumerate(box['rows']):
                        db.execute("insert or ignore into live_events values(?,?,?,?,?,?,?,'历史补读','仅归档',?,0)",
                                  (g,uid(Path(folder).name,i),now[:10],now,e.get('sender') or '昵称未知',e['text'],e['kind'],dump(dict(quote=e.get('quote','')))))
                note('补读完成 · '+str(len(box['rows']))+' 条候选 · '+box['stop_reason']+'。请回到群底部。')
            def run():
                import msvcrt
                try:
                    with (self.dbpath.parent/'collector.lock').open('a+b') as lock:
                        lock.seek(0)
                        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
                        except OSError:note('另一窗口正在监听。');return
                        from collector.runner import Session
                        Session(self.base/g,row['label'],self.stop,note,saved,config_serial=row['serial']).run(pages,align_on_error=may_align)
                        if not pages:note('已停止监听')
                except Exception as exc:
                    detail=str(exc) if type(exc).__name__=='CaptureIssue' else 'W31 · 采集启动异常（'+type(exc).__name__+'）'
                    if detail.startswith('W13') and getattr(exc,'diagnostic',None):
                        self.last_probe=dict(gid=g,serial=row['serial'],diagnostic=exc.diagnostic,count=exc.count)
                    note(detail)
            self.worker=threading.Thread(target=run,daemon=True)
            self.worker.start()
        return dict(ok=True)

    def loop(self,stop):
        while not stop.wait(.6):
            if self.running() and time.monotonic()-self.heartbeat>100:self.finish()
            try:
                with self.db() as db:groups=[r[0] for r in db.execute('select gid from live_groups')]
                groups.sort(key=lambda x:x!=self.active)
                for g in groups:self.ingest(g)
                self.last_error=''
            except Exception:self.last_error='采集事件入库异常，保留现场等待重试。'

    def jobs(self,stop):
        while not stop.wait(.25):
            try:
                if time.monotonic()>=self.next_tick:
                    self.next_tick=time.monotonic()+5
                    self.schedule()
                if not self.process():
                    self.job_ready.wait(.7)
                    self.job_ready.clear()
                self.job_error=''
            except Exception:self.job_error='助手处理暂停，待复核。';stop.wait(2)

    def handle(self,d):
        try:
            a=d['action']
            if a in ('scan','groups','suggest','plan'):
                import group_setup
                return group_setup.handle(self,d)
            if a=='directoryRead':
                import member_window
                owner,group,admin=(text(d.get(k,'')) for k in ('owner','group','admin'))
                return member_window.read(self,d,uid(owner,group),owner,group,admin)
            if a=='directorySave':return self.save_directory(d)
            if a in ('directoryPreview','directoryList'):
                if a=='directoryList':
                    g=text(d.get('gid',''))
                    if not g:raise SourceError('请先保存群设置。')
                else:g=uid(text(d.get('owner','')),text(d.get('group','')))
                return member_directory.call(self,d,g)
            if a=='taskPhrases':
                return dict(phrases=live_attendance.task_phrases(text(d.get('task',''))))
            if a=='threadWait':return self.feed_wait(d['seq'])
            if a in ('threads','threadMessages'):
                import thread_feed
                return thread_feed.catalog(self,d) if a=='threads' else thread_feed.messages(self,d)
            if a=='index':return self.index()
            if a=='view':return self.view(d)
            if a=='addGroups':return self.add_groups(d)
            if a=='save':return self.settings(d)
            if a=='saveKnowledge':return self.save_knowledge(d)
            if a in ('bind','reconcile'):return self.history.action(d)
            if a=='reply':return self.reply(d)
            if a=='review':return self.review(d)
            if a=='ocrSample' and self.fixture:
                # Fixed synthetic pixels only. Verifies that the bundled runtime
                # can actually read text without access to a desktop capture.
                from PIL import Image,ImageDraw,ImageFont
                from collector.wx_backend.visual_backend import ocr_image,parse_title
                pic=Image.new('RGB',(380,82),'white')
                f=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/'msyh.ttc'),33)
                ImageDraw.Draw(pic).text((14,14),'自习室(5)',font=f,fill='black')
                words=ocr_image(pic)
                title=''.join(t['text'] for t in sorted(words,key=lambda x:x['x']))
                from collector.wx_backend.visual_backend import line_title
                compact=Image.new('RGB',(375,56),'#202020')
                ImageDraw.Draw(compact).text((12,10),'一起自习吧！ (5)',font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/'msyh.ttc'),20),fill='#fefefe')
                rough=''.join(z['text'] for z in sorted(ocr_image(compact),key=lambda x:x['x']))
                precise=line_title(compact,rough,ocr_image)
                edge=Image.new('RGB',(670,50),'#202020')
                ImageDraw.Draw(edge).text((14,12),'一起自习吧！ (5)',font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/'msyh.ttc'),22),fill='#e3e3e3',anchor='lt')
                raw=''.join(z['text'] for z in sorted(ocr_image(edge),key=lambda x:x['x']))
                from collector.wx_backend.visual_backend import _get_ocr_engine
                from collector.wx_backend.visual_vision import locate_boundary
                panel=Image.new('RGB',(985,815),'#202020')
                d=ImageDraw.Draw(panel)
                d.rectangle((0,0,308,814),fill='#303030')
                d.rectangle((263,114,294,664),fill='#202020')
                font=ImageFont.truetype(str(Path(os.environ['WINDIR'])/'Fonts'/'msyh.ttc'),16)
                d.text((290,43),'+',font=font,fill='#e4e4e4',anchor='lt')
                d.text((326,43),'春芽讨论室 (5)',font=font,fill='#e4e4e4',anchor='lt')
                pos,method=locate_boundary(panel,100)
                area=panel.crop((pos or 0,35,845,75))
                line=line_title(area,'',ocr_image)
                panel_ok=method=='panel' and pos==309 and parse_title(line)==('春芽讨论室',True,5)
                return dict(recognized=parse_title(title)==('自习室',True,5),boxes=len(words),panel=panel_ok,
                            v5=type(_get_ocr_engine()).__name__=='CollectorOCR',edge=parse_title(line_title(edge,raw,ocr_image))==('一起自习吧!',True,5),
                            first=rough,second=precise,full=parse_title(precise)==('一起自习吧!',True,5))
            if a=='probe':
                if self.fixture:raise SourceError('隔离测试禁止连接真实微信。')
                with self.lock:
                    if self.running():raise SourceError('请先停止当前监听。')
                    with self.db() as db:row=qdb(db,d['gid'])
                    if not row or row['serial']!=d.get('serial'):raise SourceError('请重新核对群。')
                    from collector.runner import probe,CaptureIssue
                    try:
                        value=probe(row['label'])
                        if self.active==row['gid'] and not self.running():
                            self.last_probe=None
                            self.note='标题检测通过，可以开始监听' if value['ok'] else value['message']
                            if not value['ok']:self.last_probe=dict(gid=row['gid'],serial=row['serial'],diagnostic=value['diagnostic'],count=value['count'])
                        return value
                    except CaptureIssue as exc:
                        if self.active==row['gid']:self.last_probe=None;self.note=str(exc)
                        raise SourceError(str(exc)) from None
            if a=='start':return self.start(d)
            if a=='stop':
                if self.active!=d['gid']:raise SourceError('不是正在运行的群。')
                self.finish();return dict(ok=True)
            if a=='badge':
                self.heartbeat=time.monotonic()
                with self.db() as db:
                    import thread_feed
                    today=str(self.clock().date())
                    n=sum(thread_feed.question_count(db,r,today) for r in db.execute("select * from live_groups"))
                    count=db.execute("select count(*) from live_reports where day=? and kind='follow'",(str(self.clock().date()),)).fetchone()[0]
                return dict(manual=n,running=self.running(),due=count,gid=self.active)
        except (KeyError,TypeError,ValueError):raise SourceError('请核对日期、群名、消息和时间设置。') from None
        raise SourceError('操作不可用。')
