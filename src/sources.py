"""Only read local, selected group archives. All SQLite input connections are read-only."""
from pathlib import Path
import os,json,sqlite3,hashlib,zipfile
from contextlib import contextmanager
from xml.etree import ElementTree as ET
from datetime import datetime,timezone,timedelta
import packets as p

ZONE=timezone(timedelta(hours=8))
def iso(ms):return datetime.fromtimestamp(ms/1000,ZONE).isoformat(timespec='milliseconds')

@contextmanager
def readonly(path):
    with_path=Path(path).resolve()
    db=sqlite3.connect(with_path.as_uri()+'?mode=ro',uri=True,timeout=4)
    try:
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        yield db
    finally:db.close()

def configured(home,config):
    base=home/'Manager'
    fx=home/'Feishu-v5'
    if not (fx/'organizations.json').is_file():fx=base/'Feishu'
    if (fx/'organizations.json').exists():
        c=json.loads((fx/'organizations.json').read_text('utf-8-sig'))
        key=c.get('active')
        account=c['orgs'].get(key,{})
        if key and not account.get('hidden') and len(key)==32 and all(x in '0123456789abcdef' for x in key):
            path=fx/key/'cache'/'feishu-cache.sqlite3'
            for cid in dict.fromkeys(account.get('watch',[])):
                yield ('飞书',key,cid,path)
    win=base/'Window'/'visible.sqlite3'
    if win.is_file() and config.get('window',True):
        with readonly(win) as db:ids=[r[0] for r in db.execute("SELECT cid FROM rooms")]
        for cid in ids:yield ('微信窗口识别','local',cid,win)

def read_source(source):
    kind,profile,cid,path=source
    with readonly(path) as db:
        if kind=='飞书':
            row=db.execute('SELECT * FROM chats WHERE cid=? AND kind="group" AND listed=1',(cid,)).fetchone()
            if not row:raise ValueError('当前身份下不可见')
            if not row['checkpoint'] or db.execute('SELECT 1 FROM jobs WHERE cid=? LIMIT 1',(cid,)).fetchone():
                raise ValueError('本轮分页尚未完成')
            blocked=db.execute("SELECT count(*) FROM topics WHERE cid=? AND blocked=1",(cid,)).fetchone()[0]
            records=[]
            for mid, payload in db.execute('SELECT mid,payload FROM messages WHERE cid=? ORDER BY ts,mid',(cid,)):
                r=json.loads(payload)
                # The local producer writes the same opaque string in both places.
                # Reject the whole snapshot before an invalid ID can enter outbox.
                if not isinstance(r,dict) or not isinstance(mid,str) or not mid.strip() or r.get('id')!=mid:
                    raise ValueError('本地缓存消息编号缺失或不一致')
                records.append(r)
            return row['name'],records,dict(同步至=iso(row['checkpoint']*1000),受限话题=blocked,范围='授权可见群消息')
        if kind=='微信窗口识别':
            row=db.execute('SELECT * FROM rooms WHERE cid=?',(cid,)).fetchone()
            if not row:raise ValueError('窗口会话不存在')
            items=[dict(id='visible-'+str(r['seq']),ts=r['ts'],sender=r['sender'],text=r['body'],type='识别文字',score=r['confidence'])
                   for r in db.execute('SELECT * FROM records WHERE cid=? ORDER BY seq',(cid,))]
            return row['name'],items,dict(可能断档次数=row['gaps'],范围='仅窗口内可识别的文字，采集时间不代表发言时间')
        row=db.execute("SELECT name FROM chats WHERE uid=? AND kind='群聊'",(cid,)).fetchone()
        if not row:raise ValueError('不在群聊范围内')
        items=[]
        for r in db.execute("SELECT rowid rid,t,seq,sender,body FROM messages WHERE uid=? ORDER BY t,seq,rowid",(cid,)):
            text=r['body'] or ''
            typ='文字'
            if text.startswith(('[系统消息]','[系统]','[拍一拍]')) or (text.startswith('[分享]') and '拍了拍' in text):typ='系统'
            elif text.startswith('[图片]'):typ='图片'
            elif text.startswith('[文件]'):typ='文档'
            items.append(dict(id='snapshot-'+str(r['rid']),ts=r['t'],sender=r['sender'],text=text,type=typ))
        return row['name'],items,dict(范围='所选明文档案快照，行号仅在此档案内有效')

