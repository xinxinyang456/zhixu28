"""No live clients: synthetic member window contract and in-memory file validation."""
import sys,io,zipfile,base64
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from checkin25 import *
from member_table import read
from member_window import collect
from unittest.mock import patch
from subprocess import CompletedProcess,TimeoutExpired
h=Live(Ledger(lab/'business').path,model,True,lambda:clock[0])
out=[]
def test(k,expected,fn):
    try:observed=fn()
    except SourceError as e:observed='拒绝';detail=str(e)
    except Exception as e:observed=type(e).__name__;detail=str(e)
    else:detail=''
    out.append(dict(name=k,expect=expected,actual=observed,ok=observed==expected,detail=detail))
    save('outcomes',out)
    print('PASS' if out[-1]['ok'] else 'FAIL',k)
def no(k,fn):test(k,'拒绝',fn)
def blob(b,fmt='csv'):return dict(format=fmt,base64=base64.b64encode(b).decode())
def table(x):return read(x,'虚构大群！')
def window(items,n=520):
    return collect('虚构大群！',lambda:(17,18),lambda key:dict(group='虚构大群！',count=n),lambda *args:items)
def plan(label='虚构大群！'):
    return {**config(label,'测试打卡',{}),'confirmed':False,'roster':''}
def preview(c,r):
    return h.handle(dict(c,action='directoryPreview',directoryImport=r))
def save_book(c,r):
    p=preview(c,r)
    return {**c,**h.handle(dict(c,action='save',directoryImport={**r,'digest':p['digest']}))}
def stats(p):return [p['summary'][k] for k in ('rows','auto','manual','admins')]+[sum(bool(x.get('canBatch')) for x in p['rows'])]
c=plan()
names=['小序']+[f'窗台{i:04}' for i in range(1,520)]
names[6]='温柔,小风'
names[7]='小"河"'
names[8]='组一;同学'
save('plan',dict(data=names,simulation=True,expected='520 行，1 个指定管理员昵称排除，519 个新昵称核实后生效，完整性未知；姓名冲突、旧名单与重复昵称不得自动合并。'))
no('offline-route-before-any-window',lambda:h.handle(dict(c,action='directoryRead',verified=True)))
test('520-window-to-quoted-csv',names,lambda:[x['nick'] for x in table(dict(text=window(names)['text']))])
for key,update in [('short',names[:-1]),('more',names+['多出']),('blank',names[1:]+[' \n ']),('invisible',names[1:]+['零\u200b宽']),('multi-line',names[1:]+['不\n明'])]:
    no('window-'+key,lambda:window(update))
def switch(heads,positions):
    calls=[]
    def check():
        try:collect('虚构大群！',lambda:next(positions),lambda k:next(heads),lambda *args:calls.append(1) or names)
        except SourceError:return len(calls)
        return -1
    return check()
good=dict(group='虚构大群！',count=520)
for i,(heads,handles,expected) in enumerate([
 ([],[None],0),([dict(good,group='虚构大群？')],[(17,18)],0),
 ([good],[(17,18),(17,19)],0),([good],[(17,18),(17,18),(99,18)],1),
 ([good,dict(good,count=519)],[(17,18)]*4,1),
 ([good,dict(good,group='其他群')],[(17,18)]*4,1),
 ([good,good],[(17,18)]*3+[(17,19)],1),
 ([dict(good,count=3001)],[(17,18)]*2,0)]):
    test('target-check-'+str(i),expected,lambda:switch(iter(heads),iter(handles)))
