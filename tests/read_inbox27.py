"""Compare the offline Windows reader with a closed synthetic inbox27 DB.
Prereqs: tests/isolated251.ps1 -Id final-inbox27 -Test inbox27 and a clean dist.
"""
from pathlib import Path
import json, os, sys, subprocess, shutil, hashlib, re
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
root=Path.cwd().resolve()
name=sys.argv[1]
assert re.fullmatch(r'[a-z0-9-]+',name)
home=root/'lab'/('runner-'+name)
assert home.resolve()==home and all(Path(os.environ[k]).resolve()==home for k in ('HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','TMP'))
ev=root/'evidence'/name
ev.mkdir()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
src=root/'lab'/'final-inbox27'/'data'/'business.sqlite'
assert src.resolve()==src and src.is_file() and not Path(str(src)+'-wal').exists()
assert (root/'evidence'/'final-inbox27.exit').read_text().strip()=='0'
base=json.loads((root/'evidence'/'final-inbox27'/'daily.json').read_text('utf8'))['reader']
target=home/'GroupArchive'/'Zhixu'/'business.sqlite'
target.parent.mkdir(parents=True)
shutil.copyfile(src,target)
assert sha(target)==sha(src)
host=root/'dist'/'zhixu-read.exe'
assert host.resolve()==host and sha(host)==json.loads((root/'dist'/'SHA256.json').read_text('utf-8-sig'))[host.name]
sys.path.insert(0,str(root/'src'))
from reader import query
expected=query(target,'live',base['stream'],base['day'])
assert expected['report']['inbox']==base['report']['inbox']
assert expected['total']==base['total'] and not expected['auto_send']
def save(n,payload):
    with (ev/(n+'.json')).open('x',encoding='utf8') as file:json.dump(payload,file,ensure_ascii=False,indent=2)
save('expected',expected)
def run(v,code,tag):
    args=[str(host),'live','--stream',base['stream'],'--day',base['day'],'--version',v]
    p=subprocess.Popen(args,cwd=home,stdout=subprocess.PIPE,stderr=subprocess.PIPE,creationflags=subprocess.CREATE_NO_WINDOW)
    stdout,stderr=p.communicate(timeout=120)
    save(tag+'-meta',dict(args=args,pid=p.pid,code=p.returncode,expected=code,cwd=str(home),db=str(target),stderr=stderr.decode('utf8','replace'),db_sha256=sha(target)))
    (ev/(tag+'.stdout')).write_bytes(stdout)
    assert p.returncode==code,(p.returncode,stderr.decode('utf8','replace')[:350])
    result=json.loads(stdout.decode('utf-8-sig'))
    save(tag,result)
    assert sha(src)==sha(target)
    return result
assert run(expected['version'],0,'current')==expected
print('PASS packaged CLI entire response, current version and inbox match. DB unchanged.')
assert '版本已变化' in run('0'*64,1,'stale')['error']
print('PASS packaged CLI refuses stale version with exit 1, no database update.')
