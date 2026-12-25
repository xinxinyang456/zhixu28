'use strict';
const fs=require('fs'),path=require('path'),http=require('node:http'),assert=require('node:assert/strict'),crypto=require('node:crypto'),{spawn}=require('node:child_process'),{once}=require('node:events');
const e=process.env,p=path.join,root=fs.realpathSync(e.LAB_PROJECT),out=e.LAB_LOG,lab=fs.realpathSync(e.LAB_HOME);
assert.equal(lab,process.cwd());assert.equal(path.dirname(lab),p(root,'lab'));assert.equal(path.dirname(out),p(root,'evidence'));
assert(['source','exe'].includes(e.LAB_MODE));for(const k of ['HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','LARKSUITE_CLI_CONFIG_DIR','XDG_CACHE_HOME'])assert(e[k]===lab||e[k].startsWith(lab+path.sep));
const {chromium}=require(p(e.NODE_PATH,'playwright'));
const fixture=p(lab,'mock.sqlite'),vault=p(lab,'test-storage','Settings','ai.bin'),r={mode:e.LAB_MODE,lab,pid:process.pid,steps:[],calls:[],boots:[],blocked:[],pageErrors:[]};
assert(!fs.existsSync(vault)&&!fs.existsSync(fixture));
fs.mkdirSync(p(lab,'fresh'));
const write=()=>fs.writeFileSync(p(out,'run.json'),JSON.stringify(r,null,2));
const pass=x=>{r.steps.push(x);write();console.log('PASS',x)};
let chrome,browser,ctx,page,app,done;
const sleep=n=>new Promise(resolve=>setTimeout(resolve,n));
const loc=id=>page.locator('#'+id);
const shot=async name=>page.screenshot({path:p(out,name+'.png'),animations:'disabled'});
async function boot(n,suffix=''){
 const port=p(n?lab:p(lab,'fresh'),'port'+n+suffix),bin=e.LAB_MODE==='exe'?p(root,'dist','知序社群运营.exe'):e.LAB_PY;
 const args=[...(e.LAB_MODE==='exe'?[]:['-I','-B','-X','utf8','-c',"import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('main',run_name='__main__')",p(root,'src')]),'--test-fixture',n?fixture:p(lab,'fresh','empty-fixture.json'),'--port-file',port];
 app=spawn(bin,args,{cwd:lab,windowsHide:true,env:e,stdio:['ignore','ignore','ignore']});
 done=once(app,'exit');
 r.boots.push({pid:app.pid,bin,args});write();
 for(let i=0;i<700&&!fs.existsSync(port);i++){
  if(app.exitCode!==null)throw Error('host exited: '+app.exitCode);await sleep(100)
 }
 const u=new URL(fs.readFileSync(port,'utf8'));
 assert.equal(u.hostname,'127.0.0.1');
 ctx=await browser.newContext({viewport:{width:1330,height:875},locale:'zh-CN',serviceWorkers:'block'});
 await ctx.route('**/*',route=>{
   const url=new URL(route.request().url());
   if(url.origin===u.origin)return route.continue();
   r.blocked.push(url.protocol);return route.abort()
 });
 page=await ctx.newPage();page.setDefaultTimeout(6500);
 page.on('pageerror',err=>r.pageErrors.push(err.message));
 await page.addInitScript(()=>{Object.defineProperty(navigator,'clipboard',{value:{writeText:async t=>{window.copyTest=t}}})});
 await page.goto(u.href);
 await loc('liveRoom').getByRole('button',{name:'微信',exact:true}).waitFor();
 page.on('dialog',d=>d.accept());
 page.on('request',q=>{if(q.method()==='POST'&&q.url().endsWith('/api/live')){r.calls.push(q.postDataJSON().action);write()}});
 await loc('tfMessages').waitFor();
 if(!suffix)await page.getByText('从当前微信群开始').waitFor();
 else await loc('tfGroups').locator('button').first().waitFor()
}
async function stop(){
 if(ctx){await ctx.close();ctx=null}
 if(app){
   const [exit,signal]=await done;
   Object.assign(r.boots.at(-1),{exit,signal});write();
   app=null;assert.equal(exit,0)
 }
}
async function run(){
 write();
 const seed=op=>{
 const py=require('child_process').spawnSync(e.LAB_PY,['-I','-B','-X','utf8',p(root,'tests','inbox_seed.py'),op],{windowsHide:true,cwd:lab,env:e,encoding:'utf8',timeout:35000});
 fs.writeFileSync(p(out,op+'.stderr.log'),py.stderr||''); assert.equal(py.status,0,'generator: '+py.stderr);return JSON.parse(py.stdout)};
 const init=seed('init');
const mode='headless',profile=path.join(lab,'profile1');
 assert(!fs.existsSync(profile));
 console.log('Starting isolated browser');write();
 let diag='';
 chrome=spawn(process.env.LAB_CHROME,[...(mode==='Manual'?[]:['--headless=new']),'--user-data-dir='+profile,'--disable-features=msForceBrowserSignIn,msEdgeFirstRunExperience,msEdgeUpdateLaunchServicesPreferredVersion,msEdgeNewTabPage','--disable-edgeupdater',
   '--remote-debugging-port=0','--remote-debugging-address=127.0.0.1','--no-default-browser-check','--disable-gpu',
   '--no-first-run','--disable-sync','--disable-background-networking',
   '--disable-component-update','--disable-default-apps','--disable-breakpad','--disable-extensions','--no-proxy-server',
   '--disable-crash-reporter','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1','--disk-cache-dir='+path.join(lab,'disk1'),'about:blank'],
   {cwd:lab,env:process.env,windowsHide:true,stdio:['ignore','ignore','pipe']});
 r.chrome=chrome.pid;write();
 chrome.stderr.on('data',s=>diag+=s.toString());
 const portFile=path.join(profile,'DevToolsActivePort');
 for(let i=0;i<250&&!fs.existsSync(portFile);i++)await new Promise(r=>setTimeout(r,100));
 if(!fs.existsSync(portFile))throw Error('No isolated browser endpoint');
 const [port,endpoint]=fs.readFileSync(portFile,'utf8').trim().split(/\r?\n/);
 assert.match(port,/^\d+$/);assert.match(endpoint,/^\/devtools\/browser\/[a-f0-9-]+$/);
 browser=await chromium.connectOverCDP('ws://127.0.0.1:'+port+endpoint,{timeout:9000});
 await boot(0,'a');
 let room=loc('liveRoom');const nav=k=>room.locator('[data-tab="'+k+'"]'),btn=l=>room.getByRole('button',{name:l,exact:true});
 const view=filter=>page.evaluate(({gid,day,filter})=>api('live',{action:'view',gid,day,filter}),{gid:init.gid,day:init.day,filter});
 const go=async k=>{await nav(k).click();await room.locator('.lvcontent .lvbody').waitFor()};
 const read=async(label,filter)=>{
   const v=await view(filter),db=seed(label);
   assert.deepEqual(db.reader.report,v.report);
   const summary={label,title:await room.locator('h1').innerText(),buttons:await room.locator('.lvcontent button').allInnerTexts(),screen:await room.locator('.lvcontent').innerText(),tab:await nav('manual').innerText(),ids:v.events.map(i=>i.id),version:db.reader.version};
   fs.writeFileSync(p(out,label+'.json'),JSON.stringify({summary,v,db},null,2));await shot(label);
   r.screens=r.screens||[];r.screens.push(summary);write();return summary
 };
 if(await loc('lvGroup').inputValue()!==init.gid){await loc('lvGroup').selectOption(init.gid);await loc('tfMessages').getByText('写作打卡',{exact:true}).waitFor()}
 await go('mention');const answers=await read('01-answers','mention');
 await go('manual');const human=await read('02-human','manual');
 assert.equal(answers.title,'答疑');assert.equal(human.title,'待人工');
 assert.equal(answers.ids.length,2);assert.equal(human.ids.length,2);assert(!answers.ids.some(i=>human.ids.includes(i)));
 assert(answers.screen.includes('在「本周资料」')&&!human.screen.includes('领取讲义'));
 assert(!answers.screen.includes('写作打卡')&&!human.screen.includes('写作打卡'));
 for(const item of [answers,human])assert(!item.buttons.some(b=>['用作群公告','人工登记'].includes(b)));
 pass('Distinct lists, known replies, unknown questions and no check-ins.');
 const entry=(body,label)=>room.locator('.qxItem').filter({hasText:body}).getByRole('button',{name:label,exact:true});
 const hits=t=>room.getByText(t,{exact:true});
 const ensure=async k=>{await room.locator('[data-tab="'+k+'"][aria-current=page]').waitFor();await room.locator('.lvcontent .lvbody').waitFor()};
 const count=async n=>{await nav('manual').filter({hasText:'待人工 ('+n+')'}).waitFor()};
 const writeReply=async (s='请在报名页提交申请。')=>{await loc('lv_operator').fill('合成值班员');await loc('lv_reply').fill(s);await loc('lv_note').fill('建议补充调班条件')};
 const fit=async tag=>{
   const widths=await room.locator('.lvmain,.lvcontent,.qxToolbar,.qxItem,.qxEditor,.qxFields').evaluateAll(arr=>arr.map(el=>[el.className,el.clientWidth,el.scrollWidth]));
   assert(widths.length);(r.sizes??=[]).push({tag,widths});write();assert(widths.every(([k,v,n])=>n<=v+2),tag)
 };
 await count(2);
 await fit('queue');
 await room.getByRole('searchbox').fill('如何申请调班');await room.getByRole('searchbox').press('Enter');
 await btn('清除').waitFor();assert.equal(await btn('写回复').count(),1);
 await btn('写回复').click();await loc('lv_reply').waitFor();await writeReply('取消后不可保存的内容'); await btn('取消').click();
 await btn('清除').waitFor();assert.equal(await room.getByRole('searchbox').inputValue(),'如何申请调班');await ensure('manual');
 assert(!seed('cancel').review.length);
 pass('Enter search, cancel returns to the filtered manual queue, no review written.');
 await btn('清除').click();await btn('写回复').nth(1).waitFor();
 await entry('如何申请调班','写回复').click();await loc('lv_reply').waitFor();
 await btn('标记已处理').click();await room.getByText('请填写处理人。',{exact:true}).waitFor();
 await writeReply();await btn('复制回复').click();
 // The app checks the current edit and queue before it writes the clipboard.
 // Click completion alone does not mean that the server check has finished.
 await room.getByText('已复制，未发送。',{exact:true}).waitFor();
 assert.equal(await page.evaluate(()=>window.copyTest),'请在报名页提交申请。');
 assert(!seed('copy-only').review.length);await fit('editor');
 await shot('03-write');await btn('暂存回复').click();await btn('继续编辑').waitFor();await count(2);
 const draft=await read('04-saved','manual');
 assert(draft.screen.includes('已暂存'));assert(!draft.screen.includes('请在报名页提交申请。'));
 await btn('刷新数据').click();await btn('继续编辑').waitFor();
 pass('Writing, clipboard double and local draft do not claim a sent message or close the queue.');
 await stop();await boot(0,'b');room=loc('liveRoom');
 if(await loc('lvGroup').inputValue()!==init.gid)await loc('lvGroup').selectOption(init.gid);
 await go('manual');await btn('继续编辑').waitFor();await count(2);
 const after=await read('05-restart','manual');assert.equal(after.version,draft.version);
 await btn('继续编辑').click();await loc('lv_reply').waitFor();assert.equal(await loc('lv_reply').inputValue(),'请在报名页提交申请。');
 await btn('标记已处理').click();await count(1);await ensure('manual');
 assert.equal(await btn('写回复').count(),1);await read('06-after','manual');
 pass('Draft and version survive a full host restart. Explicit handling removes one item only.');
 await go('mention');await btn('处理记录 1').click();await hits('请在报名页提交申请。').waitFor();
 const closed=await read('07-history','answered');assert(closed.screen.includes('建议补充调班条件'));
 await btn('可用拟答 2').click();
 await entry('领取讲义','复制答案').click();await room.getByText('已复制，未发送。',{exact:true}).waitFor();
 assert.equal(await page.evaluate(()=>window.copyTest),'打开课程页，在「本周资料」中领取讲义。');
 assert.equal(seed('after-qa-copy').review.length,2);
 await entry('领取讲义','标记已处理').click();await loc('lv_operator').fill('合成值班员');await btn('确认处理').click();
 await btn('处理记录 2').waitFor();await btn('可用拟答 1').waitFor();await count(1);
 pass('Completed replies are in history. Copying a reviewed answer does not handle it.');
 await entry('如何提交作业','转人工').click();await loc('lv_operator').fill('合成运营');await loc('lv_note').fill('本期入口需要核实');await btn('确认转人工').click();
 await count(2);await hits('暂无可用拟答').waitFor();await shot('08-empty-answers');await btn('查看待人工').click();await ensure('manual');
 const referred=await read('09-transfer','manual');
 assert(referred.screen.includes('如何提交作业')&&!referred.screen.includes('在课程页打开')&&referred.screen.includes('负责人认为'));
 await entry('如何提交作业','写回复').click();assert.equal(await loc('lv_note').inputValue(),'本期入口需要核实');
 await btn('无需回复').click();await count(1);await ensure('manual');
 pass('Rejected drafts leave the reference list, keep the operator note and never expose an old copy action.');
 await go('attendance');await btn('核对原话').click();await btn('核对登记').waitFor();await count(1);
 const register=await read('10-checks','checks');assert.equal(register.ids.length,1);assert(register.screen.includes('写作打卡'));
 await btn('核对登记').click();assert.equal(await loc('lvDecision').inputValue(),'打卡');await btn('取消').click();await btn('核对登记').waitFor();
 await btn('核对登记').click();await loc('lv_member').fill('夏木');await loc('lv_operator').fill('合成运营');await btn('保存登记').click();
 await hits('登记已核对完毕').waitFor();await btn('返回每日打卡').click();await count(1);
 assert.deepEqual(seed('after-mark').reader.report.checkins.sort(),['小岚','夏木'].sort());
 await go('follow');assert((await room.locator('.lvcontent').innerText()).includes('打卡 2 人'));
 pass('Attendance review, cancel and save are independent. Study follow-up receives the correction.');
 await go('manual');await count(1);await loc('lvGroup').selectOption(init.other);await hits('群消息趋势').waitFor();await go('manual');
 await hits('当前没有待人工问题').waitFor();await count(0);await shot('11-other');
 await go('mention');await btn('可用拟答 0').waitFor();await btn('处理记录 0').waitFor();
 await loc('lvGroup').selectOption(init.gid);await hits('群消息趋势').waitFor();await go('manual');await count(1);
 pass('Two owners, same group label, no shared drafts, questions or counts.');
 const failView=async route=>route.request().postDataJSON().action==='view'?route.fulfill({status:503,json:{error:'synthetic unavailable'}}):route.fallback();
 await page.route('**/api/live',failView);await btn('刷新数据').click();await hits('列表暂不可用').waitFor();
 assert.equal(await nav('manual').innerText(),'待人工');assert.equal(await btn('写回复').count(),0);await shot('12-unavailable');
 await page.unroute('**/api/live',failView);await btn('刷新数据').click();await count(1);await btn('写回复').waitFor();
 pass('Unavailable view clears cards and counts; explicit refresh recovers.');
 for(const w of [1050,780,650,1330]){
   await page.setViewportSize({width:w,height:800});await fit('manual-'+w)
 }
 await btn('写回复').click();await writeReply('补课时段需要核实。');await loc('lv_note').fill('补充补课安排');
 await btn('标记已处理').click();await hits('当前没有待人工问题').waitFor();await count(0);await read('13-empty','manual');
 await go('report');await room.getByText(/补充补课安排/).first().waitFor();
 const report=await read('14-report','');
 assert(report.screen.includes('未发送')&&report.screen.includes('建议补充调班条件'));
 const final=seed('final');
 assert.equal(final.reader.report.inbox.answered.length,4);assert.equal(final.reader.report.inbox.checks.length,0);
 assert(!final.reader.report.inbox.manual.length&&!final.reader.report.inbox.mention.length);
 assert(!final.reader.report.unknown.some(q=>q.q.includes('写作打卡')));
 assert(!r.blocked.length&&!r.pageErrors.length&&!r.calls.some(x=>['start','send','scan','plan','directoryRead','probe'].includes(x)));
 pass('No horizontal overflow on the tested list sizes. Report, DB and read interface agree. No client or send paths.');
}
run().catch(async er=>{
 r.failure=String(er.stack).replace(/#[\w-]{18,}/g,'#omitted').slice(0,1100);
 r.diagnostic=await page?.locator('#liveRoom .lvwarning,#liveRoom .zxdAlert').allTextContents().catch(()=>[]);write();console.log(r.failure,r.diagnostic,r.pageErrors);process.exitCode=1;
 if(page&&!page.isClosed())await shot('blocked').catch(()=>{})
}).finally(async()=>{
 try{await stop()}finally{if(browser?.isConnected()){const ctl=await browser.newBrowserCDPSession();await ctl.send('Browser.close').catch(()=>{});await browser.close().catch(()=>{})}
 if(chrome){if(chrome.exitCode===null&&chrome.signalCode===null)await once(chrome,'exit');r.chromeExit=chrome.exitCode}
 r.exit=process.exitCode||0;write()}
})

