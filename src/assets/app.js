'use strict';
const $=s=>document.getElementById(s),num=n=>Number(n||0).toLocaleString('zh-CN');
const token=location.hash.slice(1)||sessionStorage.getItem('access');
if(token)sessionStorage.setItem('access',token);
history.replaceState(null,'',location.pathname);
const tm=t=>t?new Date(t*1000+28800000).toISOString().slice(0,19).replace("T"," "):'';
let s=null,book=null,serial=-1,cur=null,chosen=new Set(),batch=false,filter=false,shown=[],feed=[],epoch=0,timer,tid,rev=0,lastJob='',pending=false,src='fs',switching=false,reading=false;
function el(tag,cls='',content=''){const e=document.createElement(tag);e.className=cls;e.textContent=content;return e}
function button(txt,fn,cls=''){const b=el('button',cls,txt);b.onclick=fn;b.type='button';return b}
function toast(t,bad=false){const box=$('toast');box.hidden=false;box.textContent=t;box.classList.toggle('bad',bad);clearTimeout(tid);tid=setTimeout(()=>box.hidden=true,bad?6000:3300)}
function fail(e){toast(e.message==='Failed to fetch'?'本机服务已退出，请重新打开程序。':e.message||String(e),true)}
window.onunhandledrejection=e=>{e.preventDefault();fail(e.reason)};
async function api(route,d={}){
 const r=await fetch('/api/'+route,{method:'POST',headers:{'Content-Type':'application/json','X-Archive':token||''},body:JSON.stringify({source:src,key:s?.key,...d})});
 const v=await r.json();if(!r.ok)throw new Error(v.error||'操作未完成');return v
}
const close=()=>$('modal').close();
function modal(title,nodes,actions){$('modalTitle').textContent=title;$('modalBody').replaceChildren(...nodes);$('modalFoot').replaceChildren(...actions);if(!$('modal').open)$('modal').showModal()}
function center(host,title,desc,act){
 const n=el('div','center');n.append(el('h2','',title),el('p','',desc));if(act)n.append(act);host.replaceChildren(n)
}
function connect(state){
 const make=state.stage==='create',auth=state.stage==='authorize',retry=state.stage==='retry';
 const working=state.busy;
 $('headline').textContent=make?'接入群聊所在的组织':auth?'授权读取群聊':retry?'连接需要检查':'正在检查飞书连接';
 document.querySelectorAll('.steps span').forEach((e,i)=>e.classList.toggle('yes',i<=(make?0:1)));
 $('lead').textContent=make?'先在飞书官方页面选择能看到目标群的组织，再确认创建该组织使用的应用。':auth?'当前应用为「'+state.name+'」。请用创建它时选择的同一个组织身份确认群聊读取权限。':'正在确认当前应用的用户授权和群聊列表。';
 $('explain').textContent=make?'同一个名字可以对应多个组织。先在飞书中切换到目标群所在的组织，记下组织名。'+'\n'+'创建应用可能需要组织管理员批准。':auth?'如果提示没有使用权限，请检查页面中的组织名。若组织选错，请从右上角接入另一个组织。'+'\n'+'本程序只读取群列表和你选中的群消息。':'无法连接时可检查网络，或在组织管理中重新接入。';
 $('warn').hidden=!(state.problem||working&&state.portal);$('warn').textContent=state.problem||state.msg;
 $('start').disabled=pending||working&&!state.portal;
 $('start').textContent=working?(state.portal?'重新打开飞书官方页面':state.msg):make?'选择组织并创建飞书应用':auth?'在飞书中确认个人授权':retry?'重新检查连接':'正在检查…';
 $('startnote').textContent=state.portal?'完成操作后回到此处，程序会自动更新':'每个组织单独保存授权和本机档案';
}
async function launch(){
 if(pending)return;
 pending=true;const k=s.key;let w=null;
 try{
  w=window.open('about:blank','_blank');
  if(w){w.opener=null;w.document.title='飞书官方接入';w.document.body.textContent='正在获取官方页面，请稍候…'}
  if(!s.busy){const v=await api('start');paint(v)}
  for(let i=0;i<70;i++){
   if(s.key!==k)break;
   const {url}=await api('portal');
   if(url){
    if(w&&!w.closed){w.location.replace(url);return}
    const a=el('a','btn primary','前往飞书');a.href=url;a.rel='noopener noreferrer';a.target='_blank';
    modal('打开飞书官方页面',[el('p','','请在官方页面确认组织身份。完成后回到这里。')],[button('返回',close),a]);return
   }
   if(!s.busy&&i>2)break;
   await new Promise(r=>setTimeout(r,300))
  }
  if(w&&!w.closed)w.close()
 }catch(e){if(w&&!w.closed)w.close();throw e}
 finally{pending=false;await refresh()}
}
$('start').onclick=()=>s.stage==='retry'?act('start'):launch();
function orgs(){
 if(s.visible)return chooseWindow();
 const nodes=[el('p','','同一账号在不同组织能看到的群可能不同。找不到群时，请先在飞书里确认你用哪个组织打开该群。')];
 for(const o of s.orgs){
  const selected=o.key===s.key;
  const b=button((selected?'当前　':'切换　')+o.name+(o.user?'  /  '+o.user:''),async()=>{close();await act('switch',{value:o.key})},'org'+(selected?' selected':''));
  b.disabled=selected||s.busy||s.exporting;nodes.push(b)
 }
 if(s.busy||s.exporting)nodes.push(el('p','','当前步骤完成后可以切换组织。'));
 const add=button('接入其他组织',async()=>{close();await act('switch',{value:''})},'primary');
 add.disabled=s.busy||s.exporting||s.stage==='create';
 if(s.offline)nodes[0].textContent='两个合成组织使用同一群编号，分别保存消息和配置。';
 modal('组织管理',nodes,s.offline?[button('关闭',close)]:[button('关闭',close),add]);
}
$('switch').onclick=orgs;$('change').onclick=orgs;
async function act(route,d={}){
 const i=++rev;const v=await api(route,d);if(i===rev)paint(v)
}
async function refresh(){if(reading)return;const i=++rev,v=await api('status',{version:serial,stage:s?.stage});if(i===rev)paint(v)}
function paint(v){
 if(!v.items)v.items=s?.items||[];
 if(v.key!==book){
  book=v.key;cur=null;feed=[];epoch++;batch=false;chosen.clear();filter=false;serial=-1;lastJob='';$('term').value=$('query').value='';
  if($('modal').open)close()
 }
 const changed=v.serial!==serial||s?.stage!==v.stage;
 s=v;const ready=v.stage==='ready';serial=v.serial;
 $('fsStatus').classList.toggle('on',!!v.fsReady);
 $('switch').disabled=false;
 $('welcome').hidden=ready;$('work').hidden=$('refresh').hidden=$('bulk').hidden=!ready;
 $('switch').textContent=s.visible?'＋ 选择群窗口':(s.user?s.user+' · ':'')+(s.name==='新组织'?'组织管理':s.name)+'  ▾';$('switch').title='切换或接入组织';
 $('summary').textContent=ready?num(s.items.reduce((a,c)=>a+c.count,0))+' 条本机消息':'';
 $('switch').title=s.visible?'共享一个微信独立群窗口':'切换或接入组织';
 $('category').hidden=!!s.visible;
 $('refresh').hidden=!ready||!!s.visible;
 $('mine').hidden=!!s.visible;
 $('refresh').textContent='检查同步';
 $('hint').textContent='程序打开时自动检查已选群，重启保留选择';
 $('query').placeholder='搜索群名称';
 $('single').textContent='导出当前群';
 $('change').textContent='找不到群？';
 if(s.visible){
  $('hint').textContent='时间为识别时间，仅作参考';
  $('change').textContent='选择群窗口';
  $('query').placeholder='搜索群名';
 }
 if(s.offline){$('state').textContent='离线模拟';$('hint').textContent='仅在执行演练时导入合成数据';$('switch').disabled=!s.orgs.length}
 if(!ready){connect(v);return}
 if($('modal').open&&$('modalTitle').textContent==='打开飞书官方页面')close();
 $('refresh').disabled=s.busy;
 $('state').textContent=s.busy?'同步中':s.problem?'连接待检查':'飞书已连接';$('ind').className=s.problem?'':'on';
 if(s.offline)$('state').textContent='离线模拟';
 $('age').textContent=s.busy?s.msg:s.last?'最近检查 '+tm(s.last):s.msg;
 if(s.visible){
  $('state').textContent=s.watch.length?'正在识别 '+s.watch.length+' 个窗口':'未共享窗口';
  $('ind').className=s.watch.length?'on':'';
  $('age').textContent=s.watch.length&&s.last?'最近识别 '+tm(s.last):'每次启动需重新共享窗口';
 }
 $('notice').hidden=!s.problem;$('notice').textContent=s.problem||'';
 if(s.visible){$('notice').hidden=false;$('notice').textContent=windowStatus(s)}
 $('bulk').textContent=batch?'退出批量':'批量操作';
 if(changed)draw(true);
 if(lastJob==='working'&&!s.exporting){
  if(s.export.state==='done')modal('导出完成',[el('div','count',num(s.export.total)+' 条消息'),el('p','','已写入 CSV 和 JSONL，包含 '+s.export.count+' 个会话。'),el('small','',s.export.folder)],[button('完成',close),button('打开文件夹',()=>api('open'),'primary')]);
  if(s.export.state==='error')toast(s.export.error,true)
 }
 lastJob=s.export.state||'';
}
$('refresh').onclick=()=>!s.visible&&act('start');
function ava(name){
 const a=el('span','ava',Array.from(name||'?')[0]);a.style.setProperty('--tone',['#258573','#5266be','#b16a27','#24789c','#8654b2'][(name||'?').codePointAt(0)%5]);return a
}
function draw(update=false){
 const q=$('query').value.trim().toLowerCase(),watch=new Set(s.watch);
 const data=s.items.filter(c=>!q||(c.name+' '+(c.alias||'')).toLowerCase().includes(q));
 shown=data.filter(c=>!filter||watch.has(c.id)).sort((a,b)=>Number(watch.has(b.id))-Number(watch.has(a.id))||b.latest-a.latest);
 $('every').textContent=s.visible?'识别记录 '+num(data.length):'全部群聊 '+s.items.length;
 $('mine').textContent=(s.offline?'演练群 ':'自动同步 ')+s.watch.length;
 $('every').classList.toggle('selected',!filter);$('mine').classList.toggle('selected',filter);
 const old=cur;
 cur=shown.find(c=>c.id===cur?.id)||shown[0]||null;
 const box=$('people'),y=box.scrollTop,f=document.createDocumentFragment();
 for(const c of shown){
  const b=button('',()=>{if(batch){if(chosen.has(c.id))chosen.delete(c.id);else chosen.add(c.id);draw();return}cur=c;draw();chat(true)},'contact');
  b.classList.toggle('active',cur?.id===c.id);b.title=c.name+' · '+c.id;
  if(batch)b.append(el('span','check'+(chosen.has(c.id)?' yes':''),chosen.has(c.id)?'✓':''));
  const text=el('div','data'),det=el('div','detail');
  const status=!c.listed?'仅本机缓存':c.skipped_topics?'话题受限':c.complete?num(c.count)+' 条':watch.has(c.id)?'已读取 '+num(c.count)+' 条':s.offline?'未选用':'未开启同步';
  const detail=el('span','',status);
  if(s.visible&&watch.has(c.id))detail.prepend(el('span','autoMark','共享中'));
  else if(!s.visible&&watch.has(c.id)&&c.listed)detail.prepend(el('span','autoMark',s.offline?'模拟':'自动'));
  det.append(detail,el('span','',c.latest?tm(c.latest).slice(0,10):''));
  text.append(el('span','name',c.name),det);b.append(ava(c.name),text);f.append(b)
 }
 if(!shown.length)f.append(el('div','center',s.visible&&!s.items.length?'接入后，群聊会显示在这里':'没有匹配的群聊'));
 box.replaceChildren(f);box.scrollTop=y;
 $('pickline').hidden=$('pickFoot').hidden=!batch;
 $('watchPick').textContent='自动同步所选 '+chosen.size+' 个群';
 $('watchPick').hidden=!!s.visible;
 $('watchPick').disabled=!chosen.size;
 const valid=s.items.filter(c=>chosen.has(c.id)).every(c=>c.complete&&!c.pending);
 $('sendPick').disabled=!chosen.size||!valid||s.exporting;$('sendPick').textContent=valid?'导出所选 '+chosen.size+' 个会话':'同步完成后可导出';
 $('active').hidden=!cur;$('empty').hidden=!!cur;
 if(!cur){
  epoch++;
  if(s.visible)center($('empty'),s.items.length?'没有匹配的记录':'共享一个微信群窗口','在电脑版微信里双击群会话，将它单独打开。保持标题和人数可见，显示最新消息。每次只选择一个窗口，最多同时识别 3 个。',button('选择群窗口',chooseWindow,'primary'));
  else if(s.offline&&!s.orgs.length)center($('empty'),'开始离线演练','在右上角选择“初始化离线模拟来源”，点击“执行演练”。只使用本次合成数据。');
  else center($('empty'),filter?'还没有已选群':'没有找到群聊',filter?'从全部群聊中选择要同步的群。':'请检查群名或当前组织。外部群可能受可见范围限制。',filter?button('查看全部群聊',()=>$('every').click(),'primary'):button('核对组织',orgs,'primary'));return
 }
 if(cur.id!==old?.id)chat(true);
 else if(update)chat(false,cur.count!==old.count||cur.complete!==old.complete||!feed.length||feed.length<=80)
}
function chat(reset,read=true){
 if(!cur)return;
 if(reset){$('term').value='';$('category').value='';feed=[];$('feed').replaceChildren()}
 $('title').textContent=cur.name;$('title').title=cur.id;
 $('watch').hidden=!!s.visible;
 $('meta').textContent=(s.visible?'群窗口　':(s.offline?'模拟飞书群聊　':cur.alias?cur.alias+'　':'飞书群聊　'))+num(cur.count)+' 条消息'+(cur.latest?'　最新 '+tm(cur.latest).slice(0,16):'')+(cur.pending?'　正在补齐':'');
 const on=s.watch.includes(cur.id);$('watch').textContent=s.offline?(on?'停止演练此群':'选用模拟群'):(on?'暂停同步':'开启自动同步');$('watch').classList.toggle('primary',!on);
 $('watch').title=s.offline?'仅操作本次模拟群，不连接真实来源':on?'已保存此群，程序运行时自动检查，暂停后保留本机消息':'只需开启一次，重启后保留选择';
 if(s.offline)$('hint').textContent='离线模拟 · 合成时钟 · 无实时连接';
 else if(!s.visible)$('hint').textContent=on?'已保存此群 · 每轮完成约 5 秒后再查 · 北京时间':'可在「批量操作」中一次选择多个群';
 $('watch').disabled=!cur.listed&&!on;$('single').disabled=!cur.complete||cur.pending||s.exporting;
 if(s.visible){
  $('meta').textContent=(on?'共享中':'已结束')+'　'+num(cur.count)+' 条可见文字　'+tm(cur.started).slice(0,16)+' 开始'+(cur.gaps?'　可能断档 '+cur.gaps+' 次':'');
  $('watch').hidden=!on;$('watch').textContent='停止此窗口';$('watch').title='结束共享，保留本次文字记录';
 }
 if(read)readFeed(false,!reset)
}
async function readFeed(more=false,keep=false){
 if(!cur)return;
 const turn=++epoch,c=cur,host=$('feed'),q=$('term').value.trim();
 const scroll=host.scrollTop,old=host.scrollHeight,end=old-scroll-host.clientHeight<80;
 const category=s.visible?'':$('category').value;
 const page=await api('messages',{id:c.id,offset:more?feed.length:0,q,category});
 if(turn!==epoch)return;
 feed=more?feed.concat(page.items):page.items;
 $('found').textContent=num(page.total)+' 条';$('limit').textContent=num(feed.length)+' / '+num(page.total);
 const on=s.watch.includes(c.id);
 if(!feed.length){
  if(q)center(host,'群内没有匹配项','请更换关键词。');
  else if(category&&c.count)center(host,'没有这类消息','试试其他筛选条件。',button('查看全部消息',()=>{$('category').value='';readFeed()},'link'));
  else if(s.visible)center(host,'还没有识别到文字','请保持微信窗口显示在群聊底部，使用默认纯色背景。');
  else if(s.offline)center(host,on?'已选用模拟群':'选择本次演练群',on?'先打开“运营助手”配置名单和任务，再用右上角演练菜单导入合成消息。':'点击“选用模拟群”，仅在执行演练时更新。不会连接真实飞书。');
  else if(c.complete)center(host,'已同步，暂无可见消息','该群在本次可读取的时间范围里没有消息。');
  else if(on)center(host,s.problem?'同步暂未完成':'正在获取群记录',s.problem||'分批读取可访问的历史消息和话题，进度自动保存在本机。');
  else center(host,'此群尚未开启自动同步','只需开启一次。首次读取可见历史，以后打开程序自动续传。右上角「批量操作」可以一次选择多个群。',c.listed?button('开启自动同步',()=>watch([c.id],true),'primary'):null);
  return
 }
 const f=document.createDocumentFragment();
 if(feed.length<page.total)f.append(button('加载更早的消息',()=>readFeed(true),'load'));
 let day='';
 for(const m of feed.slice().reverse()){
  const t=tm(m.ts);
  if(t.slice(0,10)!==day){day=t.slice(0,10);f.append(el('div','day',day))}
  const info=eventText(m);
  if(info){
   const row=el('div','eventRow'),detail=button(info,()=>modal('群提示原文',[el('p','original',m.text||info),el('small','',t+'  ·  北京时间')],[button('关闭',close)]),'eventText');
   detail.title='查看原始提示';row.append(el('time','',t.slice(11,16)),detail);f.append(row);continue
  }
  const article=el('article','message'),wrap=el('div','inner'),line=el('div','line');
  line.append(el('b','',m.sender),el('time','',t.slice(11)+(m.pasted&&m.manual_time?' · 含手填时间':'')));
  const bubble=el('div','bubble');bubble.title=m.status||'';
  if(m.type!=='文字')bubble.append(el('span','type',m.type));
  if(s.visible&&m.score<.78)bubble.append(el('span','uncertain','需核对 '));
  if(m.text){
    let text=m.text;
    if(src==='fs'&&/^\s*<p[ >]/i.test(text))text=text.replace(/<br\s*\/?>/gi,'\n').replace(/<\/p>\s*<p[^>]*>/gi,'\n').replace(/<\/?(?:p|strong|em|span|b|i)(?:\s+[^>]*)?>/gi,'');
    bubble.append(document.createTextNode(text))
  }
  let count=0;
  if(!s.visible)(m.attachments||[]).forEach((a,index)=>{
   const ref=a?.['资源引用']||'';
   if(!/^(img|file)_/.test(ref))return;
   const image=ref.startsWith('img_'),caption=image?'查看图片':(a['文件名']||'查看文件');
   const b=button('',()=>assetPreview({id:c.id,mid:m.id,index},caption),'assetButton');
   b.append(el('span','assetKind',image?'图':(caption.split('.').pop().slice(0,5).toUpperCase()||'文件')),el('span','assetName',caption),el('span','assetArrow','↗'));
   b.title='下载到本机并预览';
   if(!count&&['图片','文档','文件'].includes(m.type))bubble.replaceChildren();
   bubble.append(b);count++
  });
  if(!count&&['文档','文件','图片'].includes(m.type))bubble.append(el('small','assetNote','未取得可用的附件引用'));
  wrap.append(line,bubble);article.append(ava(m.sender),wrap);f.append(article)
 }
 host.replaceChildren(f);host.scrollTop=more?scroll+host.scrollHeight-old:(!keep||end)?host.scrollHeight:scroll
}
async function watch(ids,on){await act('watch',{ids,on});toast(s.offline?(on?'已选用模拟群，执行演练时更新':'已停止此群演练'):(on?'已保存自动同步设置，重启后继续':'已暂停，保留本机档案'))}
$('category').onchange=()=>{clearTimeout(timer);readFeed()};
$('watch').onclick=()=>s.visible?stopWindow(cur.id):watch([cur.id],!s.watch.includes(cur.id));
$('watchPick').onclick=()=>watch([...chosen],true);
$('every').onclick=()=>{filter=false;$('query').value='';draw()};
$('mine').onclick=()=>{filter=true;draw()};
$('query').oninput=()=>draw();
$('term').oninput=()=>{clearTimeout(timer);timer=setTimeout(()=>readFeed(),200)};
$('bulk').onclick=()=>{batch=!batch;chosen.clear();$('bulk').textContent=batch?'退出批量':'批量操作';draw()};
$('choose').onclick=()=>{shown.forEach(c=>chosen.add(c.id));draw()};$('clear').onclick=()=>{chosen.clear();draw()};
function exportUI(ids){
 modal('导出 '+ids.length+' 个会话',[el('p','','保存 CSV 表格和 JSONL 消息。导出全部已读取记录，图片和文件保留引用或标记。'),el('small','',s.outdir)],
 [button('取消',close),button('开始导出',async()=>{close();lastJob='working';await act('export',{ids});toast('正在写入本机…')},'primary')])
}
$('single').onclick=()=>exportUI([cur.id]);$('sendPick').onclick=()=>exportUI([...chosen]);
async function platform(k){
 if(!['fs','window'].includes(k))throw Error('请选择微信或飞书');
 if($('boot').hidden&&window.showDeskView)window.showDeskView();
 if(switching||reading||pending)return;
 switching=true;src=k;window.syncDeskSource?.(k);book=null;serial=-1;epoch++;s=null;rev++;clearTimeout(timer);
 $('toFs').classList.toggle('chosen',k==='fs');$('toWindow').classList.toggle('chosen',k==='window');
 $('work').hidden=$('welcome').hidden=$('refresh').hidden=$('bulk').hidden=true;
 $('switch').disabled=true;
 try{await refresh()}finally{switching=false}
}
$('toFs').onclick=()=>platform('fs');
$('toWindow').onclick=()=>platform('window');
$('setup').onclick=showGuide;
$('stopWindows').onclick=()=>stopAllWindows();
async function boot(){
 for(;;){
  const v=await api('boot');$('progress').value=v.percent;$('bootText').textContent=v.percent+'%　'+v.label;
  if(v.percent===100){
   $('toFs').disabled=$('toWindow').disabled=$('setup').disabled=false;$('boot').hidden=true;
   await platform(v.initial);
   if(document.readyState==='loading')await new Promise(resolve=>document.addEventListener('DOMContentLoaded',resolve,{once:true}));
   if(window.consoleReady){
     try{await window.consoleReady;window.openLive()}catch{toast('控制台加载失败，请刷新页面。',true)}
   }else if(v.setup)showGuide();
   break
  }
  await new Promise(r=>setTimeout(r,180))
 }
 setInterval(()=>{if(!switching&&!pending)refresh().catch(fail)},1700)
}
function eventText(m){
 const type=m.type, raw=String(m.text||'').trim();
 const pat=['拍一拍','pat','62'].includes(type)||/^\[拍一拍\]/.test(raw);
 if(!pat&&!['系统','系统消息','system','10000','10002'].includes(type)&&!(/^(系统|未知|未知发送者)$/.test(m.sender)&&/拍了拍|拍一拍/.test(raw)))return '';
 let text=raw.replace(/^\[(?:系统消息|系统|拍一拍)\]\s*/,'').trim();
 if(pat)text=text.replace(/^\[分享\]\s*/,'');
 if(pat||/拍了拍|拍一拍/.test(text)){
  if(!text||/^<|wxid_|[\${}]/i.test(text))return '群内拍一拍';
  return text
 }
 if(!text||/^</.test(text))return '群系统通知';
 text=text.replace(/\.?\s*New members can view all chat history\.?$/i,'').replace(/[。.]$/,'').trim();
 const invite=/^(.+?) invited (.+?) to (?:the |this )?(?:group|chat|group chat)$/i.exec(text);
 if(invite)return invite[1]+' 邀请 '+invite[2]+' 加入群聊';
 const qr=/^(.+?) joined (?:the |this )?(?:group|chat) via (?:a |the )?QR Code shared by (.+)$/i.exec(text);
 if(qr)return qr[1]+' 扫描了 '+qr[2]+' 分享的二维码加入群聊';
 if(/updated the group name/i.test(text)&&text.includes('{'))return '群名称已更新';
 if(/clipped content to top|pinned a message/i.test(text))return text.includes('{')?'群内新增置顶消息':text.split(/ clipped| pinned/i)[0]+' 置顶了一条消息';
 if(text.includes('{'))return '群系统通知';
 return text.replace(/^(.+) updated the group photo$/i,'$1 更新了群头像')
  .replace(/^(.+) updated the group name from (.+) to (.+)$/i,'$1 将群名从「$2」改为「$3」')
  .replace(/^(.+) (?:left|quit) the (?:group|chat)$/i,'$1 退出了群聊')
  .replace(/^(.+) removed (.+) from the (?:group|chat)$/i,'$1 将 $2 移出了群聊')
  .replace(/^(.+) joined the (?:group|chat)$/i,'$1 加入群聊')
  .replace(/^(.+) (?:patted|nudged) (.+)$/i,'$1 拍了拍 $2')
  .replace(/^(.+) created (?:a |the )?(?:group|chat)$/i,'$1 创建了群聊')
  .replace(/。?新成员可(?:以)?查看全部(?:群)?聊天记录。?$/,'')||'群系统通知'
}
async function assetPreview(req,name){
 const pendingNode=el('p','', '正在从飞书读取原件，成功后保存在本机。');
 const account=book;
 modal(name,[pendingNode],[button('关闭',close)]);
 const active=()=>book===account&&$('modal').open&&pendingNode.isConnected;
 try{
  const data=await api('resource',req);
  if(!active())return;
  const note=el('small','',(data.size<1048576?(data.size/1024).toFixed(1)+' KB':(data.size/1048576).toFixed(1)+' MB')+'  ·  已保存原件');
  const nodes=[note];
  if(data.image){
   const img=el('img','assetPhoto');img.alt='图片预览';img.src=data.image;
   img.onclick=()=>img.classList.toggle('zoom');nodes.push(img)
  }else if(data.text){
   nodes.push(el('div','previewIntro',data.truncated?'正文预览已截断，完整内容见原件':'正文预览，排版和插图见原件'),el('div','previewBody',data.text))
  }else nodes.push(el('p','','原件已下载。请打开文件夹，用本机应用查看。'));
  nodes.push(el('small','cachePath',data.folder));
  modal(data.name,nodes,[button('关闭',close),button('打开原件所在文件夹',()=>api('resource',{...req,action:'folder'}),'primary')]);
  $('modalBody').scrollTop=0;
 }catch(e){
  if(active())modal('附件暂时无法查看',[el('p','error',e.message)],[button('关闭',close),button('重试',()=>assetPreview(req,name),'primary')])
 }
}
boot().catch(fail);