def cached_text(path,cid,mid,key):
    code=hashlib.sha256((cid+'/'+mid+'/'+key).encode()).hexdigest()[:24]
    base=path.parent.parent/'飞书附件'
    folder=base/code
    if not folder.is_dir() or folder.resolve().parent!=base.resolve():return ''
    for doc in folder.iterdir():
        if not doc.is_file() or doc.is_symlink() or doc.stat().st_size>16000000:continue
        try:
            if doc.suffix.lower()=='.docx':
                with zipfile.ZipFile(doc) as blob:
                    xml=blob.getinfo('word/document.xml')
                    if xml.file_size>10000000:continue
                    raw=blob.read(xml)
                if b'<!DOCTYPE' in raw.upper() or b'<!ENTITY' in raw.upper():continue
                root=ET.fromstring(raw)
                ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
                return '\n'.join(''.join(t.text or '' for t in par.iter(ns+'t')) for par in root.iter(ns+'p')).strip()
            if doc.suffix.lower() in ('.md','.txt','.csv') and doc.stat().st_size<2000000:
                return doc.read_text('utf-8-sig')
        except (OSError,ValueError,UnicodeError,KeyError,ET.ParseError,RuntimeError,zipfile.BadZipFile):pass
    return ''

def material(a):
    out={k:a[k] for k in ('类型','文件名','已读取','正文','原因','原作者','原时间','原消息引用') if k in a}
    out.update(类型=str(a.get('类型') or '未知'),已读取=bool(a.get('已读取')),正文=str(a.get('正文') or ''),
               原因=str(a.get('原因') or ('' if a.get('已读取') else '没有取得可解析正文')))
    if a.get('附件'):out['附件']=[material(x) for x in a['附件']]
    return out

TYPES={'文字':'text','图片':'image','富文本':'post','文档':'file','合并转发':'merge_forward','系统':'system','拍一拍':'system',
       '语音':'audio','视频':'media','卡片':'interactive','撤回':'deleted','识别文字':'ocr'}
def convert(info,name,records,config):
    kind,profile,cid,path=info
    msgs=[]
    for r in records:
        mid=str(r['id'])
        ms=int(r.get('ts_ms') or r['ts']*1000)
        typ=TYPES.get(r.get('type'),{'文件':'file','聊天记录':'merge_forward','系统消息':'system'}.get(r.get('type'),r.get('type') or 'unknown'))
        deleted=bool(r.get('deleted'))
        uid=r.get('sender_id') or None
        who=r.get('sender_type')
        role=config.get('members',{}).get(uid) if uid and who not in ('app','bot') else None
        files=[]
        if not deleted:
            for a in r.get('attachments') or []:
                item=material(a)
                key=a.get('资源引用')
                if kind=='飞书' and key and item['类型'] in ('文件','文档','图片'):
                    text=cached_text(path,cid,mid,key)
                    if text:
                        item.update(正文=text[:80000],已读取=len(text)<=80000,原因='' if len(text)<=80000 else '正文截断',提取方式='已缓存文件的文字层')
                    elif not item['已读取']:
                        from materials import extract
                        item.update(extract(path,cid,mid,key))
                files.append(item)
            if not files and typ in ('file','image'):files.append(material({'类型':r.get('type')}))
        m=dict(平台=kind,群ID=cid,群=name,成员=role,平台成员ID=uid,昵称=r.get('sender') or None,原消息引用=mid,
            时间=iso(ms),原时间戳=ms,更新时间=iso(int(r.get('updated') or ms)),消息类型=typ,发送者类型=who,
            回复引用=r.get('reply') or None,根引用=r.get('root_id') or None,话题=r.get('thread_id') or None,
            提及=r.get('mentions'),撤回=deleted,文字='' if deleted else str(r.get('text') or ''),附件=files,
            时间依据='采集时间' if kind=='微信窗口识别' else '来源记录时间')
        if r.get("pasted"):m["时间依据"]="手动粘贴 · "+("含手填时间" if r.get("manual_time") else "原文标注")
        if r.get('score') is not None:m['识别置信度']=r['score']
        msgs.append(m)
    bound=p.bind(msgs,config)
    for m in bound:
        if kind=='微信窗口识别':m['待核验'].append('OCR 文字及发言人需核对')
        if str(m.get("时间依据","")).startswith("手动粘贴"):m["待核验"].append("粘贴摘录，发言人及时间需核对")
        if kind=='微信档案':m['待核验'].append('档案快照，缺少实时性证明')
    return bound
