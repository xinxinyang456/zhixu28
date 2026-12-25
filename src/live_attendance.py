"""Local check-ins for the confirmed task of the day. No credentials or transports."""
import re
import unicodedata
from source_error import SourceError

def task_phrases(title):
    """Examples for the UI, not a whitelist of permitted topics."""
    title=clean(title)
    if not title:return ()
    examples=['打卡']
    if re.fullmatch(r'[\w\-\u3400-\u9fff]{1,32}',title):
        base=title.removeprefix('每日').removesuffix('打卡')
        if base.endswith('复盘'):examples.append('每日'+base)
        if base and not base.endswith('打卡') and not base.startswith('每日'):
            examples.extend([base+'打卡','每日'+base+'打卡'])
        if not base:examples.append('每日打卡')
    return tuple(t for t in dict.fromkeys(examples) if t.endswith('复盘') or declaration(t))

_RESERVED={'','本人','我','未知','系统','群通知','微信团队','未知发送者','昵称待核','昵称未知'}
def clean(value):
    return unicodedata.normalize('NFKC',value or '').strip()

def bindings(c,d,names):
    """User decisions only. A roster of size one is NOT a self binding."""
    member=d.get('selfMember','')
    raw=d.get('aliases','')
    if not isinstance(member,str) or not isinstance(raw,str) or len(raw)>120000:
        raise SourceError('请检查本人身份与群昵称对应表。')
    member=clean(member)
    excluded=_RESERVED|{c['admin'],clean(c['group'])}
    if member and (member not in names or member in excluded):
        raise SourceError('本人须选择应交名单内的实际成员，不能填写被提及的管理员或占位名。')
    table={}
    for line in raw.splitlines():
        if not line.strip():continue
        pair=[clean(x) for x in line.split('|')]
        if len(pair)!=2:raise SourceError('昵称对应每行填一对，用 | 分隔群昵称与名单姓名。')
        nick,target=pair
        if (nick in excluded or nick in names or target in excluded or target not in names
              or len(nick)>80 or '\x00' in nick or nick in table or target in table.values()
              or target==member or any(ch in nick for ch in ('@','…','...'))):
            raise SourceError('昵称对应冲突。请使用唯一群昵称和在册姓名，避免同名、截断或与管理员及本人重复。')
        table[nick]=target
    c['selfMember']=member
    c['aliases']='\n'.join(k+'|'+v for k,v in table.items())

def eligible(name,c):
    return name not in _RESERVED|{clean(c['group']),c['admin']} and c['roster'].splitlines().count(name)==1

def identity(c,sender,mine):
    """The mentioned account never supplies the sender. No fuzzy matching."""
    name=clean(sender)
    excluded=_RESERVED|{clean(c['group']),c['admin']}
    if mine:
        member=c.get('selfMember','')
        if not member:return '','未绑定本人，请在群设置的任务名单中选择本人对应的成员。'
        via='本人绑定'
    else:
        if name in excluded or any(x in name for x in ('…','...','@')):
            return '','发送者不可确认，请核实发言者。'
        if c.get('directory'):
            # OCR carries no stable account ID. Never fall back to a roster label,
            # stale alias or text when the active directory cannot prove a match.
            idx=c.get('_directory') or {}
            member=idx.get('matched',{}).get(name)
            if not member:
                return '',idx.get('blocked',{}).get(name) or '群昵称未匹配当前成员表，请核实改名或补录。'
            via='成员目录'
        else:
            table=dict(line.split('|',1) for line in c.get('aliases','').splitlines() if '|' in line)
            if name in table.values():return '','该成员已绑定其他群昵称，不能同时按同名归属，请核实发送者。'
            via='昵称对应' if name in table else '名单同名'
            member=table.get(name,name)
        if member==c.get('selfMember'):return '','左侧发言人与本人绑定冲突，请核实。'
    if not eligible(member,c):
        return '','未唯一对应到名单成员，请核对群昵称和姓名。'
    return member,via

