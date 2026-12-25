"""Group-bound member snapshots. A task roster and an imported directory are separate."""
from collections import Counter,defaultdict
import hashlib
import json
import re
from source_error import SourceError
from member_table import read as read_table, field, clean, fail
from live_attendance import _RESERVED

DDL="""
CREATE TABLE IF NOT EXISTS live_directory(
  gid TEXT NOT NULL, revision INT NOT NULL, serial INT NOT NULL, stamp TEXT NOT NULL,
  document TEXT NOT NULL, PRIMARY KEY(gid,revision));
"""

def dump(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def digest(*parts):
    return hashlib.sha256(dump(parts).encode()).hexdigest()

def ref(g,label):
    # Deliberately local, independent of nick changes. Labels are never recycled.
    return digest('directory-member',g,label)[:32]

def secret(g,kind,value):
    if not value or value.lower() in ('none','n/a','null','-','--','无','未知','未填写','暂无','待定','/','0'):
        return ''
    return digest('directory-identity',g,kind,value)

def encode_rows(g,source,group):
    out=[]
    for r in read_table(source,group):
        ext=r.pop('external')
        wx=r.pop('account')
        # Keep identifier namespaces distinct. A supplied WeChat handle is only a warning signal.
        r.update(sid=secret(g,r['kind'],ext),weak=secret(g,'wechat',wx.casefold()))
        out.append(r)
    return out

def current(db,g,c):
    meta=c.get('directory')
    if not meta:return None
    hit=db.execute('select document from live_directory where gid=? and revision=?',(g,meta['revision'])).fetchone()
    if not hit:fail('成员目录版本缺失，已暂停匹配，请重新核对。')
    doc=json.loads(hit[0])
    if doc.get('summary')!=meta:fail('成员目录版本不一致，请重新核对。')
    return doc

def index(doc):
    mapped={};reasons={};labels={}
    for r in doc['rows']:
        if r['auto']:mapped[r['nick']]=r['label']
        else:reasons[r['nick']]=r['reason']
        if r['label'] and r['ref']:labels[r['label']]=r['ref']
    return dict(matched=mapped,blocked=reasons,refs=labels,revision=doc['summary']['revision'])

def public(doc,options=None):
    if not doc:return dict(summary=None,rows=[],options=options or [])
    return dict(summary=doc['summary'],rows=doc['rows'],options=options or [])

def existing(db,g,c,old):
    # Reserve all past roster labels, including before the first directory import.
    labels=set(c.get('roster','').splitlines())
    labels.update(old.get('people',{}))
    for r in db.execute("select distinct json_extract(cfg,'$.roster') from live_config_log where gid=?",(g,)):
        labels.update((r[0] or '').splitlines())
    labels.update(old.get('prior',[]))
    labels.update(x[0] for x in db.execute("select distinct member from live_review where gid=? and member<>''",(g,)))
    return {s for s in labels if s and len(s)<=80 and s not in _RESERVED}

def list_options(doc,prior):
    return [dict(label=q,nick=doc.get('people',{}).get(q,{}).get('nick','')) for q in sorted(prior)]

def possible(n,excluded):
    return n and n not in excluded and not any(p in n for p in ('@','…','...'))

def checked_choices(values,n):
    if not isinstance(values,dict) or len(values)>n:fail('请检查核对结果。')
    for k,v in values.items():
        if not isinstance(k,str) or not re.fullmatch('[1-9][0-9]{0,3}',k) or int(k)>n or not isinstance(v,str) or not v or len(v)>82:
            fail('核对行号已变化，未应用。')
    return values

def compare_nicks(previous,rows):
    """A difference in visible names says nothing about joins or departures."""
    before=Counter(r['nick'] for r in previous if r['nick'])
    after=Counter(r['nick'] for r in rows if r['nick'])
    added=sorted((after-before).elements())
    return dict(added=len(added),addedNames=added,missing=sorted((before-after).elements()),
                blank=len(rows)-sum(after.values()))

def propose_renewals(old,rows,source,admin,prior,occupied,used,names,nicks,same,changes,decisions):
    """Offer last active, unique, unconflicted links for human review only.
    An offer is never a ref, a directory match, an enrollment or a decision.
    A saved pending offer remains reviewable on that snapshot, not a later one.
    """
    if not old or old.get('admin')!=admin:return
    old_rows=old['rows']
    old_counts=Counter(x['nick'] for x in old_rows)
    people=old['people']
    known_names=Counter(p.get('name') for p in people.values() if p.get('name'))
    offered={}
    for earlier in old_rows:
        nick=earlier['nick']
        if not nick or old_counts[nick]!=1 or earlier['admin']:continue
        label=earlier['label'] if earlier['auto'] and earlier['ref'] else (
            earlier.get('renewLabel') if same else None)
        if label and label in prior and label not in used and label not in ('+','?'):
            offered[nick]=label
    for row,src in zip(rows,source):
        key=str(row['row'])
        nick=src['nick'];name=src['name']
        label=offered.get(nick)
        if (not label or key in changes or key in decisions or row['label'] or row['auto']
                or row['admin'] or src['sid'] or src['weak'] or nicks[nick]!=1):
            continue
        former=people.get(label)
        if (not former or former['nick']!=nick or occupied[nick]!={label}
                or nick in prior and nick!=label or label in nicks and label!=nick
                or names[nick]>(1 if name==nick else 0)
                or names[label]>(1 if name==label else 0)):
            continue
        known=former.get('name')
        if known and (known_names[known]>1 or names[known]>(1 if name==known else 0)):continue
        if name and (name!=(known or label) or names[name]!=1
                     or name in prior and name!=label or occupied[name]-{label}):continue
        row['renewLabel']=label
        row['reason']='昵称与上次一致，待确认是否同一人'

def prepare(db,g,serial,old_cfg,group,admin,req):
    """Pure preview is recomputed under BEGIN IMMEDIATE on save. The browser never supplies resolved IDs."""
    if not isinstance(req,dict):fail('请重新选择成员表。')
    old=current(db,g,old_cfg) or {}
    prior=existing(db,g,old_cfg,old)
    options=list_options(old,prior)
    using_saved=req.get('stored') is True
    if using_saved:
        if not old or any(k in req for k in ('text','format','base64')):fail('本群没有可核对的成员表。')
        source=[dict(r) for r in old['source']]
        fmt=old['format']
    else:
        source=encode_rows(g,req,group)
        fmt=req.get('format','paste')
    n=len(source)
    total=req.get('total',old.get('total') if using_saved else None)
    if total is not None and (type(total)!=int or not 1<=total<=999999):fail('请核对群标题人数。')
    decisions=checked_choices(req.get('decisions',{}),n)
    changes=checked_choices(req.get('changes',{}),n)
    same=source==old.get('source')
    if changes and not (same or using_saved):
        # Rows must still refer to the previewed file, never another stored table.
        if not req.get('sourceTag'):fail('请先预览再更正群昵称。')
    tag=digest(g,serial,source)
    if req.get('sourceTag') and req.get('sourceTag')!=tag:fail('来源已改变，请重新核对成员。')
    original=old.get('rows',[]) if same else []
    for k,s in changes.items():
        nick=field(s,source[int(k)-1]['line'])
        if not nick:fail('更正后的昵称不能为空。')
        source[int(k)-1]['nick']=nick
    prev=old.get('people',{})
    people={label:{**r,'nicks':list(r['nicks'])} for label,r in prev.items()}
    old_ids={m['sid']:label for label,m in people.items() if m.get('sid')}
    names=Counter(r['name'] for r in source if r['name'])
    nicks=Counter(r['nick'] for r in source if r['nick'])
    ids=Counter(r['sid'] for r in source if r['sid'])
    handles=Counter(r['weak'] for r in source if r['weak'])
    occupied=defaultdict(set);old_wx=defaultdict(set)
    for label,m in people.items():
        for k in m['nicks']:occupied[k].add(label)
        for key in m.get('accounts',[]):old_wx[key].add(label)
    for name in prior:
        if name not in people:occupied[name].add(name)
    for saved, in db.execute("select distinct json_extract(cfg,'$.aliases') from live_config_log where gid=?",(g,)):
        for line in (saved or '').splitlines():
            if '|' in line:
                nick,label=line.split('|',1)
                occupied[nick].add(label)
    excluded=_RESERVED|{admin,clean(group),'+','?'}
    reserved=prior|set(names)|set(nicks)|excluded
    # Simultaneous choices are checked as a batch, not "first row wins".
    claims=[]
    for i,r in enumerate(source,1):
        key=str(i)
        base=original[i-1] if original else {}
        sid=r['sid'];stable=old_ids.get(sid,'')
        choice=decisions.get(key,'')
        if choice and choice not in ('+','?') and choice not in prior:fail('只能关联本群已存在的名单成员。')
        if choice and choice not in ('?','+') and choice in excluded:fail('不能将管理员或占位名用作成员。')
        if choice=='+' and (stable or base.get('label')):fail('已有对应关系，不能再新建。')
        if choice not in ('+','?',''):
            if stable and stable!=choice or base.get('label') and base['label']!=choice:
                fail('已有对应关系不能转交其他人，请核实来源。')
            if sid and prev.get(choice,{}).get('sid') not in (None,'',sid):
                fail('与已登记的固定编号冲突，不能合并。')
        if choice and choice!='?' and ids[sid]>1:fail('同一编号出现多次，请更正来源后重新导入。')
        target=choice if choice else (base.get('label') or stable if ids[sid]<=1 else '')
        if target and target not in ('+','?'):claims.append(target)
    if len(set(claims))!=len(claims):fail('多行对应到同一人，整批未应用。')
    rows=[];used=set()
    for i,r in enumerate(source,1):
        key=str(i)
        name,nick,sid,weak=(r[t] for t in ('name','nick','sid','weak'))
        stable=old_ids.get(sid,'')
        previous=original[i-1] if original else {}
        choice=decisions.get(key,'')
        supplied=choice not in ('','?')
        prior_label=previous.get('label') or stable
        dup_id=ids[sid]>1
        if dup_id:prior_label=''
        role=bool(nick==admin)
        blockers=[]
        if dup_id:blockers.append('固定编号重复，请核对源表')
        if not nick:blockers.append('缺群昵称')
        elif nicks[nick]>1:blockers.append('群昵称重名，发言需逐条核实')
        elif role:blockers.append('管理员昵称，不自动登记')
        elif not possible(nick,excluded):blockers.append('昵称不完整或为占位名')
        if name and names[name]>1:blockers.append('名单姓名重名')
        if weak and handles[weak]>1:blockers.append('微信号重复')
        if name and name in prior and name!=prior_label:blockers.append('与已有名单同名')
        if not prior_label and (nick in prior or name in occupied):blockers.append('与原成员可能重名')
        claim=choice if supplied and choice!='+' else prior_label
        if nick and occupied[nick]-{claim}:blockers.append('群昵称有历史冲突，请用不同的群昵称')
        if prior_label and name and prev.get(prior_label,{}).get('name') not in (None,'',name):
            blockers.append('姓名已改变，请核实固定编号')
        if weak and old_wx[weak]-{prior_label}:blockers.append('微信号仅供核对')
        if not sid and not previous.get('label') and not role:
            blockers.append('只有微信号，缺固定编号' if weak else '缺固定编号')
        if same and previous and not supplied and key not in changes and old.get('admin')==admin and not decisions and not changes:
            # Exact re-import is a no-op, not a new inference from the nickname.
            rows.append(dict(previous))
            if previous['label']:used.add(previous['label'])
            continue
        known=bool(previous.get('label') and previous.get('approved'))
        verified=bool(supplied or known or key in changes and prior_label)
        if known or supplied or (key in changes and prior_label):
            # Identity confirmation does not fix an indistinguishable OCR sender.
            blockers=[s for s in blockers if s.startswith(('固定编号重复','缺群昵称','群昵称重名','管理员昵称','昵称不完整','群昵称有历史冲突'))]
        if choice=='?':
            blockers=['已暂缓匹配']
            prior_label=''
        batch=bool(not old and not prior and not sid and not weak and blockers==['缺固定编号'])
        target=''
        if choice!='?' and not dup_id:
            if supplied and choice!='+':target=choice
            elif prior_label:target=prior_label
            elif (supplied or not blockers or (role and sid and len(blockers)==1)):
                base=name or nick
                target=base
                if target in prior or target in used or target in excluded or names[base]>1 or nicks[base]>1:
                    k=1
                    while (target:=base[:67]+f' · {k}') in reserved or target in used:k+=1
        if target:
            if target in used:fail('同一个成员不可被两条记录认领。')
            used.add(target)
        # A conflicting row can suggest a known person, but it must not update
        # that person's trusted name, historical aliases, ID or contact signals.
        pending_link=bool(target and target in people and blockers)
        if target and not pending_link:
            p=people.setdefault(target,dict(sid='',name=name,nick=nick,nicks=[],accounts=[]))
            if sid:
                if p.get('sid') and p['sid']!=sid:fail('固定编号已被占用，不能覆盖。')
                p['sid']=sid
            if weak:p['accounts']=sorted(set(p.get('accounts',[]))|{weak})
            if name and (not p.get('name') or verified):p['name']=name
            p['nick']=nick
            if nick:p['nicks']=sorted(set(p['nicks'])|{nick})
        auto=bool(target and not blockers)
        reason='；'.join(dict.fromkeys(blockers))
        rows.append(dict(row=i,line=r['line'],name=name,nick=nick,label=target,ref=ref(g,target) if target and not pending_link else '',candidate=pending_link,
            auto=auto,reason=reason or ('人工核实' if verified else '固定编号匹配' if stable else '固定编号建档'),
            approved=verified,admin=role,locked=dup_id,canBatch=batch and not supplied,
            identifier={'student':'学号','employee':'工号','member':'成员编号'}.get(r['kind'],'') if sid else ('仅微信号' if weak else '无编号')))
    propose_renewals(old,rows,source,admin,prior,occupied,used,names,nicks,same,changes,decisions)
    # Completeness is never inferred from row count or message activity.
    summary=dict(rows=n,linked=sum(bool(a['ref']) for a in rows),auto=sum(a['auto'] for a in rows),
                 manual=sum(not a['auto'] and not (a['admin'] and a['reason']=='管理员昵称，不自动登记') for a in rows),
                 admins=sum(a['admin'] for a in rows),total=total,
                 countState='unknown' if total is None else 'equal' if n==total else 'mismatch',
                 previous=len(old.get('rows',[])),complete=False)
    rev=(old.get('summary') or {}).get('revision',0)
    document=dict(group=group,admin=admin,format=fmt,people=people,rows=rows,
                  prior=sorted(prior-set(people)),source=source,total=total)
    unchanged=bool(old and all(document[k]==old[k] for k in document if k!='format'))
    if unchanged:
        document=old
    else:
        summary['revision']=rev+1
        document['summary']=summary
    response=public(document,options)
    if old and not unchanged:
        response['comparison']=compare_nicks(old['rows'],document['rows'])
    response.update(sourceTag=tag,unchanged=unchanged,
                    digest=digest('directory-preview',g,serial,document))
    return document,response

def call(host,d,g):
    with host.db() as db:
        row=db.execute('select cfg,serial from live_groups where gid=?',(g,)).fetchone()
        if row and (d.get('gid')!=g or row['serial']!=d.get('serial')):fail('群或名单已变化，请刷新后重新导入。')
        if not row and d.get('gid'):fail('群已变化，请刷新。')
        cfg=json.loads(row['cfg']) if row else {}
        if d['action']=='directoryList':
            if not row:fail('请先保存本群。')
            doc=current(db,g,cfg)
            return public(doc,list_options(doc or {},existing(db,g,cfg,doc or {})))
        group=d.get('group','').strip()
        admin=clean(d.get('admin','')).lstrip('@')
        if not d.get('owner','').strip() or not group or not admin:fail('请先填写账号备注、群名和管理员昵称。')
        if d.get('gid') and d['gid']!=g:fail('群已切换，请重新导入。')
        return prepare(db,g,row['serial'] if row else 0,cfg,group,admin,d['directoryImport'])[1]

def save(db,g,serial,at,old_cfg,c,d):
    req=d.get('directoryImport')
    if req is None:
        if old_cfg.get('directory'):
            if c['admin']!=old_cfg['admin']:
                req={'stored':True}
            else:
                c['directory']=old_cfg['directory']
                return
        else:return
    doc,p=prepare(db,g,serial-1,old_cfg,c['group'],c['admin'],req)
    if 'directoryImport' in d and req.get('digest')!=p['digest']:
        fail('成员表、账号、管理员或核对结果已变更，请重新预览，未保存。')
    c['directory']=doc['summary']
    if not p['unchanged']:
        db.execute('insert into live_directory(gid,revision,serial,stamp,document) values(?,?,?,?,?)',
                   (g,doc['summary']['revision'],serial,at,dump(doc)))
