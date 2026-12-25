"""Offline only: verify fixed synthetic title pixels and capture checks. No desktop access."""
from pathlib import Path
import os,sys,json,time,threading
root=Path.cwd().resolve()
assert sys.flags.isolated and (root/'src/collector/runner.py').is_file()
import re
assert len(sys.argv)==2 and re.fullmatch('[a-zA-Z0-9_-]+',sys.argv[1])
for sub in ('lab','evidence'):assert (root/sub).resolve()==root/sub
run=root/'lab'/sys.argv[1]
out=root/'evidence'/sys.argv[1]
run.mkdir(exist_ok=False,parents=True);out.mkdir(exist_ok=False,parents=True)
os.chdir(run)
windir=os.environ['WINDIR']
for k in ('HOME','USERPROFILE','LOCALAPPDATA','APPDATA','TEMP','TMP','XDG_CACHE_HOME'):os.environ[k]=str(run)
sys.path.insert(0,str(root/'src'))
def only(event,args):
    if event=='socket.gethostname':return
    if event.startswith('socket.') or event.startswith('subprocess.'):raise RuntimeError(event)
sys.addaudithook(only)
from collector.wx_backend.visual_backend import ocr_image,parse_title
from collector.runner import check_title,CaptureIssue
from PIL import Image,ImageDraw,ImageFont
target='一起自习吧！'
tests=[(18,0),(20,0),(23,0),(18,1),(20,1),(23,1)]
report={'pid':os.getpid(),'exe':sys.executable,'folder':str(run),'expected':'exact group + 5, no relaxed match','results':[]}
for size,dark in tests:
    im=Image.new('RGB',(375,56),'#202020' if dark else '#ffffff')
    ImageDraw.Draw(im).text((12,10),target+' (5)',font=ImageFont.truetype(windir+'/Fonts/msyh.ttc',size),fill='#fefefe' if dark else 'black')
    got=''.join(z['text'] for z in sorted(ocr_image(im),key=lambda x:x['x']))
    from collector.wx_backend.visual_backend import line_title
    raw=got
    got=line_title(im,raw,ocr_image)
    class Screen:
        def read_title(self,foreground=False):return got
    try:res=check_title(Screen(),target)
    except CaptureIssue as e:res=str(e).split(' ')[0]
    report['results'].append(dict(font=size,dark=dark,raw=raw,read=got,result=res))
    (out/'run.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),'utf8')
print(report['results'])
assert all(x['result']==5 for x in report['results'])