"""Local conversation browser. Live events belong to Zhixu. Optional history
is read separately and can never enqueue an event for @ processing."""
import json,time,team_link,live_inbox
from datetime import datetime
from source_error import SourceError
import history_sync as hs
from live_ops import qdb,uid,active_faq,entry,mention

def check_source(w):
    if w is None:return
    with w.reader:
        if not w.path or w.busy:return
        try:
            if not w.adapter or w.problem or w.adapter.fingerprint(w.path)!=w.fp:
                w._load(w.path)
            with w.lock:w.last=int(time.time())
        except Exception:
            with w.lock:w.problem='本机历史暂不可用，请检查来源。'

def state(host):
    return dict(active=host.active if host.running() else '',note=host.note,error=host.last_error or host.job_error,
                failedProbe=getattr(host,'last_probe',None) if not host.running() and host.note.startswith('W13') else None,
                checked=int(time.time()),heartbeat=getattr(host,'last_frame',0) if host.running() else 0)

def pending(db,g,day):
    return db.execute("select count(*) from live_events where gid=? and day=? and status='待人工'",(g,day)).fetchone()[0]

def question_count(db,group,day):
    ver=active_faq(db,json.loads(group['cfg']).get('link'))[1]
    rows=db.execute("""select * from live_events where gid=? and day=?
                       and status in ('待人工','拟答','待核对','已登记')""",(group['gid'],day))
    floor=live_inbox.draft_floor(db,group['gid'],group['serial'])
    return sum(live_inbox.locate(entry(r),group['serial'],ver,floor)[0]=='manual' for r in rows)

def catalog(host,d):
    # Sample before reading so a commit during the read wakes the next wait.
    with host.feed_changed:seq=host.feed_seq
    w=host.history.wx
    if d.get('update') is True:check_source(w)
    chats={};links={};wxkey='';version=0;problem=False
    if w:
        with w.lock:
            wxkey=w.key;version=w.serial;problem=bool(w.problem)
            if w.path and not problem:
                for cid,item in w.rows.items():
                    binding=hs.key(str(w.path),w.inbox,cid)
                    chats[binding]=dict(key='a'+binding,cid=cid,name=item['name'],kind=item['kind'],
                        latest=item['latest'] or 0,archived=item['count'],count=0)
    rows=[]
    day=str(host.clock().date())
    with host.db() as db:
        counts={r['gid']:r for r in db.execute("""select gid,count(*) n,max(stamp) latest,max(rowid) high
          from live_events where mode in ('新消息','首屏','历史补读') group by gid""")}
        for r in db.execute("""select g.gid,g.label,g.serial,g.cfg,l.source from live_groups g
                              left join live_links l using(gid) order by g.rowid desc"""):
            c=json.loads(r['cfg']);saved=r['source'] or c.get('setupSource')
            if saved:links[saved]=links.get(saved,0)+1
            rec=counts.get(r['gid'])
            rows.append(dict(gid=r['gid'],key='g'+r['gid'],name=r['label'],owner=c['owner'],
                kind='group',serial=r['serial'],admin=c['admin'],selfMember=c.get('selfMember',''),enabled=c['enable'],saved=saved,manual=pending(db,r['gid'],day),
                manualQuestions=question_count(db,r,day),latest=int(datetime.fromisoformat(rec['latest']).timestamp()) if rec else 0,
                count=rec['n'] if rec else 0,high=rec['high'] if rec else 0,archived=0))
    for rec in rows:
        saved=rec.pop('saved')
        entry=chats.get(saved)
        if entry and links.get(saved)==1 and entry['kind']=='group' and entry['name']==rec['name']:
            rec.update(cid=entry['cid'],archived=entry['archived'],latest=max(rec['latest'],entry['latest']))
            chats.pop(saved)
    value=state(host)
    rev=uid(wxkey,version,problem,rows,value['active'])
    value.update(seq=seq,version=rev,today=day,wxKey=wxkey,problem=problem,revision=version)
    if rev!=d.get('version'):
        value['items']=sorted([*rows,*chats.values()],key=lambda a:(a.get('gid')==value['active'],a['latest']),reverse=True)
    return value

def messages(host,d):
    count=80
    q=str(d.get('q') or '').strip()[:160];offset=max(0,int(d.get('offset',0)))
    if d.get('channel')=='history':
        w=host.history.wx
        if not w:raise SourceError('没有历史来源。')
        with w.reader:
            with w.lock:
                if w.problem or w.key!=d['wxKey'] or w.serial!=d['revision'] or d['cid'] not in w.rows:
                    raise SourceError('本机历史已变更，等待重新读取。')
                path,adapter,fp=w.path,w.adapter,w.fp
            if adapter.fingerprint(path)!=fp:raise SourceError('历史文件正在更新。')
            v=adapter.messages(path,d['cid'],count,offset,q,category='')
            if adapter.fingerprint(path)!=fp:raise SourceError('历史文件正在更新。')
            entries=[dict(id=x['id'],sender=x['sender'],body=x['text'],time=x['ts'],mode='历史',status='') for x in v['items']]
            return dict(total=v['total'],items=entries)
    if d.get('channel')!='live':raise SourceError('请重新选择会话。')
    with host.db() as db:
        cfg=qdb(db,d['gid'])
        if not cfg or cfg['serial']!=d['serial']:raise SourceError('群设置已变化，请刷新。')
        suffix=" from live_events where gid=? and mode in ('新消息','首屏','历史补读')"
        args=[d['gid']]
        if q:
            suffix+=" and (instr(lower(body),lower(?))>0 or instr(lower(sender),lower(?))>0 or instr(lower(json_extract(result,'$.quote')),lower(?))>0 or instr(lower(json_extract(result,'$.member')),lower(?))>0)"
            args.extend([q]*4)
        total=db.execute('select count(*)'+suffix,args).fetchone()[0]
        items=[]
        today=str(host.clock().date())
        manual=pending(db,d['gid'],today)
        questions=question_count(db,cfg,today)
        faq_ver=active_faq(db,json.loads(cfg['cfg'])['link'])[1]
        floor=live_inbox.draft_floor(db,d['gid'],cfg['serial'])
        for r in db.execute('select *'+suffix+' order by stamp desc,rowid desc limit ? offset ?',(*args,count,offset)):
            details=entry(r);status=r['status']
            stamp=int(datetime.fromisoformat(r['stamp']).timestamp())
            queue,needs=live_inbox.locate(details,cfg['serial'],faq_ver,floor)
            answer=details.get('draft') if status=='拟答' and queue=='mention' else None
            if status=='拟答' and live_inbox.stale(details,cfg['serial'],faq_ver,floor):
                answer=None;status='依据已变更'
            items.append(dict(id=r['eid'],sender=r['sender'],time=stamp,body=details['body'],quote=details['quote'],mode=r['mode'],
                   member=details.get('member',''),mark=details.get('mark',''),automatic=bool(details.get('automatic')),
                   attendance=details.get('attendance'),reason=details.get('reason',''),queue=queue,needsCheck=needs,
                   draft=answer or '',basis=details.get('basis','') if answer else '',
                   team=team_link.status(db,d['gid'],r['eid'],cfg['serial']) if status!='仅归档' else None,
                   status=status if status!='仅归档' else '',mine=r['kind']=='self',
                   tagged=bool(r['mode']=='新消息' and r['kind']!='self' and status!='仅归档'
                               and mention(details['body'],details.get('admin')))))
    return dict(total=total,items=items,today=today,manual=manual,manualQuestions=questions)
