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
 r.dialogs=[];r.startRequests=[];
 page.on('dialog',async d=>{
   r.dialogs.push({type:d.type(),text:d.message().slice(0,34)});write();
   if(d.type()==='prompt')await d.accept('2');else await d.dismiss()
 });
 page.on('request',req=>{
    if(req.method()==='POST'&&req.url().endsWith('/api/live')){
      const {action,gid,serial,pages,requestedBy,alignOnError}=req.postDataJSON();
      if(action==='start'){r.startRequests.push({gid,serial,pages,requestedBy,alignOnError});write()}
    }
 });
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
 const init=seed('tapinit');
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
 const baseline=await view('');
 const orig=seed('before');
 const waitIdle=async()=>{await page.waitForFunction(()=>document.querySelector('#zxDirectory')?.getAttribute('aria-busy')==='false')};
 const inspect=async()=>{
    const matches=await room.getByText('核对群名与账号',{exact:true}).count();
    return {extra:matches,oldInputs:await room.locator('#lv_owner,#lv_group').count(),current:await room.locator('.zxPicked').innerText()}
 };
 const clickStart=async()=>{
   const messages=r.dialogs.length;
   await btn('开始监听').click();
   if(r.dialogs.length===messages)await room.getByText(/禁止连接真实微信/).first().waitFor()
 };
 await btn('开始监听').waitFor();
 r.probes=await btn('检测监听').count();
 await shot('01-wechat');
 await clickStart();
 r.afterThread=r.dialogs.length;
 await go('attendance');
 await clickStart();
 r.afterAttendance=r.dialogs.length;
 await nav('settings').click();
 await loc('lv_admin').waitFor();await waitIdle();
 r.settings=await inspect();write();await shot('02-settings');
  r.interface=await room.evaluate(el=>{
    const nav=Array.from(el.querySelectorAll('nav [data-tab],.lvnav [data-tab]'),b=>b.dataset.tab);
    return {next:nav[nav.indexOf('mention')+1],dailyVisible:!!el.querySelector('#lv_daily')?.getClientRects().length,
      oldSwitches:el.querySelectorAll('#lv_enable,#lv_scheduled').length,oldFaq:el.querySelectorAll('#lv_faq,#lv_link').length,
      extra:Array.from(el.querySelectorAll('summary')).some(s=>s.textContent==='额外设置'),
      reuse:Array.from(el.querySelectorAll('button')).some(s=>s.textContent==='复用公告')};
  });
  r.interface.dailyVisible=await loc('lv_daily').isVisible()&&!await loc('lv_daily').locator('xpath=ancestor::details').count();
  write();assert.deepEqual(r.interface,{next:'knowledge',dailyVisible:true,oldSwitches:0,oldFaq:0,extra:true,reuse:true});
 assert(await loc('zxReadPanel').isDisabled());
 // Real fixture mode stays locked. Create a separate instance of the bundled
 // directory component with a local transport only, without changing any host flags.
 await page.evaluate(({gid,serial,cfg})=>{
    const real=document.getElementById('zxDirectory');
    const info={gid,serial,owner:cfg.owner,group:cfg.group,admin:cfg.admin};
    const trial=window.trial={calls:[],mode:'closed',scope:info};
    const widget=window.createMemberDirectory({
        scope:()=>({...info}),summary:cfg.directory,fixture:false,
        saved:()=>{throw Error('unexpected save')},adopt:()=>{throw Error('unexpected adoption')},
        call:async(action,body)=>{
           if(action==='directoryRead'){
              trial.calls.push({gid:body.gid,serial:body.serial,requestedBy:body.requestedBy});
              if(trial.mode==='closed')throw Error('未找到可读取的群成员列表。请先展开面板。');
              if(trial.mode==='partial')throw Error('可读成员数与群标题不符。');
              if(trial.mode==='stale'){info.serial++;return {count:2,text:'群昵称\n虚构甲\n虚构乙'}}
              if(trial.mode==='hold')await new Promise(done=>trial.next=done);
              return {count:520,text:['群昵称',...Array.from({length:trial.mode==='short'?519:520},(_,i)=>'演练学生'+String(i+1).padStart(3,'0'))].join('\n')};
           }
           if(!['directoryPreview','directoryList'].includes(action))throw Error('invalid test path '+action);
           return api('live',{...body,action})
        }
    });
    const marker=document.createElement('span');marker.textContent='合成面板 · 测试替身';
    widget.panel.prepend(marker);real.replaceWith(widget.panel);widget.mount();
 },{gid:init.gid,serial:baseline.serial,cfg:baseline.cfg});
 await waitIdle();
 const panel=loc('zxDirectory');
 const readPanel=async mode=>{await page.evaluate(m=>trial.mode=m,mode);await loc('zxReadPanel').click();await waitIdle()};
 const trials=()=>page.evaluate(()=>trial.calls);
 await readPanel('closed');
 r.initialRead=await trials();r.beforeDialogs=r.dialogs.slice();write();
 await shot('03-closed');
 assert.equal(r.probes,0,'unexpected detection button');
 assert.equal(r.afterThread,0,'thread confirmation dialog');
 assert.equal(r.afterAttendance,0,'attendance confirmation dialog');
 assert.equal(r.dialogs.length,0,'member read confirmation dialog');
 assert.deepEqual(r.settings,{extra:0,oldInputs:0,current:baseline.cfg.group});
 assert.equal(r.initialRead.length,1);
 assert.equal(r.initialRead[0].gid,init.gid);
 assert.equal(r.startRequests.length,2);
 assert(r.startRequests.every(b=>b.gid===init.gid&&b.serial===baseline.serial&&b.pages===0&&b.requestedBy==='startButton'&&b.alignOnError));
 assert(!r.calls.some(x=>['probe','directoryRead','send','scan','plan'].includes(x)));
 pass('Both direct start buttons emit one scoped request each. Offline guard refuses real access. No preflight button or confirmation.');
 pass('Existing group keeps its title, no redundant identity controls. Fixture still disallows real member reads.');
 assert((await panel.locator('.zxdAlert').innerText()).includes('未找到'));
 assert.equal(await panel.locator('.zxdRow').count(),0);
 assert.equal(await panel.locator('#zxSaveDirectory').count(),0);
 pass('Closed panel gives an inline error, no dialog or auto-commit.');
  await readPanel('partial');
  assert.match(await panel.locator('.zxdAlert').innerText(),/不符/);
  await readPanel('short');
  assert.match(await panel.locator('.zxdAlert').innerText(),/不符/);
  assert.equal(await panel.locator('.zxdRow').count(),0);
  assert.equal(await panel.locator('#zxSaveDirectory').count(),0);
  await readPanel('ok');
  assert.equal(await panel.locator('.zxdRow:not(.zxdLabels)').count(),20);
  await panel.getByRole('button',{name:'末页'}).click();
  await panel.getByText('演练学生520',{exact:true}).first().waitFor();await shot('03b-panel520');
  assert.equal(await panel.locator('.zxdRow:not(.zxdLabels)').count(),20);
  const previousCalls=(await trials()).length;
  await readPanel('ok');assert.equal((await trials()).length,previousCalls);
  await panel.getByRole('button',{name:'取消导入'}).click();await waitIdle();
  assert.equal(await panel.locator('#zxSaveDirectory').count(),0);
  await readPanel('stale');
  assert.equal(await panel.locator('.zxdRow').count(),0);
  assert.equal(await panel.locator('#zxSaveDirectory').count(),0);
  assert.equal(r.dialogs.length,0);assert(!r.calls.includes('directorySave'));
  assert.deepEqual((await view('')).cfg,baseline.cfg);
  assert.deepEqual(seed('preview-only').rows,orig.rows);
  r.readPanel=await trials();assert.equal(r.readPanel.length,5);
  assert(r.readPanel.every(v=>v.gid===init.gid&&v.serial===baseline.serial&&v.requestedBy==='memberButton'));
  pass('A partial list, a 519/520 reply, unsaved preview and a stale scope cannot replace the roster. 520 synthetic rows paged to the last member. No dialogs or commits.');
  await nav('settings').click();await loc('lv_admin').waitFor();
  assert.equal((await inspect()).current,baseline.cfg.group);
  const daily=loc('lv_daily'),extra=room.locator('.zxCompose > details');
  assert(await daily.isVisible());assert.equal(await daily.locator('xpath=ancestor::details').count(),0);
  assert.equal(await extra.locator('summary').first().innerText(),'额外设置');
  assert.equal(await extra.evaluate(x=>x.open),false);
  assert.equal(await loc('zxNoticePicker').isVisible(),false);
  assert.equal(await room.getByText(/^可用公告/).count(),0);
  const verifyDailyHit=async(w,h)=>{
    await page.setViewportSize({width:w,height:h});
    const pos=await daily.evaluate(el=>{
      el.scrollIntoView({block:'center',behavior:'instant'});
      const rect=el.getBoundingClientRect(),foot=document.querySelector('#liveRoom .lvsave').getBoundingClientRect();
      const hit=document.elementFromPoint(rect.left+8,rect.top+rect.height/2)===el;
      return {bottom:rect.bottom,saveTop:foot.top,hit,overflow:document.querySelector('#liveRoom .lvcontent').scrollWidth-document.querySelector('#liveRoom .lvcontent').clientWidth}
    });
    r.sizing??=[];r.sizing.push({w,h,...pos});write();assert(pos.hit&&pos.bottom<=pos.saveTop&&pos.overflow<2,JSON.stringify(pos))
  };
  await verifyDailyHit(1024,690);await shot('02b-small');await verifyDailyHit(1330,875);
  pass('Report time has no folding ancestor, stays clickable above the save bar at two desktop sizes.');
  await daily.fill('21:45');
  await btn('保存群设置').click();await room.getByText('群消息趋势').waitFor();
  const after=await view('');
  assert.deepEqual(after.report.inbox,baseline.report.inbox);
  assert.deepEqual(after.cfg,{...baseline.cfg,daily:'21:45'});assert.equal(after.serial,baseline.serial+1);
  assert.deepEqual(seed('after').rows,orig.rows);
  assert(!r.calls.includes('directorySave'));
  pass('Always-visible report time saves without overwriting the group, account, FAQ, tasks, roster or original events.');
  await go('events');await btn('用作群公告').first().click();
  await loc('lv_notice').waitFor();
  assert((await loc('lv_notice').inputValue()).startsWith(init.day+' | '));
  assert.equal((await view('')).cfg.notice,'');
  const noticeText='群公告 今天读书笔记 21:00 截止，提前30分钟提醒。';
  const notice=init.day+' | '+noticeText;
  await loc('lv_notice').fill(notice);await loc('lv_notice').blur();
  await btn('保存群设置').click();await room.getByText('群消息趋势').waitFor();
  const withNotice=await view('');assert.deepEqual(withNotice.cfg,{...after.cfg,notice});
  await nav('settings').click();await loc('zxCommand').waitFor();
  assert(!await loc('zxNoticePicker').isVisible());
  assert(!await room.locator('.zxAttached .lvtext').count());
  await btn('复用公告').click();
  const selectedRow=room.locator('.zxReuseRow').filter({hasText:noticeText});
  await selectedRow.scrollIntoViewIfNeeded();await shot('06-reuse');
  await selectedRow.getByRole('button',{name:'用于任务'}).click();
  assert.equal(await room.locator('.zxAttached .lvtext').innerText(),noticeText);
  assert(!await loc('zxNoticePicker').isVisible());
  await btn('移除引用').click();assert(!await room.locator('.zxAttached .lvtext').count());
  await btn('复用公告').click();await selectedRow.getByRole('button',{name:'用于任务'}).click();
  assert.equal(await loc('zxMode').inputValue(),'local');await btn('生成任务').click();await loc('lv_task').waitFor();
  assert.equal(await loc('lv_due').inputValue(),'21:00');assert.equal(await loc('lv_task').inputValue(),'读书笔记');
  assert.equal(await loc('lv_lead').inputValue(),'30');
  assert.deepEqual((await view('')).cfg,withNotice.cfg);
  pass('Group message creates an unsaved notice. Explicit reuse, remove, reselect and local task generation never auto-save.');
  await nav('knowledge').click();await loc('lv_faq').waitFor();
  assert.equal(await loc('lv_faq').inputValue(),baseline.cfg.faq);
  assert.equal(await loc('lv_link').inputValue(),baseline.cfg.link);
  assert.equal(await loc('lv_notice').count(),0);
  assert(await btn('保存知识库').isDisabled());
  await loc('lv_faq').fill('缺少答案 | ');await btn('保存知识库').click();
  await room.locator('.lvwarning').filter({hasText:'不能留空'}).waitFor();
  assert.deepEqual((await view('')).cfg,withNotice.cfg);
  await btn('撤销修改').click();assert.equal(await loc('lv_faq').inputValue(),baseline.cfg.faq);
  await go('report');
  const paper=loc('zxReportPaper');
  await paper.waitFor();
  const baseView=await view(''),baseStats=baseView.report.daily;
  assert.deepEqual(baseView.report,seed('paper-initial').reader.report);
  assert.equal(baseStats.checked,1);assert.equal(baseStats.leave,0);assert.equal(baseStats.questions,4);
  assert.equal(baseStats.base,3);assert.equal(baseStats.rate,33.3);
  for(const key of ['missing','coveragePct','gapMinutes','errorCount','headcount'])assert.equal(baseStats[key],null);
  const paperText=()=>paper.getAttribute('aria-label');
  const preview=await paperText();
  assert(preview.includes(init.day)&&preview.includes('33.3%')&&preview.includes('未打卡 未知')&&preview.includes('今日问题数 4'));
  assert(preview.includes('合成演练')&&preview.includes('未发送')&&!preview.includes('99.2%'));
  const fitReport=async(w,h)=>{
    await page.setViewportSize({width:w,height:h});
    const bounds=await paper.evaluate(el=>{
      const rect=el.getBoundingClientRect(),b=document.querySelector('#liveRoom .lvcontent');
      return {width:rect.width,height:rect.height,natural:[el.width,el.height],overflow:b.scrollWidth-b.clientWidth,top:rect.top,bottom:rect.bottom}
    });
    assert.deepEqual(bounds.natural,[3072,2048]);assert(bounds.overflow<=1);assert(Math.abs(bounds.width/bounds.height-1.5)<.01);
    if(w===1330)assert(bounds.bottom<=h);
    r.paperSizes??=[];r.paperSizes.push({w,h,...bounds});write()
  };
  await fitReport(1024,690);await shot('09a-paper-small');await fitReport(1330,875);await shot('09b-paper');
  const [download]=await Promise.all([page.waitForEvent('download'),btn('保存日报图片').click()]);
  const png=p(out,'report-synthetic.png');await download.saveAs(png);
  const bytes=fs.readFileSync(png);assert.equal(bytes.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  assert.equal(bytes.readUInt32BE(16),3072);assert.equal(bytes.readUInt32BE(20),2048);
  const paperHash=await paper.evaluate(async el=>{
    const a=await (await new Promise(resolve=>el.toBlob(resolve))).arrayBuffer();
    return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',a)),t=>t.toString(16).padStart(2,'0')).join('')
  });
  assert.equal(crypto.createHash('sha256').update(bytes).digest('hex'),paperHash);
  assert(download.suggestedFilename().includes('合成演练'));
  await btn('复制日报草稿').click();const copied=await page.evaluate(()=>window.copyTest);
  assert(copied.startsWith(preview)&&copied.includes('写作打卡')&&!copied.includes('补充题库\n'));
  const selector=loc('zxReportVersion');await selector.selectOption('archive');
  await room.getByText(/定时留档 · \d{4}/).waitFor();
  const archived=await paperText();assert(archived.includes('定时留档')&&archived.includes('33.3%'));
  const earlier=baseView.saved.report.data;
  assert.equal(earlier.serial,baseline.serial);assert(earlier.serial<baseView.serial);
  assert.deepEqual(earlier,seed('paper-archive').reader.saved.report);
  await btn('刷新数据').click();await selector.waitFor();
  assert.equal(await selector.inputValue(),'archive');assert.equal(await paperText(),archived);await shot('09c-archive');
  await loc('lvGroup').selectOption(init.other);
  await page.waitForFunction(()=>document.querySelector('#zxReportPaper')?.getAttribute('aria-label')?.includes('暂无可汇总的消息'));
  const empty=await paperText();assert(!empty.includes('周末可以补课')&&empty.includes('今日问题数 —'));
  assert(empty.includes('本机草稿'));await shot('09d-empty');
  await loc('lvGroup').selectOption(init.gid);await selector.waitFor();assert.equal(await selector.inputValue(),'current');
  assert.equal(await paperText(),preview);
  r.paper={preview,archived,empty,paperHash,filename:download.suggestedFilename(),snapshotSerial:earlier.serial,liveSerial:baseView.serial};
  pass('Local 3:2 daily paper = downloaded PNG. Read-only totals, unknown coverage, copy, saved version, refresh, empty peer and group switch match.');
  const yesterday=new Date(Date.parse(init.day+'T12:00:00Z')-86400000).toISOString().slice(0,10);
  const chooseDay=async day=>{
    await loc('lvDate').evaluate((n,s)=>{n.value=s;n.dispatchEvent(new Event('change',{bubbles:true}))},day);
    await page.waitForFunction(s=>document.getElementById('zxReportPaper')?.getAttribute('aria-label')?.includes(s),day);
  };
  await chooseDay(yesterday);assert.equal(await selector.count(),0);
  assert(!(await paperText()).includes('周末可以补课'));
  await chooseDay(init.day);assert.equal(await paperText(),preview);
  const outage=async route=>route.request().postDataJSON().action==='view'?route.fulfill({status:503,json:{error:'synthetic report unavailable'}}):route.fallback();
  await page.route('**/api/live',outage);await btn('刷新数据').click();
  await room.getByText('日报暂不可用').waitFor();
  assert.equal(await paper.count(),0);assert.equal(await btn('保存日报图片').count(),0);
  await shot('09e-offline');await page.unroute('**/api/live',outage);await btn('刷新数据').click();
  await paper.waitFor();assert.equal(await paperText(),preview);
  pass('Day switch, unavailable reload and retry do not show or export stale group/day data.');

  await room.locator('.lvquote').filter({hasText:'周末可以补课吗'}).first().getByRole('button',{name:'补充题库'}).click();await loc('lv_faq').waitFor();
  const draft=await loc('lv_faq').inputValue();
  assert(draft.startsWith(baseline.cfg.faq+'\n')&&draft.endsWith(' | '));assert.equal((await view('')).serial,withNotice.serial);
  const revised=draft+'周末补课请在课程页预约。';
  await loc('lv_faq').fill(revised);await btn('保存知识库').click();
  await loc('zxKnowledgeStatus').filter({hasText:'知识库已保存'}).waitFor();
  const outView=await view('');assert.deepEqual(outView.cfg,{...withNotice.cfg,faq:revised});assert.equal(outView.serial,withNotice.serial+1);
  await shot('07-knowledge');
  assert(await btn('保存知识库').isDisabled());
  assert.deepEqual(seed('after-kb').rows,orig.rows);
  pass('Old questions load; invalid entry rejected; report draft enters the knowledge editor. Only FAQ changes on save.');
  const stale=await page.evaluate(async d=>{try{await api('live',{action:'saveKnowledge',...d});return ''}catch(err){return err.message}},
    {gid:init.gid,group:baseline.cfg.group,owner:baseline.cfg.owner,serial:withNotice.serial,faq:'旧请求 | 必须拒绝',link:''});
  assert.match(stale,/已更新/);assert.equal((await view('')).cfg.faq,revised);
  await loc('lvGroup').selectOption(init.other);await page.waitForFunction(v=>document.getElementById('lv_faq')?.value===v,baseline.cfg.faq);
  assert.equal(await room.locator('.zxKnowledge h3').innerText(),baseline.cfg.group);
  await loc('lvGroup').selectOption(init.gid);await page.waitForFunction(v=>document.getElementById('lv_faq')?.value===v,revised);
  pass('Stale FAQ write rejected and two same-name groups with different account labels keep their own entries.');
  await nav('settings').click();await daily.waitFor();
  assert.equal(await daily.inputValue(),'21:45');await daily.fill('22:40');
  await daily.scrollIntoViewIfNeeded();await shot('08-daily');
  await btn('保存群设置').click();await room.getByText('群消息趋势').waitFor();
  const beforeRestart=await view('');
  assert.deepEqual(beforeRestart.cfg,{...outView.cfg,daily:'22:40'});
  r.scopes={initial:baseline,changed:after,notice:withNotice,edited:outView,preRestart:beforeRestart};
  pass('Edited knowledge and notice survive a later daily-time save.');
 await go('attendance');assert.equal(r.dialogs.length,0); 
 await btn('补读历史').click();
 assert.equal(r.dialogs.at(-1)?.type,'confirm');assert.equal(r.dialogs.at(-2)?.type,'prompt');
 assert.equal(r.startRequests.length,2);
 pass('History backfill still requires its own explicit confirmation. Cancel sends no request.');
 await loc('lvGroup').selectOption('');await loc('zxQuickScan').waitFor();
 assert.equal(await room.getByText('核对群名与账号',{exact:true}).count(),0);
 assert.equal(await room.locator('#lv_owner').count(),0);await shot('05-new-group');
 assert(!r.pageErrors.length&&!r.blocked.length&&!r.calls.includes('directoryRead'));
 pass('New group keeps its own initial input. No native read, sending, model or source access during this journey.');
  await stop();await boot(0,'restart');
  if(await loc('lvGroup').inputValue()!==init.gid)await loc('lvGroup').selectOption(init.gid);
  room=loc('liveRoom');await nav('knowledge').click();await loc('lv_faq').waitFor();
  assert.equal(await loc('lv_faq').inputValue(),revised);const reloaded=await view('');
  assert.deepEqual(reloaded.cfg,beforeRestart.cfg);assert.equal(reloaded.serial,beforeRestart.serial);
  assert.deepEqual(seed('restart').rows,orig.rows);
  assert(!r.pageErrors.length&&!r.blocked.length&&!r.calls.includes('send'));
  r.scopes.reopened=reloaded;
  pass('Restart retained the full settings snapshot, FAQ and version; no event or roster loss.');
  await go('report');await loc('zxReportVersion').waitFor();
  await loc('zxReportVersion').selectOption('archive');await room.getByText(/定时留档 · \d{4}/).waitFor();
  assert.equal(await loc('zxReportPaper').getAttribute('aria-label'),archived);
  assert.deepEqual((await view('')).saved.report.data,earlier);
  pass('The chosen scheduled report is unchanged across host restart, later FAQ and daily time edits.');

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


