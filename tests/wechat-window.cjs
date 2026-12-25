'use strict';
const fs=require('fs'),path=require('path'),http=require('node:http'),assert=require('node:assert/strict'),crypto=require('node:crypto'),{spawn}=require('node:child_process'),{once}=require('node:events');
const e=process.env,p=path.join,root=fs.realpathSync(e.LAB_PROJECT),out=e.LAB_LOG,lab=fs.realpathSync(e.LAB_HOME);
assert.equal(lab,process.cwd());assert.equal(path.dirname(lab),p(root,'lab'));assert.equal(path.dirname(out),p(root,'evidence'));
assert(['source','exe'].includes(e.LAB_MODE));for(const k of ['HOME','USERPROFILE','APPDATA','LOCALAPPDATA','TEMP','LARKSUITE_CLI_CONFIG_DIR','XDG_CACHE_HOME'])assert(e[k]===lab||e[k].startsWith(lab+path.sep));
const {chromium}=require(p(e.NODE_PATH,'playwright'));
const key='mock-'+crypto.randomUUID();
const fixture=p(lab,'empty-fixture.json'),vault=p(lab,'test-storage','Settings','ai.bin'),r={mode:e.LAB_MODE,lab,pid:process.pid,steps:[],calls:[],boots:[],blocked:[],pageErrors:[]};
assert(!fs.existsSync(vault)&&!fs.existsSync(fixture));
const samples=p(lab,'test-storage','WeChat','samples'),saved=p(lab,'test-storage','WeChat','群消息粘贴.json');
fs.mkdirSync(samples,{recursive:true});
fs.writeFileSync(p(samples,'SHA256.json'),'{}');
fs.writeFileSync(p(samples,'微信-不兼容.json'),'{}');
fs.writeFileSync(p(samples,'群聊导出.json'),JSON.stringify({schema_version:'wechat-local-chat-v1',chat_count:1,message_count:1,chats:[{chat_id:'test1',chat_type:'group',display_name:'合成入门班',message_count:1,messages:[{message_id:'t1',sender:'测试乙',sender_id:'u2',timestamp:'2031-02-03T10:00:00+08:00',type:'text',content:'合成归档消息'}]}]}));
const keep=fs.readFileSync(p(samples,'群聊导出.json'));
const write=()=>fs.writeFileSync(p(out,'run.json'),JSON.stringify(r,null,2));
const pass=x=>{r.steps.push(x);write();console.log('PASS',x)};
let chrome,browser,ctx,page,app,done;
const sleep=n=>new Promise(resolve=>setTimeout(resolve,n));
const loc=id=>page.locator('#'+id);
const shot=async name=>page.screenshot({path:p(out,name+'.png'),animations:'disabled'});
const note=async label=>loc('aiFeedback').filter({hasText:label}).waitFor();
async function boot(n){
 const port=p(lab,'port'+n),bin=e.LAB_MODE==='exe'?p(root,'dist','知序社群运营.exe'):e.LAB_PY;
 const args=[...(e.LAB_MODE==='exe'?[]:['-I','-B','-X','utf8','-c',"import runpy,sys; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('main',run_name='__main__')",p(root,'src')]),'--test-fixture',n===1?fixture:saved,'--port-file',port];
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
 await loc('tfMessages').waitFor();
 await loc('liveRoom').getByRole('button',{name:'窗口捕捉',exact:true}).click();
 await loc('switch').filter({hasText:'选择群窗口'}).waitFor();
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

 await boot(1);
 // Bind a synthetic canvas before touching the share button. No native picker or desktop media.
 const stub=await page.evaluate(()=>{
    const c=document.createElement('canvas');c.width=760;c.height=680;
    const pen=c.getContext('2d');
    window.paintSynthetic22=(extra=false)=>{
      pen.fillStyle='#efefef';pen.fillRect(0,0,760,680);
      pen.fillStyle='#151515';pen.font='30px Microsoft YaHei';pen.fillText('合成测试群 (5)',34,53);
      for(const [i,t] of (extra?['今天打卡','学习结束']:['今天打卡']).entries()){
        const y=145+140*i;
        pen.fillStyle='#404040';pen.font='21px Microsoft YaHei';pen.fillText('小安',80,y-10);
        pen.fillStyle='#ffffff';pen.fillRect(80,y,210,64);
        pen.fillStyle='black';pen.font='27px Microsoft YaHei';pen.fillText(t,98,y+43)
      }
    };window.paintSynthetic22();
    const stream=c.captureStream(3),track=stream.getVideoTracks()[0];
    const settings=track.getSettings.bind(track);
    Object.defineProperty(track,'getSettings',{value:()=>({...settings(),displaySurface:'window'})});
    const mock=async()=>{window.paintSynthetic22();return stream};
    Object.defineProperty(navigator.mediaDevices,'getDisplayMedia',{value:mock});
    return navigator.mediaDevices.getDisplayMedia===mock
 });
 assert(stub);await loc('switch').click();
 const d=page.locator('dialog.calibration');
 await d.getByRole('button',{name:'识别预览'}).click();
 await d.getByText('合成测试群',{exact:true}).waitFor({timeout:50000});
 await d.getByText(/今天打卡/).waitFor();await shot('01-preview');
 await d.getByRole('button',{name:'确认群名并开始'}).click();
 await loc('feed').getByText(/今天打卡/).waitFor({timeout:40000});
 await page.evaluate(()=>window.paintSynthetic22(true));
 await loc('feed').getByText(/学习结束/).waitFor({timeout:35000});await shot('02-capture');
 assert.equal(await loc('feed').getByText(/今天打卡/).count(),1);
 pass('synthetic stream, actual OCR preview, capture, second frame and deduplication');
 await loc('stopWindows').waitFor();
 await page.getByRole('button',{name:'群对话',exact:true}).click();
 await loc('wxShareQuick').click();await loc('wxShareQuick').waitFor({state:'hidden'});
 pass('active share remains visible and can be stopped from group dialogue');
 await stop();await boot(2);await loc('feed').getByText(/学习结束/).waitFor();
 await loc('state').getByText('未共享窗口',{exact:true}).waitFor();await shot('03-reloaded');
 assert(keep.equals(fs.readFileSync(p(samples,'群聊导出.json'))));assert(!fs.existsSync(saved));
 assert(!r.pageErrors.length&&!r.blocked.length);
 pass('stopped share, preserved window records after restart, old file unchanged')
}
run().catch(async er=>{
 r.failure=String(er.stack).replaceAll(key,'FAKE').replace(/#[\w-]{18,}/g,'#omitted').slice(0,1100);
 console.log(r.failure);process.exitCode=1;
 if(page&&!page.isClosed())await shot('blocked').catch(()=>{})
}).finally(async()=>{
 try{await stop()}finally{if(browser?.isConnected()){const ctl=await browser.newBrowserCDPSession();await ctl.send('Browser.close').catch(()=>{});await browser.close().catch(()=>{})}
 if(chrome){if(chrome.exitCode===null&&chrome.signalCode===null)await once(chrome,'exit');r.chromeExit=chrome.exitCode}
 r.exit=process.exitCode||0;write()}
})



