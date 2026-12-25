"""Exercise production launch() with in-memory servers. No network or desktop access."""
from pathlib import Path
import sys,os,json,re,time
from unittest.mock import patch
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
root=Path.cwd().resolve();name=sys.argv[1]
assert re.fullmatch('[a-z0-9-]+',name)
lab=root/'lab'/name;ev=root/'evidence'/name
for folder in (lab,ev):
    assert folder.resolve()==folder
    folder.mkdir()
os.chdir(lab)
def guard(event,args):
    if event.startswith(('socket.','subprocess.','sqlite3.')):raise RuntimeError('unexpected access '+event)
sys.addaudithook(guard)
sys.path.insert(0,str(root/'src'))
import main
plan=[('ordinary',[50243],50243),('blocked-first',[2049,50199],50199),
      ('several',[2049,2049,6000,50198],50198),('exhausted',[2049]*8,None)]
def save(tag,x):(ev/(tag+'.json')).write_text(json.dumps(x,indent=2),'utf8')
save('plan',plan)
actual=[]
for case,ports,expected in plan:
    portfile=lab/case
    used=[];closed=[];stopped=[]
    class Core:
        def __init__(self,*args,**kwargs):assert kwargs.get('fixture') and not kwargs['live']
        def working(self):return False
        def shutdown(self):stopped.append(1)
    class FakeServer:
        def __init__(self,core):
            p=ports[len(used)]
            used.append(p)
            self.server_address=('127.0.0.1',p)
            self.url='http://127.0.0.1:'+str(p)+'/'
            self.last=time.monotonic()-300
        def __enter__(self):return self
        def __exit__(self,*args):self.server_close()
        def server_close(self):closed.append(self.server_address[1])
    failed=False
    args=['main','--test-fixture',str(lab/'synth.json'),'--port-file',str(portfile)]
    with patch.object(main,'Hub',Core),patch.object(main,'Server',FakeServer),patch.object(sys,'argv',args),patch.object(main,'open_app',side_effect=AssertionError):
        try:main.launch()
        except RuntimeError as ex:
            if expected is not None or '端口' not in str(ex):raise
            failed=True
    got=int(main.urlparse(portfile.read_text('utf8')).port) if portfile.exists() else None
    ok=got==expected and used==closed==ports and stopped==[1] and failed==(expected is None)
    actual.append(dict(id=case,used=used,closed=closed,stopped=stopped,expected=expected,actual=got,ok=ok))
    save('raw',actual)
    print(case,got,ok)
assert all(x['ok'] for x in actual)
