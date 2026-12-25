'use strict';
(()=>{
 const probeTitle='群标题差异 · 知序 28';
 const launch=button('运营总览',()=>openLive());launch.id='liveLaunch';$('toWindow').before(launch);launch.title='打开社群运营控制台';
 const dlg=el('div');dlg.id='liveRoom';dlg.hidden=true;document.body.append(dlg);
 const desk=el('section','');desk.id='archiveDesk';desk.hidden=true;
 const toolbar=el('div','deskHead');
 const caption=el('h1','','飞书');toolbar.append(caption);
 const top=document.querySelector('header.top');
 document.body.append(desk);desk.append(toolbar,top,$('work'),$('welcome'));
 const assist=$('assist');assist.textContent='群分析';assist.title='打开群任务、审核与答疑记录';
 toolbar.append(assist);const aiReady=()=>{if($('aiCenter'))toolbar.append($('aiCenter'))};aiReady();
 window.addEventListener('zx-config-ready',aiReady);
 const call=(action,d={})=>api('live',{...d,action});
 const node=(tag,cls,...children)=>{const x=el(tag,cls);x.append(...children.filter(x=>x!=null));return x};
 const div=(cls,...children)=>node('div',cls,...children),row=(...kids)=>div('lvrow',...kids),note=t=>el('p','lvmuted',t),tag=t=>el('span','lvtag',t),h=t=>el('h3','',t);
 const replyQuote=q=>{
   if(!q)return null;
   const block=el('blockquote','zxReplyQuote',q);
   block.setAttribute('aria-label','引用内容');
   return block
 };
 const selfNote=c=>c.selfMember?'右侧“本人”打卡记到「'+c.selfMember+'」，请核对当前微信账号。':'本人未绑定，本机发出的打卡需人工核对。';
 const act=(t,fn,cls='')=>button(t,()=>guard(fn),cls);
 let g='',day='',page='events',filter='',offset=0,data,menu,content,warning,info,busy=false,renderID=0,last='',staged=null;
 let names=[['overview','运营总览'],['events','群消息'],['attendance','每日打卡'],['members','成员数据'],['mention','答疑'],['knowledge','知识库'],['manual','待人工'],['follow','学情跟进'],['report','运营日报'],['settings','群设置']];
 const warn=e=>{if(warning?.isConnected)warning.textContent=e.message||String(e)};
 async function guard(fn){
  if(busy)return;
  busy=true;try{if(warning){warning.textContent='';warning.classList.remove('qxSuccess');warning.setAttribute('role','alert')}await fn()}catch(e){warn(e)}finally{busy=false}
 }
 function pick(opts,val,fn,id=''){
  const x=el('select');x.id=id;for(const [k,t] of opts)x.add(new Option(t,k));x.value=val;
  if(fn)x.onchange=()=>guard(()=>fn(x.value));return x
 }
 function field(k,label,v='',ph='',type='text'){
   const inp=el(type==='area'?'textarea':'input');inp.id='lv_'+k;
   if(type!=='area')inp.type=type;
   if(type==='checkbox'){inp.checked=!!v;return node('label','lvcheck',inp,label)}
   inp.value=v??'';inp.placeholder=ph;return node('label','lvfield',label,inp)
 }
 let term='',memberSearch='',actor='',editing=null;
 const inDesk=()=>['mention','manual','checks'].includes(page);
 const glyphs={
  feishu:'M2 10 22 3l-7 18-4-7-9-4zm9 4L22 3',
  overview:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  events:'M5 4h14q2 0 2 2v10q0 2-2 2H9l-5 3v-3q-1 0-1-2V6q0-2 2-2 M7 9h10M7 13h6',
  attendance:'M8 3v4M16 3v4M3 10h18 M4 5h16v16H4z M9 15l2 2 4-4',
  members:'M15 8a4 4 0 1 1-8 0 4 4 0 0 1 8 0M3 20c0-8 16-8 16 0M17 5q5 3 0 6M19 15q3 1 3 5',
  mention:'M22 16V5H2v14h13l4 3v-6zM9 9q0-4 5-2t-2 5M12 15h.1',
  knowledge:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14',
  manual:'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18 M12 7v6m0 3h.1',
  follow:'M3 19h18M6 15V9m6 6V4m6 11v-3',
  report:'M5 3h10l4 4v14H5zM14 3v6h5M9 12h6M9 16h5',
  history:'M3 5v5h5M3 10a9 9 0 1 1 2 8M12 7v5l3 2',
  settings:'M4 7h4m4 0h8M4 17h10m4 0h2M8 5h4v4H8zM14 15h4v4h-4z',
  sources:'M3 7l9-4 9 4-9 4zM3 12l9 4 9-4M3 17l9 4 9-4',
  ai:'M12 3l2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4z'
 };
 function icon(k){
   const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),p=document.createElementNS(ns,'path');
   svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');p.setAttribute('d',glyphs[k]);svg.append(p);return svg
 }
 function side(k,label,fn,sel=false){
    const b=act('',fn,sel?'lvactive':'');b.append(icon(k),el('span','',label));b.dataset.tab=k;
    if(sel)b.setAttribute('aria-current','page');return b
 }
 function queueTitle(){return '待人工'+(data?.report?.inbox&&data.day===day?' ('+data.report.inbox.manual.length+')':'')}
 let previousThread='';
 // Share at most one outstanding long poll. It carries no messages.
 let waiter=null;
 function afterCommit(seq){
   if(!waiter){
     const w={seq};waiter=w;
     w.promise=call('threadWait',{seq}).finally(()=>{if(waiter===w)waiter=null})
   }
   return waiter.promise
 }
 async function threadPage(){
   const ticket=renderID,main=dlg.querySelector('.lvmain');
   const mounted=()=>page==='threads'&&ticket===renderID&&main.isConnected;
   main.className='tfWorkspace';
   let lastProbeKey='',selected=null,rows=[],meta=null,channel='',pageOffset=0,epoch=0,pending=false,lastBody='',lastHeader='',lastList='',total=0,query='',typing,timer,follow=true;
   const text=(v)=>el('span','',v);
   function entryButton(label,fn,cls=''){
      return button(label,async()=>{try{await fn()}catch(err){if(mounted())fault(err);else warn(err)}},cls)
   }
   const input=(id,hint)=>{const f=el('input');f.id=id;f.placeholder=hint;f.type='search';f.setAttribute('aria-label',hint);return f};
   const search=input('tfFilter','搜索已接入的群'),find=input('tfFind','搜索消息或发言人');
   const gl=div('tfList'),gc=text('');gl.id='tfGroups';
   const column=(name,count,list)=>div('tfColumn',div('tfColumnHead',el('strong','',name),count),list);
   const heading=div('tfTitle'),actions=div('tfButtons'),status=div('tfStatus');
   const footer=text(''),marker=el('small','tfMarker',''),alert=div('tfFault');
   alert.setAttribute('role','alert');status.setAttribute('role','status');alert.hidden=true;
   const feed=div('tfFeed');feed.id='tfMessages';feed.tabIndex=0;feed.setAttribute('aria-label','会话消息');
   const goBottom=()=>{feed.scrollTop=feed.scrollHeight;follow=true;jump.hidden=true};
   const jump=entryButton('查看新消息 ↓',goBottom,'tfJump');jump.hidden=true;
   feed.onscroll=()=>{follow=feed.scrollHeight-feed.clientHeight-feed.scrollTop<58;if(follow)jump.hidden=true};
   const controls=div('tfMode');
   const load=(next,off=0)=>{channel=next;pageOffset=off;lastHeader='';lastBody='';follow=!off;feed.replaceChildren();jump.hidden=true;return poll(true)};
   const back=entryButton('较早',()=>load(channel,pageOffset+80)),forward=entryButton('较新',()=>load(channel,Math.max(0,pageOffset-80)));
   const bottom=div('tfBottom',footer,div('grow'),back,forward);
   const upper=div('tfHeading',heading,actions);
   const body=div('tfRight',upper,div('tfFilters',controls,find),div('tfScroll',feed,jump),bottom);
   const add=async(scan=false,rec=null)=>{
     if(busy)return;
     await guard(async()=>{
       menu=await call('index');g=rec?.gid||'';day=menu.today;data=null;staged=null;
       await show('settings')
     });
     if(scan&&page==='settings'&&$('zxQuickScan'))$('zxQuickScan').click()
   };
   const refresh=entryButton('更新数据',async()=>{
      refresh.disabled=true;try{await poll(true,true)}finally{refresh.disabled=false}
   });
   refresh.title='刷新本机已收到的群消息';
   const scan=entryButton('识别当前微信群',()=>add(true),'primary');
   const returnTo=entryButton('回到监听群',()=>{if(meta?.active)choose('g'+meta.active)},'link');returnTo.hidden=true;
   const top=div('tfTop',el('h1','','微信'),weixinTabs('threads'),menu.fixture?tag('合成数据 · 离线演练'):null,div('grow'),returnTo,refresh,scan);
   const pane=div('tfPanel',div('tfLeft',div('tfSearch',search),column('已接入的群',gc,gl),
           div('tfFoot',marker,entryButton('添加群',()=>add(false),'link'))),body);
   main.replaceChildren(top,div('tfLine',status,alert),pane);
   function fault(e){alert.hidden=false;alert.textContent=e.message||'读取失败，请刷新';refresh.disabled=false}
   function manualBadge(count,today){
      const n=dlg.querySelector('[data-tab="manual"] span');
      if(n)n.textContent=g&&count!=null?'待人工 ('+count+')':'待人工';
      if(today)day=menu.today=today
   }
   function attachSession(){
      const next=selected?.gid||'';
      if(g!==next)data=null;
      g=next;$('lvGroup').value=g;manualBadge(selected?.manualQuestions,meta.today);
      for(const [p] of names){const b=dlg.querySelector('[data-tab="'+p+'"]');if(b){b.disabled=!g&&p!=='settings';}}
   }
   const preferred=()=> 'live';
   function choose(key){
      const current=rows.find(x=>x.key===key);if(!current)return;
      previousThread=key;selected=current;
      attachSession();query='';find.value='';clearTimeout(typing);
      const hard=preferred(current);lastList='';cards();header();load(hard)
   }
   function cards(){
      const q=search.value.trim().toLowerCase(),sig=JSON.stringify([meta.version,selected?.key,q]);
      if(sig===lastList)return;lastList=sig;
      const a=gl.scrollTop;gl.replaceChildren();
      for(const r of rows){
        if(q&&!r.name.toLowerCase().includes(q)&&!r.owner?.toLowerCase().includes(q))continue;
        const txt=el('strong','',r.name),active=!!r.gid&&r.gid===meta.active;
        const detail=(active?'监听 · ':'')+r.owner+' · '+num(r.count)+' 条';
        const item=button('',()=>choose(r.key),'tfItem'+(r.key===selected?.key?' tfOn':''));
        item.title=r.name+'　'+detail;item.dataset.thread=r.key;
        item.setAttribute('aria-pressed',String(r.key===selected?.key));
        item.append(txt,el('small',active?'tfGreen':'',detail));
        gl.append(item)
      }
      gc.textContent=num(gl.children.length);
      if(!gl.children.length)gl.append(note(q?'无匹配群聊':'还未添加群'));
      gl.scrollTop=a
   }
   search.oninput=cards;
   find.oninput=()=>{clearTimeout(typing);typing=setTimeout(()=>{if(mounted()){query=find.value.trim();load(channel)}},220)};
   function wxDiagnosis(v){
     const d=v.diagnostic;
     return div('wxCompare',el('small','','标题差异'),el('b','',d.diff),
       el('small','','字符数'),el('b','',d.expectedLen+'（目标） / '+d.observedLen+'（识别）'),
       el('small','','人数标记'),el('b','',v.count+' 人'),
       el('small','','定位方式'),el('b','',d.layout));
   }
   let switchingCapture=false;
   async function switchCapture(r,on){
     if(switchingCapture||!mounted()||r.key!==selected?.key||r.serial!==selected.serial)return;
     switchingCapture=true;
     try{
       if(on)await call('start',{gid:r.gid,serial:r.serial,pages:0,requestedBy:'startButton',alignOnError:true});
       else await call('stop',{gid:r.gid});
       if(mounted()&&selected?.key===r.key)await load('live')
     }finally{switchingCapture=false}
   }
   function header(){
     const r=selected,sig=JSON.stringify([r,channel,meta.active]);
     if(lastHeader===sig)return;lastHeader=sig;
     heading.replaceChildren();actions.replaceChildren();controls.replaceChildren();
     find.disabled=!r;bottom.hidden=!r;
     if(!r){
        heading.append(h('接入第一个群'));controls.append(text('微信消息'));return
     }
       heading.append(h(r.name),el('small','',r.owner+'　·　@'+r.admin+'　·　'+(r.selfMember?'本人对应 '+r.selfMember:'本人未绑定')+(r.enabled?'　·　模型已授权':'　·　本机登记')));
     const tab=(name,label)=>{
       const b=entryButton(label,()=>load(name),channel===name?'tfTab active':'tfTab');
       b.setAttribute('aria-pressed',String(channel===name));controls.append(b)
     };
     if(r.gid){
        tab('live','监听记录 '+num(r.count));
        if(meta.active===r.gid)actions.append(entryButton('停止采集',()=>switchCapture(r,false)));
        else if(!meta.active)actions.append(entryButton('开始监听',()=>switchCapture(r,true),'primary'));
        actions.append(entryButton('群设置',()=>add(false,r)));
     }
   }
   function draw(v){
     const sig=JSON.stringify([selected?.key,channel,pageOffset,v]);if(sig===lastBody)return;
     const old=lastBody,at=feed.scrollTop;lastBody=sig;
     const next=document.createDocumentFragment();
     const fresh=!!old&&total!==v.total;total=v.total;
     if(!v.items.length){
       const title=query?'没有匹配消息':!selected?'从当前微信群开始':meta.active===selected.gid?'等待可见群消息':'暂无监听记录';
       const d=div('tfBlank',el('b','tfBadge',query?'查':'知'),h(title),note(query?'请换个关键词。':!selected?'打开微信主窗口里的目标群，识别群名后保存。':'点击开始监听后自动核对群名和人数。首屏只保存。监听稳定后可直接发“打卡”，提问请 @ 管理员。'));
       if(!selected)d.append(entryButton('新建群设置',()=>add(false),'primary'));
       next.append(d)
     }
     let previous='';
     for(const m of [...v.items].reverse()){
       const when=tm(m.time),ds=when.slice(0,10);
       if(previous!==ds){next.append(div('tfDay',text(ds)));previous=ds}
       const name=m.sender||'昵称待核',mine=m.mine===true;
       const line=div('tfInfo',el('strong','',name),text(when.slice(11)));
       if(m.mode==='首屏'||m.mode==='历史补读')line.append(el('small','',m.mode));
       if(m.attendance){
         const badge=el('small',m.automatic?'zxConfirmed':'tfMention',m.mark?(m.automatic?'自动登记':'人工登记')+' · '+m.member+' · '+m.mark:m.needsCheck?'待核对登记':m.status);
         badge.title=m.reason||'';line.append(badge)
       }else if(m.tagged)line.append(el('small','tfMention','@ '+(m.queue==='manual'?'待人工':m.needsCheck?'待核对登记':m.status)));
       if(m.team){
         const result=m.team;
         const detail=entryButton(result.label,()=>{
           const nodes=[note('本地规则初判，供核对。以当前人工登记和群设置为准。'),...result.lines.map(x=>el('p','',x))];
           if(result.ref)nodes.push(note('建议 '+result.drafts+' 项 · 运营事项 '+result.ops+' 项 · 未发送'),note('群配置 v'+result.serial+' · '+result.ref));
           modal('消息处理记录',nodes,[button('知道了',close)])
         },'tfReceipt');
         line.append(detail)
       }
       const entry=div('tfMsg'+(mine?' tfMine':''),el('b','tfAvatar',Array.from(name)[0]),div('tfInner',line,div('tfBubble',m.body||'［非文字消息］')));
       if(m.quote)entry.lastChild.append(replyQuote(m.quote));
       if(m.attendance&&m.status==='待人工')entry.lastChild.append(el('small','zxCheckNote',m.reason||'请核对群设置与发送者'));
       if(m.draft)entry.lastChild.append(div('tfDraft',el('b','','拟答 · '+m.basis+' · 未发送'),div('',m.draft)));
       entry.dataset.ref=m.id;next.append(entry)
     }
     feed.replaceChildren(next);
     if(!old||follow)goBottom();else{feed.scrollTop=at;if(fresh)jump.hidden=false}
     footer.textContent='含首屏与补读 · 按采集时间显示　·　'+(total?num(pageOffset+1)+'–'+num(pageOffset+v.items.length)+' / ':'')+num(total)+' 条';
     back.disabled=pageOffset+80>=total;forward.disabled=!pageOffset
   }

   async function poll(force=false,update=false){
      if(!mounted()||pending&&!force)return;
      const turn=++epoch;pending=true;clearTimeout(timer);let refreshSeq=null;
      const valid=()=>mounted()&&turn===epoch;
      try{
        const prev=meta;
        const snapshot=await call('threads',{version:prev?.version,update});
        if(!valid())return;
        meta=snapshot;refreshSeq=meta.seq;
        if(meta.items){
            rows=meta.items;
            const prior=selected?.key||previousThread||'g'+g;
            const current=rows.find(r=>r.key===prior);
            const missing=!!selected&&!current;
            if(!current&&selected){feed.replaceChildren();lastBody='';query='';find.value='';pageOffset=0;channel=''}
            selected=current||(!missing&&!previousThread&&(rows.find(r=>r.gid===meta.active)||rows[0]))||null;
            if(selected){
              previousThread=selected.key;
              if(!channel){channel='live';lastBody='';pageOffset=0}
            }
            attachSession();cards()
        }
        const live=rows.find(r=>r.gid&&r.gid===meta.active);
        returnTo.hidden=!live||selected?.gid===live.gid;
        const healthy=live&&meta.heartbeat&&meta.checked-meta.heartbeat<=10&&meta.note.startsWith('监听中')&&!meta.error;
        status.classList.toggle('tfGood',!!healthy);
        const failed=meta.failedProbe;
        if(!live&&failed?.gid&&selected?.gid===failed.gid&&failed.serial===selected.serial&&failed.diagnostic){
          const probeKey=JSON.stringify([failed.gid,failed.serial,failed.count,failed.diagnostic,!total]);
          // A refresh with the same diagnosis must not remove keyboard focus or the pending click.
          if(lastProbeKey!==probeKey||!status.querySelector('button')){
            lastProbeKey=probeKey;
            const help=div('tfBlank',h('标题未匹配'),wxDiagnosis(failed),note('请确认微信头像、账号和当前群，露出完整群名和人数，再点「开始监听」。'));
            status.replaceChildren(el('i'),text('未在监听 · W13 · 群名不匹配'),entryButton('查看差异',()=>{
              if(!mounted()||lastProbeKey!==probeKey||selected?.gid!==failed.gid||selected?.serial!==failed.serial||meta.active)return;
              modal(probeTitle,[help],[button('知道了',close)])
            }),div('grow'));
            if(!total)status.append(text(failed.diagnostic.diff))
          }
        }else{
          lastProbeKey='';
          status.replaceChildren(el('i'),text(live?live.name+'　·　'+(meta.error||meta.note)+(healthy?'　·　最近核对 '+tm(meta.heartbeat).slice(11):'　·　覆盖未知'):'未在监听 · '+(meta.note&&!['尚未启动监听','已停止监听'].includes(meta.note)?meta.note:'请在微信主窗口打开目标群')),
                 div('grow'),el('small','','新消息自动刷新 · '+tm(meta.checked).slice(11)));
        }
        marker.textContent=live?'已开启主窗口监听':'主窗口未监听';
        header();
        if(!selected&&previousThread)heading.textContent='所选会话已变化，请重新选择';
        if(!selected){draw({items:[],total:0});if(!meta.error)alert.hidden=true;return}
        const r=selected;
        if(pageOffset>=r.count)pageOffset=0;
        const args={gid:r.gid,serial:r.serial,channel:'live',q:query,offset:pageOffset};
        const v=await call('threadMessages',args);if(!valid())return;
        if(!mounted()||r.key!==selected?.key)return;
        if(channel==='live')manualBadge(v.manualQuestions,v.today);
        draw(v);alert.hidden=true;
        if(update)toast('已刷新群消息。')
      }catch(e){
        if(valid()){
           refreshSeq=null;lastProbeKey='';manualBadge(null);lastBody='';feed.replaceChildren();footer.textContent='等待重新读取';status.replaceChildren(text('连接中断 · 正在重试'));status.classList.remove('tfGood');fault(e)
        }
      }finally{
        if(valid()){
          pending=false;
          const retry=()=>{if(valid())timer=setTimeout(()=>poll(),2000)};
          if(channel==='live'&&Number.isInteger(refreshSeq)){
            afterCommit(refreshSeq).then(()=>{if(valid())void poll()},retry)
          }else retry()
        }
      }
   }
   // Requests have their own generation guard. Navigation must remain
   // responsive while the first local page is being read.
   void poll(true)
 }
 function frame(){
   const groups=pick([['','＋ 新建群'],...menu.groups.map(x=>[x.gid,x.name+' / '+x.owner])],g,async id=>{
    if(page!=='report')day=menu.today;
    archiveSelection='';g=id;data=null;staged=null;previousThread=g?'g'+g:'';await show(!id?'settings':['threads','knowledge','report'].includes(page)?page:'overview')
   },'lvGroup');
   groups.setAttribute('aria-label','监听群');
   const brand=div('lvbrand',el('b','lvlogo','知'),div('',el('strong','','知序 · 社群助手'),el('small','','COMMUNITY · V28')));
   const nav=div('lvnav');nav.setAttribute('role','navigation');nav.setAttribute('aria-label','运营菜单');
   nav.append(el('small','','工作空间'));
   nav.append(side('events','微信',showWeixin,page==='threads'||page==='desk'&&src==='window'));
   nav.lastChild.dataset.tab='threads';
   nav.append(side('feishu','飞书',()=>enterSource('fs'),page==='desk'&&src==='fs'));
   for(const [p,t] of names){
     if(p==='settings')nav.append(el('small','','接入与设置'));
    const current=page==='review'?editing?.from:page;
    const b=side(p,p==='manual'?queueTitle():t,()=>show(p),p===current||p==='attendance'&&current==='checks');
    b.disabled=!g&&p!=='settings';nav.append(b)
   }
   nav.append(side('ai','配置中心',()=>{if(!$('aiCenter'))throw Error('配置中心加载中，请稍后重试');$('aiCenter').click()}),
              side('history','接入向导',()=>showGuide()));
   const foot=div('lvaccount',el('b','',menu.fixture?'隔离演练':'本机工作空间'),el('small','',g?menu.groups.find(x=>x.gid===g)?.owner||'请选择群':'尚未配置群'));
   const stop=act('停止窗口捕捉 ('+windowsLive.size+')',stopAllWindows);
   stop.id='wxShareQuick';stop.hidden=!windowsLive.size||page==='desk';foot.prepend(stop);
   const sidebar=div('lvside',brand,groups,nav,foot);
   const title=page==='review'?editing.title:page==='checks'?'核对登记':names.find(x=>x[0]===page)?.[1]||'运营总览';
   const head=div('lvcrumb',el('span','','工作空间　 / '),el('strong','',title),div('grow'),tag(menu.fixture?'合成数据 · 离线演练':'微信 · 窗口采集'),
     el('span','lvdate',day||menu.today||''));
   info=div('lvinfo');warning=div('lvwarning');warning.setAttribute('role','alert');
   content=div('lvcontent');
   const titleRow=row(div('',el('small','lveyebrow',page==='settings'?'GROUP SETTINGS':page==='overview'?'COMMUNITY OVERVIEW':'COMMUNITY  /  '+page.toUpperCase()),
     el('h1','',page==='settings'?(g?'群设置':'接入微信群'):title)),div('grow'));
   if(inDesk())titleRow.append(div('qxDate'));
   if(g&&!['review','settings','knowledge','report'].includes(page))titleRow.append(act('刷新数据',()=>show(page,false)));
   if(page==='settings')titleRow.append(note(g?'保存后仅更新当前群':'选择一个群，设置接收 @ 的管理员。'));
   const main=div('lvmain',head,div('lvhead',titleRow,info,warning),content);
   if(page==='report')main.classList.add('zxDigestPage');
   main.hidden=page==='desk';desk.hidden=!main.hidden;
   dlg.replaceChildren(sidebar,main)
 }
 function showWeixin(){previousThread=g?'g'+g:'';return show('threads')}
 window.showWeixin=()=>guard(showWeixin);
 function weixinTabs(active){
   const box=div('wxModes');
   for(const [id,title,fn] of [['threads','群对话',showWeixin],['window','窗口捕捉',()=>enterSource('window')]]){
      const b=act(title,fn);b.setAttribute('aria-pressed',String(id===active));box.append(b)
   }
   return box
 }
 window.syncDeskSource=k=>{
    if(page!=='desk')return;
    for(const tab of ['threads','feishu']){
      const node=dlg.querySelector('[data-tab="'+tab+'"]');
      if(!node)continue;
      const active=tab===(k==='fs'?'feishu':'threads');
      node.classList.toggle('lvactive',active);
      if(active)node.setAttribute('aria-current','page');else node.removeAttribute('aria-current')
    }
    caption.textContent=k==='fs'?'飞书':'微信';
    toolbar.querySelector('.wxModes')?.remove();
    if(k==='window')caption.after(weixinTabs('window'));
    toolbar.classList.toggle('wxHead',k==='window')
 };
 async function enterSource(k){
    if(k!==src&&(switching||reading||pending)){toast('消息正在读取，请稍后再切换。');return}
    window.showDeskView();
    if(k!==src||!s)await platform(k);
    window.syncDeskSource(src)
 }
 window.showDeskView=()=>{
   if(!dlg.open||page==='desk')return;
   ++renderID;page='desk';last='';frame();window.syncDeskSource(src);
 };
 const request=()=>call('view',{gid:g,day,filter,offset,search:term,member:actor,overview:page==='overview'});
 async function show(p,reset=true){
   const id=++renderID;page=p;last='';
   editing=null;
   if(reset){offset=0;term='';memberSearch='';actor='';filter=inDesk()?p:''}
   frame();
   if(page==='threads'){await threadPage();return}
   if(g){
     let fresh;
     try{
       fresh=await request();
       while(inDesk()&&offset&&!fresh.events.length&&id===renderID){offset=Math.max(0,offset-60);fresh=await request()}
     }catch(err){
       if(id===renderID&&page==='report')reportUnavailable();
       if(id===renderID&&inDesk()){data=null;frame();content.replaceChildren(div('lvempty',h('列表暂不可用'),note('请刷新后再处理。')))}
       throw err
     }
     if(id!==renderID||!dlg.open)return;data=fresh;frame()
   }
   if(page==='settings')await settings();else if(page==='knowledge')knowledgePage();else paint()
 }
 async function open(first=false){
   menu=await call('index');if(!dlg.open)return;
   if(!menu.groups.some(x=>x.gid===g))g=(menu.active&&menu.groups.find(x=>x.gid===menu.active)?.gid)||menu.groups[0]?.gid||'';
   day=menu.today;data=null;staged=null;
   await show(first?'threads':g?'overview':'settings')
 }
 window.openLive=()=>{
   if(dlg.open){guard(open);return}
   menu={groups:[]};dlg.open=true;dlg.setAttribute('open','');frame();
   guard(()=>open(true)).finally(()=>{dlg.hidden=false})
 };
 function knowledgePage(){
   const scope=g,v=data,c=v.cfg;
   const links=[['','只用本群资料'],...menu.faq.map(x=>[x.sid,x.name])];
   const missing=c.link&&!links.some(([k])=>k===c.link);
   if(missing)links.push([c.link,'原题库已不可用，请重新选择']);
   const link=pick(links,c.link||'',null,'lv_link');
   const form=field('faq','本群已审核问答',c.faq,'在哪里提交 | 课程页 → 我的作业','area');
   const faq=form.querySelector('textarea');faq.maxLength=32000;faq.rows=10;
   const count=tag(''),status=note('');status.setAttribute('role','status');
   const label=node('label','lvfield','已审核通用题库',link);
   const reset=button('撤销修改',()=>{faq.value=c.faq;link.value=c.link;changed()});
   const save=act('保存知识库',async()=>{
     if(!card.isConnected||page!=='knowledge'||scope!==g||data!==v)throw Error('请重新打开当前群知识库。');
     if(c.faq&&!faq.value.trim()&&!confirm('确定清空本群已审核问答？'))return;
     const draft={gid:scope,serial:v.serial,group:c.group,owner:c.owner,faq:faq.value,link:link.value};
     save.disabled=reset.disabled=link.disabled=faq.disabled=true;
     status.textContent='正在保存…';
     try{
       const result=await call('saveKnowledge',draft);
       if(scope!==g||page!=='knowledge'||!card.isConnected||data!==v)return;
       await show('knowledge');
       const saved=$('zxKnowledgeStatus');
       if(saved&&scope===g&&data.serial===result.serial)saved.textContent=result.unchanged?'内容未变化。':'知识库已保存，新问题将使用更新后的内容。'
     }catch(e){status.textContent='未能确认保存，请保留编辑内容。';throw e}
     finally{if(card.isConnected){link.disabled=faq.disabled=false;changed(false)}}
   },'primary');
   function changed(update=true){
     const dirty=faq.value!==c.faq||link.value!==c.link;
     count.textContent=faq.value.split(/\r?\n/).filter(x=>x.trim()).length+' 条';
     save.disabled=reset.disabled=!dirty;
     if(update)status.textContent=dirty?'有未保存的修改，请先保存再切换页面。':'仅用于当前群。'
   }
   status.id='zxKnowledgeStatus';
   const card=div('lvcard zxKnowledge',row(h(c.group),count,div('grow'),tag(c.owner)),
      label,form,note('每行填写一组「问题 | 答案」，最多 100 条。只保存已核实的答案。无可靠依据的问题会转到待人工。'));
   if(c.enable)card.append(note('本群已有模型授权。未命中时，模型可能会使用这些资料辅助检索。'));
   content.append(div('zxSetup',card),div('lvsave',status,div('grow'),reset,save));
   faq.oninput=link.onchange=()=>changed();
   const pending=staged;staged=null;
   if(pending?.key==='faq'&&pending.gid===scope&&pending.serial===v.serial){
     faq.value=(faq.value.trimEnd()?faq.value.trimEnd()+'\n':'')+pending.value;
     faq.focus();faq.setSelectionRange(faq.value.length,faq.value.length);faq.scrollTop=faq.scrollHeight
   }else if(pending)warn(Error('群或版本已变更，请从日报重新选择问题。'));
   changed()
 }
 async function settings(){
   const v=data?.cfg||{daily:'23:00',due:'22:00',lead:30,taskday:menu.today};
   const m=await api('ai',{action:'read'});
   if(page!=='settings'||!dlg.open)return;
   const box=div('zxSetup');
   const title=(k,t)=>row(el('b','stepNo',k),h(t));
   const fold=(t,...x)=>node('details','zxFold',el('summary','',t),div('zxFields',...x));
   const owner=v.owner||'本机微信';
   const newName=g?null:el('input');
   if(newName){newName.id='zxNewGroup';newName.placeholder='识别或输入完整群名';newName.setAttribute('aria-label','当前群')}
   const currentGroup=()=>newName?newName.value:(v.group||'');
   const admin=field('admin','接收 @ 的群昵称',v.admin,'只填昵称，不带 @');
   const picked=newName||el('strong','zxPicked',v.group||'还未选择群');
   const reader=el('div','zxHint');
   const planBox=el('textarea');planBox.id='zxCommand';planBox.rows=2;planBox.maxLength=1600;
   planBox.placeholder='例如，今天交读书笔记，晚上 10 点截止，提前 30 分钟提醒，沿用上次名单。';
   planBox.setAttribute('aria-label','用一句话安排任务');
   const btnScan=act('识别当前微信群',async()=>{
     reader.textContent='正在识别微信主窗口标题…';btnScan.disabled=true;
     try{
       const obj=await call('scan');
       await pickSource(obj.group,'',obj.count+' 人 · 请核对识别结果');
       if(box.isConnected)directory.setCount(obj.count)
     }finally{btnScan.disabled=false;if(reader.textContent.startsWith('正在识别'))reader.textContent='未确认群标题，可手动填写。'}
   },'zxScan');
   btnScan.id='zxQuickScan';btnScan.prepend(icon('overview'));
   const reuse=el('datalist');reuse.id='zxAliases';
   for(const n of new Set(menu.groups.map(a=>a.admin).filter(Boolean)))reuse.append(new Option(n,n));
   admin.querySelector('input').setAttribute('list',reuse.id);admin.append(reuse);
   const task=field('task','任务名称',v.task,'如 读书笔记');
   const taskday=field('taskday','任务日期',v.taskday||menu.today,'','date');
   const due=field('due','截止时间',v.due,'','time');
   const lead=field('lead','提前提醒（分钟）',v.lead,'','number');
   const daily=field('daily','北京时间',v.daily,'','time');
   daily.querySelector('input').setAttribute('aria-label','日报生成时间（北京时间）');
   const list=field('roster','应交名单 · 每行一人',v.roster,'可从公告提取，也能批量采用候选名单。','area');
   const verified=field('confirmed','已核对任务、日期及完整应交名单',v.confirmed,'','checkbox');
   const myself=pick([],'',null,'lv_selfMember');
   const inRoster=()=>[...new Set($('lv_roster').value.split(/\r?\n/).map(x=>x.normalize('NFKC').trim()).filter(Boolean))];
   function fillSelf(selected=myself.value){
      const adminName=$('lv_admin').value.normalize('NFKC').trim().replace(/^@+/,'');
      const omit=new Set([adminName,currentGroup().normalize('NFKC').trim(),'本人','我','未知','系统','群通知','微信团队','未知发送者','昵称待核','昵称未知']);
      const eligible=inRoster().filter(x=>!omit.has(x));
      myself.replaceChildren(new Option('未绑定 · 本人打卡需核对',''),...eligible.map(n=>new Option(n,n)));
      if(eligible.includes(selected))myself.value=selected
   }
   const aliases=field('aliases','群昵称 | 名单姓名 · 每行一对',v.aliases||'','如 小北一组 | 李小北','area');
   const linkNames=fold(v.directory?'原群昵称对应（留存）':'群昵称和姓名不同？',aliases,
      note('没有成员表时，仅为其他成员设置唯一完整的昵称。导入成员表后，新发言按表内昵称核对，请在成员数据里改名。旧对应保留用于核查原登记。'));
   const binding=node('label','lvfield','本机微信账号对应的名单成员（可选）',myself);
   const mode=pick([['local','本机提取'],['model','大模型理解']],m.model?'model':'local',null,'zxMode');
   const extraction=node('label','lvfield','任务提取方式',mode);
   if(window.onGroupConfig)window.removeEventListener('aiSaved',window.onGroupConfig);
   window.onGroupConfig=e=>{
     if(!mode.isConnected||!dlg.open)return;
     Object.assign(m,e.detail);mode.value=m.model?'model':'local'
   };
   window.addEventListener('aiSaved',window.onGroupConfig);
   const configs=div('lvcard zxDaily',row(title('03','日报生成时间'),note('选择 00:00 时汇总前一天，仅在本机生成草稿。'),div('grow'),daily));
   const members=div('zxRoster'),count=el('span','lvtag','');
   const outcome=div('zxOutcome');outcome.setAttribute('role','status');
   const scheduleHint=note('');scheduleHint.setAttribute('role','status');
   const updateTime=()=>{
      const date=$('lv_taskday').value,deadline=$('lv_due').value,before=$('lv_lead').value;
      scheduleHint.textContent='';
      if(!date||!deadline||!$('lv_task').value.trim()||before==='')return;
      const [hh,mm]=deadline.split(':').map(Number),minutes=hh*60+mm-Number(before);
      if(!Number.isInteger(Number(before))||+before<0||+before>600){scheduleHint.textContent='提前量可填 0 至 600 的整数。';return}
      if(!Number(before)){scheduleHint.textContent='提前 0 分钟不会生成提前提醒。';return}
      const time=String(Math.floor(Math.max(0,minutes)/60)).padStart(2,'0')+':'+String(Math.max(0,minutes)%60).padStart(2,'0');
      scheduleHint.textContent='任务日 '+date+'　·　'+time+' 本机提醒　→　'+deadline+' 截止'+(minutes<0?'（跨日提醒从任务日零点开始）':'')+'　·　仅在名单确认且程序运行时生效'
   };
   const commandHint=note('');commandHint.classList.add('zxPhraseHint');commandHint.setAttribute('role','status');
   let phraseTimer=0;
   function previewPhrases(){
     clearTimeout(phraseTimer);
     const title=$('lv_task').value.trim(),adminName=$('lv_admin').value.normalize('NFKC').trim().replace(/^@+/,'')||'管理员';
     commandHint.textContent=title?'':'填好当天任务并确认名单后，成员可以直接发“打卡”。';
     if(!title)return;
     phraseTimer=setTimeout(async()=>{
       try{
         const {phrases}=await call('taskPhrases',{task:title});
         if(!commandHint.isConnected||$('lv_task').value.trim()!==title||(($('lv_admin').value.normalize('NFKC').trim().replace(/^@+/,'')||'管理员')!==adminName))return;
         const example=phrases.find(t=>t!=='打卡')||'写作打卡';
         commandHint.textContent='确认后直接发“打卡”即可，无需 @ 或照抄任务名。也可发“写作打卡 作品名”“复盘打卡”或“@'+adminName+' '+example+'”。同一人当天只计一次。'
       }catch{commandHint.textContent='暂时无法预览口令，请先核对任务名称。'}
     },180)
   }
   const result=fold('额外设置',extraction,div('zxFour',task,taskday,due,lead),scheduleHint,members,list,binding,
     note('右侧气泡只显示“本人”。请选择当前登录微信对应的成员。换账号请新建群设置。'),linkNames,
     commandHint,
     verified,note('只统计监听中的新发言。首屏、补读、引用原文不登记。疑问和否定不自动登记。'));
   let active=null,context=null,preview=false,edited=false,selectedId='';
   const countNames=()=>{count.textContent=$('lv_roster').value.split('\n').filter(n=>n.trim()).length+' 人'};
   function invalidate(){
      $('lv_confirmed').checked=false;countNames();updateTime();fillSelf();previewPhrases()
   }
   function applyList(names){
      $('lv_roster').value=names.join('\n');invalidate();result.open=true
   }
   const scope=()=>({gid:g,serial:data?.serial,owner,group:currentGroup().trim(),
         admin:admin.querySelector('input').value.normalize('NFKC').trim().replace(/^@+/,'')});
   const directory=window.createMemberDirectory({call,scope,summary:v.directory,fixture:menu.fixture,
     adopt:labels=>{
       const old=$('lv_roster').value,checked=$('lv_confirmed').checked,oldSelf=myself.value,oldAliases=$('lv_aliases').value;
       const changed=old.trim()&&old.trim()!==labels.join('\n');
       if(changed&&!confirm('替换表单里的应交名单？请先核对原登记与本人绑定。保存前仍可取消。'))return null;
       applyList(labels);edited=true;
       outcome.textContent='已填入 '+labels.length+' 人，请核对当天任务、名单与本人后再保存。';
       result.scrollIntoView({block:'nearest'});$('lv_confirmed').focus();
       return ()=>{
         if($('lv_roster')?.value===labels.join('\n')){
           $('lv_roster').value=old;$('lv_aliases').value=oldAliases;
           invalidate();fillSelf(oldSelf);$('lv_confirmed').checked=checked&&$('lv_task').value===v.task&&$('lv_taskday').value===v.taskday;
           outcome.textContent='已撤销本次填入，请核对当前应交名单。'
         }
       }
     }
   });
   function rosterBar(){
     members.replaceChildren(h('名单来源'),count);
     if(v.roster)members.append(act('沿用上次名单',()=>applyList(v.roster.split('\n'))));
     if(context?.speakers.length)members.append(act('选入发言人（'+context.speakers.length+'）',()=>applyList(context.speakers)));
     members.append(note('发言人仅为候选，可能漏掉未说话的成员。全表请在上方导入。'));
     if(!v.roster&&!context?.speakers.length)members.append(note('可在指令里写“名单：小安、小北”'));
     if(context?.excluded)members.append(note('重名成员需另行核对。'));
     countNames()
   }
   // Only an explicit choice attaches a notice to a task. Suggestions never
   // enter the approved material just by being displayed or reused.
   const noticeField=field('notice','已核实公告 · 生效日期 | 原文',v.notice,menu.today+' | 今日作业 21:00 截止。','area');
   const noticeText=noticeField.querySelector('textarea');noticeText.maxLength=32000;
   const manage=fold('管理已核实公告',noticeField,note('每行一条。仅在保存群设置后用作答疑依据。'));
   const attached=div('zxAttached');attached.setAttribute('aria-live','polite');
   const choices=div('zxReuseList');
   const drawer=div('zxReusePane',choices,manage);drawer.id='zxNoticePicker';drawer.hidden=true;
   const reuseNotice=button('复用公告',()=>{setDrawer(drawer.hidden)});
   reuseNotice.id='zxReuseNotice';reuseNotice.setAttribute('aria-controls',drawer.id);
   reuseNotice.setAttribute('aria-expanded','false');
   function setDrawer(open){
     drawer.hidden=!open;reuseNotice.setAttribute('aria-expanded',String(open));
     if(open){showTips();drawer.scrollIntoView({block:'nearest'})}
   }
   function attach(it){
     active=it;attached.replaceChildren();
     if(it){
       attached.append(row(tag('已选公告'),note(it.at.slice(0,10)+' · '+it.origin),div('grow'),
         button('移除引用',()=>{attach(null);planBox.focus()},'link')),div('lvtext',it.text));
       setDrawer(false);planBox.focus()
     }
     if(preview)outcome.textContent='引用已变动。需要更新任务时，请重新生成。'
   }
   function stageNotice(it){
     const line=it.at.slice(0,10)+' | '+it.text.replaceAll('|','｜').replace(/\s+/g,' ').trim();
     if(!noticeText.value.split('\n').includes(line))
       noticeText.value=[noticeText.value.trimEnd(),line].filter(Boolean).join('\n');
     edited=true;setDrawer(true);manage.open=true;
     noticeText.focus();noticeText.setSelectionRange(noticeText.value.length,noticeText.value.length);
     noticeText.scrollIntoView({block:'nearest'})
   }
   function showTips(){
     if(drawer.hidden)return;
     choices.replaceChildren();
     const known=noticeText.value.split('\n').flatMap(line=>{
       const [at,...body]=line.split('|'),text=body.join('|').trim();
       return /^\d{4}-\d{2}-\d{2}$/.test(at.trim())&&text?[{text,at:at.trim(),origin:'已核实公告',author:'本群'}]:[]
     }).sort((a,b)=>b.at.localeCompare(a.at));
     const rows=[...known,...(context?.notices||[]).filter(x=>!known.some(k=>k.at===x.at.slice(0,10)&&k.text===x.text))];
     if(!rows.length)choices.append(note('本群暂无可复用公告。可在群消息中选「用作群公告」，或在下方录入。'));
     for(const it of rows){
       const item=div('zxReuseRow',div('',note(it.at+' · '+(it.origin==='已核实公告'?it.origin:'群消息候选')+' · '+it.author),div('lvtext',it.text)),
         button('用于任务',()=>attach(it)));
       choices.append(item)
     }
   }
   const lookup=async(cid,label)=>{
      context=null;attach(null);showTips();rosterBar();
      if(!cid&&!g)return;
      reader.textContent='正在从本群提取公告和发言人…';
      try{
        context=await call('suggest',{gid:g,serial:data?.serial,group:label});
        reader.textContent='已检查 '+num(context.read)+' 条记录 · '+context.speakers.length+' 位发言人 · '+context.notices.length+' 条公告候选';
        showTips();rosterBar()
      }catch(e){reader.textContent='来源暂不可用';throw e}
   };
   async function pickSource(name,cid,reason=''){
      if(!name)return;
      const switching=currentGroup()&&(currentGroup()!==name||selectedId!==cid);
      if(switching&&edited&&!confirm('切换群后将清空本次未保存的任务和资料，继续吗？'))return;
      if(switching){
        for(const k of ['roster','task','notice','admin','aliases','selfMember'])$('lv_'+k).value='';
        $('lv_confirmed').checked=false;setDrawer(false);manage.open=false;
        $('lv_due').value='22:00';$('lv_taskday').value=menu.today;$('lv_lead').value='30';updateTime();
        planBox.value='';needsPlan=false;outcome.replaceChildren();preview=false;edited=false
        directory.reset();
      }
      newName.value=name;
      reader.textContent=reason;
      const hit=menu.groups.find(x=>x.name===name&&x.owner===owner);
      if(hit&&!g){g=hit.gid;day=menu.today;data=null;await show('settings');return}
      await lookup(cid,name);
      if(reason)reader.textContent=reason+'　'+reader.textContent.replace(reason,'');
   }
   const parse=act('生成任务',async()=>{
     const command=planBox.value.trim(),prompt=command||(active?'请根据所选公告安排任务。':'');
     if(!prompt)throw Error('请先输入任务或复用一条公告。');
     if(!currentGroup().trim())throw Error('请先选择微信群。');
     const use=mode.value==='model';
     if(use&&!m.model)throw Error('请先到左侧配置中心保存模型。');
     if(use&&!confirm('本次将把指令和选中公告交给 '+m.base+' 提取任务，可能计费。不会附加聊天记录或候选成员列表。'))return;
     const selected=active,forGroup=currentGroup();
     if(selected&&selected.at.slice(0,10)!==menu.today&&!confirm('所选公告来自其他日期。确认它仍适用于这次任务？'))return;
     parse.disabled=true;outcome.textContent='正在整理任务…';planBox.readOnly=true;
     try{
       const a=await call('plan',{gid:g,serial:data?.serial,model:use,revision:m.revision,confirmed:use,prompt,today:menu.today,notice:selected?.text||''});
       if(!box.isConnected||forGroup!==currentGroup()||active!==selected||planBox.value.trim()!==command)throw Error('资料已变化，请重新生成。');
       for(const k of ['task','due','taskday','lead'])$('lv_'+k).value=a[k]??'';
       if(a.selection==='check')applyList([]);
       else if(a.selection==='named')applyList(a.names);
       else if(a.selection==='prior')applyList(v.roster?v.roster.split('\n'):[]);
       else if(a.selection==='speakers')applyList(context?.speakers||[]);
       else if(!a.selection&&v.roster&&!$('lv_roster').value)applyList(v.roster.split('\n'));
       invalidate();preview=true;needsPlan=false;edited=true;result.open=true;
       if(!$('lv_roster').value.trim())a.issues.push('还没有应交名单，可选入发言人或在指令中点名');
       outcome.textContent=a.engine+' · '+(a.issues.join('，')||'时间已提取，请核对名单后保存。');
       result.scrollIntoView({block:'center',behavior:'instant'})
     }catch(e){outcome.textContent='本次未生成，已保留原设置。';throw e}
     finally{parse.disabled=false;planBox.readOnly=false}
   },'primary');
   const main=div('lvcard zxCompose',title('02','用一句话安排任务'),
      div('zxPrompt',planBox,attached,row(reuseNotice,div('grow'),parse)),drawer,outcome,result);
   const top=div('lvcard zxConnection',title('01','微信群接入'));
   if(!g)top.append(row(btnScan,note('请让微信群标题与人数完整可见，或手动填写群名。')));
   top.append(div('zxIdentity',div('zxBound',el('small','','当前群'),picked,reader),admin));
   box.append(top,directory.panel,main,configs);
   let needsPlan=false;
   planBox.addEventListener('input',()=>{needsPlan=!!planBox.value.trim();outcome.textContent=needsPlan&&preview?'指令已改动，请重新生成任务。':''});
   const save=act('保存群设置',async()=>{
     if(needsPlan){planBox.focus();throw Error('指令还没有应用，请先点“生成任务”，或清空指令后直接保存。')}
     if(preview&&(!$('lv_task').value.trim()||!$('lv_due').value||!$('lv_taskday').value||$('lv_lead').value==='')){result.open=true;throw Error('任务信息还不完整，请核对任务、日期、截止时间和提前量。')}
      const payload={gid:g,group:currentGroup().trim(),owner,serial:data?.serial,section:'settings'};
      const importDraft=directory.payload();
      if(importDraft)payload.directoryImport=importDraft;
     for(const e of box.querySelectorAll('[id^="lv_"]'))payload[e.id.slice(3)]=e.type==='checkbox'?e.checked:e.value;
     if(!payload.daily){$('lv_daily').focus();throw Error('请填写日报生成时间。')}
     if(!payload.due||payload.lead===''||!Number.isInteger(Number(payload.lead))){result.open=true;throw Error('请核对截止时间和提醒分钟数。')}
     payload.lead=Number(payload.lead);
     if(!payload.group.trim()||!payload.admin.trim()||!payload.owner.trim()){if(!payload.group.trim())newName?.focus();else $('lv_admin').focus();throw Error('请选群并填写群昵称。')}
     let saved;
     try{saved=await call('save',payload)}catch(e){
       if(noticeText.value!==(v.notice||'')){setDrawer(true);manage.open=true}
       result.open=true;if(e.message.includes('昵称对应'))linkNames.open=true;throw e
     }
     g=saved.gid;await open()
   },'primary');
   content.append(box,div('lvsave',note('保存后可开始监听。任务、提醒和日报仅在本机生成。'),div('grow'),save));
   directory.mount();
   fillSelf(v.selfMember||'');
   $('lv_admin').oninput=()=>{directory.reset(true);fillSelf();previewPhrases()};
   previewPhrases();
   const resetIdentity=()=>{directory.reset();myself.value='';$('lv_aliases').value=''};
   if(newName)newName.oninput=()=>{
     resetIdentity();noticeText.value='';setDrawer(false);manage.open=false;
     if(context||preview){for(const k of ['roster','task'])$('lv_'+k).value='';preview=false;outcome.replaceChildren();planBox.value='';needsPlan=false}
     selectedId='';attach(null);context=null;rosterBar();reader.textContent='手动填写';invalidate()
   };
   noticeText.onchange=showTips;
   for(const key of ['task','taskday','due','lead','roster'])$('lv_'+key).oninput=invalidate;
   box.oninput=()=>{edited=true};
   rosterBar();updateTime();
   if(g)await lookup('',v.group);
   const pending=staged;staged=null;
   if(pending?.key==='notice'&&pending.gid===g&&pending.serial===data?.serial)stageNotice(pending);
   else if(pending)warn(Error('群或版本已变更，请重新选择公告。'))
 }
 function dash(body,v,r){
    const summary=div('lvstats');
    for(const [label,value,desc,p] of [
     ['本日应交成员',r.roster??'—',r.task||'任务或名单未确认','members'],
     [r.automatic?.length?'已登记打卡':'已确认打卡',r.checkins.length,'已请假 '+r.leave.length+' 人','attendance'],
     ['待人工问题',r.inbox.manual.length,'查看未能可靠答复的问题','manual'],
     ['新采集消息',r.messages,'查看群消息','events']]){
       const b=act('',()=>show(p),'lvmetric');b.append(el('span','',label),el('b','',String(value)),note(desc));summary.append(b)
    }
    const graph=div('lvchart'),peak=Math.max(1,...v.trend.map(x=>x[1]));
    for(const [d,n] of v.trend){
       const bar=el('meter');bar.min=0;bar.max=peak;bar.value=n;bar.setAttribute('aria-label',d+' 新采集 '+n+' 条');
       graph.append(div('lvcol',el('b','',String(n)),div('lvbar',bar),note(d.slice(5).replace('-','/'))))
    }
    const chart=div('lvcard',h('群消息趋势'),note('近七日新采集条数 · 零条仅表示未采集到'),graph);
    const task=div('lvcard',h('当日任务进度'),note(r.task?r.task+' · '+r.due+' 截止':r.follow));
    for(const [k,z] of [['打卡',r.checkins],['请假',r.leave],['汇报',r.progress]]){
       const line=row(el('span','',(k==='打卡'&&r.automatic?.length?'已登记':'已确认')+k),div('grow'),el('strong','',z.length+' 人'));
       task.append(line);
       if(r.roster){const p=el('progress');p.max=r.roster;p.value=z.filter(n=>v.cfg.roster.split('\n').includes(n)).length;p.setAttribute('aria-label',k);task.append(p)}
    }
    if(r.pending)task.append(act('核对登记 '+r.pending+' 条',()=>show('checks'),'link'));
    task.append(act('查看跟进名单',()=>show('follow'),'link'));
    const check=div('lvcard',h('需要关注'),note(r.follow),note('可见范围内断点提示 '+r.gaps+' 条 · 完整性未知'),
      row(act('查看待人工',()=>show('manual')),act('检查群消息',()=>show('events'))));
    const summaryCard=div('lvcard',h('运营日报'),note('每日 '+v.cfg.daily+' · '+(v.saved.report?'已生成草稿，未发送':'暂无定时草稿')),
      row(act('查看日报',()=>show('report'))));
    body.append(summary,div('lvdash',chart,task,check,summaryCard))
 }
 function people(body,v,r){
   if(page==='members'){
     const from=g;
     const directory=window.createMemberDirectory({call,fixture:menu.fixture,summary:v.cfg.directory,
       scope:()=>({gid:from,serial:v.serial,owner:v.cfg.owner,admin:v.cfg.admin,group:v.cfg.group}),
       goSettings:()=>guard(()=>show('settings')),
       saved:async res=>{
         if(g!==from||page!=='members')return;
         await show('members');toast(res.unchanged?'成员表没有变化。':'已保存群成员，原任务和登记保留。')
       }});
     body.append(directory.panel);
     directory.mount()
   }
    const roster=r.roster?v.cfg.roster.split('\n').filter(Boolean):[];
    const all=new Set([...roster,...r.checkins,...r.leave,...r.progress,...Object.values(r.detected).flat()]);
    const card=div('lvcard',h(page==='members'?'当日应交与登记':'打卡与请假'),note(r.follow+' · 按成员去重，未见记录不代表未交。'));
    if(page==='attendance'){
      card.append(row(note(selfNote(v.cfg)),act('设置本人和名单',async()=>{
          await show('settings');
          const target=$('lv_selfMember');
          if(target){target.closest('details').open=true;target.focus();target.scrollIntoView({block:'center'})}
       },'link')));
      if(r.pending)card.append(row(note('待核对登记 '+r.pending+' 条'+(r.unassigned?' · 其中 '+r.unassigned+' 条未确认成员':'')),act('核对原话',()=>show('checks'),'link')))
    }
    const input=el('input');input.placeholder='筛选成员姓名';input.value=memberSearch;input.setAttribute('aria-label','筛选成员姓名');
    const list=div('lvtable'),nav=row(),limit=50;
    const known=new Set(roster);
    const typesAt=[['打卡',new Set(r.checkins)],['请假',new Set(r.leave)],['汇报',new Set(r.progress)]];
    const pendingAt=Object.entries(r.detected).map(([t,a])=>[t,new Set(a)]);
    const automatic=new Set(r.automatic||[]);
    let step=0;
    function fill(){
      memberSearch=input.value;
      list.replaceChildren(div('lvtrow lvth',...['姓名','应交名单','登记情况','原话'].map(t=>el('span','',t))));
      const names=Array.from(all).filter(n=>n.includes(memberSearch));
      step=Math.max(0,Math.min(step,Math.ceil(names.length/limit)-1));
      nav.replaceChildren();const begin=step*limit;
      if(names.length>limit){
         const back=button('上一页',()=>{step--;fill()}),more=button('下一页',()=>{step++;fill()});
         back.setAttribute('aria-label','上一页登记');more.setAttribute('aria-label','下一页登记');
         back.disabled=!step;more.disabled=begin+limit>=names.length;
         nav.append(note((begin+1)+'–'+Math.min(begin+limit,names.length)+' / '+num(names.length)+' 人'),div('grow'),back,more)
      }
      nav.hidden=names.length<=limit;
      for(const n of names.slice(begin,begin+limit)){
         const types=typesAt.filter(x=>x[1].has(n)).map(x=>x[0]);
         const pending=pendingAt.filter(x=>x[1].has(n)).map(x=>x[0]);
         const status=[types.length?types.map(k=>((k==='打卡'&&automatic.has(n))?'自动登记 ':'已确认 ')+k).join('、'):'',pending.length?'待核对 '+pending.join('、'):''].filter(Boolean).join(' · ');
         list.append(div('lvtrow',el('strong','',n),el('span','',!r.roster?'未确认':known.has(n)?'在册':'名单外'),el('span','',status||'暂无确认记录'),
          act('查消息',()=>{actor=n;term='';filter='';offset=0;return show('events',false)},'link')))
      }
      if(!names.length)list.append(note('没有符合条件的成员。请先在群设置中确认当日名单。'))
    }
    input.oninput=()=>{step=0;fill()};fill();card.append(input,nav,list);body.append(card)
 }
 function searchBar(placeholder='搜索消息、发言人或备注'){
   const input=el('input');input.type='search';input.maxLength=120;input.placeholder=placeholder;input.setAttribute('aria-label',input.placeholder);input.value=term;
   const find=()=>{term=input.value.trim();offset=0;return show(page,false)};
   input.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)guard(find)};
   return row(input,act('搜索',find),term?act('清除',()=>{input.value='';return find()}):null)
 }
 function answerBar(v){
    const q=v.report.inbox,section=page==='mention';
    const head=div('qxToolbar');
    if(section){
      const tabs=div('qxTabs');
      for(const [k,t] of [['mention','可用拟答'],['answered','处理记录']]){
        const b=act(t+' '+q[k].length,()=>{filter=k;offset=0;term='';return show(page,false)});
        b.setAttribute('aria-pressed',String(filter===k));tabs.append(b)
      }
      head.append(tabs)
    }else if(page==='manual')head.append(div('qxPending',el('i'),el('strong','','待回复 '+q.manual.length)));
    else head.append(act('返回每日打卡',()=>show('attendance')),note('待核对 '+q.checks.length+' 条'));
    const search=searchBar(section?'搜索问题、答案或提问人':page==='manual'?'搜索问题、提问人或备注':'搜索登记内容或成员');
    search.classList.add('qxSearch');head.append(div('grow'),search);
    return head
 }
 function questionLine(e){
    return div('qxMeta',el('span','qxAvatar',Array.from(e.sender)[0]||'群'),el('strong','',e.sender),note(e.time.slice(11,19)))
 }
 function questionText(e){
    return div('qxText',div('lvtext',e.body),replyQuote(e.quote))
 }
 function payloadFor(e,queue){
    return {gid:g,day,serial:data.serial,id:e.id,edit:e.edit,queue}
 }
 function answerCard(e){
   const q=e.qaReview||{},lane=e.queue,card=div('lvcard qxItem');
   card.dataset.eid=e.id;
   if(lane==='manual'){
      card.classList.add('qxWaiting');
      const meta=questionLine(e);
      if(q.state==='草稿')meta.append(el('span','qxSaved','已暂存'));
      const copyline=div('qxReason',el('span','','转入原因'),el('span','',e.queueReason));
      card.append(div('qxBody',meta,questionText(e),copyline),
                  act(q.state==='草稿'?'继续编辑':'写回复',()=>replyEditor(e,'human'),'primary'));
      return card
   }
   const meta=questionLine(e);
   card.append(meta,questionText(e));
   if(lane==='answered'){
     const outcome=q.state||(e.decision==='忽略'?'无需回复':'已处理');
     meta.append(tag(outcome));
     const reply=q.reply||(!q.referred&&e.draft);
     if(reply)card.append(div('qxAnswer',el('small','',q.reply?'人工留存 · 未自动发送':'当时拟答 · '+e.basis),div('lvtext',reply)));
     const noteText=q.note||e.note;
     card.append(note([q.operator||e.operator,q.at?.slice(11,19),noteText].filter(Boolean).join('　')||'已在本机记录。'));
     return card
   }
   const identity=payloadFor(e,lane);
   const use=act('复制答案',async()=>{
     const res=await call('reply',{...identity,operation:'copy'});
     if(!card.isConnected||day!==identity.day||g!==identity.gid)return;
     await copy(res.text)
   },'primary');
   const cited=div('qxSource',el('span','',e.basis),el('span','','·'),el('span','','未发送'));
   card.append(div('qxAnswer',cited,div('lvtext',e.draft)),
      div('qxActions',act('转人工',()=>replyEditor(e,'transfer'),'link'),div('grow'),
                      act('标记已处理',()=>replyEditor(e,'close')),use));
   return card
 }
 async function replyEditor(e,mode){
   const from=page,scope=payloadFor(e,e.queue),human=mode==='human',transfer=mode==='transfer';
   const q=e.qaReview||{},prior=content.scrollTop;
   ++renderID;editing={from,title:human?'人工回复':transfer?'转人工':'确认处理'};
   page='review';frame();
   const back=async()=>{await show(from,false);content.scrollTop=prior};
   const card=div('lvcard qxEditor',questionLine(e),questionText(e));
   card.dataset.eid=e.id;
   if(human)card.append(div('qxReason',el('span','','转入原因'),el('span','',e.queueReason)));
   else card.append(div('qxAnswer',el('small','',e.basis+' · 未发送'),div('lvtext',e.draft)));
   const name=field('operator','处理人',q.operator||e.operator||'','填写处理人姓名');
   const memo=field('note','备注（可选，写入日报）',q.note||'','例如需要补充的规则');
   const label=human?'本机暂存。复制后可自行回复，系统不会发送。':transfer?'确认后将撤下这条拟答，交给负责人重新回答。':'只更新问题状态，系统不会发送消息。';
   if(human){
     const input=field('reply','人工回复',q.reply||'','写下要回复给成员的内容','area');
     card.append(input);
     const writeCopy=act('复制回复',async()=>{
       const draft=$('lv_reply').value.trim();
       if(!draft)throw Error('请先填写回复内容。');
       await call('reply',{...scope,operation:'check'});
       if(card.isConnected&&g===scope.gid&&day===scope.day)await copy(draft)
     });
     card.append(div('qxActions',note(label),div('grow'),writeCopy))
   }else card.append(note(label));
   card.append(div('qxFields',name,memo));
   async function record(operation){
     if(!card.isConnected||scope.gid!==g||scope.day!==day)throw Error('群或日期已变化，请返回刷新。');
     const operator=$('lv_operator').value.trim(),memo=$('lv_note').value.trim(),draft=human?$('lv_reply').value.trim():'';
     if(!operator){$('lv_operator').focus();throw Error('请填写处理人。')}
     if(operation==='skip'&&!confirm('确认此条无需回复？将从待人工移到处理记录。'))return;
     await call('reply',{...scope,operation,operator,reply:draft,note:memo});
     await back();
     toast(({save:'草稿已暂存，仍在待人工。',close:'已移入答疑的处理记录。',transfer:'已转入待人工。',skip:'已记录为无需回复。'})[operation]+' 未发送。')
   }
   const foot=div('qxActions qxFoot',act('取消',back));
   if(human)foot.append(act('无需回复',()=>record('skip'),'link'));
   foot.append(div('grow'));
   if(human)foot.append(act('暂存回复',()=>record('save')));
   foot.append(act(transfer?'确认转人工':human?'标记已处理':'确认处理',()=>record(transfer?'transfer':'close'),'primary'));
   card.append(foot);content.replaceChildren(card);
   $('lv_operator').maxLength=120;$('lv_note').maxLength=600;
   if(human)$('lv_reply').maxLength=2000;
   $(human?'lv_reply':'lv_operator').focus()
 }
 function checkCard(e){
   const card=div('lvcard qxItem qxWaiting',div('qxBody',questionLine(e),questionText(e),
        note(e.reason||'核对发言人和登记类型后再确认。')),
        act('核对登记',()=>review(e),'primary'));
   card.dataset.eid=e.id;return card
 }
 function inboxList(body,v){
   body.classList.add('qxList');
   body.append(answerBar(v));
   if(!v.events.length){
     const [t,why]={
       mention:['暂无可用拟答','成员 @ 管理员提问后，会先查已审核的答案库。答不上时转到待人工。'],
       manual:['当前没有待人工问题','无法可靠答复的问题会出现在这里。'],
       checks:['登记已核对完毕','需要核实的打卡、请假和汇报会出现在这里。'],
       answered:['还没有处理记录','标记已处理或无需回复后，可在这里回看。']
     }[filter];
     const empty=div('lvempty',h(term?'没有匹配结果':t),note(term?'尝试其他关键词，或清除搜索。':why));
     if(!term&&filter==='mention'&&v.report.inbox.manual.length)empty.append(act('查看待人工',()=>show('manual')));
     body.append(empty)
   }
   for(const e of v.events)body.append(filter==='checks'?checkCard(e):answerCard(e));
   pages(body)
 }
 function pages(body){
    if(data.more||offset)body.append(row(offset?act('上一页',()=>{offset-=60;return show(page,false)}):null,
         data.more?act('下一页',()=>{offset+=60;return show(page,false)}):null));
 }
 let archiveSelection='';
 function reportUnavailable(){
   data=null;last='';info.replaceChildren();
   content.replaceChildren(div('lvempty',h('日报暂不可用'),note('未能核实当前群和日期的数据。请刷新后再保存。'),act('刷新数据',()=>show('report',false))));
 }
 function dailyPage(body,v,dates){
   const now=v.report,saved=v.saved.report,source=g,when=now.day;
   const same=saved?.data?.day===when&&saved.data.group===now.group;
   const key=source+'/'+when;
   const archived=!!same&&archiveSelection===key;
   if(!archived)archiveSelection='';
   const x=archived?saved.data:now;
   const fixture=!!menu.fixture,view=ZXDaily.model(x,fixture,archived);
   const sheet=ZXDaily.paint(x,view),schedule='每日 '+v.cfg.daily;
   const switcher=same?pick([['current','最新汇总'],['archive','定时留档 · '+saved.at.slice(11,16)]],archived?'archive':'current',k=>{
     archiveSelection=k==='archive'?key:'';
     paint();$('zxReportVersion')?.focus()
   },'zxReportVersion'):note(schedule+' 生成草稿');
   if(same)switcher.setAttribute('aria-label','日报版本');
   const records=[
     '打卡　'+(x.checkins.join('、')||'暂无'),
     '请假　'+(x.leave.join('、')||'暂无'),
     '汇报　'+(x.progress.join('、')||'暂无')
   ];
   if(x.automatic?.length)records.push('其中本机自动登记 '+x.automatic.length+' 人');
   for(const [k,m] of Object.entries(x.detected||{}))if(m.length)records.push('待核对'+k+' · '+m.join('、'));
   const qa=x.unknown||[],notes=x.notes||[];
   const copies=[...view.text,'登记明细（含名单外记录）',...records];
   if(qa.length)copies.push('知识库待补充',...qa.map(a=>(a.resolved?'已人工登记　':'需核对　')+a.q));
   for(const a of notes)copies.push('负责人备注　'+a.text);
   const sendToFile=act('保存日报图片',async()=>{
     const msg=warning;
     await ZXDaily.save(sheet,x,archived,fixture);
     if(msg.isConnected){
       msg.classList.add('qxSuccess');msg.setAttribute('role','status');msg.textContent='已请求保存 PNG 图片，请查看浏览器下载记录。'
     }
   },'primary');
   sendToFile.title='保存当前版本的图片，可能包含群名、昵称和提问摘录。仅本机下载。';
   const actions=div('zxReportTools',dates,switcher,div('grow'),act('刷新数据',()=>show('report',false)),
     act('复制日报草稿',()=>copy(copies.join('\n'))),sendToFile);
   info.replaceChildren(actions);
   const version=archived?'定时留档 · '+saved.at.slice(0,16).replace('T',' ')+' · '+(x.focus||'本机汇总'):
     '当天最新汇总 · '+schedule+' 出稿'+(same?'':' · 尚无该日定时草稿');
   const label=div('zxReportMeta',el('strong','',version),tag('未发送'));
   const d=view.d;
   const reviewed=div('lvcard zxReportFacts',label,
     note(view.activity+' · '+view.todo+' · 仅统计可见消息，全天覆盖未知。'),
     div('lvtext',records.join('\n')));
   if(!x.daily)reviewed.append(note('旧版留档没有保存当时的完整统计依据，缺失项目未按当前设置补算。'));
   if(d.outside)reviewed.append(note('名单外另有 '+d.outside+' 人登记，已从图中名单统计排除。'));
   if(d.overlap)reviewed.append(note('其中 '+d.overlap+' 人同时登记了打卡和请假，两项有重叠。'));
   const basis=node('details','zxFold zxReportBasis',el('summary','','统计口径与采集限制'),
     note('日期按北京时间计算。00:00 生成前一天的日报。群人数取本次汇总时保存且人数核对相符的成员表，仅用于参考。'),
     note('有当日任务和已确认名单时，按名单内已登记打卡人数除以应交人数计算，请假不抵打卡。否则只列已登记人数。未打卡显示“—”表示无法确认。'),
     note('问题按答疑中已识别的提问消息统计，含已处理，不含纯打卡、无需回复和仅归档消息。“—”表示依据不足。摘要在本机摘录最多 3 条，关注成员取待处理记录中的可辨识发言名，最多展示 3 位。'),
     note('数据缺口按已记录事件计段，0 段不代表没有漏收。最近核对状态来自当天最近一次历史核对，不能证明全天采集完整。'));
   reviewed.append(basis);
   const todo=div('lvcard zxReportQA',h('知识库待补充'),note('核实答案后再保存到本群知识库。'));
   if(!qa.length)todo.append(note('暂无缺依据或需要人工核对的问题。'));
   for(const a of qa)todo.append(div('lvquote',div('lvtext',a.q),note((a.resolved?'已人工登记 · ':'需核对 · ')+(a.note||'暂无备注')),act('补充题库',()=>{
     if(g!==source||day!==when||v!==data)throw Error('当前群或日报版本已变化，请刷新。');
     staged={key:'faq',gid:source,serial:v.serial,value:(a.prompt||a.q).replaceAll('|',' ').replaceAll('\n',' ')+' | '};
     return show('knowledge')
   },'link')));
   for(const a of notes)todo.append(note('负责人备注 · '+a.text));
   body.classList.add('zxReport');
   body.append(sheet,reviewed,todo)
 }
 function paint(){
   const v=data,c=v.cfg,r=v.report;
   last=JSON.stringify(v);
   const other=v.running&&v.active!==g;
   const controls=row(el('span',v.running&&!other?'lvtag':'lvtag zxIdle',other?'另一个群正在运行':v.running?'采集中':'监听已停'),el('span','lvstate',other?'请先停止正在采集的群':v.active===g?v.note:'先在微信主窗口打开这个群。'));
   const control=pages=>async()=>{
     if(pages&&!confirm('确认后请在 4 秒内切回目标微信群，将尝试向上翻读最多 '+pages+' 屏。请确认当前账号和群「'+c.group+'」正确，已取得授权。请保留完整群标题与最新消息。'))return;
     await call('start',{gid:g,serial:v.serial,pages,...(pages?{confirmed:true}:{requestedBy:'startButton'}),alignOnError:!pages});previousThread='g'+g;await show(pages?'events':'threads')
   };
   if(!v.running)controls.append(act('开始监听',control(0),'primary'),act('补读历史',async()=>{
     const n=prompt('输入补读屏数（1 到 60）。请保持微信前台，结束后回到聊天底部。','5');if(n==null)return;
     if(!Number.isInteger(+n)||+n<1||+n>60)throw Error('请输入 1 至 60 的整数');
     await control(+n)()
   }));
   else if(!other)controls.append(act('停止采集',async()=>{await call('stop',{gid:g});await show(page,false)}));
   const dates=el('input');dates.type='date';dates.id='lvDate';dates.value=day;dates.max=menu.today;dates.min='1970-01-01';
   dates.onchange=()=>{if(!dates.value||!dates.validity.valid){dates.value=day;return}guard(()=>{day=dates.value;return show(page)})};
   dates.setAttribute('aria-label','查看日期');
   if(inDesk()){
     const labels={mention:'先查已审核答案库'+(c.enable?'，未匹配时由模型辅助检索':'')+'，无法可靠答复时转人工。',manual:'处理未能可靠答复的问题。写回复后由你自行发送。',checks:'核对打卡、请假和汇报。确认后计入当日登记。'};
     dlg.querySelector('.qxDate').replaceChildren(dates);
     info.replaceChildren(note(labels[page]+(r.processing&&page!=='checks'?'　识别中 '+r.processing+' 条':'')))
   }else if(page!=='report')info.replaceChildren(controls,row(dates,tag('@'+c.admin),note(c.enable?'打卡免 @ · 模型已启用':'打卡免 @ · 本机题库优先'),note('可见消息可能漏读')));
   if(v.error)warning.textContent=v.error;
   const body=div('lvbody');
   if(page==='overview')dash(body,v,r);
   else if(inDesk())inboxList(body,v);
   else if(['members','attendance'].includes(page))people(body,v,r);
   else if(page==='follow'){
      const card=div('lvcard',h(r.task||'本日跟进'),note(r.follow+'　'+(r.task?'截止 '+r.due+'　应交名单 '+r.roster+' 人':'')));
      card.append(note((r.automatic?.length?'已登记打卡 ':'已确认打卡 ')+r.checkins.length+' 人　请假 '+r.leave.length+' 人　待核对 '+r.pending+' 条'));
      for(const [k,m] of Object.entries(r.detected))if(m.length)card.append(note('待核对'+k+' · '+m.join('、')));
      if(r.ready){
       card.append(h('需核对记录 · '+r.verify.length+' 人'),div('lvtext',r.verify.join('、')||'名单中没有其他人。'),note('这些人尚无已登记的打卡或请假记录。请先核对群内原文。'));
       if(r.verify.length&&r.follow.startsWith('提醒'))card.append(act('复制提醒草稿',()=>copy('请核对「'+r.task+'」提交状态，今天 '+r.due+' 截止。已交或已请假的同学请忽略。')))
      }
      if(v.saved.follow)card.append(note('已生成本机提醒　'+v.saved.follow.at.slice(11,16)+' · '+v.saved.follow.data.focus));
      body.append(card)
   }else if(page==='report'){
      dailyPage(body,v,dates)
   }else{
      if(page==='events')body.append(searchBar());
      if(page==='events'&&actor)body.append(row(tag('按成员归属 · '+actor),act('查看全群',()=>show('events'),'link')));
      if(page==='events')body.append(row(...[['',actor?'该成员记录':'全部记录'],['history','仅看补读与首屏']].map(([x,t])=>act(t,()=>{filter=x;offset=0;return show(page,false)},x===filter?'lvactive':''))));
      if(!v.events.length)body.append(div('lvempty',h(term?'没有符合条件的消息':actor?'没有归属于该成员的记录':'这一天还没有采集记录'),note('首屏与补读仅归档。直接发“打卡”即可。提问请 @'+c.admin+' 后空一格再写内容。')));
      for(const e of v.events)body.append(eventCard(e));
      pages(body)
   }
   const old=content.scrollTop;content.replaceChildren(body);content.scrollTop=old
 }
 async function copy(t){
   const notice=warning;
   try{await navigator.clipboard.writeText(t)}catch{throw Error('未能复制，请选中文本手动复制。')}
   if(notice.isConnected){notice.classList.add('qxSuccess');notice.setAttribute('role','status');notice.textContent='已复制，未发送。'}
 }
 function eventCard(e){
    const card=div('lvcard',row(el('strong','',e.sender),note(e.time.slice(11,19)+' · '+e.mode),tag(e.queue==='manual'?'待人工':e.needsCheck?'待核对登记':e.status),...(e.intents||[]).map(tag)),div('lvtext',e.body),replyQuote(e.quote));
    if(e.reason)card.append(note(e.reason));
    if(e.draft)card.append(div('lvquote',el('strong','',e.obsolete?'旧版拟答 · 请重新核对':'回复草稿 · '+e.basis),note(e.topic),div('lvtext',e.draft)));
    if(e.qaReview)card.append(note('答疑 · '+e.qaReview.state+' · '+e.qaReview.operator+' · 未自动发送'));
    if(e.mark)card.append(note((e.automatic?'本机自动登记 · ':'已确认 · ')+e.member+' · '+e.mark));
    if(e.note)card.append(note('备注 · '+e.note));
    const bar=row();
    if(e.queue==='manual')bar.append(act('写回复',()=>replyEditor(e,'human'),'primary'));
    if(!['仅归档','处理中','待识别'].includes(e.status)&&(!e.queue||e.mark||e.needsCheck))bar.append(act('人工登记',()=>review(e),'primary'));
    if(e.mode!=='缺口')bar.append(act('用作群公告',()=>{staged={key:'notice',gid:g,serial:data.serial,at:day,text:e.body};return show('settings')},'link'));
    card.append(bar);return card
 }
 async function review(e){
    const from=page,checks=from==='checks'||e.needsCheck,prior=content.scrollTop;
    const back=async()=>{await show(from,false);content.scrollTop=prior};
    ++renderID;editing={from,title:checks?'核对登记':'人工登记'};page='review';const v=data;frame();
    const actions=[...new Set([...(e.intents||[]).filter(t=>['打卡','请假','汇报'].includes(t)),...(checks?[]:['待人工','已处理']),'打卡','请假','汇报','忽略'])];
    const options=actions.map(a=>[a,a]);
    if(checks&&!e.checkKind)options.unshift(['','请选择登记类型']);
    const select=pick(options,checks?(e.checkKind||''):actions[0],null,'lvDecision');
    const proposed=e.member||(e.attendance?e.attendance.member:(e.kind==='self'||e.sender===v.cfg.admin||e.sender==='昵称待核'?'':e.sender));
    const card=div('lvcard',h('核对原话并登记'),note(e.sender+'　'+e.time),div('lvtext',e.body),replyQuote(e.quote),
     e.attendance?note(e.reason):null,
     node('label','lvfield','人工结果',select),field('member','登记姓名 · 打卡、请假、汇报时填写',proposed),
     field('operator','登记人',e.operator||''),field('note','负责人备注 · 写入日报',e.note||'','','area'),
     note(checks?'仅更新该成员的本次登记。请核对发言人和原文。':'核实昵称和时间后再确认。“已处理”只记录人工结果，不代表系统发过消息。'),
     row(act('取消',back),act('保存登记',async()=>{
       if(!select.value){select.focus();throw Error('请先核实登记类型。')}
       await call('review',{gid:g,day,registrationOnly:!!checks,serial:v.serial,id:e.id,edit:e.edit,decision:select.value,operator:$('lv_operator').value,member:$('lv_member').value,note:$('lv_note').value});
       await back()
     },'primary')));
    info.replaceChildren();content.replaceChildren(card)
 }
 dlg.addEventListener('close',()=>{++renderID;data=null;content?.replaceChildren()});
 setInterval(async()=>{
   if(busy||!dlg.open||!data||['settings','knowledge','review','desk','threads'].includes(page)||content.contains(document.activeElement)||content.querySelector('.zxdActive'))return;
   const id=renderID;
   try{
    const v=await request();
    if(!busy&&id===renderID&&dlg.open&&JSON.stringify(v)!==last){
       if(day!==v.day)return;
       data=v;
       dlg.querySelector('[data-tab="manual"] span').textContent=queueTitle();
       paint()
    }
   }catch(e){if(id===renderID){
      if(page==='report')reportUnavailable();
       else if(inDesk()){
         data=null;frame();content.replaceChildren(div('lvempty',h('列表暂不可用'),note('请刷新后再处理。')))
      }
      warn(e)
   }}
 },2000);
 let lastBadge='',liveGroup='';
 window.addEventListener('pagehide',()=>{if(liveGroup)fetch('/api/live',{method:'POST',keepalive:true,headers:{'X-Archive':token,'Content-Type':'application/json'},body:JSON.stringify({action:'stop',gid:liveGroup})}).catch(()=>{})});
 setInterval(async()=>{
   if($('boot')&&!$('boot').hidden)return;
   try{
    const b=await call('badge');
    liveGroup=b.running?b.gid:'';
    const today=tm(Date.now()/1000).slice(0,10);
    if(dlg.open&&menu?.today&&menu.today!==today&&!busy&&!['settings','knowledge','review','desk'].includes(page)){
      if(day===menu.today)day=today;
      menu.today=today;guard(()=>show(page))
    }
    const badge=b.manual+'-'+b.due;
    launch.textContent='运营总览'+(b.manual?' · '+b.manual:b.due?' · 跟进':b.running?' · 开':'');
    if(lastBadge&&badge!==lastBadge&&(b.manual||b.due))toast('全部群动态已更新 · '+[b.manual?'有待人工事项':'',b.due?'有跟进提醒':''].filter(Boolean).join(' · '));
    lastBadge=badge
   }catch{}
 },4500)
})();
