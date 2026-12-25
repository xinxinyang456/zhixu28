"""No real source or clipboard. Run with tests/portable.ps1 unit -WeChat."""
import os,sys,json,sqlite3
from pathlib import Path
from unittest.mock import patch
root=Path(os.environ["LAB_PROJECT"])
lab=Path(os.environ["LAB_HOME"])
assert lab.resolve()==Path.cwd() and lab.parent==root/'lab' and sys.flags.isolated and not sys.flags.optimize
sys.path.insert(0,str(root/'src'))
import wx_import as wi,local_chats as lc
def denied(fn,part):
    try:fn()
    except wi.SourceError as e:
        assert part in str(e),str(e)
    else:raise AssertionError('unexpected success')
def hook(event,args):
    if event.startswith('socket.'):raise RuntimeError(event)
sys.addaudithook(hook)
base=lab/'test-storage'/'WeChat'
with patch.object(lc,'background',lambda f:None),patch.object(lc,'candidates',side_effect=AssertionError):
    w=lc.WeChat(base,lab/'synthetic-empty.json')
    def call(route,**kw):return w.call(route,dict(key=w.key,**kw))
    src=base/'samples';src.mkdir()
    (src/'SHA256.json').write_text('{}')
    (src/'source.json').write_text('{}')
    (src/'群聊未完成.json').write_text('{}')
    old=src/'archive.sqlite'
    con=sqlite3.connect(old)
    with con:con.executescript("""CREATE TABLE chats(uid,name,kind,terms);
    CREATE TABLE messages(uid,t,seq,sender,body);
    INSERT INTO chats VALUES ('t','合成档案','群聊','');
    INSERT INTO messages VALUES ('t',1928000000,1,'甲','虚构消息');""")
    con.close()
    before=old.read_bytes()
    result=call('findLocal')
    assert {c['title'] for c in result['choices']}=={'archive.sqlite','群聊未完成.json'},result
    token=next(c['token'] for c in result['choices'] if c['title']=='archive.sqlite')
    denied(lambda:call('useLocal',token='bad'),'候选位置')
    assert call('useLocal',token=token)['items'][0]['name']=='合成档案'
    denied(lambda:w.load(src/'SHA256.json',True),'校验清单')
    assert w.path==old and old.read_bytes()==before
    print('PASS explicit local search, bad handle and manifest rejection, SQLite read without overwrite')
    msg='甲 2031年2月3日 10:30:00\n第一条\n第二行\n乙 2031-02-03 10:35\n虚构问题？'
    req=dict(name='合成群',text=msg)
    rows=wi.parse(req)
    assert len(rows)==2 and rows[0]['content']=='第一条\n第二行'
    denied(lambda:wi.parse(dict(text='甲 10:32\n正文')),'日期')
    denied(lambda:wi.parse(dict(text='甲 2031-02-30 10:32\n正文')),'核对日期')
    assert wi.parse(dict(text='甲 10:32\n正文',day='2031-02-03'))[0]['manual_time']
    assert len(wi.parse(dict(text='甲：你好\n乙：再见',day='2031-02-03',time='10:00')))==2
    assert wi.parse(dict(text='正文',day='2031-02-03',time='10:00',sender='小甲'))[0]['manual_time']
    assert wi.parse(dict(text='2031-02-03 11:22:33 甲\n摘录'))[0]['sender']=='甲'
    print('PASS multiline text, explicit times, missing time refusal, manual supplements and invalid date')
    plan=call('pastePreview',**req)
    assert not w.pasted.exists()
    denied(lambda:call('pasteSave',name='错群',text=msg,proof=plan['proof']),'重新预览')
    assert not w.pasted.exists()
    saved=call('pasteSave',**req,proof=plan['proof'])
    assert saved['added']==2 and w.rows[saved['cid']]['count']==2 and w.prior["file"]==str(old)
    gid=call('pasteGroups')['groups'][0]['gid']
    denied(lambda:call('pastePreview',**req),'名称已存在')
    again=dict(gid=gid,text=msg)
    assert call('pastePreview',**again)['added']==0
    b=dict(name='第二群',text=msg)
    late=call('pastePreview',**again)['proof']
    call('pasteSave',**b,proof=call('pastePreview',**b)['proof'])
    denied(lambda:call('pasteSave',**again,proof=late),'重新预览')
    assert len(w.rows)==2 and old.read_bytes()==before
    print('PASS preview-only, stale proof refusal, group isolation, duplicate batch and previous file retained')
    w2=lc.WeChat(base)
    assert w2.path==w.pasted and w2.rows==w.rows and w2.snapshot()['canReturn']
    w2.call('priorSource',{'key':w2.key})
    assert w2.path==old and len(w2.rows)==1 and old.read_bytes()==before
    w2.call('pasteOpen',{'key':w2.key})
    assert w2.path==w.pasted and w2.rows==w.rows
    print('PASS restart via saved path, previous archive and paste archive switch')
    broken=base/'broken.json';broken.write_text('{"chats":')
    denied(lambda:wi.plan(broken,req),'保留原文件')
    assert broken.read_text()=='{"chats":'
    print('PASS corrupted store refused and preserved')
