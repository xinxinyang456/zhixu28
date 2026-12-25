"""Parse a user-selected table in memory. Never open user paths or fetch resources."""
import base64
import csv
import io
import posixpath
import re
import unicodedata
import zipfile
from xml.etree import ElementTree as ET
from source_error import SourceError

MAX_ROWS = 3000
MAX_BYTES = 1_800_000
SHEET_BYTES = 14_000_000
HEADERS = {
    'name': ('姓名','名单姓名','真实姓名','成员姓名','名称','姓名/备注','name','full_name'),
    'nick': ('群昵称','昵称','群名片','我在群里的昵称','成员昵称','微信群昵称','在群里的昵称','nickname','nick','display_name'),
    'member': ('成员编号','成员id','用户id','固定编号','成员唯一编号','member_id','memberid','member_no'),
    'student': ('学号','学员编号','学员id','student_id'),
    'employee': ('工号','员工编号','employee_id'),
    'account': ('微信号','wechat','wechat_id','微信id','wxid','微信账号'),
    'group': ('群名称','群聊名称','群名','所在群','group'),
    'num': ('序号','序','编号顺序','no.','#'),
}
ALIASES={name:key for key,opts in HEADERS.items() for name in opts}
TYPES=('member','student','employee')
def fail(message):
    raise SourceError(message)
def control(x):
    return any(unicodedata.category(c) in ('Cc','Cs') or c in '\u200b\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069\ufeff' for c in x)
def clean(value):
    return unicodedata.normalize('NFKC',value or '').strip()
def field(value,idx,exact=False):
    s=value.strip() if exact else clean(value)
    if len(s)>80 or control(s):
        fail(f'第 {idx} 行含异常字符、换行或单元格超过 80 字，请修正后整表重导。')
    return s

def xml(archive,path):
    data=archive.read(path)
    # Only simple UTF-8 OOXML, no DTD, custom entities, XInclude or external resources.
    if b'\0' in data or b'<!' in data or data[:4].startswith((b'\xff\xfe',b'\xfe\xff')):
        fail('工作簿含不支持的 XML，请另存为纯值 CSV。')
    return ET.fromstring(data.decode('utf-8-sig'))

def xtext(node):
    return ''.join(x.text or '' for x in node.findall('./{*}t')+node.findall('./{*}r/{*}t'))

def xlsx(buf):
    with zipfile.ZipFile(io.BytesIO(buf)) as z:
        infos=z.infolist()
        if len(infos)>256 or sum(m.file_size for m in infos)>SHEET_BYTES or len(set(z.namelist()))!=len(infos):
            fail('工作簿过大或有重名内部文件，请仅保留名单或另存为 CSV。')
        if any(m.flag_bits&1 or 'vbaproject' in m.filename.lower() or '/externallinks/' in m.filename.lower() for m in infos):
            fail('不读取加密、宏或外部链接工作簿，请提供纯值表格。')
        sheets=xml(z,'xl/workbook.xml').findall('./{*}sheets/{*}sheet')
        if len(sheets)!=1 or sheets[0].get('state','visible')!='visible':
            fail('请仅保留一张可见的成员表，避免漏读其他工作表。')
        key=next((v for k,v in sheets[0].attrib.items() if k.endswith('}id')),None)
        rel=[a for a in xml(z,'xl/_rels/workbook.xml.rels') if a.get('Id')==key and key]
        if len(rel)!=1 or rel[0].get('TargetMode','Internal')!='Internal' or not rel[0].get('Type','').endswith('/worksheet'):
            fail('未找到唯一的本地工作表。')
        path=posixpath.normpath(posixpath.join('xl',rel[0].get('Target',''))).lstrip('/')
        if not re.fullmatch(r'xl/worksheets/[^/\\]+\.xml',path):
            fail('工作表路径异常。')
        shared=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            shared=[xtext(x) for x in xml(z,'xl/sharedStrings.xml').findall('./{*}si')]
        doc=xml(z,path)
        if any(doc.find('.//{*}'+t) is not None for t in ('mergeCell','f','hyperlink','drawing','oleObject')):
            fail('表内有公式、合并单元格或外部对象，请只粘贴值后再导入。')
        if any(x.get('hidden') in ('true','1') for x in doc.findall('.//{*}col')):
            fail('请先核对工作表隐藏列，导入前取消隐藏。')
        rows=[];numeric=set();prev=0
        for row in doc.findall('./{*}sheetData/{*}row'):
            rn=int(row.get('r',prev+1))
            if rn<=prev or rn>10000 or row.get('hidden') in ('true','1'):fail('表格行号异常或含隐藏行，请先整理表格。')
            prev=rn; values={}
            for cell in row.findall('./{*}c'):
                match=re.fullmatch(r'([A-Z])([1-9][0-9]*)',cell.get('r',''))
                if not match or int(match[2])!=rn:fail('表格过宽或坐标错误，请仅保留成员信息列。')
                col=ord(match[1])-65
                if col in values:fail('表格坐标重复，未导入。')
                value=cell.findtext('./{*}v','')
                mode=cell.get('t','n')
                if mode=='s':
                    if not value.isdecimal() or int(value)>=len(shared):fail('表格共享文本异常。')
                    value=shared[int(value)]
                elif mode=='inlineStr':
                    child=cell.find('./{*}is')
                    value=xtext(child) if child is not None else ''
                elif mode=='n' and value:numeric.add((rn,col))
                elif mode not in ('str','n'):fail(f'第 {rn} 行请改为纯文本。')
                if len(value)>256:fail(f'第 {rn} 行文本过长。')
                values[col]=value
            arr=[values.get(i,'') for i in range(max(values,default=-1)+1)]
            while arr and not arr[-1].strip():arr.pop()
            if arr:rows.append((rn,arr))
        return rows,numeric