# Look for a declaration at the beginning of the author's own message.
# The subject is a short label, not a keyword from a task dictionary.
_TOPIC=re.compile(r'[\w ·+\-]{0,32}')
_QUESTION=re.compile(r'[?？]|[吗么嘛呢](?:$|[!。,.~])|请问|是否|怎么|如何|什么|能否|几[点时次]|哪[里天个儿]|何时|谁|要不要|可不可以|能不能|算不算')
# Scope these to the speaker's action. A work title in the attached note
# can itself contain words like 没有. A single 代 inside 现代诗 is not a proxy.
_NOT_DONE=re.compile(r'不|没|未|别|无[需法]|撤[回销]|取消|失败|忘|漏|请假|作废')
_NOT_NOW=re.compile(r'明[天日早晚]|[昨前]天|稍后|等会|晚[点些]|准备|计划|打算|待会|再$')
_REQUEST=re.compile(r'^(?:帮|替|叫|让|他|她)|(?:我|今天)?[要想]$|请|提醒|建议|通知|大家|各位|记得|要求|需要|必须|应该|如果|禁止|催')
_PROXY=re.compile(r'(?:^|我)代(?:$|[人你我他她]|同[学事桌]|朋友|组员|成员|家人|小.|阿.)')
_DISCUSSION=re.compile(r'示例|举例|教程|规则|统计|这里|那[里儿]|是$')
# A payload needs an actual word break, punctuation, or a completion suffix.
# "打卡时间" and "打卡群" therefore cannot be read as a declaration + title.
_BOUNDARY=re.compile(r'[\s\u200b,:;、。.!~#\-+|(/《【「“✅✔☑👍🎉💪]|(?:已?完成|成功|完毕|了|啦|咯|第\d+天)(?:$|[\s,。!.~])')
_WITHDRAWAL=re.compile(r'^(?:还|并|暂|其实|今天)?(?:没有?|未|不|失败|取消|作废|撤[回销]|忘[记了]|请假|别算)|(?:没|未|无法|不能).{0,4}(?:交|完成|提交|成功|登记)|提交失败')

def declaration(phrase):
    topic,marker,note=phrase.partition('打卡')
    if not marker or marker in note:return False
    topic=topic.strip().strip('#').strip()
    if not _TOPIC.fullmatch(topic):return False
    name=re.sub(r'\s+','',topic)
    if any(cue.search(name) for cue in (_NOT_DONE,_NOT_NOW,_REQUEST,_PROXY,_DISCUSSION)):return False
    if _QUESTION.search(re.sub(r'[\s\u200b]+','',phrase)):return False
    if not note:return True
    if not _BOUNDARY.match(note):return False
    detail=re.sub(r'[\s\u200b]+','',note).lstrip(',:;、。.!~#-+|(')
    if _WITHDRAWAL.search(detail) or _DISCUSSION.match(detail) or _REQUEST.match(detail):return False
    return True

def command(body,admin,forms):
    """A message addressed elsewhere cannot fall back to an unaddressed check-in."""
    s=clean(body)
    if not s or len(s)>3500:return None
    trigger='plain'
    if '@' in s:
        at='@'+admin
        if not admin or s.count('@')!=1 or not s.startswith(at):return None
        rest=s[len(at):]
        sep=re.match(r'[\s,:、\u200b]+',rest)
        if not sep:
            glued=rest.rstrip('。!.').strip()
            if glued in forms or glued=='打卡':return glued,'ambiguous'
            return None
        s=rest[sep.end():]
        trigger='mention'
    phrase=s.rstrip('。!.').strip()
    # Keep the explicit @ + 每日复盘 shortcut for the corresponding task.
    legacy=trigger=='mention' and phrase in forms and phrase.endswith('复盘')
    if legacy or declaration(phrase):return phrase,trigger
    return None

def local_record(e,c,day,serial,settings_at,stamp):
    if e.get('kind') not in ('text','quote','self') or e.get('possible_echo'):return None
    if not c['task']:return None
    forms=task_phrases(c['task'])
    parsed=command(e.get('text'),c['admin'],forms)
    if parsed is None:return None
    phrase,trigger=parsed
    who,via=identity(c,e.get('sender'),e.get('kind')=='self')
    audit=dict(phrase=phrase,task=c['task'],day=day,serial=serial,
               identity=via if who else '',member=who,exactMention=trigger=='mention',trigger=trigger)
    reason=''
    if trigger=='ambiguous':reason='@ 后的昵称边界不清，未按相近昵称登记。'
    elif e.get('capture_schema')!=25 or e.get('config_serial',serial)!=serial or stamp<settings_at:
        reason='采集时的群设置无法核对，请核实发送者和当时任务。'
        audit.update(member='',identity='')
    elif e.get('read_status')!='ocr_unverified' or e.get('attachments'):
        reason='原消息不完整，请核实。'
    elif not c['confirmed'] or not c['roster'] or not c['task']:
        reason='当前任务或名单尚未确认。'
    elif c['taskday']!=day:reason='消息采集日期与任务日期不一致。'
    elif not who:reason=via
    if c.get('directory'):
        audit['directoryVersion']=c['directory']['revision']
        if audit['member']:
            audit['memberRef']=c.get('_directory',{}).get('refs',{}).get(who,'')
    if reason:
        audit['outcome']='核对'
        return dict(intents=['打卡'],attendance=audit,reason=reason)
    audit['outcome']='登记'
    return dict(intents=['打卡'],attendance=audit,mark='打卡',member=who,automatic=True,
                reason='按打卡声明和'+via+'登记到当天任务，可人工更正。')
