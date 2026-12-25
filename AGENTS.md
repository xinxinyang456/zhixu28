# 知序 · 社群运营助手 | 开发 Agent 交接指南

**知序 28，Windows x64。** 请打开包含 src、tests 和 build.ps1 的源码根目录。运行说明见[微信使用说明](微信使用说明.txt)和[开始使用](开始使用.txt)，外部助手取数见[助手接口](助手接口.md)。

## 1. 接到任务先做什么

1. 用一句话写下用户动作、期望结果和不能影响的旧行为。先看下表中对应的入口与测试，再动代码。沿用组员已有修改，保留能回退的基线。
2. 用下面的合成测试确认能复现。改业务时先补一个能区分正确与错误的用例，保存改前结果。只改涉及的层，按原条件复跑。
3. 交付时给出修改文件、操作步骤、命令和退出码、证据目录、未测项。更新涉及的接口说明和测试。不要把配置测试写成四类业务全部验收。

### 28 版重点

- 在 [群运营界面](src/assets/live.js) 中，手动点开始监听后提交 requestedBy=startButton，窗口、群名和版本的自动校验照常执行。补读历史保留单独确认。成员预览用 requestedBy=memberButton，保存、应用到应交名单仍独立。标记仅描述入口，不能作为权限证明。
- 知识库单独用 saveKnowledge 写入本群的 faq 和 link。section=settings 不替换原知识和模型授权。仅改 daily 时同事务记录 live_daily_changes。只有连续的可证时间调整才保留原有拟答。请勿降级群、版本、FAQ 版本和事件编辑校验。
- [日报统计](src/live_daily.py) 使用同一 snapshot、同一组事件做计算。[日报画面](src/assets/daily.js) 只读单个快照，保存图片复用同一张画布。历史定时留档不从当前名单或消息反推当时的数据。界面和读取器都不启用新授权，不负责外发。
- 全部用独立目录和合成数据。用新的 Id 逐项运行 ./tests/isolated251.ps1 -Id run28a -Test daily28 -Python $py，将测试名换成 report_flow28、schedule28、member_read28 并为每次另取 Id。原生面板走 panel26.ps1 和 panel261.ps1。浏览器测试用 ./tests/portable.ps1 source -Live -Tap -Python $py -Node $node -NodeModules $mods -Chrome $chrome。打包后将 source 换成 exe。另以 -Inbox、-Directory 和不加这三项分别回归答疑、目录和主流程。

### 26.1 版群成员导入

先读 [成员目录](src/member_directory.py)、[内存表格解析](src/member_table.py)、[窗口成员读取](src/member_window.py) 和 [只读控件读取器](src/native/MemberList.cs)。[成员面板](src/assets/directory.js) 在群设置与成员数据共用。实时群的业务入口是 [live_ops](src/live_ops.py)，不接已停用的旧微信档案。正式环境使用 %LOCALAPPDATA%/GroupArchive，Manager 下保存窗口与程序配置，Zhixu/business.sqlite 保存业务记录与成员目录。测试一律使用全新 LAB_HOME 或 --test-fixture。不得把真实目录、凭证、运行日志放入分发包。

- directoryRead 只能由用户点击读取按钮发起，测试模式拒绝。用原微信主窗口的窗口句柄、进程、群标题和人数核对。只读已经可访问的群成员列表。当前客户端可能完全不提供，禁止从其他列表猜人、强行切群或绕开认证。群名相同、数量相同都不能证明真实账号或全员。
- 26.1 中，如果同一已验证控件提供 ItemContainerPattern，会遍历它的逻辑项，两遍顺序及数量必须吻合。控件运行时编号只用于检测单遍重复，不保存也不作为成员标识。不可调用滚动、选中、激活、Realize。
- 换表时，comparison 反映昵称的数量差异，不能推断进退群。renewLabel 仅供人工复核。匹配索引只用 auto 有效行。用户逐条排除存疑者并确认整批时，仍走原 decisions、sourceTag 和 digest 校验。不得把建议当登记。
- directoryPreview 不写库，按当前群 gid 和设置版本 serial 预览。directorySave 只保存成员表。新建群可以在 save 同事务提交 directoryImport。服务端按源表、decisions、changes 重新计算，核对预览 digest 并拒绝旧版本。directoryList 按 gid、serial 读取，禁止跨群复用。live_directory 只追加版本，配置中的 directory 指定当前版本。仅改目录也会推进群设置序号，旧自动登记的证据不改写。
- 成员表与每日应交名单独立。导入后新发言只按当前目录的无冲突昵称匹配，仍需任务、名单、日期和消息条件。保留显式本人绑定。显示昵称、微信号、姓名不能独立证明换名。用户提供的成员编号、学号或工号按群和类型分开摘要保存，摘要不等于匿名。编号需要用户保证稳定。目录历史包含本地姓名和昵称，按私有数据处理。
- 改同一成员的群昵称可保留原记录。旧人不能因昵称被复用而自动获得新人的发言。同一名字不能默认为同一成员。遇到重名或信息不足，请保留原行并让负责人核实。不要用“可匹配”数量推算交作业的人数。
- 只读助手的 attendance.directoryVersion、memberRef 是可选的当时证据。原版历史可能没有这些字段。不可把 memberRef 当微信账号或跨群 ID。

