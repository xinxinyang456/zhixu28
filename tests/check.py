import os,sys,json,uuid
from pathlib import Path
root=Path(os.environ['LAB_PROJECT'])
lab=Path(os.environ['LAB_HOME'])
assert lab.resolve()==Path.cwd() and lab.parent==root/'lab' and not (lab/'Settings').exists()
sys.path.insert(0,str(root/'src'))
import ai_config as ai
def guard(event,args):
    if event.startswith('socket.'):raise PermissionError(event)
sys.addaudithook(guard)
a=ai.Settings(lab,True)
token='fake-'+uuid.uuid4().hex
def deny(d,msg):
    try:a.handle(d)
    except ai.SourceError as e:
        assert msg in str(e) and token not in str(e),str(e)
    else:raise AssertionError('not denied')
data=dict(action='save',secret=token,base='https://example.invalid',model='demo-a',revision=a.handle({'action':'read'})['revision'])
v=a.handle(data)
assert v['base']=='https://example.invalid/v1' and v['hasKey'] and token not in json.dumps(v)
assert token.encode() not in a.path.read_bytes() and b'demo-a' not in a.path.read_bytes()
assert ai.Settings(lab,True).read()['secret']==token
print('PASS encrypted save, no key readback, restart')
deny(data,'其他窗口')
b=dict(data,action='models',revision=v['revision'],reuse=True,secret='')
deny(b,'隔离测试')
deny(dict(b,base='https://else.invalid/v1'),'沿用')
for url in ['http://example.invalid','https://foo.invalid/v1?x=1','https://user@foo.invalid','https://a.invalid/#x','http://127.0.0.1:0','https://foo.invalid/v1/../a','https://foo.invalid/v1/chat/completions']:
    deny(dict(b,base=url),'地址')
print('PASS stale edit, fixture outbound denied, key binding, endpoint validation')
v=a.handle(dict(b,action='save',model='second'))
assert a.read()['secret']==token and a.read()['model']=='second'
v=a.handle(dict(action='clear',revision=v['revision']))
assert not v['model'] and not v['hasKey'] and not a.read()['secret']
a.path.write_bytes(b'invalid-test-only')
deny(dict(action='read'),'无法')
assert a.path.read_bytes()==b'invalid-test-only'
print('PASS retain, clear, corrupt file left intact')

# No network. A 200 with an output limit must never be accepted as a draft.
from unittest.mock import patch
def inspect_request(base,finish='stop'):
    with patch.object(ai.http.client,'HTTPSConnection') as factory:
        stub=factory.return_value
        resp=stub.getresponse.return_value
        resp.status=200
        resp.read.return_value=json.dumps(dict(choices=[dict(finish_reason=finish,message=dict(content='{"task":"打卡"}'))])).encode()
        answer=ai.request_model(base,'','deepseek-demo','live',False,job=('JSON',{'request':'打卡'}))
        assert answer['task']=='打卡'
        return json.loads(stub.request.call_args.args[2])
s=inspect_request(ai.DEFAULT)
assert s['thinking']==dict(type='disabled') and s['response_format']==dict(type='json_object')
assert 'thinking' not in inspect_request('https://example.invalid/v1')
try:inspect_request(ai.DEFAULT,'length')
except ai.SourceError as err:assert '截断' in str(err)
else:raise AssertionError('accepted truncated result')
print('PASS provider-specific output settings, no changes to other endpoints, truncated output refused')