p=dict(text=window(names)['text'],total=520)
initial=preview(c,p)
test('520-first-confirmation',[520,0,519,1,519],lambda:stats(initial))
dups=dict(text=window(names[:-1]+[names[1]])['text'],total=520)
test('same-nick-not-batch',[520,0,519,1,517],lambda:stats(preview(c,dups)))
test('same-as-admin',[520,0,520,2,518],lambda:stats(preview(c,dict(text=window(names[:-1]+[names[0]])['text']))))
decisions={str(x['row']):'+' for x in initial['rows'] if x['canBatch']}
frozen={**p,'sourceTag':initial['sourceTag'],'decisions':decisions}
test('confirmation-is-explicit',[520,519,0,1,0],lambda:stats(preview(c,frozen)))
no('changed-file-decisions',lambda:preview(c,dict(frozen,text=dups['text'])))
c=save_book(c,frozen)
test('deferred-names-can-reopen',[520,519,0,1,0],lambda:stats(preview(c,dict(stored=True))))
test('new-nick-without-number-no-inference',False,lambda:preview(c,dict(p,text=p['text'].replace(names[-1],'换昵称')))['rows'][-1]['auto'])
test('max-3000',3000,lambda:len(table(dict(text='群昵称\n'+'\n'.join('N'+str(i) for i in range(3000))))))
no('3001-no-truncation',lambda:table(dict(text='群昵称\n'+'\n'.join('N'+str(i) for i in range(3001)))))
for enc in ['utf-8-sig','utf-16','gb18030']:
    test('CSV-'+enc,'00007',lambda:table(blob('姓名,群昵称,学号\n合成,学员,00007'.encode(enc)))[0]['external'])
test('TSV-sparse-IDs',['','','X'],lambda:[r['external'] for r in table(blob('群昵称\t学号\n甲\t\n乙\t\n丙\tX'.encode(),'tsv'))])
test('one-col-txt',2,lambda:len(table(blob('学员1\n学员2'.encode(),'txt'))))
test('excel-copy-tabs',['甲','乙'],lambda:[r['nick'] for r in table(dict(text='群昵称\t姓名\n甲\t名字1\n乙\t名字2'))])
for k,t in [
 ('wrong-group','群昵称,群名\n一一,别的群'),
 ('similar-group','群昵称,群名\n一一,虚构大群!'),
 ('unknown-column','群昵称,手机号\n老师,1123'),
 ('numeric-notation','群昵称,学号\n老师,2.3009E+15'),
 ('two-numbers','成员编号,群昵称,学号\n001,甲,001'),
 ('repeated-header','群昵称,姓名\n甲,乙\n群昵称,姓名'),
 ('malformed','姓名,学号\n"学员,0002'),('blank-nick','群昵称,学号\n学员1,001\n,002'),
 ('overflow','群昵称\n'+'甲'*81),('extra-field','群昵称\n甲,乙'),
 ('duplicate-fields','姓名,群昵称,昵称\n甲,甲,甲'),('ID-alone','微信号\nXX')]:
    no(k,lambda:table(dict(text=t)))
def workbook(t='s',extra='',line='',sheet='',flag=''):
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:
        z.writestr('xl/workbook.xml','<workbook xmlns:r="urn:test"><sheets><sheet r:id="i"/>'+sheet+'</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="i" Type="a/worksheet" Target="worksheets/test.xml" '+flag+'/></Relationships>')
        z.writestr('xl/sharedStrings.xml','<sst><si><t>群昵称</t></si><si><t>成员编号</t></si><si><r><t>新</t></r><r><t>星</t></r></si><si><t>001</t></si></sst>')
        z.writestr('xl/worksheets/test.xml','<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row><row r="3" '+line+'><c r="A3" t="s"><v>2</v></c><c r="B3" t="'+t+'">'+extra+'<v>3</v></c></row></sheetData></worksheet>')
    return blob(b.getvalue(),'xlsx')
test('shared-rich-strings',['新星','001',3],lambda:[table(workbook())[0][k] for k in ('nick','external','line')])
for k,x in [('formula',dict(extra='<f>4</f>')),('numeric-id',dict(t='n')),('extra-sheet',dict(sheet='<sheet r:id="x"/>')),('hidden-row',dict(line='hidden="1"')),('external',dict(flag='TargetMode="External"'))]:
    no('xlsx-'+k,lambda:table(workbook(**x)))
no('xlsx-corrupt',lambda:table(blob(b'x','xlsx')))
no('file-oversize',lambda:table(blob(b'0'*1800001)))
no('file-unknown',lambda:table(blob(b'x','xls')))
no('wrong-base64',lambda:table(dict(format='csv',base64='@@@')))
test('no-model',[],lambda:model.calls)
print(len(out),'tests',sum(not x['ok'] for x in out),'failures')
if any(not x['ok'] for x in out):sys.exit(1)