本机 Windows x64 的 .NET Framework 4 编译器用于 [build-reader.ps1](build-reader.ps1)，在 build.ps1 自动调用，生成的只读辅助程序打入主应用。源码开发可先单独编译该辅助程序。仅表格路线使用 Python 标准库。完整应用仍沿用原有依赖。

新建测试目录 lab、evidence（若不存在）。PowerShell 7 使用独立虚构输入，以下每次请用新 Id，且不要给真实来源参数。

```powershell
./tests/isolated251.ps1 -Id check-directory -Test roster26 -Python $py
./tests/isolated251.ps1 -Id check-sources -Test sources26 -Python $py
./tests/panel26.ps1 -Id check-ui-controls
./tests/panel261.ps1 -Id check-virtual
./tests/isolated251.ps1 -Id check-virtual-link -Test panel_chain261 -Python $py
./tests/isolated251.ps1 -Id check-repeat -Test reimport261 -Python $py
./tests/isolated251.ps1 -Id check-limits -Test limits261 -Python $py
./tests/isolated251.ps1 -Id upgrade-demo -Stage make -Test upgrade26 -Python $py
./tests/isolated251.ps1 -Id upgrade-demo -Stage check -Test upgrade26 -Python $py
./tests/portable.ps1 source -Live -Directory -Python $py -Node $node -NodeModules $modules -Chrome $chrome
./tests/portable.ps1 exe -Live -Directory -Python $py -Node $node -NodeModules $modules -Chrome $chrome
```

[目录回归](tests/roster26.py)、[表格回归](tests/sources26.py)、[旧版升级](tests/upgrade26.py)、[窗口控件测试](tests/panel26.ps1)、[工作台交互](tests/directory-window.cjs) 分开看。升级测试需要同级 25.1 原始开发包并验散列。WPF 测试只打开不可见的自行构造窗口，生产读取器拒绝该测试进程。控件能力与真正微信读取分开报告。

## 27 答疑和待人工

微信窗口群的新问题先查已审核答案库。只有完整、可靠且唯一的整句匹配才生成本机拟答。其余按本群授权走既有模型检索或待人工。模型不得自由编写无依据答案。界面不代发消息。

- 先读 `src/live_inbox.py` 与 `src/live_ops.py` 的 ingest、process、snapshot、reply、review 和 view。使用当前账号所选 gid、day 和 report.inbox 的 ID 分页。旧 report.manual 包含待核对登记，不能用作问题角标。旧快照不回写。
- `src/assets/live.js` 的答疑展示 mention 可用拟答和 answered 处理记录。manual 仅展示转人工问题。checks 在每日打卡核对。两条业务独立，处理混合消息的一项时不能改另一项。审阅记录 live_review 和最新结果 qaReview 均在本地。保存和复制仍需核对当前事件、日期、审核状态和编辑版本。接口说明见《助手接口》。
- 在独立根用新 Id 跑 `./tests/isolated251.ps1 -Id runq -Test inbox27 -Python $py`，换 Id 复跑 inbox_edges27。旧版兼容用同一 Id 分两次跑 upgrade27 的 -Stage make 和 -Stage check，需要相邻目录的已核验 26.1 开发源码包。用 `./tests/portable.ps1 source -Live -Inbox -Python $py -Node $node -NodeModules $mods -Chrome $chrome` 跑主界面验收。打包后将 source 改为 exe。
- 28 版通过复用公告选取任务材料，保留公告和旧授权。

### 25.1 版本机打卡