def decode(buf):
    if buf.startswith((b'\xff\xfe',b'\xfe\xff')):return buf.decode('utf-16')
    try:return buf.decode('utf-8-sig')
    except UnicodeDecodeError:return buf.decode('gb18030')

def read(source,group):
    """Return only recognized fields. Empty rows are ignored, malformed rows stop the batch."""
    try:
        fmt=source.get('format','paste')
        if fmt=='paste':
            content=source.get('text')
            if not isinstance(content,str) or len(content.encode())>MAX_BYTES:fail('请粘贴 1.8 MB 以内的成员表。')
        else:
            if fmt not in ('xlsx','csv','txt','tsv') or not isinstance(source.get('base64'),str):
                fail('支持 .xlsx、.csv、.txt、.tsv 或直接粘贴表格，不支持旧 .xls。')
            if len(source['base64'])>MAX_BYTES*4//3+8:fail('请使用 1.8 MB 以内的文件。')
            blob=base64.b64decode(source['base64'],validate=True)
            if len(blob)>MAX_BYTES:fail('请使用 1.8 MB 以内的文件。')
            if fmt!='xlsx':content=decode(blob)
        if fmt=='xlsx':
            rows,numeric=xlsx(blob)
        else:
            if '\x00' in content:fail('文本含无效字符，请另存为 UTF-8 CSV。')
            content=content.removeprefix('\ufeff')
            first=next((s for s in content.splitlines() if s.strip()),'')
            delim='\t' if fmt=='tsv' or '\t' in first else (';' if ';' in first and ',' not in first else ',')
            reader=csv.reader(io.StringIO(content,newline=''),delimiter=delim,strict=True)
            rows=[];numeric=set()
            for cells in reader:
                if any(q.strip() for q in cells):rows.append((reader.line_num,cells))
                if len(rows)>MAX_ROWS+1:fail('成员表超过 3000 行，未截断或导入。')
        if not rows:fail('没有找到有效成员行。')
        head=[clean(x).lower() for x in rows[0][1]]
        if len(head)>10:fail('请只保留姓名、群昵称、固定编号等名单列。')
        if any(k in ALIASES for k in head):
            cols=[ALIASES.get(k) for k in head]
            if None in cols or len(cols)!=len(set(cols)) or not {'name','nick'}.intersection(cols):
                fail('请核对表头，需姓名或群昵称。请去掉无关列和重复列。')
            rows=rows[1:]
        elif len(head)==1:cols=['nick']
        else:fail('多列需要表头，例如 姓名、群昵称、成员编号。仅一列可直接粘贴群昵称。')
        if not rows or len(rows)>MAX_ROWS:fail('每份名单需有 1 至 3000 行成员。')
        ids=set(cols)&set(TYPES)
        if len(ids)>1:fail('请只保留一种固定编号列，避免混用不同编号。')
        namespace=next(iter(ids),'')
        result=[]
        for idx,cells in rows:
            if len(cells)>len(cols):fail(f'第 {idx} 行有多余数据，请核对分隔符。')
            data={}
            for col,k in enumerate(cols):
                val=field(cells[col] if col<len(cells) else '',idx,k in TYPES or k in ('account','group'))
                if (idx,col) in numeric and k in (*TYPES,'account'):
                    fail(f'第 {idx} 行编号被 Excel 存为数值，可能丢失前导零。核对后请使用文本列或 CSV。')
                if k in (*TYPES,'account') and re.fullmatch(r'[+-]?(?:\d+\.?\d*|\.\d+)[Ee][+-]?\d+',val):
                    fail(f'第 {idx} 行编号为科学计数法，请用原始文本编号，不能猜测已丢失的数字。')
                data[k]=val
            if 'group' in data and data['group']!=group.strip():fail(f'第 {idx} 行不属于当前群，整表未导入。')
            if not (data.get('nick') or data.get('name')):fail(f'第 {idx} 行缺少姓名和群昵称。')
            if [clean(x).lower() for x in cells]==head and idx!=1 and len(head)>1:fail(f'第 {idx} 行重复表头。')
            result.append(dict(line=idx,name=data.get('name',''),nick=data.get('nick',''),
                               kind=namespace,external=data.get(namespace,''),account=data.get('account','')))
        return result
    except SourceError:raise
    except Exception:
        raise SourceError('无法读取这份成员表，请核对文件类型或另存为 UTF-8 CSV。') from None
