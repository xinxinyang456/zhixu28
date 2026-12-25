'use strict';
const fs=require('fs'),path=require('path'),http=require('node:http'),assert=require('node:assert/strict'),crypto=require('node:crypto'),{spawn}=require('node:child_process'),{once}=require('node:events');
const e=process.env,p=path.join,root=fs.realpathSync(e.LAB_PROJECT),out=e.LAB_LOG,lab=fs.realpathSync(e.LAB_HOME);
assert.equal(lab,process.cwd());assert.equal(path.dirname(lab),p(root,'lab'));assert.equal(path.dirname(out),p(root,'evidence'));
assert(['source','exe'].includes(e.LAB_MODE));for(const k of ['HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','LARKSUITE_CLI_CONFIG_DIR','XDG_CACHE_HOME'])assert(e[k]===lab||e[k].startsWith(lab+path.sep));
const {chromium}=require(p(e.NODE_PATH,'playwright'));
const key='mock-'+crypto.randomUUID();
const fixture=p(lab,'mock.sqlite'),vault=p(lab,'test-storage','Settings','ai.bin'),r={mode:e.LAB_MODE,lab,pid:process.pid,steps:[],calls:[],boots:[],blocked:[],pageErrors:[]};
assert(!fs.existsSync(vault)&&!fs.existsSync(fixture));
const msgs=[{message_id:'m1',sender:'演练甲',sender_id:'u1',timestamp:'2031-02-03T10:00:00+08:00',type:'text',content:'群公告 今天的练习 21:00 截止。'}];
msgs[0].timestamp=new Date(Date.now()-3000).toISOString();
fs.mkdirSync(p(lab,'fresh'));
const write=()=>fs.writeFileSync(p(out,'run.json'),JSON.stringify(r,null,2));
const pass=x=>{r.steps.push(x);write();console.log('PASS',x)};
const server=http.createServer((req,res)=>{
 let content='';req.setEncoding('utf8');req.on('data',b=>content+=b);req.on('end',()=>{
   const authorized=req.headers.authorization==='Bearer '+key;
   const data=JSON.parse(content);
   const i=JSON.parse(data.messages[1].content);assert(authorized);
   const answer=i.request?{task:'读书打卡',due:'21:00',lead:'提前 30 分钟',roster:'named',names:['阿文','小北','子昂']}:i.candidates?{id:i.text.includes('截止')?'告0':'invented',draft:'必须丢弃编造文字'}:{intents:[i.text.includes('打卡')?'打卡':i.text.includes('请假')?'请假':'提问']};
   if(i.request){assert(!JSON.stringify(i).includes('演练甲'));r.planCall=i}else r.calls.push({question:i.text,role:i.candidates?'qa':'interpret'});write();
   res.setHeader('Content-Type','application/json');
   res.end(JSON.stringify({choices:[{message:{content:JSON.stringify(answer)}}]}))
 })
});
let chrome,browser,ctx,page,app,done;
const sleep=n=>new Promise(resolve=>setTimeout(resolve,n));
const loc=id=>page.locator('#'+id);
const shot=async name=>page.screenshot({path:p(out,name+'.png'),animations:'disabled'});
const note=async label=>loc('aiFeedback').filter({hasText:label}).waitFor();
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
 page.on('pageerror',err=>r.pageErrors.push(err.name));
 await page.goto(u.href);
 await loc('liveRoom').getByRole('button',{name:'微信',exact:true}).waitFor();
 const raw=await page.request.post(u.origin+'/api/ai',{data:{action:'read'}});assert.equal(raw.status(),403);
 await loc('aiCenter').waitFor({state:'attached'});assert.equal(await loc('aiCenter').textContent(),'配置中心');
 await loc('tfMessages').waitFor();
 if(n===0&&suffix==='r'){
    await loc('tfMessages').locator('.tfMsg').first().waitFor();
    assert.equal(await loc('tfGroups').locator('button').count(),1);
    assert.equal(await page.getByText('从当前微信群开始').count(),0);
    return
 }
 if(n===0){await page.getByText('从当前微信群开始').waitFor();return}
 if(n===1){
    await page.getByText('从当前微信群开始').waitFor();
    assert.equal(await loc('tfGroups').locator('button').count(),0);
    assert.equal(await page.locator('#toWx,#zxChats,#tfPeople').count(),0);
    assert.equal(await page.getByText(/微信档案|历史核对|导入历史|消息工作台/).count(),0);
    const refused=await page.evaluate(async()=>{
      const out=[];
      for(const [route,d] of [['status',{source:'wx'}],['live',{action:'reconcile'}],['live',{action:'bind'}],['live',{action:'groups'}],['live',{action:'threadMessages',channel:'history'}]]){
          try{await api(route,d);out.push('accepted')}catch(err){out.push(err.message)}
      }return out
    });
    assert(refused.every(x=>x==='该来源已停用。'));r.retired=refused;
    await shot('01-entry');
    pass('old archive ignored, no picker, five retired source requests refused')
 }
 await loc('liveRoom').getByRole('button',{name:'配置中心',exact:true}).click();
 await page.waitForFunction(()=>!document.getElementById('aiFields').disabled);
 assert((await loc('aiScope').innerText()).includes('隔离测试'));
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
 write();await new Promise((ok,fail)=>{server.on('error',fail);server.listen(0,'127.0.0.1',ok)});pass('mock listening');
 const address='http://127.0.0.1:'+server.address().port;
 r.mock=address;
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

 seed('init');const original=fs.readFileSync(fixture);await boot(1);page.on('dialog',d=>d.accept());
 await loc('aiProvider').selectOption('custom');await loc('aiUrl').fill(address+'/v1');
 await loc('aiKey').fill(key);await loc('aiModel').fill('demo-chat');await loc('aiSave').click();await note('配置已保存');
 await page.keyboard.press('Escape');
 await loc('liveRoom').waitFor();
 let room=loc('liveRoom');const btn=x=>room.getByRole('button',{name:x,exact:typeof x==='string'});
 await btn('群设置').click();await loc('zxCommand').waitFor();
 const fold=x=>room.locator('summary').filter({hasText:x}).click();
 await btn('识别当前微信群').click();await room.getByText(/离线演练不访问微信/).waitFor();
 await loc('zxNewGroup').fill('合成读书营');
 await loc('lv_admin').fill('小序');
 assert.equal(await room.locator('#lv_enable,#lv_scheduled').count(),0);assert(await loc('lv_daily').isVisible());
 const today22=await page.evaluate(()=>new Date(Date.now()+28800000).toISOString().slice(0,10));
 await btn('复用公告').click();await fold('管理已核实公告');
 await loc('lv_notice').fill(today22+' | '+msgs[0].content);await loc('lv_notice').blur();
 await btn('用于任务').click();
 await loc('zxCommand').fill('今天读书打卡，提前 30 分钟提醒，名单：阿文、小北、子昂');
 assert.equal(await loc('zxMode').inputValue(),'model');await shot('01-setup');
 await btn('生成任务').click();await loc('lv_task').waitFor();
 assert.equal(r.planCall.notice,msgs[0].content);
 assert.equal(await loc('lv_task').inputValue(),'读书打卡');assert.equal(await loc('lv_due').inputValue(),'21:00');
 assert.equal(await loc('lv_lead').inputValue(),'30');assert.equal(await loc('lv_roster').inputValue(),'阿文\n小北\n子昂');
 assert(!await loc('lv_confirmed').isChecked());await room.getByText(/20:30 本机提醒/).waitFor();await loc('lv_confirmed').check();await shot('01-plan');
 pass('standalone group setup, reviewed notice and scoped model task with roster, due and reminder');
 await btn('复用公告').click();assert((await loc('lv_notice').inputValue()).includes('群公告'));
 const now=await page.evaluate(()=>new Date(Date.now()+28800000).toISOString().slice(0,10));
 await loc('lv_notice').fill(now+' | 今天的练习 21:00 截止。');
 assert.equal(await loc('lv_taskday').inputValue(),now);
 await shot('01-config');
 await btn('保存群设置').click();
 await room.getByText('群消息趋势').waitFor();
 // A new V28 group has no model grant. Seed a legacy authorized group only
 // through the full API contract, against the loopback-only mock for V27 coverage.
 const prev=await page.evaluate(async gid=>{
   const snapshot=await api('live',{action:'view',gid});
   if(snapshot.cfg.enable||snapshot.cfg.scheduled)throw Error('unexpected grant');
   const m=await api('ai',{action:'read'});
   return api('live',{...snapshot.cfg,action:'save',gid,serial:snapshot.serial,modelRevision:m.revision,enable:true})
 },await loc('lvGroup').inputValue());
 assert(prev.serial>1);
 await btn('群设置').click();await room.getByText(/已检查 0 条记录/).waitFor();assert.equal(await loc('lv_admin').inputValue(),'小序');
 assert.equal(await room.locator('.zxPicked').innerText(),'合成读书营');assert.equal(await loc('lv_group').count(),0);
 await btn('保存群设置').click();await room.getByText('群消息趋势').waitFor();
 const same=await page.evaluate(gid=>api('live',{action:'view',gid}),prev.gid);
 assert(same.cfg.enable&&!same.cfg.scheduled&&same.cfg.notice.includes('21:00'));
 await btn('运营总览').click();await room.getByText('群消息趋势').waitFor();
 await btn('开始监听').click();await room.getByText(/禁止连接真实微信/).waitFor();pass('saved scoped model and notice, real WeChat start denied in fixture');
 function seed(a){
   const w=require('node:child_process').spawnSync(e.LAB_PY,['-I','-B','-X','utf8',p(root,'tests','live_seed.py'),a],{cwd:lab,env:e,encoding:'utf8',windowsHide:true,timeout:25000});
   fs.writeFileSync(p(out,a+'.log'),w.stderr||String(w.error||''));assert.equal(w.status,0,'see '+a+'.log');return w.stdout
 }
 await btn('微信').click();await room.getByRole('button',{name:/监听记录 0/}).click();
 const started=Date.now();seed('seed');
 await loc('tfMessages').getByText('@小序 今天打卡',{exact:true}).waitFor();
 r.displayFromInjection=Date.now()-started;
 await loc('tfMessages').getByText('@ 拟答',{exact:true}).waitFor({timeout:15000});
 r.replyFromInjection=Date.now()-started;
 await btn(/待人工 \(1\)/).waitFor();await loc('tfMessages').locator('.tfDraft').filter({hasText:'今天的练习 21:00 截止。'}).waitFor();const processed=loc('tfMessages').getByRole('button',{name:'处理记录',exact:true});
 await processed.nth(3).waitFor({timeout:18000});
 assert.equal(await processed.count(),4);await processed.first().click();
 await loc('modalBody').getByText(/运营事项.*未发送/).waitFor();
 await shot('15-handoff');await page.getByRole('button',{name:'知道了',exact:true}).click();
 pass('four exact mentions have local rule receipts, visible and unsent');
 await shot('01-realtime');assert.equal(await loc('tfMessages').locator('.tfMention').count(),3);
 assert.equal(await loc('tfMessages').getByText('自动登记 · 阿文 · 打卡',{exact:true}).count(),1);
 assert.equal(await room.getByText(/历史消息/).count(),0);pass('collector @ and draft in WeChat conversations without archive');
 await btn('群消息').click();
 await room.getByText('今天的练习 21:00 截止。',{exact:true}).waitFor({timeout:30000});
 await btn(/待人工 \(1\)/).waitFor({timeout:30000});
 await shot('02-stream');
 assert.equal(r.calls.length,5);assert(!r.calls.some(x=>/旧的|辛苦|小序同学|今天打卡/.test(x.question)));
 assert(!(await room.innerText()).includes('必须丢弃'));
 pass('Collector events, 4 exact @ (1 local, 3 with loopback doubles), 2 retrievals, approved announcement and no invented reply');
 await btn(/待人工 \(1\)/).click();
 await room.getByText('@小序 是否可以退费？').waitFor();await shot('03-human');
 assert.equal(await btn('人工登记').count(),0);assert.equal(await btn('用作群公告').count(),0);
 await btn('写回复').click();await loc('lv_operator').fill('合成运营');await loc('lv_reply').fill('需要核对具体适用条件。');await loc('lv_note').fill('补写规则');await btn('暂存回复').click();
 await btn('继续编辑').waitFor();await btn(/待人工 \(1\)/).waitFor();await btn('群消息').click();
 const card=room.locator('.lvcard').filter({hasText:'今天打卡'});await card.getByRole('button',{name:'人工登记'}).click();
 await loc('lv_operator').fill('合成运营');await btn('保存登记').click();await room.getByText('已确认 · 阿文 · 打卡').waitFor();
 await btn('运营日报').click();await room.getByText('阿文',{exact:false}).first().waitFor();await shot('04-report');
 fs.writeFileSync(p(out,'verified.json'),seed('verify'));pass('human review, attendance, note, live reader and report agree');
 await btn('运营总览').click();await room.getByText('群消息趋势').waitFor();await shot('05-overview');
 await btn('成员数据').click();await room.getByText('已确认 打卡').waitFor();
 await room.getByPlaceholder('筛选成员姓名').fill('阿文');await room.getByRole('button',{name:'查消息'}).click();
 await room.getByText('@小序 今天打卡',{exact:true}).waitFor();
 await btn('每日打卡').click();await room.getByText('已确认 打卡').waitFor();
 await btn('学情跟进').click();await room.getByText(/已确认打卡 1 人/).waitFor();
 await shot('06-check');pass('overview, member, search, attendance and follow-up');
 await btn('微信').click();await btn('窗口捕捉').click();await loc('switch').filter({hasText:'选择群窗口'}).waitFor();
 const fit=async label=>{
   const widths=await page.evaluate(()=>Array.from(document.querySelectorAll('#archiveDesk, #archiveDesk header.top, #archiveDesk #work, #archiveDesk #welcome,.deskHead')).filter(el=>el.clientWidth).map(el=>({view:el.id||el.className,client:el.clientWidth,scroll:el.scrollWidth})));
   (r.widths||=[]).push({label,widths});write();assert(widths.every(w=>w.scroll<=w.client+3),label);
 };
 const tab=x=>page.locator('#archiveDesk').getByRole('button',{name:x,exact:true});
 await fit('window 1330');await shot('09-window');
 assert.equal(await btn('微信').getAttribute('aria-current'),'page');
 assert.equal(await tab('窗口捕捉').getAttribute('aria-pressed'),'true');
 await page.setViewportSize({width:1100,height:720});await fit('window 1100');await shot('07-compact');
 await page.setViewportSize({width:1330,height:875});
 await tab('群对话').click();await loc('tfMessages').getByText('@小序 今天打卡',{exact:true}).waitFor();
 await btn('飞书').click();await loc('welcome').waitFor();await fit('feishu');await shot('08-feishu');
 assert.equal(await btn('飞书').getAttribute('aria-current'),'page');assert.equal(await btn('微信').getAttribute('aria-current'),null);
 await btn('微信').click();await loc('tfMessages').getByText('@小序 今天打卡',{exact:true}).waitFor();
 assert.equal(await btn('微信').getAttribute('aria-current'),'page');
 pass('WeChat conversations -> window capture -> conversations -> Feishu -> WeChat, state and widths');
 await stop();await boot(2);await page.keyboard.press('Escape');await loc('liveRoom').waitFor();
 const reopened=loc('liveRoom');room=reopened;
 await loc('tfMessages').getByText('@小序 今天打卡',{exact:true}).waitFor();assert.equal(await loc('tfMessages').locator('.tfMention').count(),4);
 await loc('tfFind').fill('今天打卡');await page.waitForFunction(()=>document.querySelectorAll('#tfMessages .tfMsg').length===1);
 await reopened.getByRole('button',{name:'运营日报'}).click();
 await loc('liveRoom').getByText(/补写规则/).first().waitFor();
 fs.writeFileSync(p(out,'verified-restart.json'),seed('verify'));assert(original.equals(fs.readFileSync(fixture)));pass('archive fixture byte-identical after restart');
 assert(!r.blocked.length&&!r.pageErrors.length&&r.calls.length===5);pass('host restart keeps report without repeating model requests');
 await reopened.getByRole('button',{name:'群设置',exact:true}).click();
 await loc('zxCommand').waitFor();
 assert.equal(await loc('lv_admin').inputValue(),'小序');
 await fold('额外设置');await loc('zxMode').selectOption('local');assert(!await room.locator('.zxAttached .lvtext').count());
 await loc('zxCommand').fill('明晚十点半前交读书笔记，提前半小时提醒，沿用上次名单');
 await btn('生成任务').click();await room.locator('.zxOutcome').filter({hasText:'本机提取'}).waitFor();
 assert.equal(await loc('lv_due').inputValue(),'22:30');assert.equal(await loc('lv_lead').inputValue(),'30');await room.getByText(/22:00 本机提醒/).waitFor();
 assert.equal(await loc('lv_roster').inputValue(),'阿文\n小北\n子昂');assert(!await loc('lv_confirmed').isChecked());
 await loc('lvGroup').selectOption('');await loc('zxCommand').waitFor();
 assert.equal(await loc('lv_roster').inputValue(),'');
 await loc('zxNewGroup').fill('合成朝读营');await loc('lv_admin').fill('合成运营');
 await btn('保存群设置').click();await room.getByText('群消息趋势').waitFor();assert.equal(await loc('lvGroup').locator('option').count(),3);
 await btn('群设置').click();await loc('zxCommand').waitFor();assert.equal(await loc('lv_admin').inputValue(),'合成运营');
 assert.equal(await loc('lv_enable').count(),0);assert(!await loc('lv_confirmed').isChecked());assert.equal(await loc('lv_notice').inputValue(),'');
 assert(!r.blocked.length&&!r.pageErrors.length&&r.calls.length===5);
 pass('next-day plan, fresh confirmation, new group with no copied notices');
 await stop();await boot(0);room=loc('liveRoom');await shot('11-independent');
 await btn('新建群设置').click();
 await loc('zxNewGroup').fill('独立自习班');await loc('lv_admin').fill('小序');await btn('保存群设置').click();await room.getByText('群消息趋势').waitFor();
 await btn('微信').click();await loc('tfMessages').getByText('暂无监听记录').waitFor();seed('empty-base');
 assert.equal(await btn('检测监听').count(),0);
 assert(await page.evaluate(async()=>{try{await api('live',{action:'probe'});return false}catch(e){return e.message.includes('禁止连接真实微信')}}));
 pass('No manual probe button. Legacy probe is blocked before desktop access in fixture mode.');
 await btn('开始监听').click();await room.getByText(/禁止连接真实微信/).first().waitFor();
 pass('One-click request reaches the isolation guard; no real capture.');
 const list24=await page.evaluate(()=>api('live',{action:'threads'}));
 const obj24=list24.items.find(t=>t.name==='独立自习班');
 const fail24={gid:obj24.gid,serial:obj24.serial,count:5,diagnostic:{diff:'第 1 个字符起不同',expectedLen:5,observedLen:5,layout:'分栏线 · 125%'}};
 const state24=async route=>{
    if(route.request().postDataJSON().action!=='threads')return route.fallback();
    return route.fulfill({json:{...list24,failedProbe:fail24,note:'W13 · 群名不匹配'}})
 };
 await page.route('**/api/live',state24);
 await btn('查看差异').click();
 await page.getByText('群标题差异 · 知序 28',{exact:true}).waitFor();
 await page.locator('#modal .wxCompare').getByText('第 1 个字符起不同').waitFor();
 await shot('14b-retry-mismatch');
 await page.getByRole('button',{name:'知道了',exact:true}).click();
 fail24.serial+=1;
 await btn('查看差异').waitFor({state:'hidden'});
 await page.unroute('**/api/live',state24);
 pass('mocked failure detail follows group version and disappears on stale serial');
 await loc('tfMessages').getByText('@小序 这是历史问题').waitFor();assert.equal(await loc('tfMessages').locator('.tfMention').count(),0);
 const commit=Number(seed('empty-push').trim());
 await loc('tfMessages').getByText('@小序 今天打卡',{exact:true}).waitFor();
 const seen=Date.now();
 r.noArchiveDelayMs=seen-commit;
 const measure=JSON.parse(fs.readFileSync(p(out,'synthetic-crop.json'),'utf8'));
 r.timings={...measure,visibleAt:seen,afterPoll:commit,totalMs:seen-measure.cropStarted,ocrMs:measure.ocrDone-measure.cropStarted,displayMs:seen-commit};write();
 assert.equal(await loc('tfMessages').locator('.tfMention').count(),1);assert((await loc('tfMessages').innerText()).includes('待核对登记'));assert.equal(await loc('tfMessages').locator('.tfMsg').count(),4);
 await btn(/待人工 \(0\)/).waitFor();await shot('12-independent');await btn('更新数据').click();
 await btn('每日打卡').click();await btn('核对原话').click();await room.getByText('@小序 今天打卡',{exact:true}).waitFor();
 const check=await page.evaluate(gid=>api('live',{action:'view',gid,filter:'checks'}),await loc('lvGroup').inputValue());
 assert.equal(check.report.manual.length,1);assert.equal(check.report.inbox.manual.length,0);
 assert.deepEqual(check.report.inbox.checks,[check.events[0].id]);
 await shot('13-independent-queue');
 r.ocrSmoke=await page.evaluate(()=>api('live',{action:'ocrSample'}));write();
 assert(r.ocrSmoke.recognized&&r.ocrSmoke.full&&r.ocrSmoke.v5&&r.ocrSmoke.edge&&r.ocrSmoke.panel);pass('host OCR engine reads fixed synthetic group title and count');assert(!r.blocked.length&&!r.pageErrors.length&&r.calls.length===5);
 assert(r.noArchiveDelayMs>=0&&r.noArchiveDelayMs<5000);pass('fresh host without source files, existing Bridge.poll -> automatic display within 5s, one @ task and no replay');
 await btn('群设置').click();await fold('额外设置');
 await loc('lv_task').fill('每日复盘');
 await room.locator('.zxPhraseHint').filter({hasText:'@小序 每日复盘'}).waitFor();await loc('lv_task').fill('测试打卡');
 await loc('lv_roster').fill('晴川\n帆帆\n小林\n小序');
 assert.equal(await loc('lv_selfMember').inputValue(),'');
 assert.equal(await loc('lv_selfMember').locator('option').count(),4);
 await room.locator('.zxPhraseHint').filter({hasText:'@小序 测试打卡'}).filter({hasText:'直接发“打卡”'}).waitFor();
 await loc('lv_selfMember').selectOption('帆帆');
 await fold('群昵称和姓名不同');await loc('lv_aliases').fill('清泉|晴川');
 await loc('lv_confirmed').check();assert.equal(await loc('lv_enable').count(),0);
 await shot('16-binding');await btn('保存群设置').click();
 await room.getByText('群消息趋势').waitFor();await btn('微信').click();
 const injected=JSON.parse(seed('empty-check25'));
 await loc('tfMessages').getByText('知道了',{exact:true}).waitFor();
 await loc('tfMessages').getByText('自动登记 · 晴川 · 打卡',{exact:true}).waitFor();
 await loc('tfMessages').getByText('自动登记 · 帆帆 · 打卡',{exact:true}).waitFor();
 assert.equal(await loc('tfMessages').locator('.tfMine .zxConfirmed').count(),1);
 assert.equal(await loc('tfMessages').getByText('自动登记 · 小林 · 打卡',{exact:true}).count(),2);
 assert.equal(await loc('tfMessages').locator('.zxReplyQuote').count(),3);
 const visual=await loc('tfMessages').locator('.zxReplyQuote').evaluateAll(nodes=>nodes.map(n=>{
   const m=n.previousElementSibling,q=getComputedStyle(n);
   return {text:n.textContent,main:m.textContent,after:n.getBoundingClientRect().top>=m.getBoundingClientRect().bottom,
     opacity:parseFloat(q.opacity),font:parseFloat(q.fontSize),body:parseFloat(getComputedStyle(m).fontSize),
     mine:n.closest('.tfMsg').classList.contains('tfMine'),ref:n.closest('.tfMsg').dataset.ref}
 }));
 assert(visual.every(x=>x.after&&x.opacity<1&&x.opacity>.55&&x.font<x.body));
 assert.equal(visual.filter(x=>x.mine).length,1);assert.equal(visual.at(-1).main,'知道了');
 await shot('17-bubble');
 const cross=async stage=>{
   const reader=JSON.parse(seed('empty-read25'));
   const view=await page.evaluate(gid=>api('live',{action:'view',gid}),injected.gid);
   const thread=await page.evaluate(({gid,serial})=>api('live',{action:'threadMessages',gid,serial,channel:'live'}),injected);
   assert.deepEqual(view.report,reader.reader.report);assert.equal(view.serial,reader.serial);
   assert.deepEqual([...view.report.checkins].sort(),['晴川','帆帆','小林'].sort());
   assert.equal(view.report.manual.length,2);assert.equal(view.report.unassigned,1);
   assert.equal(view.report.messages,11);assert.equal(thread.total,12);assert.equal(thread.manual,2);
   assert.equal(view.report.send,false);assert(!reader.reader.auto_send);
   assert.equal(view.report.task,'测试打卡');assert.equal(view.report.automatic.length,3);
   const registered=thread.items.filter(x=>x.automatic);assert.equal(registered.length,4);
   for(const x of registered){assert.equal(x.attendance.task,view.report.task);assert.equal(x.attendance.serial,view.serial);assert.equal(x.tagged,x.body.startsWith('@小序 '));assert.equal(!!x.team,x.tagged)}
   const byBody=s=>registered.filter(x=>x.body===s).map(x=>x.member);
   assert.deepEqual(byBody('打卡'),['帆帆']);assert.deepEqual(byBody('@小序 写作打卡 阿波罗号'),['晴川']);
   assert.deepEqual(byBody('复盘打卡'),['小林','小林']);
   for(const s of ['知道了','打卡吗？','今天不打卡']){const m=thread.items.find(x=>x.body===s);assert(m&&!m.automatic&&!m.tagged&&!m.team)}
   for(const x of visual){const found=thread.items.find(i=>i.id===x.ref);assert.equal(found.quote,x.text);assert.equal(found.body,x.main)}
   fs.writeFileSync(p(out,stage+'.json'),JSON.stringify({reader,view,thread,visual,injected},null,2));
   return reader.reader.version
 };
 // The read-only version includes saved follow-up drafts. A legitimate
 // scheduler write must land before freezing the restart baseline.
 const anchor=await page.evaluate(gid=>api('live',{action:'view',gid}),injected.gid);
 const dueNow=anchor.report.ready && anchor.report.follow==='提醒时间已到 · 请核对记录';
 r.followBarrier={serial:anchor.serial,day:anchor.day,reminder:dueNow,prior:!!anchor.saved.follow};
 write();
 if(dueNow){
   const settled=await page.waitForFunction(async gid=>{
     const view=await api('live',{action:'view',gid});
     return view.saved.follow?{serial:view.serial,day:view.day,at:view.saved.follow.at,
        group:view.saved.follow.data.group,sent:view.saved.follow.data.send}:false
   },injected.gid,{timeout:15000,polling:250});
   const entry=await settled.jsonValue();
   await settled.dispose();
   assert.equal(entry.serial,anchor.serial);assert.equal(entry.day,anchor.day);
   assert.equal(entry.group,anchor.report.group);assert.equal(entry.sent,false);
   r.followBarrier.saved=entry;write();
 }
 const version=await cross('checkin-pre-restart');
 await btn('每日打卡').click();await room.getByText('自动登记 打卡',{exact:true}).first().waitFor();
 assert.equal(await room.getByText('自动登记 打卡',{exact:true}).count(),3);
 for(const n of ['晴川','帆帆','小林'])assert((await room.locator('.lvtrow').filter({hasText:n}).innerText()).includes('自动登记'));
 assert((await room.locator('.lvtrow').filter({hasText:'小序'}).innerText()).includes('暂无确认记录'));
 await shot('18-attendance');
 for(const who of ['小序','帆帆','晴川']){
   await room.locator('.lvtrow').filter({hasText:who}).getByRole('button',{name:'查消息'}).click();
   await room.getByText('按成员归属 · '+who,{exact:true}).waitFor();
   if(who==='小序')await room.getByText('没有归属于该成员的记录').waitFor();
   else{
     await room.getByText('本机自动登记 · '+who+' · 打卡',{exact:true}).waitFor();
     assert.equal(await room.locator('.lvtext').filter({hasText:who==='帆帆'?/^打卡$/:/^@小序 写作打卡 阿波罗号$/}).count(),1)
   }
   await btn('每日打卡').click();await room.getByText('自动登记 打卡',{exact:true}).first().waitFor()
 }
 pass('25. Member lookup follows assigned speaker only. Mention target has no checkin records.');
 await btn('运营日报').click();
 await room.getByText(/其中本机自动登记 3 人/).first().waitFor();await shot('19-report');
 pass('25.1. Self, alias, bare text, new topics with payload and a repeated submission: 4 receipts / 3 members; negative, question and quoted-only ignored');
 await stop();await boot(0,'r');room=loc('liveRoom');
 await room.locator('.tfMsg .zxConfirmed').first().waitFor();
 const nextVersion=await cross('checkin-restart');assert.equal(version,nextVersion);
 r.attendance={version,nextVersion,auto:3,marks:4,pending:2,uncertain:1,quotes:visual.length};
 await btn('每日打卡').click();await room.getByText('自动登记 打卡',{exact:true}).first().waitFor();
 assert.equal(await room.getByText('自动登记 打卡',{exact:true}).count(),3);
 assert(!r.blocked.length&&!r.pageErrors.length&&r.calls.length===5);
 await btn('设置本人和名单').click();await loc('lv_selfMember').waitFor();
 assert.equal(await loc('lv_selfMember').inputValue(),'帆帆');
 assert.equal(await loc('lv_aliases').inputValue(),'清泉|晴川');
 await loc('lv_task').fill('每日速写');
 await room.locator('.zxPhraseHint').filter({hasText:'@小序 速写打卡'}).waitFor();
 assert(!await loc('lv_confirmed').isChecked());
 pass('25. Same isolated automatic registrations and read snapshot after host restart. No additional model calls');
}
run().catch(async er=>{
 r.failure=String(er.stack).replaceAll(key,'FAKE').replace(/#[\w-]{18,}/g,'#omitted').slice(0,1100);
 console.log(r.failure);process.exitCode=1;
 if(page&&!page.isClosed())await shot('blocked').catch(()=>{})
}).finally(async()=>{
 try{await stop()}finally{if(browser?.isConnected()){const ctl=await browser.newBrowserCDPSession();await ctl.send('Browser.close').catch(()=>{});await browser.close().catch(()=>{})}
 if(chrome){if(chrome.exitCode===null&&chrome.signalCode===null)await once(chrome,'exit');r.chromeExit=chrome.exitCode}
 server.close();r.exit=process.exitCode||0;write()}
})