主窗口中的新消息先由 [本机打卡](src/live_attendance.py) 检测“可选的短主题 + 打卡 + 可选说明”。成员可以直接发“打卡”，也可 @ 已配置管理员。当天一项已确认任务决定记录归属，任务名称仅用于示例和原“每日复盘”快捷写法。按发言人和名单匹配，正文、引用、管理员均不用于推断本人。不要给各个课程单独维护关键词，不改首屏与补读边界。原生 OCR 如已读到“打卡”和说明之间的空格，只在气泡正文中保留。核对界面 tagged、人工复核、日报去重与 live_team 的触发范围。

在解压的开发目录用现有 Python 运行，测试程序会拒绝已使用的会话名。以 Windows PowerShell 7 调用 [隔离脚本](tests/isolated251.ps1)。将变量设置为本机实际 python.exe 路径。依赖详见下文。

~~~powershell
$py=(Get-Command python -CommandType Application | Select-Object -First 1).Source
./tests/isolated251.ps1 -Python $py -Test checkin251 -Id demo-text
./tests/isolated251.ps1 -Python $py -Test sequence251 -Id demo-restart
./tests/isolated251.ps1 -Python $py -Test phrasing251 -Id demo-words
./tests/isolated251.ps1 -Python $py -Test images251 -Id demo-pixels
./tests/isolated251.ps1 -Python $py -Test longname251 -Id demo-long
~~~

[25 版升级对照](tests/upgrade251.py) 需要同级目录中的未改动 25 开发压缩包。以同一新 Id 分别执行 -Stage make、-Stage check。仅生成并打开合成数据库。图像测试的业务结果与逐字结果分别存放，原始空格或标点变化也须报告。旧版 checkin25 的 task-conflict 与 untagged 预期因这次范围调整而变更。普通的未提及消息和本人的打卡都不能触发外部模型。旧 live_check 中的“今天打卡”改为本机判断，缺采集证据的输入必须待核，不作为已确认。

### 25 版身份与采集基线

- [本机登记](src/live_attendance.py) 保留 task_phrases 作为任务示例，不能用示例限定可提交的主题。不要按业务场景继续维护全局关键词表。宽泛的语义理解沿用已授权入口，模型不决定身份、登记或外发。
- [群对话](src/assets/live.js) 的本人身份是明确选择的名单成员。管理员只作提及目标。OCR 身份不能当作微信账号 ID。核对绑定、名单和当日任务，仅在可证的新消息登记。自动和人工在显示时分开，按姓名汇总。异动时回到待核对，保留历史依据和定时草稿。
- [视觉采集](src/collector/wx_backend/visual_backend.py) 只把气泡内文字记作正文。竖线区域在气泡下方单独提取。引用不能触发答疑或登记。分栏、人数和同帧群名保护保留。按 [有序画面](src/collector/groups.py) 对齐，不以单条文本全局去重。断点、首屏与历史补读不执行口令。
- 运行下列命令时使用独立的任务目录名。每次改掉末尾的名字，测试拒绝覆盖。需要已有依赖，图片由脚本在内存生成，网络和外部进程受测试守卫限制。用 Windows 本机字体跑视觉用例。scenes25 同时严格比较原始 OCR 文本、人员与登记，标点全半角差异也会返回非零。

```powershell
python -I -B -X utf8 tests/checkin25.py checkin-dev
python -I -B -X utf8 tests/overlap25.py overlap-dev
python -I -B -X utf8 tests/journey25.py journey-dev
python -I -B -X utf8 tests/visual25.py visual-dev
python -I -B -X utf8 tests/scenes25.py scenes-dev
```

24 版旧库兼容可用 [隔离升级](tests/upgrade25.py) 在 24 与 25 两版源码根目录同级时验证，需要已封存的 24 开发包。执行 `python -I -B -X utf8 tests/upgrade25.py upgrade-dev make`，再用同样命令把最后一个参数换成 `check`。程序只处理该测试在 lab 内新建的虚构记录，不能用已有业务库代替。

### 24 版分栏与群名核对

每帧先看列表和聊天区间的竖直边界，标题和正文必须使用同一帧。遇到多条候选分栏线时中止。没有结构线索时保留原先留白或固定位置判据。不得根据目标名称选裁剪框。W13 仅在拒绝后计算 diagnostic，外层不接收原始标题。复测仅用下方合成数据。

### 23 版监听与处理交接

