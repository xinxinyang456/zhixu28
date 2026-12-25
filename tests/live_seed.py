"""Generate events only for an isolated live-window.cjs host with synthetic settings."""
import sys,os,json,sqlite3
from pathlib import Path
root=Path(os.environ['LAB_PROJECT']).resolve()
lab=Path(os.environ['LAB_HOME']).resolve()
assert lab==Path.cwd() and lab.parent==root/'lab' and sys.flags.isolated and not sys.flags.optimize
sys.path.insert(0,str(root/'src'))
import time
op=sys.argv[1]
if op in ('init','append'):
    file=lab/'mock.sqlite'
    assert file.exists()==(op=='append')
    cx=sqlite3.connect(file)
    names=['合成读书营','合成朝读营','合成晚读营','周小棠','林一禾','苏芮']
    with cx:
        if op=='init':
            cx.executescript("""create table chats(uid,name,terms,kind,n,last);
            create table messages(uid text,t integer,seq integer,sender text,body text);
            create index timeline on messages(uid,t,seq);""")
            for i,n in enumerate(names):
                stamp=int(time.time())-10-5*i
                cx.execute('insert into chats values(?,?,?,?,1,?)',(str(i),n,n,'群聊' if i<3 else '联系人',stamp))
                body=['群公告 今天的练习 21:00 截止。','朝读营开营','晚读营开营','@小序 这是私聊记录','假期安排收到了','读书笔记收到'][i]
                cx.execute('insert into messages values(?,?,?,?,?)',(str(i),stamp,1,'演练甲' if i<3 else n,body))
        else:cx.execute('insert into messages values(?,?,?,?,?)',('3',int(time.time()),2,names[3],'@小序 私聊更新仍然只读'))
    cx.close();sys.exit(0)
