"""Build a synthetic offline workbook and an edited CSV, without any Excel dependency."""
import os,sys,zipfile,csv
from pathlib import Path
from xml.sax.saxutils import escape
root=Path(__file__).resolve().parent.parent
lab=Path(os.environ['LAB_HOME']).resolve()
assert sys.flags.isolated and lab==Path.cwd().resolve() and lab.parent==root/'lab' and os.environ['LAB_MODE'] in ('source','exe')
items=[('姓名','群昵称','学号')]+[(f'成员{i:04}',f'虚构{i:04}',f'00{i:04}') for i in range(1,521)]
ns='http://schemas.openxmlformats.org/'
book=ns+'spreadsheetml/2006/main'
rels=ns+'officeDocument/2006/relationships'
pack=ns+'package/2006/relationships'
xml='<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
def rel(t,target):
    return f'<Relationships xmlns="{pack}"><Relationship Id="rId1" Type="{rels}/{t}" Target="{target}"/></Relationships>'
with zipfile.ZipFile(lab/'synthetic.xlsx','x',compression=zipfile.ZIP_DEFLATED) as z:
    z.writestr('[Content_Types].xml',xml+f'<Types xmlns="{ns}package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>')
    z.writestr('_rels/.rels',xml+rel('officeDocument','xl/workbook.xml'))
    z.writestr('xl/workbook.xml',xml+f'<workbook xmlns="{book}" xmlns:r="{rels}"><sheets><sheet name="虚构" sheetId="1" r:id="rId1"/></sheets></workbook>')
    z.writestr('xl/_rels/workbook.xml.rels',xml+rel('worksheet','worksheets/sheet1.xml'))
    rows=[]
    for i,line in enumerate(items,1):
        cells=''.join(f'<c r="{j}{i}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for j,v in zip('ABC',line))
        rows.append(f'<row r="{i}">{cells}</row>')
    z.writestr('xl/worksheets/sheet1.xml',xml+f'<worksheet xmlns="{book}"><sheetData>'+''.join(rows)+'</sheetData></worksheet>')
items[-1]=(items[-1][0],'改名样例',items[-1][2])
with (lab/'rename.csv').open('x',encoding='utf-8-sig',newline='') as file:csv.writer(file).writerows(items)
print('Generated offline 520-person workbook and CSV',os.getpid())
