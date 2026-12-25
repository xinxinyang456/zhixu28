'use strict';
// Lab-only replacement for the desktop window bridge. No source selector or file picker.
function showGuide(){toast('离线合成演练，不接入真实平台')}
document.addEventListener('DOMContentLoaded',()=>{
 const style=document.createElement('style');
 style.textContent='header nav,#setup,#bulk,#single,#refresh,#change,#summary {display:none!important}';
 document.head.append(style);
 const stages={init:'初始化离线模拟来源',import:'导入三条合成消息',repeat:'重复读取',gap:'已截止，检查点不足',full:'完整覆盖截止',blocked:'话题再次受限',edit:'恢复并修订第一条',withdraw:'撤回第二条',other:'组织乙同编号消息'};
 stages.start='推进至任务开始';
 const select=el('select');select.id='labStage';
 for(const [id,title] of Object.entries(stages))select.add(new Option(title,id));
 const go=button('执行演练',async()=>{
    go.disabled=true;
    try{const result=await api('demo',{stage:select.value});paint(result);go.dataset.done=String(result.serial)}
    catch(e){fail(e)}finally{go.disabled=false}
 },'primary');
 go.id='labApply';
 document.querySelector('header').append(el('span','','仅合成数据'),select,go);
});
