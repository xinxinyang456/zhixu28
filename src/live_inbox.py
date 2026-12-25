"""Read-only routing of live events. QA and member registration are independent.
No transport, credentials, or model calls. Display names never determine authorship.
"""
import re
import live_attendance

MARKS=('打卡','请假','汇报')
QUEUES=('mention','manual','answered','checks')
_DONE=('已处理','无需回复')

def prompt(body,admin):
    """Strip only an explicit leading addressee. Preserve digits and meaningful punctuation."""
    if not admin:return ''
    m=re.fullmatch(r'\s*[@＠]'+re.escape(admin)+r'[\s,，:：、\u200b]+([^@＠]+)',body)
    return m[1].strip() if m else ''

def key(s):
    return re.sub('[?？]$','',s.strip()).rstrip()

def exact(body,admin,refs):
    """Only verbatim approved FAQ entries. Announcements need scope/date verification."""
    target=key(prompt(body,admin))
    if not target:return None,False
    hits=[f for f in refs if not f[0].startswith('告') and key(f[1])==target]
    if not hits:return None,False
    if len({s[2] for s in hits})!=1:return None,True
    return hits[0],False

def suggested_record(body,admin):
    """Conservative queue hint for old/no-model @ messages. Never creates a mark."""
    phrase=prompt(body,admin)
    if not phrase or re.search(r'[?？]',phrase):return ''
    if live_attendance.command(phrase,admin,()):return '打卡'
    m=re.fullmatch(r'(?:我)?(?:今天|今日|明天)?(?:想|要|申请)?(请假|请个假|汇报|汇报进度)(?:半天|一天|一晚|[0-9]+天)?[。！!]*',phrase)
    if m:return '请假' if m[1].startswith('请') else '汇报'
    return ''

def draft_floor(db,gid,serial):
    """Only an unbroken suffix of recorded daily-only saves preserves existing drafts.
    Older read-only databases have no proof, so they retain strict serial equality.
    """
    if serial<=1 or not db.execute(
            "select 1 from sqlite_master where type='table' and name='live_daily_changes'").fetchone():
        return serial
    floor=serial
    for (n,) in db.execute("""select d.serial from live_daily_changes d
            join live_config_log a on a.gid=d.gid and a.serial=d.serial-1
            join live_config_log b on b.gid=d.gid and b.serial=d.serial
            where d.gid=? and d.serial between 2 and ? order by d.serial desc""",(gid,serial)):
        if n!=floor:break
        floor-=1
    return floor

def stale(v,serial,version,floor=None):
    if not v.get('draft'):return False
    cfg=v.get('cfg')
    if floor is None:floor=serial
    return type(cfg) is not int or not floor<=cfg<=serial or v.get('faqVersion')!=version

def locate(v,serial,version,floor=None):
    """Derive from the same event, group and reviewed-library revision as the view.
    Keep the old aggregate 'manual' intact. A mixed event can separately need a
    registration and a reply. No backfill or mutation of retained events.
    """
    if v['mode'] not in ('新消息','档案补录') or v['status'] in ('仅归档','处理中','待识别'):
        return '',False
    intents=v.get('intents',())
    review=v.get('qaReview',{})
    question=bool(v.get('draft') or '提问' in intents or review)
    registration=bool(v.get('attendance') or v.get('mark') or any(i in MARKS for i in intents))
    if not question and not registration and v.get('missing'):
        registration=bool(suggested_record(v['body'],v.get('admin','')))
    decision=v.get('decision')
    checks=registration and not v.get('mark') and not v.get('registrationDismissed') and decision not in ('已处理','忽略')
    if not question:
        if registration or not (v.get('missing') or v['status']=='待人工'):return '',checks
        # Unclassified inbound @ (including incomplete capture) needs a human,
        # but is not a verified knowledge gap merely because it entered this queue.
    if review.get('state') in _DONE or (not review and decision in ('已处理','忽略')):
        return 'answered',checks
    if review or decision=='待人工' or v['status']=='待人工' or stale(v,serial,version,floor):
        return 'manual',checks
    if v.get('draft'):return 'mention',checks
    return 'manual',checks

def routing_note(v,serial,version,floor=None):
    if stale(v,serial,version,floor):return '题库或群设置已变化，旧拟答已停用。'
    if v.get('qaReview',{}).get('reason'):return v['qaReview']['reason']
    if v.get('reason'):return v['reason']
    return '缺少可靠答案，请核对原消息。'
