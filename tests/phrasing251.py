"""Regression for modal language unlike a declaration. No real paths or model."""
from pathlib import Path
import sys,os,json,re
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
root=Path.cwd().resolve()
run=sys.argv[1]
assert re.fullmatch('[a-z0-9-]+',run)
lab=root/'lab'/run;out=root/'evidence'/run
for p in lab,out:
    assert p.resolve()==p
    p.mkdir(parents=True)
os.chdir(lab)
def guard(event,args):
    if event.startswith(('socket.','subprocess.','sqlite3.')):raise RuntimeError(event)
sys.addaudithook(guard)
sys.path.insert(0,str(root/'src'))
from live_attendance import command,task_phrases
yes=[
 '打卡','写作打卡','复盘打卡，完成 800 字','晨读打卡 DAY 3','阅读打卡 第三章','打卡：阿波罗号',
 '第7天打卡 · 今日小结','写作打卡+阿波罗号','写作打卡 作品《没有月亮的夜晚》','复盘打卡 已完成',
 '速写打卡 #雨中','现代诗打卡','Python 打卡 第 2 题','英语打卡完成','今日已打卡','打卡了',
 '小组复盘打卡 今日项目进度 60%','写作打卡《飞向月球》','复盘打卡\n学习了排版','打卡 ✅',
]
no=[
 '请问怎么打卡','打卡了没','写作打卡要写几字','打卡要交到哪里','几点需要打卡','现在可以打卡吗',
 '打卡 有时间限制吗','打卡 是否完成','打卡 还有谁没交','打卡 几点结束','打卡 失败','没来得及打卡',
 '今天没有参加打卡','忘打卡了','漏打卡','不想打卡','先别打卡','今天没法打卡','取消我的打卡','打卡 不算',
 '打卡 但还未完成','打卡 并未提交','之后再打卡','明早再打卡','晚些再打卡','建议每天打卡',
 '大家记得打卡','在这里打卡','请帮我打卡','替同桌打卡','代同学打卡','叫同学打卡','通知大家写作打卡',
 '打卡 规则如下','打卡 不能提交','打卡 提醒一下','打卡的要求是什么','打卡通知','打卡 还没成功','没法打卡',
 '作业是否需要打卡','明天再来打卡','忘了今天的打卡','这句话的关键词是打卡','打卡是不是只发两个字就行',
]
plan=[dict(text=a+s,auto=target) for a in ('','@星月助教 ') for target,items in [(True,yes),(False,no)] for s in items]
def save(n,d):(out/(n+'.json')).write_text(json.dumps(d,ensure_ascii=False,indent=2),'utf8')
save('plan',plan)
results=[]
forms=task_phrases('测试打卡')
for t in plan:
    parsed=command(t['text'],'星月助教',forms)
    actual=bool(parsed and parsed[1] in ('mention','plain'))
    results.append(dict(id=t['text'],expected=t['auto'],actual=actual,ok=actual==t['auto']))
save('raw',results)
print(os.getpid(),sys.executable,lab)
print('matched',sum(x['ok'] for x in results),'of',len(results))
assert all(x['ok'] for x in results)
