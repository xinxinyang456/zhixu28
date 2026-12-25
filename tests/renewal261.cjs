'use strict';
// Third synthetic group in the same fixture. No WeChat, accounts or network outside loopback.
module.exports=async function({loc,btn,room,dir,summary,panel,bring,snap,waitFree,pass,stop,boot,r,assert}){
 const names=Array.from({length:520},(_,i)=>'星海'+String(i+1).padStart(4,'0'));
 const nextNames=['新昵称甲','新成员丁',...names.slice(2).reverse()];
 async function fill(items){
   await waitFree();await dir('粘贴名单').click();
   await loc('zxMemberPaste').fill(['群昵称',...items].join('\n'));
   await dir('预览粘贴内容').click();await waitFree()
 }
 await loc('lvGroup').selectOption('');await loc('zxCommand').waitFor();
 await loc('zxNewGroup').fill('合成成员甲群');await loc('lv_admin').fill('合成管理员');
 await loc('zxHeadCount').fill('520');await loc('zxHeadCount').press('Tab');
 await fill(names);await summary('待核对 520');
 await dir('批量核实 520 个唯一新昵称').click();await summary('可匹配 520');await waitFree();
 await loc('zxUseDirectory').click();await loc('lv_task').fill('合成跑步打卡');await loc('lv_confirmed').check();
 await btn('保存群设置').click();await room().getByText('群消息趋势').waitFor();
 await btn('成员数据').click();await summary('可匹配 520');
 const saved=await snap('active-520');
 assert.equal(saved.report.roster,520);assert.equal(saved.report.send,false);
 pass('Third group holds 520 confirmed unique nicknames and an active assignment.');
 await fill(nextNames);await summary('可匹配 0');await summary('待核对 520');
 const detail=panel().locator('.zxdDiff');await detail.locator('summary').click();
 assert.match(await detail.innerText(),/新出现 2 个昵称.*本次未见 2 个/);
 assert.match(await detail.innerText(),/星海0001/);assert.match(await detail.innerText(),/新昵称甲/);
 await bring('08-change');await detail.locator('summary').click();
 await dir('复核 518 个原昵称').click();await loc('zxMemberSearch').fill('星海0520');
 assert(await loc('zxConfirmRenewal').isDisabled());assert.equal(await panel().locator('.zxdRow').count(),2);
 await loc('zxMemberSearch').fill('');await dir('核对 · 第 4 行').click();
 await dir('留待单独核对').click();await dir('确认沿用 517 人').waitFor();await waitFree();
 await dir('确认沿用 517 人').click();await summary('待核对 3');await waitFree();
 assert.equal(await panel().locator('.zxdRow').count(),4);
 assert.deepEqual((await snap('not-committed')).d,saved.d);
 await dir('取消导入').click();await summary('可匹配 520');await waitFree();
 assert.equal((await snap('cancel-review')).serial,saved.serial);
 pass('Shows two new and two missing nicknames. Search blocks batch. Excluding one person leaves 517 renewals. Cancel is read-only.');
 await fill(nextNames);await dir('复核 518 个原昵称').click();
 await bring('09-review');await dir('确认沿用 518 人').click();await summary('待核对 2');await waitFree();
 assert.equal(await panel().locator('.zxdRow').count(),3);
 await bring('10-remaining');await dir('核对 · 第 2 行').click();
 await panel().getByLabel('选择本群已有成员').fill('星海0001');await dir('对应已有成员').click();await summary('待核对 1');await waitFree();
 await dir('核对 · 第 3 行').click();await dir('确认为独立新成员').click();await summary('可匹配 520');await waitFree();
 assert.equal((await snap('reviewed-not-saved')).serial,saved.serial);
 await loc('zxSaveDirectory').click();await loc('zxSaveDirectory').waitFor({state:'detached'});await summary('可匹配 520');await waitFree();
 const final=await snap('reviewed');
 assert.deepEqual({...saved.cfg,directory:null},{...final.cfg,directory:null});
 assert.equal(final.serial,saved.serial+1);assert.equal(final.d.rows[0].ref,saved.d.rows[0].ref);
 assert(!saved.d.rows.some(x=>x.ref===final.d.rows[1].ref));
 for(let j=2;j<520;j++)assert.equal(final.d.rows[j].ref,saved.d.rows[521-j].ref);
 assert.equal(final.d.summary.manual,0);assert.equal(final.report.roster,520);
 assert(!final.cfg.roster.includes('新成员丁'));assert(final.cfg.roster.includes('星海0002'));
 pass('Confirmed 518 exact existing links, one explicit rename and one separate new member. Original task and roster retained.');
 await stop();await boot(0,'resume');await loc('lvGroup').selectOption(final.gid);await btn('成员数据').click();
 await summary('可匹配 520');await waitFree();
 const check=await snap('renewal-restart');
 assert.equal(final.serial,check.serial);assert.deepEqual(check.d,final.d);assert.deepEqual(check.cfg,final.cfg);
 await bring('11-restart');
 assert(!r.blocked.length&&!r.pageErrors.length&&!r.calls.some(x=>['start','send','scan','directoryRead','plan','review'].includes(x)));
 pass('After a second restart all links and original enrollment agree. No real source, send or model path triggered.');
}