1. 视觉端使用组员 V3.4 的 PP-OCRv5 检测与识别权重，存在 src/collector/models，随 build.ps1 打入程序。首次识别失败后可临时调整微信窗口，重试后必须重新校验。不得按相似群名开采集。不要恢复原包的切群或发消息代码。
2. 新 @ 与 live_team 交接项、游标一起提交。src/team_link.py 在后台写入按群与配置版本隔离的目录，并调用 src/team_processor/exchange.py。消费端只用本地规则。其结果为处理时点的初判，不能当人工决定，不能外发。不要为简化任务自动生成起始时间、验收条件或同步完成凭证。
3. 组员文件说明原件在 tests/team/EXCHANGE.md，适用于其独立工程。当前版只接入处理核心，不使用其 Web 服务、定时器、模型配置和控制台。不应另起一个消费者。src/processor/rules.py 是原有审核链，不能用组员相似度规则直接替换。
4. 新增离线命令。每次使用新的英文数字短标识。以下命令不连接微信，画面来自内存生成。测试端要求 Windows 自带微软雅黑字体。边界用例名称以 before 结尾时专用于已有 lab/before22 基线。

```powershell
python -I -B -X utf8 tests/prefix24.py prefix-new
python -I -B -X utf8 tests/guard24.py guard-new
python -I -B -X utf8 tests/edge23.py edge-new
python -I -B -X utf8 tests/whole23.py whole-new
python -I -B -X utf8 tests/session23.py link-new
```

### 22 版平台和功能边界

- [主界面](src/assets/live.js)只有微信、飞书两个平台。微信内可切换群对话与窗口捕捉。主窗口新 @ 处理与独立群窗口识别记录分开，后者不触发主窗口答疑。两处都要能停止。可见数据不代表全量覆盖。
- [群对话](src/thread_feed.py)由 live.handle 处理 threads 与 threadMessages。主程序不构造旧档案源，[路由](src/hub.py)拒绝旧来源、档案选群和补录请求。不得启用自动发现、迁移或清理已有用户文件。遗留读取代码只为开发兼容与合成底层回归保留，没有产品入口。
- [群设置](src/group_setup.py)与[监听](src/collector/runner.py)复用标题读取。保留人数、群名和标点校验。W13 差异仅随对应群和版本展示，不能把 OCR 结果作为目标群自动保存。识别结果不应进入日志。群名也不能证明账号身份。
- [工作台旅程](tests/live-window.cjs)含隔离模式拒绝访问桌面、模拟 W13 展示、新消息、已审核公告、人工、报表、重启与过期入口拒绝。模型是回环替身。合成标题可在源码根目录执行 `python -I -B -X utf8 tests/title22.py fresh-run`，需新目录名和 Windows 微软雅黑。
### 保留的 17 版能力

- `src/assets/live.js` → `/api/live` → `src/live_ops.py`。实时卡片、群配置、来源授权、答疑依据、人工登记、跟进和定时日报入口都在这里。原来的“运营助手”不自动合并实时区。读取器新增 `live`，见[助手接口](助手接口.md)。
- [Collector 改编说明](Collector来源.txt)。`src/collector/runner.py` 调用视觉后端、Groups、Bridge.poll、history.archive。只读当前目标会话，不引入原包中安装器、原数据、自动点击切群和消息发送。采集器改用知序现有的本机 RapidOCR。补读会向上滚动，时间是观察时间。使用者主动启动，停止后不自动恢复微信窗口访问。
- 采集落库后按群和事件编号去重。库绑定账号备注和唯一群全名，无真实账号鉴权。换账号时必须停止并分开配置。未取得稳定成员 ID，昵称仅供人工核实。旧消息、本人消息、普通消息、群不匹配的记录不会触发模型。丢帧、重复、时段、历史滚屏和误读均需要标明限制。
- `src/skills/*/SKILL.md` 约束理解、检索、跟进和日报的模型输出。必须通过群授权与配置修订校验。不要把任意自由回答输出为已核对的答复。模型可选一个已审核的题库 ID 或一条公告，最终仅输出原文。该选择可能仍有误判，需人工审核；引用的旧知识范围变化后请重新核实。每日一个任务。提醒与日报默认按数字生成，保留旧群已授权读取汇总数字选择关注重点的行为。
- 新增隔离命令 `pwsh -NoProfile -File ./tests/portable.ps1 unit -Live`、`source -Live`、`exe -Live`，后两者使用浏览器和本地模型替身。三个模式都需要 Python，EXE 仅由测试脚本使用它写合成采集事件，成品不要求用户安装 Python。只在新的开发目录构建；历史版本和数据不要放入发行包。

## 2. 第一次跑通

用 PowerShell 7 在解压后的根目录执行。使用普通本地目录，避开符号链接、目录联接和云同步目录。不要在运行包或真实使用中的目录试改。

