'use strict';
// The offline demo substitutes offline.js for this bridge and cannot load model settings.
document.addEventListener('DOMContentLoaded',()=>{
 const liveStyle=document.createElement('link');liveStyle.rel='stylesheet';liveStyle.href='/live.css';document.head.append(liveStyle);
 const liveScript=document.createElement('script');liveScript.src='/live.js';
 const dailyScript=document.createElement('script');dailyScript.src='/daily.js';
 const memberScript=document.createElement('script');memberScript.src='/directory.js';
 window.consoleReady=new Promise((ok,fail)=>{
   liveScript.onload=ok;liveScript.onerror=fail;
   memberScript.onload=()=>document.body.append(dailyScript);
   dailyScript.onload=()=>document.body.append(liveScript);
   dailyScript.onerror=memberScript.onerror=fail;
 });
 document.body.append(memberScript);
 const link=document.createElement('link');link.rel='stylesheet';link.href='/ai.css';document.head.append(link);
 const shell=document.createElement('link');shell.rel='stylesheet';shell.href='/shell.css';document.head.append(shell);
 const settings=document.createElement('script');settings.src='/ai.js';document.body.append(settings)
});

// Explicit local onboarding. No implicit clipboard access or path supplied by the browser.
function wxTile(label,hint,action,tag=''){
 const b=button('',action,'sourceChoice'),hd=el('div','choiceHead');
 hd.append(el('strong','',label),el('span','',tag),el('i','','→'));
 b.append(hd,el('div','choiceNote',hint));return b
}
const windowsLive=new Map();
let windowWarning='',pendingStream=null;
function showGuide(){
 const pane=el('div','sourceGuide');
 pane.append(el('p','guideLead','选择平台开始使用。以后可以从左侧切换，记录保存在本机。'));
 const tile=(mode,label,tag,detail)=>{
  const b=button('',async()=>{
   close();
   await platform(mode);
   if(mode==='fs'&&s.stage==='ready')orgs()
  },'sourceChoice');
  const hd=el('div','choiceHead');hd.append(el('strong','',label),el('span','',tag),el('i','','→'));
  b.append(hd,el('div','choiceNote',detail));pane.append(b)
 };
 pane.append(wxTile('微信','主窗口看对话和处理 @，独立群窗口使用窗口捕捉。',()=>{close();window.showWeixin()},'主窗口与独立窗口'));
 tile('fs','飞书','历史与增量','在官方页选对组织，确认个人授权。勾选需要同步的群，重启后继续。');
 modal('接入你的群聊',[pane],[button('稍后设置',close,'link')])
}
function windowStatus(state){
 if(windowWarning)return windowWarning;
 if(state.watch.length)return '只识别可见文字。请保持窗口展开并停在最新消息，刷屏可能漏读。每次共享单独保存。';
 return '本机文字识别 · 不保存截图，不操作微信。首次请将目标群独立打开。'
}
const windowApi=(route,data={})=>api(route,{source:'window',...data});
function trackUI(){
 const stop=$('wxShareQuick');
 if(stop){
   stop.hidden=!windowsLive.size||!$('archiveDesk').hidden;
   stop.textContent='停止窗口捕捉 ('+windowsLive.size+')'
 }
 $('shareStatus').classList.toggle('on',windowsLive.size>0);
 $('stopWindows').hidden=!windowsLive.size;
 $('stopWindows').textContent='停止共享 ('+windowsLive.size+')';
}
function release(x){
 clearTimeout(x.timer);
 x.stream.getTracks().forEach(t=>t.stop());
 x.video.pause();x.video.srcObject=null
}
async function stopWindow(id,note=''){
 const x=windowsLive.get(id);
 if(x){windowsLive.delete(id);release(x)}
 trackUI();
 if(note){windowWarning=note;toast(note,true)}
 try{await windowApi('stopCapture',{id})}finally{if(src==='window')await refresh()}
}
async function stopAllWindows(){for(const k of Array.from(windowsLive.keys()))await stopWindow(k)}
window.addEventListener('pagehide',()=>{
 if(pendingStream)release(pendingStream);
 for(const [id,x] of windowsLive){
  release(x);
  fetch('/api/stopCapture',{method:'POST',keepalive:true,headers:{'X-Archive':token,'Content-Type':'application/json'},body:JSON.stringify({id,source:'window'})}).catch(()=>{})
 }
 windowsLive.clear()
})
function frame(x){
 if(!x.video.videoWidth||x.video.readyState<2||x.stream.getVideoTracks()[0]?.readyState!=='live')throw Error('共享窗口已关闭或无法读取。');
 if(x.video.videoWidth!==x.width||x.video.videoHeight!==x.height)throw Error('窗口大小已变化，请重新选择窗口并核对范围。');
 const [a,b,w,h]=x.rect;
 const ratio=Math.min(1,1250/w,1350/h);
 if(w*ratio<320||h*ratio<220)throw Error('聊天区域太小，请放大独立群窗口。');
 const out=x.canvas;
 out.width=Math.round(w*ratio);out.height=Math.round(h*ratio);
 out.getContext('2d').drawImage(x.still||x.video,a,b,w,h,0,0,out.width,out.height);
 const raw=out.toDataURL('image/png').split(',')[1];
 return raw.length<3200000?raw:out.toDataURL('image/jpeg',.94).split(',')[1]
}
async function repeatFrame(id){
 const x=windowsLive.get(id);
 if(!x)return;
 try{
  const data=frame(x);
  if(data===x.last){
   if(Date.now()-x.checked>12000){await windowApi('heartbeat',{id});x.checked=Date.now()}
  }else{
   const result=await windowApi('capture',{id,frame:data});
   if(!windowsLive.has(id))return;
   x.last=data;x.checked=Date.now();
   if(result.gap)toast('可见内容跳变，部分消息可能漏读。',true);
   if(src==='window')await refresh()
  }
 }catch(e){if(windowsLive.has(id))await stopWindow(id,e.message+' 共享已停止。');return}
 if(windowsLive.has(id))x.timer=setTimeout(()=>repeatFrame(id),1600)
}
async function chooseWindow(){
 if(pendingStream||windowsLive.size>=3){toast('最多同时识别三个群窗口。',true);return}
 if(!navigator.mediaDevices?.getDisplayMedia){toast('请使用支持窗口共享的 Edge 或 Chrome。',true);return}
 let x;
 try{
  const stream=await navigator.mediaDevices.getDisplayMedia({video:{displaySurface:'window',frameRate:{ideal:3,max:6}},audio:false,monitorTypeSurfaces:'exclude',selfBrowserSurface:'exclude',surfaceSwitching:'exclude'});
  const track=stream.getVideoTracks()[0],video=el('video');
  x={stream,video,canvas:el('canvas')};pendingStream=x;
  if(track.getSettings().displaySurface!=='window')throw Error('仅支持共享单个应用窗口，请在选择器中选「窗口」下的微信群。');
  video.muted=true;video.playsInline=true;video.srcObject=stream;
  await video.play();
  x.width=video.videoWidth;x.height=video.videoHeight;
  if(!x.width||!x.height)throw Error('没有接收到画面，请展开窗口。');
  if(src!=='window')throw Error('已切换来源，请重新选择。');
  calibrate(x,track)
 }catch(e){
  if(x)release(x);pendingStream=null;
  toast(e.name==='NotAllowedError'?'窗口未共享，未写入任何记录。':e.message,true)
 }
}
function calibrate(x,track){
 const dlg=el('dialog','calibration'),body=el('div','calBody'),left=el('div','calView'),right=el('div','calControls');
 const frozen=el('canvas'),display=el('canvas','pickArea');
 for(const c of [frozen,display]){c.width=x.width;c.height=x.height}
 frozen.getContext('2d').drawImage(x.video,0,0);
 const ctx=display.getContext('2d');
 let drag=null,changed=0,detected='',inUse=false,transferred=false;
 const sample=el('div','sample'),hint=el('p','calhint','选择范围后，先核对识别结果。预览不会保存记录。');
 const start=button('确认群名并开始',commit,'primary'),test=button('识别预览',preview),reset=button('恢复默认范围',selectDefault,'link');
 const quit=button('取消共享',()=>dlg.close());
 function selectDefault(){select([0,0,x.width,Math.floor(x.height*.76)])}
 function select(r){
  changed++;detected='';start.disabled=true;sample.replaceChildren();
  x.rect=r.map(Math.round);
  const [a,b,w,h]=x.rect;ctx.drawImage(frozen,0,0);
  ctx.fillStyle='#06111dc9';ctx.fillRect(0,0,x.width,x.height);
  if(w>0&&h>0)ctx.drawImage(frozen,a,b,w,h,a,b,w,h);
  ctx.strokeStyle='#12c8a9';ctx.lineWidth=4;ctx.strokeRect(a+2,b+2,w-4,h-4);
  hint.textContent='只在本机处理框内区域。点击「识别预览」核对群名和正文。'
 }
 function coords(ev){
  const box=display.getBoundingClientRect();
  return [Math.round(Math.max(0,Math.min(1,(ev.clientX-box.left)/box.width))*x.width),
   Math.round(Math.max(0,Math.min(1,(ev.clientY-box.top)/box.height))*x.height)]
 }
 display.onpointerdown=e=>{if(inUse)return;display.setPointerCapture(e.pointerId);drag=coords(e)};
 display.onpointermove=e=>{
  if(!drag)return;
  const [u,v]=coords(e),[a,b]=drag;
  select([Math.min(u,a),Math.min(v,b),Math.abs(u-a),Math.abs(v-b)])
 };
 display.onpointerup=display.onpointercancel=()=>{drag=null};
 function busy(v){inUse=v;test.disabled=reset.disabled=v;start.disabled=v||!detected}
 async function preview(){
  const seq=changed;busy(true);detected='';sample.replaceChildren();
  hint.textContent='正在本机识别，首次加载模型需要几秒钟…';
  try{
   const result=await windowApi('preview',{frame:frame({...x,video:{videoWidth:x.width,videoHeight:x.height,readyState:4},still:frozen})});
   if(seq!==changed||!dlg.open)return;
   detected=result.title;
   sample.append(el('strong','',result.title));
   for(const m of result.items.slice(-3))sample.append(el('p','',m.sender+'　'+m.text.slice(0,110)));
   hint.textContent=result.items.length?'识别到 '+result.items.length+' 条可见文字。请核对群名和内容。':'只读到了群名，请调整范围或等待有文字后重试。';
   if(!result.items.length)detected=''
  }catch(e){hint.textContent=e.message}finally{busy(false)}
 }
 async function commit(){
  if(!detected||inUse)return;
  busy(true);hint.textContent='正在复核当前群名…';
  try{
   const raw=frame(x);
   const r=await windowApi('startCapture',{title:detected,frame:raw});
   if(!dlg.open||track.readyState!=='live'){await windowApi('stopCapture',{id:r.id});return}
   transferred=true;pendingStream=null;windowWarning='';x.checked=Date.now();x.last=raw;
   windowsLive.set(r.id,x);track.onended=()=>stopWindow(r.id,'系统已结束此窗口的共享。');
   dlg.close();trackUI();x.timer=setTimeout(()=>repeatFrame(r.id),1600);
   if(src==='window'){
    $('query').value='';filter=false;cur=null;await refresh();
    cur=s.items.find(c=>c.id===r.id)||cur;
    if(cur){draw();chat(true)}
   }
   toast('已开始识别「'+r.title+'」的可见文字')
  }catch(e){hint.textContent=e.message;busy(false)}
 }
 selectDefault();
 left.append(display);
 right.append(el('h2','','核对微信群窗口'),el('p','','拖动框选群标题和聊天区域。保留顶部群名及人数，排除会话列表、输入框和私人内容。'),reset,sample,hint,test,start,quit);
 body.append(left,right);dlg.append(body);document.body.append(dlg);
 dlg.onclose=()=>{if(!transferred){release(x);pendingStream=null}dlg.remove()};
 track.onended=()=>dlg.close();
 dlg.showModal()
}
