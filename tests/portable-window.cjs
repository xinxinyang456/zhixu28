'use strict';
const fs=require('fs'),path=require('path'),http=require('node:http'),assert=require('node:assert/strict'),crypto=require('node:crypto'),{spawn}=require('node:child_process'),{once}=require('node:events');
const e=process.env,p=path.join,root=fs.realpathSync(e.LAB_PROJECT),out=e.LAB_LOG,lab=fs.realpathSync(e.LAB_HOME);
assert.equal(lab,process.cwd());assert.equal(path.dirname(lab),p(root,'lab'));assert.equal(path.dirname(out),p(root,'evidence'));
assert(['source','exe'].includes(e.LAB_MODE));for(const k of ['HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','LARKSUITE_CLI_CONFIG_DIR','XDG_CACHE_HOME'])assert(e[k]===lab||e[k].startsWith(lab+path.sep));
const {chromium}=require(p(e.NODE_PATH,'playwright'));
const key='mock-'+crypto.randomUUID();
const fixture=p(lab,'mock.json'),vault=p(lab,'test-storage','Settings','ai.bin'),r={mode:e.LAB_MODE,lab,pid:process.pid,steps:[],calls:[],boots:[],blocked:[],pageErrors:[]};
assert(!fs.existsSync(vault)&&!fs.existsSync(fixture));
const msgs=[{message_id:'m1',sender:'演练甲',sender_id:'u1',timestamp:'2031-02-03T10:00:00+08:00',type:'text',content:'合成问题，作业几点截止？'}];
fs.writeFileSync(fixture,JSON.stringify({schema_version:'wechat-local-chat-v1',chat_count:1,message_count:1,chats:[{chat_id:'test1',chat_type:'group',display_name:'读书营（隔离测试）',message_count:1,messages:msgs}]}));
const write=()=>fs.writeFileSync(p(out,'run.json'),JSON.stringify(r,null,2));
const pass=x=>{r.steps.push(x);write();console.log('PASS',x)};
const server=http.createServer((req,res)=>{
 let content='';req.setEncoding('utf8');req.on('data',b=>content+=b);req.on('end',()=>{
   const authorized=req.headers.authorization==='Bearer '+key;
   const fixed=content===''||require('node:util').isDeepStrictEqual(JSON.parse(content),{model:'demo-chat',stream:false,messages:[{role:'user',content:'Reply with only OK.'}],max_tokens:16});
   r.calls.push({path:req.url,method:req.method,authorized,fixed,bodyBytes:Buffer.byteLength(content)});
   res.setHeader('Content-Type','application/json');
   if(!authorized){res.statusCode=401;return res.end(JSON.stringify({error:'hidden-echo'}))}
   if(req.url==='/redirect/models'){res.writeHead(302,{Location:'/v1/models'});return res.end()}
   if(req.url==='/v1/models')return res.end(JSON.stringify({data:[{id:'demo-chat'},{id:'demo-b'},{id:'demo-chat'}]}));
   if(req.url==='/v1/chat/completions'&&fixed)return res.end(JSON.stringify({choices:[{message:{content:'OK'}}]}));
   res.statusCode=404;res.end('{}')
 })
});
let chrome,browser,ctx,page,app,done;
const sleep=n=>new Promise(resolve=>setTimeout(resolve,n));
const loc=id=>page.locator('#'+id);
const shot=async name=>page.screenshot({path:p(out,name+'.png'),animations:'disabled'});
const note=async label=>loc('aiFeedback').filter({hasText:label}).waitFor();
async function boot(n){
 const port=p(lab,'port'+n),bin=e.LAB_MODE==='exe'?p(root,'dist','知序社群运营.exe'):e.LAB_PY;
 const args=[...(e.LAB_MODE==='exe'?[]:['-I','-B','-X','utf8','-c',"import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('main',run_name='__main__')",p(root,'src')]),'--test-fixture',fixture,'--port-file',port];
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
 await loc('liveRoom').getByRole('button',{name:'飞书',exact:true}).click();
 await loc('welcome').waitFor();
 const raw=await page.request.post(u.origin+'/api/ai',{data:{action:'read'}});assert.equal(raw.status(),403);
 await loc('aiCenter').waitFor();assert.equal(await loc('aiCenter').innerText(),'配置中心');
 if(n===1)await shot('01-entry');
 await loc('aiCenter').click();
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

 await boot(1);pass('fresh isolated fixture; authenticated UI and unauthenticated request denied');
 assert.equal(await loc('aiKey').inputValue(),'');assert.equal(await loc('aiUrl').inputValue(),'https://api.deepseek.com/v1');
 await shot('02-center');
 await loc('aiProvider').selectOption('local');assert.equal(await loc('aiUrl').inputValue(),'http://127.0.0.1:11434/v1');
 await loc('aiProvider').selectOption('custom');await loc('aiUrl').fill(address+'/v1');
 await loc('aiKey').fill('wrong-test');await loc('aiList').click();await note('认证失败');
 assert(!(await loc('aiFeedback').innerText()).includes('hidden-echo'));pass('401 feedback does not echo provider text');
 await loc('aiUrl').fill(address+'/redirect');await loc('aiKey').fill(key);await loc('aiList').click();await note('拒绝重定向');
 assert.equal(r.calls.length,2);pass('redirect rejected');
 await loc('aiUrl').fill(address+'/v1');await loc('aiKey').fill(key);await loc('aiList').click();await note('已获取 2 个模型');
 await loc('aiChoices').selectOption('demo-chat');assert.equal(await loc('aiModel').inputValue(),'demo-chat');
 await loc('aiTest').click();await note('连接成功');await shot('03-tested');
 assert.equal(r.calls.length,4);assert.equal(r.calls.at(-1).method,'POST');assert(r.calls.every(x=>x.fixed));pass('list, choose and test fixed request only');
 await loc('aiSave').click();await note('配置已保存');await shot('04-saved');
 assert(!fs.readFileSync(vault).includes(Buffer.from(key)));assert.equal(await loc('aiKey').inputValue(),'');
 const read=await page.evaluate(()=>api('ai',{action:'read'}));
 assert(read.hasKey&&!('secret' in read)&&!JSON.stringify(read).includes(key));
 assert.equal(r.calls.length,4);pass('local encrypted save without network or secret return');
 for(const w of [1000,820,650]){
   await page.setViewportSize({width:w,height:730});
   const size=await page.evaluate(()=>{const h=document.querySelector('header.top'),d=document.getElementById('aiSettings');return [h.scrollWidth-h.clientWidth,d.scrollWidth-d.clientWidth]});
   (r.widths??={})[w]=size;write();
   assert(size.every(t=>t<=1),'layout overflow '+w+' '+size)
 }
 await page.setViewportSize({width:1330,height:875});await page.keyboard.press('Escape');
 await loc('assist').click();
 const ops=loc('ops');
 await ops.getByText('等待完整消息批次').waitFor();assert.equal(await ops.getByRole('button',{name:'接入此微信群'}).count(),0);
 await shot('05-empty');
 await ops.getByRole('button',{name:'配置中心'}).click();await loc('aiBadge').filter({hasText:'已保存'}).waitFor();
 assert.equal(await loc('aiModel').inputValue(),'demo-chat');pass('empty workspace, secondary settings entry, widths and Escape')
 await stop();await boot(2);
 assert.equal(await loc('aiModel').inputValue(),'demo-chat');assert.equal(await loc('aiKey').inputValue(),'');
 await loc('aiTest').click();await note('连接成功');assert.equal(r.calls.length,5);assert(r.calls.at(-1).authorized);
 pass('host restart keeps settings, saved key used only for same target');
 await loc('aiUrl').fill(address+'/new');await loc('aiKeyInfo').filter({hasText:'停用旧密钥'}).waitFor();
 await loc('aiTest').click();await note('认证失败');assert(!r.calls.at(-1).authorized);
 await loc('aiUrl').fill('https://example.invalid/v1');await loc('aiKey').fill(key);
 await loc('aiTest').click();await note('仅允许本机回环');assert.equal(r.calls.length,6);
 pass('new target receives no saved key, fixture rejects non-loopback before transport');
 page.on('dialog',d=>d.accept());await loc('aiClear').click();await note('已清除');
 const value=await page.evaluate(()=>api('ai',{action:'read'}));assert(!value.hasKey&&!value.model);
 assert.equal(r.calls.length,6);assert(!r.blocked.length&&!r.pageErrors.length);pass('reset and no outgoing browser requests');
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