```powershell
# 先跑配置单测。默认从 .venv\Scripts\python.exe 或 PATH 找 Python
pwsh -NoProfile -File .\tests\portable.ps1 unit
$LASTEXITCODE

# 再跑源码工作台。自动打开独立的无头 Chrome，执行后退出
pwsh -NoProfile -File .\tests\portable.ps1 source
$LASTEXITCODE
```

| 模式 | 本机需已有的环境 | 核对结果 |
| --- | --- | --- |
| `unit` | Windows、PowerShell 7、Python 3.14 | 配置加密、重启、过期写入拒绝、密钥绑定、损坏文件保留。禁止网络请求 |
| `source` | 上述环境、[Python 依赖](requirements.txt)、Node.js、Playwright 和 Chrome | 配置界面、模拟服务、保存、重启、清除 |
| `build` | Python 依赖含 PyInstaller，另备 `@larksuite/cli` 1.0.83 的 Windows 可执行文件 | 仅在不存在 `dist/` 和 `.build/` 的新副本运行 |
| `exe` | 已构建的主程序、PowerShell 7、Node.js、Playwright 和 Chrome | 从 `dist/` 启动打包版做界面冒烟，不运行 Python 快照断言 |

交接验证所用版本为 Python 3.14.6、Node.js 24.19.0、Playwright 1.62.1。脚本不会安装依赖。若工具不在默认位置，替换下面的**示例路径**。`-NodeModules` 指向包含 `playwright` 的父目录。缺少前置条件时记录阻塞，勿用真实数据补测。

```powershell
.\tests\portable.ps1 source -Python 'D:\tools\venv\Scripts\python.exe' -Node 'D:\tools\node.exe' -NodeModules 'D:\tools\node_modules' -Chrome 'D:\tools\chrome.exe'
```

**看哪里算跑通**　每次运行会打印 evidence 下的新目录。先看 exit.json、console.log，界面测试另查 run.json 和合成截图。失败保留原目录，重跑用新编号。

### 两条微信界面旅程

```powershell
pwsh -NoProfile -File .\tests\portable.ps1 unit -Live
pwsh -NoProfile -File .\tests\portable.ps1 source -Live
pwsh -NoProfile -File .\tests\portable.ps1 source -WeChat
```

- 构建后将 source 换成 exe 可测试发行程序。-Live 需要 Python 和合成种子。-WeChat 的[界面测试](tests/wechat-window.cjs)用 canvas 代替真实群窗口，经过预览、识别、增量、停止及重启。
- unit -WeChat 与 check_snapshot.py 是旧版档案测试，不能据此宣称本版支持导入。unit -Live 含单独注入的旧存储兼容样例。
## 3. 想改什么，先找哪里

以下路径均相对 `src/`。桌面程序启动一个随机端口的本机 HTTP 服务，界面是原生 HTML、CSS 和 JavaScript。修改静态文件无需前端打包。

| 目标 | 建议阅读顺序 |
| --- | --- |
| 启动、导航、会话列表 | `main.py` 的 `launch / Handler / FILES` → `hub.py` 的 `Hub.call` → `assets/index.html`、`app.js`、`window.js`。新增静态文件要注册白名单 |
| 配置中心 | `assets/window.js` 加载 `ai.js` 和 `ai.css` → `/api/ai` → `ai_config.py` 的 `Settings.apply`。操作为 `read / models / test / save / clear` |
| 运营助手及人工待办 | `assets/ops.js`、`ops.css` → `/api/ops` → `workbench.py` 的 `Workbench.handle` → `ledger.py` 的 `Ledger.view / change` |
| 来源、附件和归属 | 飞书看 `appcore.py / feishu.py / lark_source.py`，独立窗口看 `visible.py / window_text.py`，主窗口看 `collector/runner.py` |
| 消息理解、答疑 | `brain.py` 的 `understand / subquestions / answer_all / candidates`，再看组员的 `processor/rules.py`。先判断问题切分、任务范围，再核对批准依据 |
| 学情、审核、日报 | `learning.py` 的 `progress / schedule`，`ledger.evaluate`，`review_legacy.py` 和 `read_guard.py`。统计口径在后端统一维护 |
| 助手只读接口 | `reader.py` 的 `query`，配合 `助手接口.md`。`agent.py` 的 `Feed.pull / ack` 属于另一套投递与确认机制 |

### 一条消息如何变成结果

