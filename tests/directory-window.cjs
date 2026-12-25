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
 const prep=require('child_process').spawnSync(e.LAB_PY,['-I','-B','-X','utf8',p(root,'tests','directory_fixture.py')],{windowsHide:true,cwd:lab,env:e,encoding:'utf8'});
 r.generator={output:prep.stdout,err:prep.stderr,pid:prep.pid,status:prep.status};write();assert.equal(prep.status,0);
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

 await boot(0);
 const room=()=>loc('liveRoom'),btn=x=>room().getByRole('button',{name:x,exact:typeof x==='string'});
 const panel=()=>loc('zxDirectory');
 const dir=x=>panel().getByRole('button',{name:x,exact:typeof x==='string'});
 const bring=async name=>{await panel().scrollIntoViewIfNeeded();await panel().locator('h3').evaluate(x=>x.scrollIntoView({block:'start'}));await shot(name)};
 const summary=t=>panel().locator('.zxdSummary').filter({hasText:t}).first().waitFor();
 const waitFree=()=>page.locator('#zxDirectory[aria-busy=false]').waitFor();
 const setFile=async file=>{await waitFree();await loc('zxMemberFile').setInputFiles(p(lab,file))};
 const snap=async name=>{
   const gid=await loc('lvGroup').inputValue();
   const result=await page.evaluate(async gid=>{
      const {cfg,report,serial}=await api('live',{action:'view',gid});
      const d=await api('live',{action:'directoryList',gid,serial});
      return {gid,serial,cfg,report,d}
   },gid);
   fs.writeFileSync(p(out,name+'.json'),JSON.stringify(result,null,2));return result
 };
 await btn('新建群设置').click();await loc('zxNewGroup').fill('合成大群');await loc('lv_admin').fill('虚构运营');
 assert(await loc('zxReadPanel').isDisabled(),'offline mode must disable native reads');
 await loc('zxHeadCount').fill('520');await loc('zxHeadCount').press('Tab');
 await setFile('synthetic.xlsx');await summary('可匹配 520');await waitFree();
 assert((await panel().innerText()).includes('数量相符'));
 assert.equal(await loc('lv_roster').inputValue(),'');assert(!await loc('lv_confirmed').isChecked());
 assert.equal(await panel().locator('.zxdRow').count(),21);
 await bring('01-preview');await dir('末页').click();
 await panel().getByText('虚构0520',{exact:true}).waitFor();
 await loc('zxMemberFilter').selectOption('manual');await panel().getByText(/没有符合条件的成员/).waitFor();
 await loc('zxMemberFilter').selectOption('auto');await loc('zxMemberSearch').fill('虚构0520');
 assert.equal(await panel().locator('.zxdRow').count(),2);await bring('02-last');
 pass('520 silent students, count check, 20 rows per page, search and filter. Preview keeps the roster empty.');
 await loc('zxUseDirectory').click();await loc('lv_task').waitFor();
 assert.equal((await loc('lv_roster').inputValue()).split('\n').length,520);
 assert(!await loc('lv_confirmed').isChecked());await loc('lv_task').fill('离线打卡');await loc('lv_confirmed').check();
 assert.equal(await loc('lv_enable').count(),0);await shot('03-task');
 await btn('保存群设置').click();await room().getByText('群消息趋势').waitFor();
 const v1=await snap('v1');assert.equal(v1.cfg.confirmed,true);assert.equal(v1.cfg.task,'离线打卡');
 assert.equal(v1.d.rows.length,520);assert.equal(v1.d.summary.complete,false);assert(!v1.report.send);assert.deepEqual(v1.report.checkins,[]);
 pass('Explicit adoption + confirmation commits 520 names with zero submissions. No model and no sends.');
 await btn('成员数据').click();await summary('可匹配 520');
 const grid=room().locator('.lvtable');
 assert.equal(await grid.locator('.lvtrow').count(),51);
 await btn('下一页登记').click();await grid.getByText('成员0051',{exact:true}).waitFor();
 await room().getByLabel('筛选成员姓名').fill('成员0520');await grid.getByText('成员0520',{exact:true}).waitFor();
 assert.equal(await grid.locator('.lvtrow').count(),2);await room().getByLabel('筛选成员姓名').fill('');
 pass('Daily roster renders 50 at a time. Member 520 searchable without loading all 520 rows.');
 await setFile('rename.csv');await loc('zxSaveDirectory').waitFor();await waitFree();
 await loc('zxMemberSearch').fill('改名样例');await panel().getByText('改名样例',{exact:true}).waitFor();
 await bring('04-rename');
 await loc('zxSaveDirectory').click();await loc('zxSaveDirectory').waitFor({state:'detached'});
 await summary('可匹配 520');await waitFree();
 const v2=await snap('v2');assert.equal(v2.serial,v1.serial+1);assert.equal(v2.d.rows.at(-1).nick,'改名样例');
 assert.equal(v1.d.rows.at(-1).ref,v2.d.rows.at(-1).ref);assert.deepEqual({...v2.cfg,directory:null},{...v1.cfg,directory:null});
 pass('CSV rename saves the member directory only. Same local ID, same task/roster/binding/config.');
 await setFile('rename.csv');await panel().getByText(/与已存名单相同/).waitFor();await waitFree();
 await loc('zxSaveDirectory').click();await loc('zxSaveDirectory').waitFor({state:'detached'});await summary('可匹配 520');
 assert.deepEqual((await snap('repeat')).d,v2.d);assert.equal((await snap('repeatSerial')).serial,v2.serial);
 pass('Identical re-import leaves serial and directory unchanged.');
 await waitFree();await dir('粘贴名单').click();
 await loc('zxMemberPaste').fill('姓名\t群昵称\t学号\n成员0520\t核实名\t\n白露\t相同\tB01\n桃子\t相同\tB02\n云朵\t一朵\tD03\n橙子\t橙汁\tD03');
 await dir('预览粘贴内容').click();await summary('待核对 5');await waitFree();await dir('只看待核对').click();
 await dir('核对 · 第 2 行').click();await panel().getByLabel('选择本群已有成员').fill('成员0520');
 await dir('对应已有成员').click();await summary('待核对 4');await waitFree();
 await bring('05-review');await dir('取消导入').click();await summary('可匹配 520');await waitFree();
 assert.deepEqual((await snap('cancelled')).d,v2.d);
 pass('Paste, conflict filter, manual matching and cancel preserve the previous roster.');
 await setFile('synthetic.xlsx');await loc('zxSaveDirectory').waitFor();await waitFree();
 await loc('zxMemberFile').setInputFiles({name:'bad.xls',mimeType:'application/octet-stream',buffer:Buffer.from('invalid')});
 await panel().getByRole('alert').filter({hasText:'请选择'}).waitFor();await waitFree();
 assert.equal(await loc('zxSaveDirectory').count(),0,'stale preview must not remain actionable');
 await dir('取消导入').click();await summary('可匹配 520');await waitFree();
 pass('An invalid later file cannot commit an old preview.');
 await btn('群设置').click();await summary('可匹配 520');
 assert.equal((await loc('lv_roster').inputValue()).split('\n').length,520);assert(await loc('lv_confirmed').isChecked());
 await stop();await boot(0,'r');await btn('成员数据').click();await summary('可匹配 520');
 const v3=await snap('restart');assert.deepEqual(v3.cfg,v2.cfg);assert.deepEqual(v3.d,v2.d);assert.equal(v3.serial,v2.serial);
 await loc('zxMemberSearch').fill('改名样例');await panel().getByText('改名样例',{exact:true}).waitFor();
 await bring('06-restart');
 assert(!r.blocked.length&&!r.pageErrors.length&&!r.calls.some(x=>['start','send','scan','plan','review'].includes(x)));
 pass('Restart retained the same directory, group version and roster. No WeChat capture, send or model request.');
 await loc('lvGroup').selectOption('');await loc('zxCommand').waitFor();
 await loc('zxNewGroup').fill('虚构昵称群');await loc('lv_admin').fill('运营');
 await loc('zxHeadCount').fill('520');await loc('zxHeadCount').press('Tab');
 await dir('粘贴名单').click();
 const names=['运营','重名来客','重名来客',...Array.from({length:517},(_,i)=>'画画'+(i+1))];
 await loc('zxMemberPaste').fill(['群昵称',...names].join('\n'));
 await dir('预览粘贴内容').click();await summary('待核对 519');await waitFree();
 await dir('批量核实 517 个唯一新昵称').click();await summary('可匹配 517');await summary('待核对 2');await waitFree();
 assert(await loc('zxUseDirectory').isDisabled());
 await dir('只看待核对').click();assert.equal(await panel().locator('.zxdRow').count(),3);await bring('07-nicknames');
 await btn('保存群设置').click();await room().getByText('群消息趋势').waitFor();
 const b=await snap('nicknames');assert.equal(b.d.rows.length,520);
 assert.equal(b.cfg.roster,'');assert(!b.cfg.confirmed);assert.equal(b.d.summary.admins,1);
 assert.equal(b.d.summary.manual,2);assert.equal(b.d.summary.auto,517);
 assert(!b.d.rows[1].label&&!b.d.rows[2].label);
 pass('Second group: user confirms 517 unique new nicknames, 1 administrator excluded, both duplicates kept for manual checks. No automatic task.');
 await loc('lvGroup').selectOption(v1.gid);await btn('成员数据').click();await summary('可匹配 520');
 const v4=await snap('return');assert.deepEqual(v4.cfg,v2.cfg);assert.deepEqual(v4.d,v2.d);
 assert(!r.blocked.length&&!r.pageErrors.length&&!r.calls.some(x=>['start','send','scan','directoryRead','plan','review'].includes(x)));
 pass('Switching back to first group preserves both snapshots and selected task.');
 await require('./renewal261.cjs')({loc,btn,room,dir,summary,panel,bring,snap,waitFree,pass,stop,boot,r,assert});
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