if op.startswith('empty-'):
    path=lab/'fresh'/'test-storage'/'sandbox'/'Zhixu'/'business.sqlite'
    assert path.resolve(strict=True)==path and not (lab/'fresh'/'empty-fixture.json').exists()
    from collector.core import Bridge
    from reader import query
    g,=query(path,'live')['groups']
    assert g['group']=='独立自习班'
    if op in ('empty-check25','empty-read25'):
        snap=query(path,'live',g['stream'])
        assert not snap['auto_send']
        with sqlite3.connect(path.as_uri()+'?mode=ro',uri=True) as con:
            con.row_factory=sqlite3.Row
            setting=con.execute("select * from live_groups where gid=?",(g['stream'],)).fetchone()
            cfg=json.loads(setting['cfg'])
            assert cfg['selfMember']=='帆帆' and cfg['admin']=='小序' and not cfg['enable']
            assert cfg['task']=='测试打卡' and cfg['confirmed'] and cfg['aliases']=='清泉|晴川'
            assert setting['serial']==snap['report']['serial']
            dbrows=con.execute('select * from live_events where gid=? order by rowid',(g['stream'],)).fetchall()
            assert len(dbrows)==snap['total']
        con.close()
        if op=='empty-read25':
            checked=[dict(id=x['eid'],sender=x['sender'],status=x['status'],result=json.loads(x['result'])) for x in dbrows if x['status']=='自动登记']
            assert sorted(x['result']['member'] for x in checked)==sorted(['晴川','帆帆','小林','小林'])
            assert sorted(x['id'] for x in checked)==sorted(x['id'] for x in snap['items'] if x.get('automatic'))
            print(json.dumps(dict(reader=snap,db=checked,path=str(path),serial=setting['serial']),ensure_ascii=False))
            sys.exit(0)
        b=Bridge(path.parent/'Collector'/g['stream'],{g['group']:[]},recover=False)
        b.config_serial=setting['serial']
        rows=[]
        def emit(n,s,k='text',q=''):
            rows.append(dict(sender=n,kind=k,content=s,quote=q,sig=('self' if k=='self' else 't',n,s)))
        emit('周小安','@小序 今天打卡')
        emit('清泉','@小序 写作打卡 阿波罗号','quote','小林：练习已交')
        emit('本人','打卡','self','清泉：今天记得复盘')
        emit('小林','知道了','quote','清泉：@小序 每日复盘')
        emit('未登记成员','复盘打卡')
        emit('小林','复盘打卡')
        emit('小林','复盘打卡')
        emit('小林','今天不打卡')
        emit('小林','打卡吗？')
        assert b.poll(g['group'],rows)==8
        assert b.poll(g['group'],rows)==0
        b.db.close()
        print(json.dumps(dict(gid=g['stream'],serial=setting['serial'],input=rows),ensure_ascii=False))
        sys.exit(0)
    b=Bridge(path.parent/'Collector'/g['stream'],{g['group']:[]},recover=False)
    rows=[]
    def add(n,s):rows.append(dict(sender=n,kind='text',content=s,sig=('t',n,s)))
    add('阿南','@小序 这是历史问题')
    if op=='empty-base':b.poll(g['group'],rows,initial=True)
    else:
        add('阿南','今天复习到第二课了')
        add('夏宁','@小序同学 明天见')
        # Real local OCR on an in-memory synthetic line. Sender and title are fixtures.
        from collector.wx_backend.visual_backend import ocr_image
        from PIL import Image,ImageDraw,ImageFont
        from collector.wx_backend import visual_backend as vis
        image=Image.new('RGB',(360,82),'white')
        ImageDraw.Draw(image).text((14,14),'@小序 今天打卡',font=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',33),fill='black')
        picstart=int(time.time()*1000)
        tokens=ocr_image(image)
        observed=' '.join(x['text'] for x in sorted(tokens,key=lambda t:t['x']))
        end=int(time.time()*1000)
        timing=dict(cropStarted=picstart,ocrDone=end,observed=observed)
        (Path(os.environ['LAB_LOG'])/'synthetic-crop.json').write_text(json.dumps(timing,ensure_ascii=False),'utf8')
        assert observed=='@小序 今天打卡',observed
        add('周小安',observed)
        b.poll(g['group'],rows)
        assert b.poll(g['group'],rows)==0
    print(int(time.time()*1000))
    b.db.close();sys.exit(0)
path=lab/'test-storage'/'sandbox'/'Zhixu'/'business.sqlite'
assert path.resolve(strict=True)==path
from collector.core import Bridge
from reader import query
g,=query(path,'live')['groups']
assert g['group']=='合成读书营' and g['account']=='本机微信'
sid=g['stream']
if sys.argv[1]=='verify-history':
    stats=query(path,'live',sid)
    assert stats['total']==9 and stats['report']['messages']==6 and stats['report']['supplemented']==1
    assert stats['report']['check']['ok'] and stats['report']['check']['kept']==1
    assert len([e for e in stats['items'] if e.get('archiveRef') and e['mode']=='档案补录'])==1
    assert not stats['auto_send']
    print(json.dumps(stats,ensure_ascii=False))
    sys.exit(0)
if sys.argv[1]=='verify':
    stats=query(path,'live',sid)
    assert stats['total']==8 and stats['report']['messages']==6 and stats['report']['checkins']==['阿文']
    assert len(stats['report']['unknown'])==1 and stats['report']['unknown'][0]['note']=='补写规则'
    assert len(stats['report']['manual'])==1 and not stats['auto_send']
    assert not list((path.parent/'Collector'/sid/'commands').glob('*'))
    print(json.dumps(stats,ensure_ascii=False))
    sys.exit(0)
b=Bridge(path.parent/'Collector'/sid,{'合成读书营':[]},recover=False)
rows=[]
def add(sender,txt):
    rows.append(dict(sender=sender,kind='text',content=txt,sig=('t',sender,txt)))
add('小北','@小序 旧的打卡')
b.poll(g['group'],rows,initial=True)
for n,t in [('小北','今天辛苦了'),('小北','@小序同学 你好'),('阿文','@小序 今天打卡'),('小北','@小序 我今天请假'),('小北','@小序 今天的截止时间是几点？'),('小北','@小序 是否可以退费？')]:add(n,t)
assert b.poll(g['group'],rows)==6
assert b.poll(g['group'],rows)==0
b.db.close()