- **选群和转换**　群分析由 `Workbench.run` 调用 `Feed.sync`，与实时群的 `live_ops` 入口分开。
- **发布和入库**　`agent.update` 经 `packets.stage` 维护分流事件库和 `handoff.json`。`receiver.read_batch`、`provenance.validate` 校验后，`Ledger.accept` 在业务库事务中保存事件、游标与批次，触发 `evaluate` 重算并按条件写回执。文件发布与业务库提交有不同边界，不能据此承诺跨系统恰好一次。
- **派生和读取**　`latest` 选取当前有效修订。`facts → questions → learning / reports` 由同一批业务状态生成。工作台走 `Ledger.view`，下游走 `reader.query`。若 UI 和日报不一致，先比下表，再排查前端过滤或后端计算。

## 4. 修改时要守住的契约

| 核对项 | 判定方法 |
| --- | --- |
| 身份与版本 | 来源、身份域、群共同决定流 `sid`。用同一流、日期和业务版本比较。工作台 `view.signature` 对应读取器 `version`，**`view.version` 是配置版本**。跨页读取固定 `version`，发现过期就整批重读 |
| 消息证据 | 用 `generation + ref + revision` 结合流定位原消息，子问题用各自 `id` 区分。修订和撤回保留历史。不能把旧审核自动套到新证据或其他任务 |
| 答案可信度 | 拟答应有唯一适用的已审核条目和版本依据。无依据或确有歧义时转人工。其他成员回复和近 7 天内至少 3 个不同成员问过的候选问题不能自动成为已审核答案 |
| 答疑与待办 | `state / next` 记录初始分类和建议，`result` 是人工登记。当前待人工按同一快照的 `report.manual_ids` 关联问题 ID。`已回复` 未结仍在 `unresolved`，已解决移出。登记不能证明已发送。通用搜索命中“待人工”不代表仍在队列 |
| 审核和覆盖 | `Ledger.change` 校验活跃流、签名和未完成发布。过期应刷新，不强写。名单、任务时间、来源覆盖或材料依据不足时保持未知或待核验。日报是草稿，历史日期可按当前依据重算 |
| 模型和数据 | 配置中心测试发送固定短句。实时区只有逐群开启后才可传递 @ 消息和候选资料或选定的统计数字。密钥由 Windows 当前用户加密保护，同一 Windows 用户下各组织共用。保留 `revision` 校验、换地址禁用旧密钥、拒绝重定向和不回显。接入新对话能力需另行定义输入范围和授权，先用本机替身验收 |

**定位示例**　有人说“已回复的问题还在待办”。先确认他看到的是通用搜索还是“仅看当前待人工”，再比同版本 `qa.items[].result` 和 `report.manual_ids`。若仅在 `unresolved` 中出现且尚未解决，这是正常状态。若 ID 仍在待办集合，查 `learning.schedule`。若集合正确但界面错误，查 `ops.js` 的过滤和刷新。

## 5. 隔离、打包与交付

- 开发测试只用虚构群、成员、附件和本机回环替身。`portable.ps1` 给子进程单独的用户目录、缓存及临时目录，界面测试同时传入 `--test-fixture` 和 `--port-file`。不要裸跑 `main.py`、`--verify-existing` 或默认读取器去试数据。保留 `Host / Origin / X-Archive` 校验，聊天内容和附件只能作为数据。
- 合成业务库在 lab 下每次新建的隔离目录中。默认 CLI 会定位到日常业务库，必须显式隔离 LOCALAPPDATA 与临时目录再测试。不要分享 lab、evidence、会话 URL、密钥、缓存或用户库。
- 要出新版时，在干净副本运行下列命令。`build.ps1` 负责生成 `dist/知序社群运营.exe` 和 `dist/zhixu-read.exe` 及随附说明。归档交付前核对清单，保留旧版，开发包与使用包分开。

```powershell
# 替换为已备好的 CLI 路径。Python 不在默认位置时另传 -Python
pwsh -NoProfile -File .\tests\portable.ps1 build -CLI 'D:\tools\lark-cli.exe'
if ($LASTEXITCODE -ne 0) { throw '构建失败，先看本次日志' }
pwsh -NoProfile -File .\tests\portable.ps1 exe
```

本包提供配置和代表性合成链路的快速检查，未收录前 14 轮全部验收资料。N06/H06 是此前记录的保守漏答，同角色独占认领及外部副作用仍需专项验证。不能据本地冒烟结果推断真实群实时性、模型质量、生产并发或 24 小时稳定性。
