'use strict';
// All files are selected by the user. Only the current loopback API receives them.
window.createMemberDirectory=function({call,scope,summary,adopt,saved,goSettings,fixture}){
 const n=(tag,cls,...kids)=>{const item=el(tag,cls);item.append(...kids.filter(x=>x!=null));return item};
 const block=(cls,...kids)=>n('div',cls,...kids),line=(...kids)=>block('lvrow',...kids);
 const note=t=>el('p','lvmuted',t), spacer=()=>block('grow');
 function field(tag,accessible,placeholder=''){
   const x=el(tag);x.setAttribute('aria-label',accessible);x.placeholder=placeholder;return x
 }
 const panel=block('lvcard zxd');panel.id='zxDirectory';
 const status=block('zxdStatus'),alert=block('zxdAlert'),meta=block('zxdSummary'),bar=line(),results=block('zxdList'),editor=block('zxdEditor'),foot=line();
 alert.setAttribute('role','alert');status.setAttribute('role','status');meta.setAttribute('aria-live','polite');
 const title=el('h3','','群成员'),amount=el('span','lvtag');
 const count=field('input','核对群总人数','可留空');count.id='zxHeadCount';count.type='number';count.min=1;count.max=999999;count.step=1;
 const picker=field('input','选择本机成员表');picker.id='zxMemberFile';picker.type='file';picker.accept='.xlsx,.csv,.tsv,.txt';picker.hidden=true;
 const paste=field('textarea','粘贴成员表','从表格复制带表头的姓名、群昵称和固定编号，或粘贴一列群昵称。');paste.rows=4;paste.maxLength=600000;paste.id='zxMemberPaste';
 const search=field('input','搜索成员表','搜索姓名或群昵称');search.type='search';search.id='zxMemberSearch';
 const filter=field('select','筛选成员状态');filter.id='zxMemberFilter';
 for(const [key,text] of [['','全部成员'],['manual','待核对'],['renew','原昵称待复核'],['auto','可匹配'],['admin','管理员']])filter.add(new Option(text,key));
 const prev=button('上一页',()=>{page--;draw()}),next=button('下一页',()=>{page++;draw()});
 const range=el('span','lvmuted');range.setAttribute('role','status');
 let view=null,pending=null,page=0,version=0,busy=false,failed=false,scopeKey='',undo=null,editing=false;
 const limit=20;
 const id=()=>JSON.stringify(scope());
 const ready=()=>{const s=scope();if(!s.owner||!s.group||!s.admin)throw Error('请先选择群并填写管理员昵称。');return s};
 const total=()=>{
   if(!count.validity.valid)throw Error('请输入有效的群人数。');
   return count.value?Number(count.value):null
 };
 function mark(){
   panel.classList.toggle('zxdActive',!!(pending||busy||failed||editing||!pasteArea.hidden));
   fileButton.disabled=busy;pasteButton.disabled=busy;count.disabled=busy;
   if(panelButton)panelButton.disabled=busy||!!fixture;
   panel.setAttribute('aria-busy',String(busy))
 }
 async function run(work){
   if(busy)return;
   busy=true;mark();alert.textContent='';
   try{await work()}catch(e){alert.textContent=e.message||String(e)}
   finally{busy=false;mark()}
 }
 function template(){
   const data='\ufeff姓名,群昵称,成员编号\r\n';
   const url=URL.createObjectURL(new Blob([data],{type:'text/csv;charset=utf-8'}));
   const a=el('a');a.download='知序-群成员模板.csv';a.href=url;panel.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1200)
 }
 function clearEdit(){editing=false;editor.replaceChildren();mark()}
 function restore(){if(undo){undo();undo=null}}
 function clear(msg='',keep=false){
   version++;restore();view=null;pending=null;page=0;failed=false;scopeKey='';
   paste.value='';pasteArea.hidden=true;picker.value='';search.value='';filter.value='';
   if(!keep)count.value=summary?.total||'';
   clearEdit();alert.textContent='';status.textContent=msg;draw()
 }
 async function load(){
   if(!summary||!scope().gid){clear();return}
   const current=id(),v=++version;
   status.textContent='读取本群成员表…';
   const j=await call('directoryList',scope());
   if(current!==id()||v!==version||!panel.isConnected)return;
   if(j.summary?.revision!==summary.revision)throw Error('本群版本已变，请先刷新。');
   view=j;scopeKey=current;pending=null;failed=false;page=0;count.value=j.summary.total||'';
   status.textContent='';draw()
 }
 async function preview(req,label='正在核对成员表…',expected=null){
   const conf=ready(),current=id(),v=++version;
   const input={...req,total:total()};status.textContent=label;
   try{
     const p=await call('directoryPreview',{...conf,directoryImport:input});
     if(current!==id()||v!==version||!panel.isConnected)return;
     if(expected!==null&&(p.rows?.length!==expected||p.summary?.total!==expected||p.summary?.countState!=='equal'))
       throw Error('可读取的成员数与群标题不符，本次读取未应用。');
     restore();view=p;pending={...input,digest:p.digest,sourceTag:p.sourceTag};failed=false;scopeKey=current;
     status.textContent=p.unchanged?'与已存名单相同。':saved?'预览中 · 点「保存成员表」后生效，原任务不变。':'预览中 · 点「保存群设置」后生效，原任务不会自动改动。';
     pasteArea.hidden=true;paste.value='';clearEdit();page=0;draw();
   }catch(e){if(current===id()&&v===version){status.textContent='本次操作未保存。';throw e}}
 }
 async function readNew(produce){
   const current=id();ready();
   if(pending&&!confirm('替换未保存的成员表预览？已保存的记录不变。'))return;
   const started=++version;
   try{
     const input=await produce();
     if(current!==id()||started!==version||!panel.isConnected)return;
     search.value='';filter.value='';
     await preview(input)
   }catch(e){
     if(current!==id()||!panel.isConnected)return;
     restore();pending=null;view=null;failed=true;clearEdit();
     status.textContent='未应用本次导入，已保存的名单仍保持原样。';
     draw();throw e
   }
 }
 const panelButton=button('从微信读取成员',()=>run(async()=>{
   const s=ready(),key=id();
   if(pending||editing||paste.value.trim()){status.textContent='请先保存或取消正在编辑的成员表，再读取微信成员。';return}
   const ver=++version,oldCount=count.value;
   status.textContent='正在核对群标题和成员列表…';
   try{
     const res=await call('directoryRead',{...s,requestedBy:'memberButton'});
     if(key!==id()||version!==ver||!panel.isConnected){
       if(panel.isConnected&&version===ver)status.textContent='群信息已变化，本次读取未应用。';
       return
     }
     if(!Number.isInteger(res.count)||res.count<2||res.count>3000||typeof res.text!=='string'||!res.text.trim())
       throw Error('成员列表不完整，未导入。');
     count.value=res.count;
     await preview({text:res.text},'正在核对成员表…',res.count);
     if(key===id()&&version===ver+1&&panel.isConnected){search.value='';filter.value='';draw()}
   }catch(err){
     if(key!==id()||!panel.isConnected||version>ver+1)return;
     count.value=oldCount;status.textContent='本次读取未应用，原名单与登记保持不变。';throw err
   }
 }),fixture?'':'primary');
 panelButton.id='zxReadPanel';
 if(fixture)panelButton.title='演练模式不会读取微信';
 const fileButton=button('导入成员表',()=>run(async()=>{ready();picker.value='';picker.click()}),fixture?'primary':'');
 fileButton.id='zxImportMembers';
 picker.onchange=()=>run(async()=>{
   const file=picker.files[0];if(!file)return;
   try{await readNew(async()=>{
     const format=file.name.toLowerCase().split('.').pop();
     if(!['xlsx','csv','txt','tsv'].includes(format)||file.size>1800000)throw Error('请选择 1.8 MB 以内的 XLSX、CSV、TSV 或 TXT 文件。');
     const bytes=new Uint8Array(await file.arrayBuffer());let raw='';
     for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384));
     return {format,base64:btoa(raw)}
   })}finally{picker.value=''}
 });
 const pasteButton=button('粘贴名单',()=>{pasteArea.hidden=!pasteArea.hidden;mark();if(!pasteArea.hidden)paste.focus()});
 const pasteArea=block('zxdPaste',paste,line(button('预览粘贴内容',()=>run(()=>readNew(async()=>({text:paste.value}))), 'primary'),
   button('取消粘贴',()=>{paste.value='';pasteArea.hidden=true;mark()},'link')));
 pasteArea.hidden=true;
 const selectFile=line(title,amount,spacer(),panelButton,fileButton,pasteButton,button('下载模板',template,'link'));
 const tools=line(n('label','zxdCount','群总人数 ',count));
 if(!fixture&&scope().gid){
   tools.append(button('读取标题人数',()=>run(async()=>{
     const key=id(),s=ready(),h=await call('scan');
     if(key!==id()||h.group!==s.group)throw Error('当前微信群标题与目标群不符，未填入人数。');
     count.value=h.count;
     if(view)await preview(pending||{stored:true});else status.textContent='只读取了标题人数。请再选择成员表。'
   }),'link'))
 }
 tools.append(note('仅核对数量，相符也不能证明成员齐全。'));
 count.value=summary?.total||'';
 count.onchange=()=>run(async()=>{if(view)await preview(pending||{stored:true});else total()});
 const desc=n('details','zxdHelp',el('summary','','如何导入微信成员或已有名单？'),
   note(fixture?'离线演练不读取微信，请使用虚构名单。':'先停采集，在微信打开目标群，点右上角「…」展开群成员，保持群标题和人数可见。仅当微信提供可核对的成员列表时可读。此途径只有昵称，需先核对；人数相符也不能证明全员。若读不到，请导入现有表格。换表时可复核与上次相同的昵称。遇到换人或改名，先单独核对。'),
   note('支持 XLSX、CSV、TSV、TXT 和粘贴。使用有权取得的报名表或成员表，保留一个工作表。推荐三列「姓名、群昵称、成员编号」，固定编号也可用学号或工号，编号请按文本保存。群昵称请用当前微信显示的完整昵称。'),
   note('可只提供一列群昵称，未提供稳定编号时先核对。微信号可选，只提示冲突。相同来源的固定编号要始终代表同一人。可附“群名”列核对目标群。'),
   note('目录包括未发言者。导入新表后只用当前表匹配新发言，旧目录、历史登记与应交名单保留。微信消息只有可见昵称，旧昵称或重名发言需核实。'));
 const tableBar=line(search,filter,spacer(),range,prev,next);tableBar.classList.add('zxdBar');
 search.oninput=filter.onchange=()=>{page=0;draw()};
 const cancel=button('取消导入',()=>run(async()=>{clear();await load();status.textContent='已取消，本次导入未保存。'}),'link');
 const commit=button('保存成员表',()=>run(async()=>{
   const req=payload(true);if(!req)return;
   const g=scope();const res=await call('directorySave',{...g,directoryImport:req});
   if(id()===JSON.stringify(g)&&panel.isConnected)await saved(res)
 }),'primary');commit.id='zxSaveDirectory';
 panel.append(selectFile,picker,desc,tools,pasteArea,alert,status,meta,bar,editor,tableBar,results,foot);
 function edit(r){
   editing=true;mark();editor.replaceChildren();
   const nick=field('input','核实后的群昵称');nick.value=r.nick;nick.maxLength=80;
   const person=field('input','选择本群已有成员','输入或选择已有名单姓名');person.setAttribute('list','zxChooseKnown');
   const options=el('datalist');options.id='zxChooseKnown';
   for(const x of view.options)options.append(new Option(x.nick?x.label+' · '+x.nick:x.label,x.label));
   const root=pending||{stored:true},k=String(r.row);
   const chosen=root.decisions?.[k];
   if(chosen&&chosen!=='+'&&chosen!=='?')person.value=chosen;
   function change(choice){
     return run(async()=>{
       const next={...root,changes:{...root.changes},decisions:{...root.decisions}};
       if(nick.value.trim()!==r.nick)next.changes[k]=nick.value.trim();
       if(choice)next.decisions[k]=choice;
       await preview(next)
     })
   }
   const actions=line(button('返回列表',clearEdit,'link'));
   editor.append(line(el('strong','','核对第 '+r.line+' 行 · '+(r.name||r.nick)),note(r.reason)),
       note('请先独立核实本人。只影响后续发言，旧消息仍需在人工登记中确认。'));
   if(!r.locked){
      const fields=line(n('label','lvfield','当前群昵称',nick));
      if(!r.label||chosen){
         if(r.renewLabel){
           person.value=r.renewLabel;
           actions.prepend(button('留待单独核对',()=>change('?')))
         }
         if(view.options.length){
           fields.append(n('label','lvfield','本群已有成员',person,options));
           actions.prepend(button('对应已有成员',()=>{
              const x=person.value.trim();
              if(!x||!view.options.some(o=>o.label===x)){alert.textContent='请从本群已有成员中选择确切姓名。';return}
              change(x)
           }))
         }
         actions.prepend(button('确认为独立新成员',()=>change('+'),'primary'))
      }else{
         actions.prepend(button('确认本人及昵称',()=>change(view.options.some(x=>x.label===r.label)?r.label:null),'primary'))
      }
      editor.append(fields)
   }else editor.append(note('同一固定编号重复出现。请在源表中核实并更正后整表重导。'));
   editor.append(actions);editor.scrollIntoView({block:'nearest'});if(!r.locked)nick.focus()
 }
 function payload(ownSave=false){
   if((busy&&!ownSave)||editing||failed||(!pasteArea.hidden&&paste.value.trim()))throw Error('请先完成或取消成员表核对。');
   if(!pending)return;
   if(scopeKey!==id()||pending.total!==total())throw Error('群信息或人数已变，请重新预览名单。');
   if(!view?.unchanged&&view?.rows.some(r=>r.renewLabel)&&
        !confirm('尚有原昵称没有复核。保存后，这些昵称的新发言需人工核对，已登记的记录保留。仍要保存吗？'))
      throw Error('未保存。可先点「复核原昵称」。');
   return pending
 }
 function draw(){
   const stat=view?.summary||summary;amount.textContent=stat?num(stat.rows)+' 行':'未导入';
   meta.replaceChildren();bar.replaceChildren();foot.replaceChildren();results.replaceChildren();
   tableBar.hidden=!view;
   if(view){
     const noteCount=stat.countState==='unknown'?'群总人数未核对':stat.countState==='equal'?'与 '+num(stat.total)+' 人数量相符':'目标 '+num(stat.total)+' 人，数量不符';
     meta.append(line(el('strong','',num(stat.rows)+' 行'),el('span','zxdOk','可匹配 '+num(stat.auto)),
       el('span',stat.manual?'zxdWarn':'','待核对 '+num(stat.manual)),stat.admins?note('管理员昵称 '+stat.admins):null,
       el('span',stat.countState==='mismatch'?'zxdWarn':'lvmuted',noteCount)));
     if(pending&&stat.previous&&!view.unchanged)meta.append(note('将更新上次的 '+num(stat.previous)+' 行。旧名单和原有登记保留，未出现在新表中的昵称停止匹配。'));
     const delta=view.comparison;
     if(delta&&(delta.added||delta.missing.length)){
       const info=n('details','zxdHelp zxdDiff',el('summary','','新出现 '+num(delta.added)+' 个昵称 · 上次有、本次未见 '+num(delta.missing.length)+' 个'));
       info.append(note('仅比较两张表的昵称。改名也会出现差异，不据此判断入群或退群。原应交名单和登记不会随成员表增减。'));
       if(delta.added)info.append(note('新出现　'+delta.addedNames.join('、')));
       if(delta.missing.length)info.append(note('本次未见　'+delta.missing.join('、')));
       meta.append(info)
     }
     const renew=view.rows.filter(x=>x.renewLabel);
     if(stat.manual>0)bar.append(button('只看待核对',()=>{filter.value='manual';page=0;draw()},'link'));
     if(renew.length){
       if(filter.value!=='renew'){
         bar.append(button('复核 '+renew.length+' 个原昵称',()=>{
           if(editing){alert.textContent='请先完成当前行核对。';return}
           search.value='';filter.value='renew';page=0;draw();filter.focus()
         }))
       }else{
         const apply=button('确认沿用 '+renew.length+' 人',()=>run(async()=>{
           if(editing||search.value.trim()||scopeKey!==id()||total()!==stat.total||stat.countState==='mismatch')
             throw Error('请先核对群与人数，清空搜索并完成当前行。');
           if(!confirm('请确认列表中全部 '+renew.length+' 个原昵称仍对应同一批人（含其他页）。同昵称可能换人，有疑问请取消，在相应行点「核对」再选「留待单独核对」。确认后仍需保存。'))return;
           const src=pending||{stored:true};const decisions={...src.decisions};
           for(const x of renew)decisions[x.row]=x.renewLabel;
           await preview({...src,decisions});
           if(!panel.isConnected||!view)return;
           filter.value=view.summary.manual?'manual':'';page=0;draw()
         }),'primary');
         apply.id='zxConfirmRenewal';
         apply.disabled=stat.countState==='mismatch'||!!search.value.trim()||editing;
         bar.append(apply,note(stat.countState==='mismatch'?'人数不符，暂停批量操作。':search.value.trim()?'清空搜索后才可整批确认。':'请核对原昵称是否仍为同一人。可逐行排除存疑者。'))
       }
     }else if(filter.value==='renew'){filter.value=stat.manual?'manual':''}
     const batch=view.rows.filter(x=>x.canBatch);
     if(batch.length&&stat.countState!=='mismatch')bar.append(button('批量核实 '+batch.length+' 个唯一新昵称',()=>run(async()=>{
       if(!confirm('请确认这 '+batch.length+' 个唯一昵称对应不同的新成员，且群里没有未列出的同名者。没有固定编号，换名或换表后可能需要再次核对。'))return;
       const src=pending||{stored:true};const decisions={...src.decisions};for(const x of batch)decisions[x.row]='+';
       await preview({...src,decisions})
     })));
     if(adopt){
       const roster=view.rows.filter(r=>r.auto).map(r=>r.label);
       const take=button('设为应交名单（'+roster.length+' 人）',()=>run(async()=>{
         if(editing||stat.total!==total()||scopeKey&&scopeKey!==id())throw Error('请先完成核对，或重新预览成员表。');
         if(!undo)undo=adopt(roster);
       }));
       take.id='zxUseDirectory';take.disabled=!roster.length||!!stat.manual||stat.countState==='mismatch'||editing;
       bar.append(take);
       if(take.disabled)bar.append(note('先核对待处理行和数量差异。成员表可单独保存。'));
       else bar.append(note('排除管理员昵称。采用后仍需确认当日任务。'))
     }else if(!pending&&goSettings)bar.append(button('设置应交名单',goSettings,'link'));
     if(pending)bar.append(el('span','zxdWarn','尚未保存'));
     if(pending||failed)bar.append(cancel);
     if(pending&&saved)bar.append(commit);
     const q=search.value.trim().normalize('NFKC').toLowerCase(),f=filter.value;
     const filtered=view.rows.filter(x=>(!q||[x.label,x.renewLabel||'',x.nick,x.name,String(x.line)].some(k=>k.toLowerCase().includes(q)))&&
       (!f||(f==='renew'?!!x.renewLabel:f==='manual'?!x.auto&&(!x.admin||x.reason!=='管理员昵称，不自动登记'):x[f])));
     const countPages=Math.ceil(filtered.length/limit);
     page=Math.max(0,Math.min(page,countPages-1));
     prev.disabled=page===0;next.disabled=page+1>=countPages;
     const start=page*limit;
     range.textContent=filtered.length?(start+1)+'–'+Math.min(start+limit,filtered.length)+' / '+num(filtered.length):'0 行';
     results.append(block('zxdRow zxdLabels',...['源行','名单姓名','群昵称','对应成员','处理依据','操作'].map(s=>el('span','',s))));
     for(const x of filtered.slice(start,start+limit)){
       const member=block('zxdCell',el('strong','',x.renewLabel?'上次 · '+x.renewLabel:x.candidate?'候选 · '+x.label:x.label||'尚未对应'),el('small','',x.identifier));
       const action=button(x.locked?'查看':x.auto?'改昵称':'核对',()=>edit(x),'link');
       action.setAttribute('aria-label',action.textContent+' · 第 '+x.line+' 行');
       results.append(block('zxdRow',el('span','lvmuted',String(x.line)),el('span','',x.name||'—'),
                  el('span','',x.nick||'—'),member,el('span',x.auto?'zxdOk':x.admin?'lvmuted':'zxdWarn',x.reason),action))
     }
     if(!filtered.length)results.append(note('没有符合条件的成员。可更换关键词或清除筛选。'));
     if(filtered.length>limit)foot.append(note('本机分页 · 可按群昵称查找成员'),spacer(),button('首页',()=>{page=0;draw()}),button('末页',()=>{page=countPages-1;draw()}))
   }else{
     if(failed)bar.append(cancel);
     if(!stat)meta.append(note('从报名表或已有名单整批导入，包括从未发言的成员。不会自动读取微信通讯录。'))
   }
   mark()
 }
 panel.addEventListener('dragover',e=>{if(e.dataTransfer?.types.includes('Files'))e.preventDefault()});
 panel.addEventListener('drop',e=>{
   e.preventDefault();if(!e.dataTransfer?.files.length||busy)return;
   if(e.dataTransfer.files.length!==1){alert.textContent='一次请只选择一份名单。';return}
   picker.files=e.dataTransfer.files;picker.dispatchEvent(new Event('change'))
 });
 draw();
 function mount(){if(summary)run(load)}
 function reset(keepCount=false){
   const hadData=Boolean(view||pending||busy||summary);
   clear(hadData?'群信息已改变，请重新核对成员表。':'',keepCount)
 }
 return {panel,mount,reset,payload,setCount(v){count.value=v||''}}
};
