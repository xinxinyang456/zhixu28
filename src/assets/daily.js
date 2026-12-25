'use strict';
// One local renderer for the report page and the downloaded image.
// It only receives the chosen group/day snapshot. Old drafts stay self-contained.
window.ZXDaily=(()=>{
 const ink='#171615',red='#b11215',soft='#645c54',rule='#cfc6bd';
 const family='"Microsoft YaHei UI","Microsoft YaHei","PingFang SC",sans-serif';
 const strong='"Arial","Microsoft YaHei",sans-serif';
 const serif='"STZhongsong","方正小标宋简体","SimSun","Songti SC",serif';
 const integer=(n,unit='',fallback='—')=>Number.isFinite(n)?n+unit:fallback;
 const clean=s=>String(s??'').replace(/[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069\s]+/gu,' ').trim();
 const shortDay=x=>x.day.slice(5).replace('-',' / ');
 const weekday=x=>'星期'+'日一二三四五六'[new Date(x.day+'T12:00:00Z').getUTCDay()];
 function model(x,fixture,archived){
   const d=x.daily||{checked:x.checkins.length,leave:x.leave.length,topics:[],attention:[]};
   const named=Number.isInteger(d.base)&&d.base>0;
   const source=fixture?'微信（合成）':'微信';
   const title=(fixture?'合成演练 · ':'')+(archived?'定时留档':'本机草稿')+' · 未发送';
   const check=clean(d.checkState)||(x.check?.ok===true?'核对成功':x.check?.ok===false?'核对失败':'暂无记录');
   const issues=integer(d.errorCount,' 条','未统计');
   const gap=Number.isFinite(d.gapMinutes)?integer(d.gapMinutes,' 分钟'):integer(x.gaps,' 段','未统计');
   const coverage=integer(d.coveragePct,'%','未知');
   const basis=!x.daily?'历史留档仅展示原登记数据。':named?'已确认名单 '+d.base+' 人，按已登记打卡人数计算，含请假人员在内。':'未确认当日任务与名单，仅展示已有登记。';
   const note=!x.daily?'旧版留档未记录当时的统计依据。':!named?'以上为已有登记，确认当日任务和名单后显示比例。':'比例仅统计名单内已登记打卡，未见记录不代表未交。';
   const total=integer(d.headcount,'','未核实');
   const question=integer(d.questions,'','—');
   const activity='新采集 '+integer(x.messages)+' 条，补录 '+integer(x.supplemented||0)+' 条';
   const summary=d.topics.map(t=>clean(t.text)).filter(Boolean);
   const topic=summary.length?'群内提问摘录':!x.daily?'旧版日报留档':x.processing?'正在整理今日提问':x.messages||x.supplemented?'暂无可摘录的提问':'暂无可汇总的消息';
   const paragraphs=summary.length?summary:[!x.daily?'该版本没有保存讨论摘录，原有登记和负责人备注见日报明细。':
     x.messages||x.supplemented?activity+'。仅摘录本日已识别的问题，打卡和请假单独统计。':'今天没有新增或补录。首屏与历史回看不计入讨论。'];
   const attention=d.attention.filter(i=>i.label&&i.reason);
   const noAttention=!x.daily?'旧留档未记录此项':x.inbox?.manual?.length||x.pending?'发言人身份待核对':'暂无明确的待办成员';
   const manual=x.inbox?.manual?.length;
   const todo=[integer(manual,' 条待人工'),integer(x.pending,' 条登记待核对')].join(' · ');
   const footer=['采集覆盖 '+coverage,'数据缺口 '+gap,'检查报错 '+issues,'最近核对状态 '+check];
   const text=['社群运营日报　'+x.day+' '+weekday(x),title,
     '统计范围 '+clean(x.group)+'　数据来源 '+source+'　群人数 '+total,
     '今日打卡情况　已打卡 '+d.checked+'　未打卡 '+integer(d.missing,'','未知')+'　请假 '+d.leave,
     named?clean(x.task)+'　已登记 '+d.checked+' / '+d.base+' 人　'+integer(d.rate,'%'):'完成率待核实',
     basis,note,'今日讨论摘要　'+topic,...paragraphs,'今日问题数 '+question,
     '需要关注的成员　'+(attention.map(i=>clean(i.label)+' · '+i.reason).join('，')||noAttention),
     todo,footer.join('　'),activity+'。仅统计可见记录，未核实全天覆盖。'];
   if(d.outside)text.push('名单外另有 '+d.outside+' 人登记。');
   if(d.overlap)text.push('同时登记打卡和请假 '+d.overlap+' 人。');
   return {d,named,source,title,check,gap,coverage,issues,note,total,question,activity,topic,paragraphs,attention,noAttention,todo,text};
 }
 function paint(x,m){
   const {d,named,source,title,check,gap,coverage,issues,note,total,question,activity,topic,paragraphs,attention,noAttention,todo,text}=m;
   const canvas=document.createElement('canvas');
   canvas.id='zxReportPaper';canvas.width=3072;canvas.height=2048;
   canvas.setAttribute('role','img');canvas.setAttribute('aria-label',text.join('\n'));
   const z=canvas.getContext('2d',{alpha:false});z.scale(2,2);
   function font(size,weight=400,face=family){z.font=weight+' '+size+'px '+face}
   function fit(t,w){
     if(z.measureText(t).width<=w)return t;
     const a=Array.from(t);let lo=0,hi=a.length;
     while(lo<hi){
       const n=Math.ceil((lo+hi)/2);
       if(z.measureText(a.slice(0,n).join('')+'…').width>w)hi=n-1;else lo=n
     }
     return a.slice(0,lo).join('')+'…'
   }
   function draw(t,a,b,size=24,weight=400,color=ink,align='left',w=1448,face=family,spacing=0){
     z.save();font(size,weight,face);
     if('letterSpacing' in z)z.letterSpacing=spacing+'px';
     z.fillStyle=color;z.textAlign=align;z.textBaseline='middle';
     z.fillText(fit(clean(t),w),a,b);z.restore()
   }
   const number=(t,a,b,size,color=red,w=200)=>draw(t,a,b,size,700,color,'center',w,strong);
   function rect(a,b,w,h,color,r=0){
     z.fillStyle=color;
     if(r){z.beginPath();z.roundRect(a,b,w,h,r);z.fill()}
     else z.fillRect(a,b,w,h)
   }
   function ruleV(x,y,h){rect(x,y,1.45,h,'#bcb4ab')}
   function panel(label,a,b,w,h,bar=58){
     z.save();z.beginPath();z.roundRect(a,b,w,h,20);z.lineWidth=2;z.strokeStyle='#d2cbc2';z.stroke();
     z.clip();const g=z.createLinearGradient(a,b,a+w,b+bar);
     g.addColorStop(0,'#1a1a19');g.addColorStop(.48,'#222120');g.addColorStop(1,'#191918');
     rect(a,b,w,bar,g);
     draw(label,a+(w<300?30:41),b+bar/2+2,29,700,'#fff','left',w-53,family,1.7);z.restore()
   }
   function wrap(t,width,size=22){
     font(size);const lines=[];let cur='';
     for(const s of Array.from(t)){
       if(cur&&z.measureText(cur+s).width>width){
         if(/[。，、！？；：,.!?）】”]/u.test(s)){
           const a=Array.from(cur);cur=a.pop();lines.push(a.join(''))
         }else{lines.push(cur);cur=''}
       }
       cur+=s
     }
     if(cur)lines.push(cur);
     return lines
   }
   // Keep the same 3:2 paper, gutters and type hierarchy at every viewport.
   const bg=z.createLinearGradient(0,0,1536,1024);
   bg.addColorStop(0,'#faf4eb');bg.addColorStop(.57,'#f8f2e9');bg.addColorStop(1,'#f8f1e7');
   rect(0,0,1536,1024,bg);
   rect(70,34,10,67,red);
   draw('社群运营日报',98,71,72,700,ink,'left',675,serif,2.4);
   draw('社群运营 · 每日数据汇总',102,135,25,500,ink,'left',575,family,8.2);
   draw(shortDay(x),1478,65,61,700,ink,'right',375,'"Georgia","Times New Roman",serif');
   draw(x.day.slice(0,4)+' · '+weekday(x),1477,121,27,600,ink,'right',320);
   rect(1398,143,78,1.8,red);
   draw('统计范围',73,199,26,500,ink,'left',130,family,1);
   const name=clean(x.group)||'未指定群';font(27,700);
   const p1=Math.max(398,Math.min(source==='微信'?610:520,202+z.measureText(name).width+42));
   draw(name,202,199,27,700,ink,'left',p1-224);
   ruleV(p1,182,33);
   draw('数据来源',p1+48,199,26,500);draw(source,p1+174,199,26,700);
   const p2=p1+(source==='微信'?294:380);
   ruleV(p2,182,33);
   draw('群人数',p2+48,199,26,500);
   draw(total,p2+152,199,d.headcount?38:25,700,red,'left',166,strong);
   if(d.headcount)draw('表内',p2+165+Math.min(140,String(total).length*21.5),201,18,400,soft);
   draw(title,1476,199,19,500,soft,'right',Math.min(375,1476-p2-340));
   rect(69,233,1410,1.4,'#e8dfd5');
   panel('今日打卡情况',43,261,718,218);
   ruleV(297,350,103);ruleV(519,350,103);
   const counts=[d.checked,d.missing,d.leave];
   [183,408,632].forEach((cx,i)=>{
     const n=counts[i],known=Number.isFinite(n);
     number(known?n:'—',cx,388,known&&n>=1000?46:74,i===1?ink:red,199);
     draw(['已打卡','未打卡','请假'][i],cx,441,24,500,ink,'center')
   });
   panel('完成率统计',43,511,718,270,56);
   const rate=Number.isFinite(d.rate)?Math.max(0,Math.min(100,d.rate)):null;
   draw(named?x.task:'当日任务',87,616,26,700,ink,'left',212);
   rect(318,602,285,24,'#dfd8cf',12);
   if(rate>0){
     const w=285*rate/100;
     rect(318,602,w,24,red,Math.min(12,w/2));
   }
   draw(integer(rate,'%'),725,616,rate!=null&&String(rate).length>=4?32:39,700,red,'right',116,strong);
   draw(named?'已登记 '+d.checked+' / '+d.base+' 人':'当日任务或应交名单尚未确认',87,673,24,600,ink,'left',615);
   if(named)draw('名单内打卡占比',719,674,21,400,soft,'right',240);
   rect(87,704,630,1.2,'#d8d0c6');
   draw(note,87,741,21,400,soft,'left',635);
   panel('今日讨论摘要',791,261,705,259);
   rect(821,342,9,32,red);
   draw(topic,844,360,32,700,ink,'left',618);
   const lines=[];
   for(let i=0;i<paragraphs.length;i++){
     const s=paragraphs[i];
     if(paragraphs.length===1){lines.push(...wrap(s,620))}
     else lines.push((i+1)+'．'+s)
   }
   lines.slice(0,3).forEach((s,i)=>draw(s+(i===2&&lines.length>3?'…':''),844,406+35*i,22,400,ink,'left',620));
   panel('今日问题数',791,553,259,227,59);
   const qSize=question.length>3?48:question.length>2?67:88;
   number(question,question==='—'?920:898,700,qSize,red,160);
   if(question!=='—'){
     font(qSize,700,strong);const w=z.measureText(question).width;
     draw('个',Math.min(1005,911+w/2),725,29,600)
   }
   panel('需要关注的成员',1081,553,415,227,59);
   if(attention.length){
     const step=attention.length===3?46:57;
     attention.forEach(({label,reason},i)=>{
       const y=698+step*(i-(attention.length-1)/2);
       rect(1112,y-7,13,13,red,7);
       const split=reason.length>8?126:149;
       draw(label,1140,y,23,700,ink,'left',split-12);
       draw(reason,1140+split,y,reason.length>8?19:22,400,ink,'left',331-split)
     })
   }else{
     draw(noAttention,1289,677,23,600,ink,'center',360);
     draw(x.daily?todo:activity,1289,724,19,400,soft,'center',360)
   }
   panel('数据采集情况',42,812,1454,185,51);
   [480,831,1188].forEach(cx=>ruleV(cx,884,89));
   const metrics=[['采集覆盖',coverage,244],['数据缺口',gap,597],['检查报错',issues,949],['最近核对状态',check,1309]];
   for(const [i,[name,value,cx]] of metrics.entries()){
     draw(name,cx,898,24,600,ink,'center',278);
     if(i===3){
       const checked=!!d.checkState||typeof x.check?.ok==='boolean';
       rect(cx-89,924,178,54,checked?red:'#e6ddd1',27);
       draw(value,cx,952,25,700,checked?'white':soft,'center',170)
     }else{
       const parts=/^(\d+(?:\.\d+)?)(?:\s*)(.*)$/.exec(value);
       if(!parts)draw(value,cx,954,34,700,red,'center',248);
       else{
         const [_,n,unit]=parts;const size=n.length>5?38:54;
         font(size,700,strong);const w=z.measureText(n).width;
         font(26,600);const u=z.measureText(unit).width+9;
         number(n,cx-u/2,955,size,red,201);
         draw(unit,cx+(w-u)/2+10,961,26,600,unit==='%'?red:ink)
       }
     }
   }
   return canvas
 }
 async function save(canvas,x,archived,fixture){
   const data=await new Promise(ok=>canvas.toBlob(ok,'image/png'));
   if(!data||!canvas.isConnected)throw Error('日报视图有变化，请刷新后重试。');
   const a=document.createElement('a');
   a.href=URL.createObjectURL(data);
   a.download='知序-'+(fixture?'合成演练-':'')+'社群运营日报-'+x.day+(archived?'-定时留档':'-草稿')+'.png';
   try{document.body.append(a);a.click()}finally{a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),30000)}
 }
 return Object.freeze({model,paint,save})
})();
