"""从当前组织已经收录的飞书消息取资源。前端只能提交群、消息 ID 和附件序号。"""
import base64
import hashlib
import os
import re
import tempfile
import threading
import zipfile
from pathlib import Path
from xml.etree import ElementTree
import feishu as fs

GUARD=threading.BoundedSemaphore(3)
MAX_TEXT=80000
SAFE_EXT={".txt",".csv",".pdf",".docx",".doc",".xlsx",".xls",".ppt",".pptx",".md",".rtf",".json",
          ".png",".gif",".jpg",".jpeg",".webp",".bmp",".mp4",".mov",".mp3",".m4a",".ogg",".wav",".zip",".7z",".rar"}

def signature(p):
    with p.open('rb') as file:
        start=file.read(16)
    for sig, mime, ext in ((b'\xff\xd8\xff','jpeg','.jpg'),(b'\x89PNG\r\n\x1a\n','png','.png'),
                           (b'GIF89a','gif','.gif'),(b'GIF87a','gif','.gif'),(b'BM','bmp','.bmp')):
        if start.startswith(sig):return 'image/'+mime,ext
    if start[:4]==b'RIFF' and start[8:12]==b'WEBP':return 'image/webp','.webp'
    return '',''

def filename(name,ext):
    label=re.sub(r'[\x00-\x1f\\/:*?"<>|\u202a-\u202e\u2066-\u2069]',"_",name).strip(" .")
    suffix=Path(label).suffix
    if ext:label=(label[:-len(suffix)] if suffix else label)+ext
    elif suffix.lower() not in SAFE_EXT:label=(label or "附件")+".bin"
    stem=Path(label).stem.strip(" .")[:68].rstrip(' .') or "附件"
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com[0-9]|lpt[0-9])",stem.split('.')[0]):stem="_"+stem
    return stem+Path(label).suffix

def preview(p):
    info=dict(name=p.name,size=p.stat().st_size,folder=str(p.parent))
    mime,_=signature(p)
    if mime and info["size"]<=12*1024*1024:
        info["image"]="data:"+mime+";base64,"+base64.b64encode(p.read_bytes()).decode('ascii')
    elif p.suffix.lower()=='.docx':
        try:
            with zipfile.ZipFile(p) as z:
                part=z.getinfo("word/document.xml")
                if part.file_size>10*1024*1024:return info
                data=z.read(part)
            if b'<!DOCTYPE' in data.upper() or b'<!ENTITY' in data.upper():return info
            root=ElementTree.fromstring(data)
            ns='{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
            lines=[]
            for par in root.iter(ns+"p"):
                line=''.join((x.text or '') if x.tag==ns+'t' else '\n' if x.tag==ns+'br' else '\t' if x.tag==ns+'tab' else '' for x in par.iter())
                if line.strip():lines.append(line)
            text='\n'.join(lines)
            info.update(text=text[:MAX_TEXT],truncated=len(text)>MAX_TEXT)
        except (RuntimeError,KeyError,zipfile.BadZipFile,ElementTree.ParseError,ValueError,LookupError):
            pass
    elif p.suffix.lower() in ('.txt','.csv','.json','.md'):
        with p.open('rb') as f:data=f.read(MAX_TEXT*4)
        for codec in ('utf-8-sig','gb18030'):
            try:text=data.decode(codec)
            except UnicodeDecodeError:continue
            info.update(text=text[:MAX_TEXT],truncated=len(text)>MAX_TEXT or info["size"]>len(data))
            break
    return info

def resource(source,folder,cid,mid,index,action="preview"):
    if action not in ('preview','folder') or type(index)!=int or index<0 or not isinstance(mid,str) or not re.fullmatch(r'om_[a-zA-Z0-9_-]{1,180}',mid):
        raise fs.SourceError("附件请求不正确。")
    with GUARD:
        msg=source.one_message(cid,mid)
        files=msg.get("attachments") or []
        if msg.get("deleted") or index>=len(files):raise fs.SourceError("附件已撤回或不存在。")
        a=files[index]
        key=a.get("资源引用") or ""
        if not isinstance(key,str) or not re.fullmatch(r'(img|file)_[a-zA-Z0-9_-]{1,280}',key):
            raise fs.SourceError("消息中没有可下载的资源标识。")
        typ="image" if key.startswith("img_") else "file"
        code=hashlib.sha256((cid+'/'+mid+'/'+key).encode('utf-8')).hexdigest()[:24]
        base=Path(folder)/'飞书附件'
        dest=base/code
        base.mkdir(exist_ok=True,parents=True)
        if base.resolve().parent!=Path(folder).resolve() or dest.resolve().parent!=base.resolve():
            raise fs.SourceError("附件目录不正确。")
        def cached():
            if dest.is_dir():
                for p in dest.iterdir():
                    if p.is_file() and not p.is_symlink() and p.stat().st_size:return p
        p=cached()
        if not p:
            if action=="folder":raise fs.SourceError("文件还未保存，请重新加载。")
            source._auth(False)
            with tempfile.TemporaryDirectory(dir=base,prefix='.fetch-') as td:
                try:
                    fs.run_cli(['im','+messages-resources-download','--as','user','--message-id',mid,
                        '--file-key',key,'--type',typ,'--output','payload.dat','--format','json'],cwd=td,timeout=120)
                except fs.SourceError as ex:
                    raise fs.SourceError("下载未成功，请检查飞书资源权限、原文件状态及网络。"+str(ex)) from None
                tmp=Path(td)/'payload.dat'
                if not tmp.is_file() or tmp.is_symlink() or not tmp.stat().st_size:
                    raise fs.SourceError("飞书未返回有效文件。")
                _,ext=signature(tmp)
                label=str(a.get('文件名') or ("图片" if typ=="image" else "附件"))
                name=filename(label,ext)
                dest.mkdir(exist_ok=True)
                p=dest/name
                if not cached():os.replace(tmp,p)
                p=cached()
                if not p:raise fs.SourceError("无法保存附件。")
        if action=='folder':
            os.startfile(str(dest))
            return {"opened":True}
        return preview(p)
