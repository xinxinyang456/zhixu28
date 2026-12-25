# 知序控制台与处理小人 · 信息对照表

## 怎么看演示

用浏览器打开 combined-demo.html。默认选中 12 月 24 日的知序模拟营，可切换到 10 人的第二个群。两个群都是模拟数据。离线文件只供查看，保存进度用本地服务。

- 从「成员数据」搜索佳宁。她已提交，文档正文没能读取。先核实文档能否打开，必要时收一份纯文字再复核，避免直接催她重新做作业。
- 在「处理记录 → 人工事项」看负责人小周的安排。按创建日查看，跨日找事项时切换到「全部日期」。人工事项和需跟进人数分别计数，一人可能有多个问题，系统告警也可能没有对应的成员。
- 在「处理记录 → 常见问题」看“可以延期吗”。模拟配置中 7 天内 3 位不同成员提出 4 次，产生 1 条候选。达到门槛后仍需审核才能作为正式答案。
- 在「答疑与跟进」点「查看答复」，可对比拟答与实际发送的文字。到「处理记录 → 发送与回执」看每次发送。提醒发送失败时先核对最新提交，避免给已补交的成员再发提醒。

## 两边如何对应

控制台用 GET /api/dashboard 一次读取。下表以单群为单位，额外群在 otherGroups 数组中，结构与主群相同。console-sample.json 是完整单群返回示例。

| 原缺口 | 信息从哪里来 | 现在在哪里看 | 缺数据如何处理 |
|---|---|---|---|
| 群切换和合计 | 每群独立配置和 SQLite 库 | 页面上方切换，运营总览显示各群汇总 | 合计仅纳入同步有效群，按群内人次统计，同名成员不跨群合并 |
| 入群日期、名单变化 | members[].joined、rosterCounts | 成员卡片、总览和日报 | 不用首次发言推断入群日。缺上周基数时显示暂无可比数据 |
| 分项完成率、分母、任务时间和标准 | tasks[].rows、accept、minChars、required、remind、leaveUntil 等 | 成员卡片近 14 天分项率、每日打卡的任务规则 | 准假按对应任务豁免。缺完整同步时暂停未交判断和催办 |
| 消息、引用和补交 | messages[].parts、quote、supplement，任务行 materials、earlier | 处理记录的消息处理、成员详情 | 原件未读不显示正文，归属异常的材料包不展开 |
| 问题类别、回复来源、实际文字、处理依据 | questions[].category、actor、answer、draft、basis、sendId、receipt | 答疑与跟进及详情 | 关键词匹配失败显示未分类。缺来源或实际文字时保留空值 |
| 是否已回复和已解决 | questions[].replied、resolved | 答疑表、成员详情、CSV | 发送成功只更新回复状态，解决要另行确认 |
| 发送状态和失败原因 | notices[].id、text、actual、status、at、actor、note | 处理记录的发送与回执 | 无回执只显示已生成，不能据此判断已送达或已读 |
| 困难、证据和帮助方式 | followups、exceptions | 答疑与跟进、成员详情 | 依据当前业务状态生成。未归属的异常单列 |
| 人工事项的负责人、进度和结果 | manual[].owner、state、note、revision、updated | 处理记录的人工事项，保存后写入群库和业务变化 | 人工办结不等于作业通过、请假获批或问题解决 |
| 常见问题来源和审核结果 | faqCases[].members、messages、days、review、reviewer | 处理记录的常见问题 | 展示触发时人数和次数。主群本地页面可直接跳转审核 |
| 模型处理数、请求数和回退 | messages[].ai、aiCalls、aiMode | 总览、日报、消息处理 | 已启用不表示本次调用成功，旧记录缺少调用结果时标明未知 |
| 同步过程和状态变动 | syncHistory、activity、fresh、ttl | 处理记录的同步记录、业务变化 | 最近一次完整同步不一定仍在有效期内 |

## 运营配置和抓取端

在每个群的 config.json 顶层按需增加以下字段。成员编号要与 members 一致。比较日期按北京时间，取所选日和 7 天前的名单人数。原件链接只接受指定主机的 HTTPS 地址，禁止携带账号、口令、查询串和片段。原件服务自行控制访问权限。

```json
{
  "joined": {"u1": "2026-05-02"},
  "roster_counts": {"2026-05-25": 9, "2026-06-01": 10},
  "file_hosts": ["files.example.org"]
}
```

原消息附件可带 type、name、read、content、url。content 由抓取端提供已提取文本。材料归属依赖群、成员、任务、原消息编号和带时区的时间。分次补交见 CONTEXT.md。

抓取端从待发消息取得发送编号，用同群同编号回传。下面是基于 demo.json 中 m01 的演示事件。每次回传使用独立事件 id，通过现有 main.py 批量导入。仅从可信业务系统接收控制事件。

```json
[
  {"type":"delivery","group":"阅读一班","id":"receipt-001","time":"2026-06-01T16:02:00+08:00","send_id":"m01:0","status":"已发送","by":"规则","reply":"第一课读书笔记今晚 22 点截止。"},
  {"type":"delivery","group":"阅读一班","id":"receipt-002","time":"2026-06-01T16:02:05+08:00","send_id":"m01:0","status":"已送达"}
]
```

status 还支持“发送失败”，可用 note 提供原因。by 可填“规则”“人工”“AI”。实际文字可通过 reply 回传。旧版 ack 仅按 qid 确认已回复，无法证明对应草稿曾发送。问题解决用 resolve。系统没有接入真实群发送、自动重试或已读确认。

## 本地服务

在 processor 目录安装 requirements.txt。演示可写但重启重置。正式使用时每个群的配置和库一一对应，附加群必须已建库，群标识不得重复。以下两条启动命令任选一条。

```sh
python review.py --console-demo --open
python review.py --config config.json --db trial.db --extra other.json other.db --open
```

人工处理表单 POST /api/handling，传 token、group、ticket、revision、operator、state、note。状态可选待处理、跟进中、已办结。负责人必填，办结要写结果，版本冲突需刷新。主群与附加群均能保存。答案库审核、AI 设置和独立跟进单入口只服务主群。管理附加群配置时，以该群为主群启动相应服务。

面板全量读取已配置群的信息，仅限本机可信人员。请勿将含真实原文的接口、数据库或导出文件公开。操作细节见 INTEGRATION.md。

## 本轮验证

- 在 processor 下运行 python -m unittest -q，共 75 项。浏览器脚本在 checks 目录，需另装 Playwright 和系统 Chromium。
- 运行 python ../simulation/simulate.py 可重放 30 人、14 天、每天两项任务的模拟。补交前 24/29 人全通过，8 人 9 项待跟进。补交和答疑后 26/29 人全通过，4 人 4 项待跟进。1 人两项均准假。同步中断时暂停，恢复后生成 3 条提醒，重复检查没有重发。
- 运行 python ../simulation/combined.py 生成双群样例。此步骤另加模拟入群信息、处理备注和回执，供检查页面使用。再运行 python checks/combined.py 复核。模拟未调用付费模型，也没有向真实群发送消息。
