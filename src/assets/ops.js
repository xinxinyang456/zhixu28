'use strict';
(()=>{
 const host=$('ops'), op=(action,p={})=>api('ops',{action,...p});
 let sid='',day='',pane=0,list,data,container,note,seq=0,bar,selected;
 let onlyManual=false,account,manual,submitting=false;
 const scope=()=>JSON.stringify([src,s?.key]);
 const node=(tag,cls,...nodes)=>{const x=el(tag,cls);x.append(...nodes.filter(v=>v!=null));return x};
 const box=(cls,...x)=>node('div',cls,...x), line=(...x)=>box('oline',...x),stack=(...x)=>box('oflex',...x),
 sub=t=>box('osub',t),tag=t=>el('span','otag',t),p=t=>el('p','',t),
 card=(title,...a)=>box('ocard',title?el('h3','',title):null,...a),
 btn=(t,fn,cls='')=>{const b=button(t,()=>{if(host.open&&host.contains(b))return run(fn)},cls);return b},
 warn=t=>box('onote warn',t),stamp=t=>t?t.slice(0,16).replace('T',' '):'未知',
 empty=(a,b='')=>box('oempty',el('h3','',a),sub(b)),
 inp=(v='',hint='')=>{const n=el('input');n.type='text';n.placeholder=hint;n.value=v;return n};
 const choose=(opts,val,fn)=>{const n=el('select');for(const [k,t] of opts)n.add(new Option(t,k));n.value=val;if(fn)n.onchange=()=>run(()=>fn(n.value));return n};
 const info=t=>{if(!note){if(t)toast(t,true);return}note.textContent=t;note.hidden=!t};
 async function run(fn){try{info('');await fn()}catch(e){info(e.message||String(e))}}
 function download(name,v){
   const link=document.createElement('a');link.href=URL.createObjectURL(new Blob([JSON.stringify(v,null,2)],{type:'application/json'}));link.download=name+'.json';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),5000)
 }
 function frame(){
   delete host.dataset.version;delete host.dataset.stream;
   const top=box('oh',el('h2','',s?.offline?'知序 · 离线模拟':'知序运营助手'));note=box('onote warn');note.hidden=true;
   host.replaceChildren(top,note);
   return top
 }
 function unavailable(reason){
   ++seq;data=manual=null;
   const h=frame();
   h.append(btn('重新核对',()=>open(false,true),'opush'));
   if($('aiCenter'))h.append(btn('配置中心',()=>$('aiCenter').click(),'oghost'));
   h.append(btn('关闭',()=>host.close()));
   note.setAttribute('role','alert');
   info('当前数据不可用。'+reason+' 请重新核对。')
 }
 function active(i){
   if(i!==seq||!host.open)return false;
   if(account!==scope()){unavailable('组织或来源已切换。');return false}
   return true
 }
 // Same tuple as agent.streamid. Group names and question IDs can repeat across orgs.
 async function checkGroup(group){
   const st=group.status;
   if(src!=='fs'||st.来源!=='飞书')return;
   const bytes=new TextEncoder().encode(JSON.stringify(['飞书',s.key,st.群ID]));
   const digest=new Uint8Array(await crypto.subtle.digest('SHA-256',bytes));
   if(Array.from(digest.slice(0,12),n=>n.toString(16).padStart(2,'0')).join('')!==group.sid)
     throw Error('组织与消息流不一致。')
 }
 function accept(v){
   const r=v.report,t=r?.trace,st=v.status,qs=v.questions;
   if(!v.signature||!sid||v.sid!==sid||st.流ID!==sid||selected.sid!==sid||
      selected.status.库版本!==st.库版本||selected.status.群ID!==st.群ID||
      selected.status.批次!==st.批次||!v.day||(day&&v.day!==day)||!Array.isArray(qs))
     throw Error('群、日期或批次已变化。');
   if(!r&&qs.length===0&&r===null){manual=null;data=v;day=v.day;return}
   if(r?.day!==v.day||t?.version!==v.signature||t.stream!==sid||t.generation!==st.库版本||
      t.batch!==st.批次||t.high!==st.最新序号||t.configVersion!==v.version||
      !Array.isArray(t.questions)||t.questions.length!==qs.length||r.questions!==qs.length||
      !Array.isArray(r.manual_ids)||r.manual_ids.length!==r.manual)
     throw Error('日报与问题版本或条数不一致。');
   const rows=new Map(qs.map(q=>[q.id,q])),ids=new Set(r.manual_ids);
   if(rows.size!==qs.length||ids.size!==r.manual||new Set(t.questions.map(x=>x.id)).size!==qs.length||
      t.questions.some(x=>{
        const q=rows.get(x.id);
        return !q||!q.id||q.day!==v.day||q.reviewSerial!==x.reviewSerial||
          !q.origin?.event||q.ref!==q.origin.ref||
          ['ref','event','seq','revision'].some(k=>q.origin[k]!==x.origin?.[k])
      })||r.manual_ids.some(id=>rows.get(id)?.result!=='未处理'))
     throw Error('待办与问题证据无法一一对应。');
   data=v;day=v.day;manual=ids
 }
 async function open(reset=false,refresh=false){
   const i=++seq;
   if(reset||scope()!==account){onlyManual=false;sid=day='';pane=0}
   account=scope();data=manual=null;
   const h=frame();h.append(sub('正在核对本机业务库…'),btn('关闭',()=>host.close(),'opush'));
   if(!host.open)host.showModal();
   try{
     const groups=await op(refresh?'refresh':'list');
     if(!active(i))return;
     list=groups;
     if(reset)sid=list.groups.find(g=>g.status.群ID===cur?.id&&g.status.来源===({fs:'飞书',window:'微信窗口识别'})[src])?.sid||'';
     selected=sid?list.groups.find(g=>g.sid===sid):list.groups[0];
     if(sid&&!selected){sid=day='';onlyManual=false;throw Error('原群已不在当前组织或暂不可用。')}
     if(selected){
        sid=selected.sid;
        await checkGroup(selected);
        if(!active(i))return;
        const response=await op('view',{sid,day});
        if(!active(i))return;
        accept(response)
     }else{sid=day=''}
     draw()
   }catch(e){if(active(i))unavailable(e.message||'无法加载工作台。')}
 }
 function draw(){
   const h=frame();
   if(data){
    h.append(choose(list.groups.map(g=>[g.sid,g.status.来源+' / '+g.status.群]),sid,id=>{onlyManual=false;sid=id;day='';return open()}),
      choose([...new Set([list.today,day,...data.days])].sort().reverse().map(d=>[d,d===list.today?d+'  今天':d]),day,d=>{onlyManual=false;day=d;return open()}));
    if(data.peak)h.append(btn('问题最多的一天',()=>{day=data.peak;pane=1;return open()},'oghost'))
   }
   h.append(btn('重新核对',()=>open(false,true),'opush'));
   if($('aiCenter'))h.append(btn('配置中心',()=>$('aiCenter').click(),'oghost'));
   h.append(btn('关闭',()=>host.close()));
   if(list.errors.length)info(list.errors.join('　'));
   if(!data){
     host.append(empty('等待完整消息批次','请在飞书选择自动同步的群，或在微信的窗口捕捉中共享群窗口。初次整理完成后点“重新核对”。'));return
   }
   host.dataset.version=data.signature;host.dataset.stream=data.sid;
   const r=data.report;
   const labels=['运营日报','知识答疑 '+(r?.questions||0),'学情跟进','消息理解 '+data.facts.length,'答案库与任务'];
   bar=box('onav',...labels.map((t,j)=>btn(t,()=>{pane=j;render()})));container=box('ocontent');host.append(bar,container);
   host.append(box('oline obar',el('span','','仅本机处理　 /　北京时间　 /　无自动发信'),el('span','opush',(s?.offline?'模拟批次':data.status.同步状态)+'　 ·　接入 '+num(selected.high)+' 次投递　 ·　最近检查 '+stamp(list.last))));
   render()
 }
 function show(...a){container.replaceChildren(stack(...a));container.scrollTop=0}
 function render(){
   [...bar.children].forEach((n,i)=>n.classList.toggle('on',i===pane));info(list.errors.join('　'));
   if(pane===4){settings();return}
   if(!data.report){show(empty('所选日期没有可用数据','切换到有记录的日期或重新核对。'));return}
   [daily,qa,learning,understanding][pane]()
 }
 function jump(i){pane=i;render()}
 function evidence(ref){return btn('查看原话',()=>inspect(ref),'oghost')}
 async function inspect(ref){
    const i=seq,v=data;
    if(!active(i))return;
    let x;
    try{x=await op('view',{sid,ref,expected:v.signature})}
    catch(e){if(active(i)&&v===data)unavailable(e.message);return}
    if(!active(i)||v!==data)return;
    if(x.signature!==v.signature||x.fact?.ref!==ref)return unavailable('原话与当前版本不一致。');
    const f=x.fact;
    const parts=f.files.map(z=>{
      const details=el('details');details.append(el('summary','',(z.文件名||z.类型)+'　'+(z.已读取?'已提取':'未读完整')+'　'+(z.提取方式||'')),p(z.正文||z.原因||'暂无原文'));return details
    });
    show(line(btn('返回列表',render),...f.labels.map(tag)),card(f.name+'　'+stamp(f.at),p(f.text||'无文字正文'),sub('消息编号　'+f.ref+'　 /　修订 '+f.rev),sub('成员编号　'+(f.uid||'未知')+'　 /　任务 '+(f.task||'未关联')+'　 /　'+f.reason),sub('投递序号 '+x.source.序号+'　投递编号 '+x.source.投递编号),sub('业务版本 '+x.signature)),
      f.flags.length?warn(f.flags.join('　')):null,x.parent?card('引用的上文',sub(x.parent.name+'　'+stamp(x.parent.at)),p(x.parent.text)):null,...parts,
      line(btn('保存原始事件 JSON',()=>download('消息证据-'+f.day,x.source))))
 }
 function daily(){
   const r=data.report,stats=[['有效发言',r.messages],['可识别成员',r.people],['问题',r.questions],['待人工问题',r.manual],['已解决',r.resolved]];
   const items=r.topics.map(t=>box('orow',box('',el('b','',t.name),sub(t.count+' 条相关发言')),evidence(t.ref)));
   const priorities=r.next.map(x=>p(x));const tasks=r.stats.map(t=>card(t.name,p('通过 '+t.passed+' / 应交 '+t.due+'　完成率 '+(t.rate==null?'不可计算':t.rate+'%')),sub('名单 '+t.enrolled+' 人　已交 '+t.submitted+' 人　准假 '+t.leave+' 人'),t.gate?sub(t.gate):null));
   show(box('ohead',el('h3','',day+'　'+data.status.群+(s?.offline?'　·　日报草稿（未发送）':'')),btn('保存日报 JSON',()=>download((s?.offline?'合成日报草稿-':'运营日报-')+day,{...r,questionsDetail:data.questions}),'oghost')),
     box('ostats',...stats.map(([k,v])=>box('ostat',sub(k),el('b','',num(v))))),
     r.gate?warn((r.history?'历史回放　 /　':'')+r.gate+'，不生成新提醒。'):null,
     box('ogrid',stack(card('群内讨论',p(r.summary),...items),card('打卡与请假',p('提交线索 '+r.submissions+' 条　请假线索 '+r.leaves+' 条　未归属 '+r.pending.length+' 条'),sub('线索按消息统计。完成率按任务名单计算，准假从分母扣除。'),line(btn('查看学情',()=>jump(2)))) ,...tasks),
     stack(card('下一步',...(priorities.length?priorities:[p('暂无新增建议')]),line(btn('进入答疑',()=>jump(1),'primary'))),
       card('答疑进度',p('已拟答 '+r.drafts+'　需追问 '+r.clarify+'　已回复未结 '+r.replied),sub('拟答不计为已回复。回复和解决由人工登记。')),
       card('数据范围',p(s?.offline?'合成演练数据 · 未连接真实平台':r.coverage),sub(s?.offline?'模拟覆盖至 '+(r.asOf?r.asOf.slice(0,19).replace('T',' '):'未知'):'完整同步至 '+stamp(r.asOf)),sub('系统事件 '+r.system+' 条　缺成员编号 '+r.unidentified+' 条'),sub('本机规则识别，主题可重叠。')))))
 }
 function collection(arr,fn,hint,queue=null){
   const panel=stack(),text=inp('','按成员、内容或状态筛选');let limit=35;
   const toggle=queue?btn('仅看当前待人工',()=>{onlyManual=!onlyManual;limit=35;fill()}):null;
   const result=sub(''),extras=box('');
   result.setAttribute('role','status');
   text.setAttribute('aria-label',text.placeholder);
   function fill(){
     const filtered=queue&&onlyManual;
     const rows=filtered?arr.filter(x=>queue.ids.has(x.id)):arr;
     const q=text.value.trim().toLowerCase(),a=rows.filter(o=>!q||JSON.stringify(o).toLowerCase().includes(q));
     if(queue){
       toggle.setAttribute('aria-pressed',String(onlyManual));
       toggle.classList.toggle('primary',onlyManual);
       result.textContent=(filtered?'当前待人工 '+rows.length+' 条 · 再按一次查看全部':'全部问题 '+arr.length+' 条 · 当前待人工 '+queue.ids.size+' 条')+(q?' · 匹配 '+a.length+' 条':'');
       extras.replaceChildren(...(filtered?[]:queue.tips));extras.hidden=filtered||!queue.tips.length
     }
     panel.replaceChildren(...a.slice(0,limit).map(x=>{
       const row=fn(x);if(queue)row.dataset.questionId=x.id;return row
     }));
     if(!a.length)panel.append(filtered&&!rows.length?empty('当前没有待人工问题','仍可切回全部问题查看已回复未结和已解决记录。'):
       q?empty('没有匹配的记录','请修改或清空关键词。'):empty(hint));
     if(a.length>limit)panel.append(btn('继续查看（余 '+(a.length-limit)+'）',()=>{limit+=50;fill()}))
   }
   fill();text.oninput=()=>{limit=35;fill()};
   return queue?stack(line(toggle,result),text,extras,panel):stack(text,panel)
 }
 async function save(action,payload,base=data){
   const i=seq;
   if(submitting||!active(i))return;
   if(!base||base!==data||base.sid!==sid||base.day!==day)return unavailable('处理对象已变化。');
   submitting=true;
   try{
     const v=await op(action,{sid,day,signature:base.signature,...payload});
     if(!active(i)||base!==data)return;
     accept(v);draw();info('已保存至本机，业务结果已重新计算。没有发送群消息。')
   }catch(e){
     if(!active(i)||base!==data)return;
     if(action==='review'||action==='faq'&&/变化|切换/.test(e.message))unavailable(e.message);
     else throw e
   }finally{submitting=false}
 }
 function author(){return inp('本机审核人','审核人姓名')}
 // Routing is retained as provenance. The manual result controls the current work queue.
 const recorded=x=>x.result==='已回复'||x.result==='已解决';
 const questionRoute=x=>recorded(x)?'初始分类 · '+x.state:x.state;
 const questionResult=x=>recorded(x)?'人工登记 · '+x.result+(x.result==='已回复'?'（未结）':''):x.result;
 function review(x,types,current){
   const base=data;
   if(!active(seq)||!base)return;
   if(current&&(!base.questions.includes(x)||(onlyManual&&!manual.has(x.id))))
     return unavailable('问题已离开当前列表。');
   const who=author(),n=el('textarea'),state=choose(types.map(v=>[v,v]),types.includes(current)?current:types[0]);n.placeholder='填写已确认的处理依据或实际回复内容';
   show(line(btn('返回',render),tag('人工处理'),current?tag(recorded(x)?questionResult(x):x.state+' · '+current):null),card(x.name,p(x.text||x.basis)),current?sub('登记只更新本机记录，不会发送群消息。'):null,sub('处理结果'),line(state),sub('审核人'),who,n,line(btn('保存处理结果',()=>{
     if(!n.value.trim()){info('请输入复核依据');n.focus();return}
     if(!who.value.trim()){info('请填写审核人');who.focus();return}
     return save('review',{id:x.id,note:n.value,state:state.value,operator:who.value},base)
   },'primary')))
 }
 function editFaq(q='',tid='',f=null){
   const question=inp(q,'问题原文'),answer=el('textarea'),who=author(),scope=choose([['','本群通用'],...Object.entries(data.config.tasks).map(([id,t])=>[id,t.name])],tid||'');
   answer.value=f?.answer||'';answer.placeholder='填写可复用且已经核实的答复';
   if(f){question.disabled=true;scope.disabled=true}
   const withdraw=f?.approved?btn('撤销审核',()=>save('config',{config:{...data.config,faq:data.config.faq.map(a=>a.id===f.id?{...a,approved:false}:a)},operator:who.value})):null;
   show(line(btn('返回',render),tag('本群答案审核')),sub('适用范围'),line(scope),sub('问题'),question,f?sub('一并审核的问法　'+f.questions.join(' / ')):null,sub('审核答案'),answer,sub('审核人'),who,warn('发布后会重新匹配本群已有提问并生成拟答，不会代你发送。'),line(btn('审核并发布',()=>save('faq',{question:question.value,answer:answer.value,task:scope.value,fid:f?.id,operator:who.value}),'primary'),withdraw))
 }
 function qa(){
   const r=data.report;
   const tips=r.faq.map(x=>card('近七天候选　'+x.people+' 人共问 '+x.count+' 次',p(x.question),line(evidence(x.refs[0]),btn('审核答案',()=>editFaq(x.question,x.task),'primary'))));
   show(box('ohead',sub('按选中日展示提问。近七天候选需至少 3 人提出，重复发言只计一人。'),btn('新增审核答案',()=>editFaq())), 
    collection(data.questions,x=>card('',line(tag(questionRoute(x)),tag(questionResult(x)),tag('第 '+x.questionIndex+' 问 · '+(x.task||'未绑定任务')),sub(x.name+'　'+stamp(x.at)+(x.history?'　历史':''))),p(x.text),x.draft?box('onote',x.draft):null,sub(recorded(x)?'初判依据 · '+x.basis:x.basis+'　 /　'+x.next),x.note?p(x.note):null,
      x.evidence?sub('依据 '+x.evidence.entryId+' · 题库 v'+x.evidence.configVersion+' · '+(x.evidence.scope||'本群通用')+' · '+x.evidence.alias):null,
      x.near?.length?sub('仅供核对，未采用　'+x.near.map(a=>a.entryId+' '+a.score.toFixed(1)).join(' / ')):null,
      ...(x.direct||[]).map(y=>box('orow',box('',sub('群内直接回复，尚未审核　'+y.name+'　'+stamp(y.at)),p(y.text)),evidence(y.ref))),
      line(evidence(x.ref),btn('登记处理',()=>review(x,['未处理','已回复','已解决'],x.result)),btn('加入答案库',()=>editFaq(x.text,x.task)))),'当天没有识别到问题',{ids:manual,tips}))
 }
 function learning(){
   const r=data.report;
   show(r.gate?warn(r.gate+'。仅展示提交、请假和求助线索。'):null,
    box('ohead',el('h3','','需要跟进的线索　'+r.risks.length),btn('配置名单与任务',()=>jump(4),'oghost')),
    ...r.risks.map(x=>card('',line(tag(x.reason),sub(x.name+'　'+stamp(x.at))),p(x.evidence),sub(x.next),x.ref?line(evidence(x.ref)):null)),
    ...r.pending.map(ref=>{const x=data.facts.find(v=>v.ref===ref);return card('待核对归属',p((x?.name||'')+'　'+(x?.text||'无正文')),line(evidence(ref)))}),
    el('h3','','分任务进度　'+r.rows.length),collection(r.rows,x=>card(x.name+'　'+x.task,line(tag(x.state),sub(x.basis)),p(x.next),x.draft?box('onote','提醒草稿　'+x.draft):null,line(...x.refs.map(evidence),x.refs.length?btn('人工复核',()=>review(x,['待核验','已通过','需补充材料','已准假'])):null)),'当天无可核对的任务名单'))
 }
 function understanding(){
   show(sub('点击原话检查回复关系、附件正文和平台成员编号。系统通知不计入有效发言。'),
     collection(data.facts,x=>card('',line(...x.labels.map(tag),sub(x.name+'　'+stamp(x.at))),p((x.text||'无文字正文').slice(0,400)),sub([x.task,...x.flags].filter(Boolean).join('　')),line(evidence(x.ref))),'未找到对应消息'))
 }
 function settings(){
   const c=data.config,editor=el('textarea','ocode'),who=author();editor.value=JSON.stringify(c,null,2);
   const confirmed=el('input');confirmed.type='checkbox';confirmed.checked=c.roster_confirmed===true;
   editor.oninput=()=>{confirmed.checked=false};
   const confirmLine=node('label','oline',confirmed,'已逐项核对完整应交名单（含未发言成员）');
   const dlg=el('details');dlg.append(el('summary','','任务与名单配置　 /　兼容组员 config.json'),p('请使用群内稳定成员编号。一个任务编号代表一个期次，时间含 +08:00。名单和材料要求均由运营确认。首份配置只能导入已核验的审核状态。后续通过配置新增或改动答案、问法或关联任务会取消相应批准，请逐条重新审核。'),
    line(btn('填入空白任务模板',()=>{
      const cfg=JSON.parse(editor.value),t=day+'T';let id='D1';while(cfg.tasks[id])id='D'+(Number(id.slice(1))+1);
      cfg.tasks[id]={name:'学习记录',start:t+'08:00:00+08:00',remind:t+'20:00:00+08:00',end:t+'22:00:00+08:00',due:[],leave:{auto:false},accept:['文字','图片','文档'],min_chars:10,required:[]};editor.value=JSON.stringify(cfg,null,2);confirmed.checked=false
    }),btn('保存本群配置副本',()=>download('本群配置',JSON.parse(editor.value)))),
    p('展开下方成员表，点“加入名单”后再核对保存。未确认完整名单时，只保留提交和请假证据。'),editor,confirmLine,sub('审核人'),who,line(btn('确认并保存配置',()=>save('config',{config:{...JSON.parse(editor.value),roster_confirmed:confirmed.checked},operator:who.value}),'primary')));
   dlg.open=!Object.keys(c.tasks).length;
   const members=el('details');members.append(el('summary','','有发言记录的成员　'+data.participants.length+' 人（不代表完整名单）'),
    ...data.participants.map(x=>box('orow',box('',p(x.name),sub(x.uid)),btn('加入名单',()=>{
      const cfg=JSON.parse(editor.value),k=Object.keys(cfg.tasks).at(-1);if(!k)throw Error('请先填入任务模板');
      cfg.members[x.uid]=x.name;const due=cfg.tasks[k].due;if(!due.includes(x.uid))due.push(x.uid);editor.value=JSON.stringify(cfg,null,2);confirmed.checked=false;dlg.open=true;info('已加入 '+k+' 草稿，请核对名单后保存。')
    }))));
   show(box('ohead',el('h3','','本群答案库　'+c.faq.length+' 条'),btn('新增审核答案',()=>editFaq(),'primary')),
    ...c.faq.map(f=>card(f.questions.join(' / '),line(tag(f.approved?'已审核':'未审核'),sub(f.task||'本群通用')),p(f.answer),line(btn('编辑并审核',()=>editFaq(f.questions[0],f.task,f))))),
    dlg,members,sub('配置版本 '+data.version+'　 /　审核会保留版本。群消息不能修改任务和答案。'))
 }
 $('assist').onclick=()=>run(()=>open(true));
 // app.paint updates the organization selector when the active account changes.
 new MutationObserver(()=>{if(host.open&&account!==scope()){
   account=scope();sid=day='';onlyManual=false;unavailable('组织或来源已切换。')
 }}).observe($('switch'),{childList:true});
 host.onclose=()=>{if(!host.open){seq++;data=manual=null}}
})();
