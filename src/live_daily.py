"""Pure, local daily facts for one live snapshot. Never reclassify or edit a ticket."""
import re
import unicodedata

import live_inbox


def _headcount(c):
    # Only a saved group-title total cross-checked against the member table.
    # This is the current directory, not a historical membership timeline.
    directory=c.get('directory') or {}
    total=directory.get('total')
    if (type(total) is int and 1<=total<=999999 and directory.get('countState')=='equal'
            and directory.get('rows')==total):
        return total
    return None


def _attendance(c,report):
    # The snapshot already reconciles automatic marks and manual corrections.
    # Never infer a mark from a sender, an obsolete audit, or an inbox item.
    checked=set(report['checkins'])
    leave=set(report['leave'])
    roster={s.strip() for s in c['roster'].splitlines() if s.strip()}
    base=outside=rate=None
    if (roster and c['confirmed'] and c['taskday']==report['day'] and c['task']
            and c['task']==report['task'] and report['roster']==len(roster)):
        base=len(roster)
        outside=len((checked | leave)-roster)
        checked &= roster
        leave &= roster
        # A registration ratio. Leave does not count as a submission.
        rate=round(100*len(checked)/base,1)
    return dict(base=base,checked=len(checked),leave=len(leave),rate=rate,
                outside=outside,overlap=len(checked & leave),missing=None)


def _speaker(e,c):
    # A local display label, never a directory identity. Mention targets, quotes
    # and the member on a corrected registration do not establish authorship.
    label=(e.get('sender') or '').strip()
    name=unicodedata.normalize('NFKC',label)
    if (e['kind']=='self' or name in ('','本人','我','系统','群通知','微信团队','未知',
            '未知发送者','昵称待核','昵称未知',c['group'],c['admin'],e.get('admin'))
            or len(label)>80 or any(s in name for s in ('@','...','\n','\r'))):
        return ''
    return label


def _question(e,body,mention,check):
    if not body or e['kind'] not in ('text','quote','文字') or e.get('decision')=='忽略':
        return False
    if e.get('qaReview',{}).get('state')=='无需回复':
        return False
    if re.search(r'^\s*(?:>|\[引用|(?:引用|回复)[：:])',body,re.M):
        return False
    intents=e.get('intents',())
    if mention or '提问' in intents:
        return True
    if check or e.get('attendance') or e.get('mark') or any(i in live_inbox.MARKS for i in intents):
        return False
    # A manual queue can contain unclassified @ messages. A question needs
    # independent evidence in the utterance itself; never use a quoted line.
    utterance=re.sub(r'https?://\S+|[@＠]\S+', '',body,flags=re.I).strip()
    return bool(re.search(r'\w',utterance) and
                (utterance.rstrip('!！。').endswith(('?','？')) or
                 re.search(r'^(?:请问|如何|怎么|能否|是否|为什么).+|吗[。！!]?$',utterance)))


def _discussion(c,report,events):
    inbox=report['inbox']
    manual=set(inbox['manual'])
    checks=set(inbox['checks'])
    mentions=set(inbox['mention'])
    qa=manual | mentions | set(inbox['answered'])
    topics=[]
    attention=[]
    names=set()
    seen=set()
    count=0
    uncertain=bool(report['processing'])
    observed=False
    for e in events:
        eid=e['id']
        if e['mode'] not in ('新消息','档案补录') or e['time'][:10]!=report['day']:
            continue
        observed=True
        pending=eid in manual
        check=eid in checks
        if (pending or check) and len(attention)<3:
            label=_speaker(e,c)
            if label and label not in names:
                names.add(label)
                reason='待人工处理并核对登记' if pending and check else '待核对登记' if check else '待人工处理'
                attention.append(dict(label=label,reason=reason,id=eid))
        if eid not in qa:
            continue
        text=e['body'].strip()
        if len(text)>3500:
            uncertain=True
            continue
        body=live_inbox.prompt(text,e.get('admin','')) or text
        if not _question(e,body,eid in mentions,check):
            uncertain |= pending
            continue
        count+=1
        if len(topics)>=3:
            continue
        key=live_inbox.key(unicodedata.normalize('NFKC',body[:80]))
        if key and key not in seen:
            seen.add(key)
            topics.append(dict(title='提问摘录',text=body[:80],id=eid))
    return dict(questions=count if count or (observed and not uncertain) else None,
                topics=topics,attention=attention)


def describe(c,report,events):
    """Consume the full ordered snapshot rows, before search and pagination."""
    check=report.get('check') or {}
    state=None
    if type(check.get('ok')) is bool:
        state='核对成功' if check['ok'] else '核对失败'
    # live_checks retains just the most recent attempt per group/day. Gap events
    # have no measured duration. Neither source proves whole-day coverage.
    return dict(headcount=_headcount(c),coveragePct=None,gapMinutes=None,
                errorCount=None,checkState=state,**_attendance(c,report),
                **_discussion(c,report,events))
