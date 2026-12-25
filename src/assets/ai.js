'use strict';
(()=>{
  const entry=button('配置中心',openSettings);
  entry.id='aiCenter';entry.title='配置大模型服务';
  entry.insertAdjacentHTML('afterbegin','<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="M4 7h4m5 0h7M4 17h8m5 0h3" stroke-linecap="round"/><circle cx="10.5" cy="7" r="2.5"/><circle cx="14.5" cy="17" r="2.5"/></svg>');
  $('assist').after(entry);window.dispatchEvent(new Event('zx-config-ready'));
  const dlg=el('dialog');dlg.id='aiSettings';dlg.setAttribute('aria-labelledby','aiTitle');
  dlg.innerHTML=`
   <div class="aiTop"><h2 id="aiTitle">配置中心</h2><span id="aiScope">本机设置</span><button id="aiClose" class="square" aria-label="关闭配置中心">✕</button></div>
   <div class="aiBody">
    <div class="aiPanel">
     <div class="aiHeading"><h3>AI 服务</h3><span id="aiBadge">读取中</span></div>
     <p>使用兼容 OpenAI Chat Completions 的服务。</p>
     <fieldset id="aiFields" disabled>
      <label for="aiProvider">服务商</label>
      <select id="aiProvider"><option value="deep">DeepSeek</option><option value="open">OpenAI</option><option value="local">本机 Ollama</option><option value="custom">自定义兼容接口</option></select>
      <label for="aiUrl">接口地址 <small>Base URL</small></label>
      <input id="aiUrl" type="url" autocomplete="off" spellcheck="false" placeholder="https://api.example.com/v1" maxlength="500">
      <p>填写基础地址，程序会追加 /models 或 /chat/completions。</p>
      <label for="aiKey">API Key <small id="aiKeyInfo"></small></label>
      <input id="aiKey" autocomplete="off" type="password" spellcheck="false" placeholder="输入密钥，本机无认证服务可留空" maxlength="4096">
      <p id="aiKeyHint"></p>
      <label for="aiModel">模型 <small>模型 ID</small></label>
      <div class="aiPair"><input id="aiModel" autocomplete="off" spellcheck="false" maxlength="180" placeholder="手动输入或从列表选择"><button id="aiList">获取模型列表</button></div>
      <select hidden id="aiChoices" aria-label="可选模型"></select>
     </fieldset>
    </div>
    <aside>
     <h3>接入说明</h3>
     <p><strong>本机保存</strong>配置由当前 Windows 账户加密保存，同一账户下的组织共用。保存不会发起模型请求。</p>
     <p><strong>按需连接</strong>获取列表和测试时，密钥会发给指定地址。测试只发送一条固定短句，可能产生少量费用。</p>
     <p><strong>业务处理</strong>任务提取经确认才发送指令和所选公告。新群默认本机处理。旧群已有授权继续生效，可发送命中的 @ 文字和答疑资料，或定时汇总数字。不会自动发群。</p>
     <div class="aiTarget">当前请求目标<b id="aiHost">未选择</b></div>
    </aside>
   </div>
   <div id="aiFeedback" role="status" aria-live="polite"></div>
   <div class="aiActions">
    <button id="aiClear">清除配置</button><button id="aiReload">重新载入</button><span></span>
    <button id="aiTest">测试连接</button><button id="aiSave" class="primary">保存配置</button>
   </div>`;
  document.body.append(dlg);
  const presets={deep:'https://api.deepseek.com/v1',open:'https://api.openai.com/v1',local:'http://127.0.0.1:11434/v1'};
  const base=$('aiUrl'),model=$('aiModel'),secret=$('aiKey'),select=$('aiProvider'),choices=$('aiChoices');
  let saved=null,busy=false,epoch=0,dirty=false;
  const note=(msg='',bad=false)=>{const x=$('aiFeedback');x.textContent=msg;x.classList.toggle('bad',bad)};
  const reuse=()=>!!saved?.hasKey&&!secret.value&&base.value.trim()===saved.base;
  function enable(lock){
    busy=lock;
    $('aiFields').disabled=lock||!saved;
    $('aiReload').disabled=lock;
    for(const k of ['aiList','aiTest','aiSave'])$(k).disabled=lock||!saved;
    $('aiClear').disabled=lock||!saved||saved.revision==='initial'||(!saved.hasKey&&!saved.model)
  }
  function hint(){
    const same=reuse(),moved=saved?.hasKey&&base.value.trim()!==saved.base;
    $('aiKeyInfo').textContent=same?'已保存 · 留空沿用':moved?'已停用旧密钥':'';
    secret.placeholder=same?'已安全保存，输入新密钥可替换':'输入密钥，本机无认证服务可留空';
    $('aiKeyHint').textContent=moved?'接口地址已变更，原密钥不会传到新地址。':'已保存的密钥不会回显。仅向你信任的服务提供密钥。';
    let host='请填写地址';
    try{const u=new URL(base.value);host=u.origin==='null'?'请检查地址':u.origin}catch{}
    $('aiHost').textContent=host;
    $('aiBadge').textContent=dirty?'尚未保存':saved?.model?'已保存':'未配置'
  }
  function resetList(){choices.hidden=true;choices.replaceChildren()}
  function changed(drop=true){dirty=true;if(drop)resetList();hint();note()}
  select.onchange=()=>{
    base.value=presets[select.value]||'';secret.value=model.value='';changed();if(!base.value)base.focus()
  };
  base.oninput=()=>{
    select.value=Object.keys(presets).find(k=>presets[k]===base.value.trim())||'custom';
    secret.value='';changed()
  };
  secret.oninput=()=>changed();
  model.oninput=()=>{choices.value='';changed(false)};
  choices.onchange=()=>{if(choices.value){model.value=choices.value;changed(false)}};
  function load(v){
    saved=v;dirty=false;secret.value='';base.value=v.base;model.value=v.model;
    select.value=Object.keys(presets).find(k=>presets[k]===v.base)||'custom';
    $('aiScope').textContent=v.fixture?'隔离测试 · 仅回环':'当前 Windows 账户';
    resetList();hint()
  }
  async function call(action){
    if(busy||!dlg.open)return;
    if(action==='clear'&&!confirm('清除本机的接口地址、模型选择和已保存的密钥？不会改变群聊数据。'))return;
    if(action==='read'&&dirty&&!confirm('放弃本次未保存的修改，重新载入配置？'))return;
    const i=++epoch;
    if(!['read','clear'].includes(action)&&!base.value.trim()){note('请先填写接口地址。',true);base.focus();return}
    if(['test','save'].includes(action)&&!model.value.trim()){note('请先输入或选择模型 ID。',true);model.focus();return}
    const body={action,revision:saved?.revision};
    if(!['read','clear'].includes(action))Object.assign(body,{base:base.value.trim(),model:model.value.trim(),secret:secret.value.trim(),reuse:reuse()});
    if(action==='models')resetList();
    enable(true);note(({test:'正在用固定短句测试模型…',models:'正在读取可用模型…',save:'正在加密保存…',read:'正在读取本机设置…',clear:'正在重置…'})[action]);
    const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),20000);
    try{
      const res=await fetch('/api/ai',{method:'POST',headers:{'Content-Type':'application/json','X-Archive':token||''},
        body:JSON.stringify(body),signal:controller.signal});
      const v=await res.json();
      if(i!==epoch||!dlg.open)return;
      if(!res.ok){note(v.error||'操作失败，请重试。',true);return}
      if(action==='models'){
        choices.add(new Option('选择模型（'+v.models.length+' 个）',''));
        for(const id of v.models)choices.add(new Option(id,id));
        choices.hidden=false;choices.value=v.models.includes(model.value)?model.value:'';
        note('已获取 '+v.total+' 个模型，请选择支持对话的模型。'+(v.total>v.models.length?'仅展示前 1000 个。':''))
      }else if(action==='test'){
        note('连接成功，所选模型已返回文本。'+(dirty?'请点「保存配置」保留本次设置。':''))
      }else{
        load(v);
        if(action==='clear'||action==='save')window.dispatchEvent(new CustomEvent('aiSaved',{detail:{model:saved.model,base:saved.base,revision:saved.revision}}));
        note(action==='clear'?'已清除模型配置。':action==='save'?'配置已保存到本机。保存本身不验证连接。':'')
      }
    }catch(e){if(i===epoch)note(e.name==='AbortError'?'操作超时，请重新载入确认。':'本机服务不可用，请重新打开程序。',true)}
    finally{clearTimeout(timeout);if(i===epoch)enable(false)}
  }
  function openSettings(){
    if(dlg.open)return;
    saved=null;dirty=busy=false;secret.value=base.value=model.value='';resetList();
    $('aiBadge').textContent='读取中';$('aiKeyInfo').textContent=$('aiKeyHint').textContent=$('aiHost').textContent='';
    dlg.showModal();call('read')
  }
  $('aiList').onclick=()=>call('models');$('aiSave').onclick=()=>call('save');
  $('aiClear').onclick=()=>call('clear');$('aiTest').onclick=()=>call('test');$('aiReload').onclick=()=>call('read');
  $('aiClose').onclick=()=>dlg.close();
  dlg.onclose=()=>{if(!dlg.open){epoch++;secret.value='';saved=null;resetList()}}
})();
