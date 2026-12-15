# 多国模型对局：原生执行

`tools/native_campaign.py` 复用已有 `model_trial` 与 `showrunner`：各参赛国独立私密意图、两轮同步公开讨论、定向私信/回复、密封决策、裁判哈希审核。批准后的原始决策转换为 `NativeTurn`，由游戏主线程提交正常命令，不操作鼠标或键盘。新场可显式启用下文的战役窗口，在窗口内使用较短的战术检查。

## 双人战争局

原生配置、执行与审计现支持2–5名玩家。仅把Agent操控的国家放入`countries`；`observer_countries`只提供非玩家国家公开控制权标签，保留其原版AI，不把它们接入玩家模型。

本国观察同时提供完整`divisions`及可下令子集；菜单不是全军清单。新V3观察用同日期文本存档补入本国参与战斗、进攻／防守状态、组织度、兵力和补给原始值。正在交战的师即使位置不变也算实际军事活动，不能据此判定命令失效。

`tools/record_war.py`复用OBS录制器，按回合拍摄多尺度净地图并保留日期／时码。新镜头优先跟随各国已确认的活动战斗，每国最多两个交战位置；无活动战斗时标为战区概览，不称作交战确认。观察日期必须与暂停游戏一致。`tools/war_recordings.py`在录像正常结束后绑定视频片段和原速推进镜头。

投影版本由manifest的`native_projection_versions`明确记录：旧场无表按v1审计和续跑，不自动升级；v2提供完整本国部队的位置与路径；v3加入军事读回；新场从第1轮声明v4，加入原生命令能力、可理解的海空资料与新的发言上下文。旧场需要新投影时，先留下明确的切换轮次，已缓存的旧模型调用不重写。

### 战争观察与推进（V3/V4）

新场配置用`initial_military_save`指定**与当前暂停日期一致**的已核实文本存档；后续自动使用每轮原生保存且已核实的输出。解析器只保留参赛国自己的部队与参战信息，并与原生单位ID、位置匹配。没有匹配存档时军事数据明确为unknown；日期不符拒绝注入。`organisation`、`strength_raw`、`supply_ratio_raw`均为存档原始量，不当成百分比；缺失值不是零。

V3菜单为闲置单位保留本国邻接机动选项及不同进攻方向。V4新场设置`native_army_orders:true`并加载`iron_army_v1.dll`后，提供正常停令、改令、跨已知盟友陆路调防及本国港到港海运；单位ID、完整路径、日期和归属均需匹配。新征师的句柄通过游戏自身完整句柄解析验证，不能假定低32位恒为51。旧`native_move`入口不变，新师候选走受完整保护的改令入口。使用与实局证据见[陆军改令与海运](../native/iron_bridge/ARMY_ORDERS.md)。

`native_army_groups:true`再启用`army.redeploy`，每条包含2–12师的明确名单，共同目标、各师源省/路径和日期均冻结；每轮仍最多6个高层动作。群组只继承合法且已排序的单师目标，已知组织度相对高者优先成组，可单独选择出动或休整。所有成员先通过构造检查，之后逐师正常提交、逐师验证；部分拒绝或未知立即停止，不整组重发。只有全体成员实际抵达才算组抵达。它是批量命令，不是自动前线AI；新场decision输出预算应容纳完整名单。

输出预算以实际请求为准：`request_parameters.max_tokens`可覆盖阶段预算，检查`request_body`及回执的`effective_max_tokens`，不能只看`phase_max_tokens`。三日试跑中ITA实际预算从4096经既有`model_switch`切到8192；冻结配置和已成功的历史请求保留。未完整结束的响应保留最终文本片段、用量及停止原因（服务商有返回时），不自动重采样决定；恢复前先核对已成功请求和已执行军令。一般瞬时错误默认最多尝试两次。

同回合因接口故障切换模型时，用已有`--resume --switch-model`记录切换，只重新请求缺失阶段。演员表中的`execution_model`随切换派生更新，但成功请求保留当时看到的旧表及原字节；审计按调用时间核对。该兼容只允许模型身份及其派生执行模型字段变化，规则、人设和演员身份仍冻结。

`native_force_orders:true`为海空各提供至多两个地区分配建议，并附地区名、基地/母港依据、影响范围与未知航程风险。海军地区变更影响整个父舰队。地区读回只表示分配，不证明已经飞行、取得制空或完成海上作战；地区分配也不会自动切换任务。

V4可启用`show.public_self_knowledge:true`：玩家公开发言时仍知道自己的部队和高层计划，自主决定披露、隐瞒或虚张声势。该输入标记为`player_private_context`，不发送给其他玩家，不进入主持的公开来源；旧严格公开输入不变。真实军令与战果仍由回执记录，角色自报不认证为事实。

当战争预算为72小时、可复议选项为24／48／72时，V3/V4缺省使用完整72小时，玩家可主动选短。旧V1/V2观测仍按原来的最短选项。密封决定可以维持有效战斗，不强制每轮新增命令；等待须说明可核实的条件或游戏时间。

### 战役窗口与战术复议（新场显式启用）

`show.operation_window_hours=72`把整场战略协商与中途战术检查分开。首轮、战役窗口到期或已核实的重大公开事件触发战略复议，保留完整讨论流程；窗口内的战术复议默认只生成各国意图、密封决定及裁判审核。`trials/turn_NNN/review_selection.json`冻结模式、窗口锚点和触发依据，恢复时复用已成功调用。

每名玩家的私有`own_operation_plan`接续自己的窗口初始目标、计划及外交后密封决定；盟友不自动看到。历史发言与承诺继续保留，空的当轮讨论文件表示未进行交流，不能剪成玩家沉默拒绝或新对白。

新场设`show.tactical_briefings=true`，战术回合改为：各自意图→每国一次同步公开短报→各自密封决定→裁判。两国共7次模型调用，不增加回复轮、私信、主持或采访。发报时看不到同轮他国短报，决定前能看到全部短报；本国私有观察只交本人，是否披露由本人选择。通报复用`diplomacy`请求与`public_diplomacy.json`，进入公开历史、承诺及节目素材；不把提案当成盟友已接受或已经支援。省略或关闭开关保持旧路径，战略回合不变。

2026-11-12首次三日试跑已验证一次战略＋两次战术复议和真实军事执行，见`runs/axis_operation_pilot_20261112/试跑结果.md`。那一场没有短通信通道，未能发送约定战报是流程限制，不能当作故意违约。用户随后批准补通信并继续实局，当前场次和结果以`docs/战争篇筹备与制作接续.md`最新接续节为准。

目标与止损条件放入现有`goal/plan`及密封`reason`，不另加必填结构：明确期望改变的局势、期限、可取得的观察与调整条件。`default_war_review_hours=12`可在24小时战争预算中提供12／24小时复议选择；具体何时检查仍由玩家根据新部署、代价和盟友等待条件决定，不按动作数量评分。

### 玩家自选变化复议（开发线 v6，可选）

在场次的 `show` 里设 `player_change_review: true`；要只让指定方设置私人条件，再填 `player_change_review_countries: ["GER"]`。没有既有战争复议档位的回合，所有国家均可用 `review_after_hours` 在 1 到预算上限之间选整数；省略按本轮默认值。时间档位已有配置时不改。全场按最早时间请求、公开中断或私下变化触发复议。

**只叫到点的玩家。** 新开发场用 [德意私人复核配置](../configs/campaign.axis-private-reviews.example.json)。开局前在场次副本填入 `initial_military_save`，指向与当前已暂停开发游戏同日期的本线存档（组织度和参战名单从该档取得）。仍从 `tools/native_campaign.py` 开局。这个机动局只提供实际列出的单师、多师军令、停止/改令和只读查询，不加载经营动作模块。

`show.private_player_reviews: true` 把一个节目回合分成共享时钟上的私人复核。德国可以约 4 小时、意大利约 12 小时，也可各自设一条变化提醒。若德国的条件在第 2 小时触发，程序只把德国的读数和军令回执交还德国；意大利原令继续，距原定时点还剩 10 小时。两国同时到期就各自复核，不开会。到原定节目边界或全桌公开中断，再按节目流程处理。私人复核不单占回合号，不产生公开发言、主持或私信。

启用该模式后可选 1 到本窗口剩余上限的任一整数；正常战时 `default_war_review_hours` 是不填时间时的默认值，不再是可选步长。原有场次按 manifest 冻结的配置接续。每段的密令、到期国和原生回执分别落在本回合的 `trials/.../private_reviews/` 与 `native_turns/.../private_reviews/`，本回合的 `private_review_timeline.json` 供开发对照，不作为公共发言来源。

密令顶层可省略 `wait_condition`，或从 `change_review_options` 选一种：

- `{"kind":"division_organisation","unit_id":21,"op":"lte","threshold":10}`：观察本国师组织度原值下穿至阈值或以下；上穿用 `gte`。起点已满足时，不会立即触发。
- `{"kind":"battle_roster_changed","province_id":549}`：观察某个当前参战省的本国名单变动或已证实的战斗结束。
- `{"kind":"province_control_changed","province_id":549}`：观察某个已列省的实际控制方变动。

只有实际选了条件才逐游戏小时检查。组织度／名单读同日正常存档，检查后回收临时样本文件。未知值或缺测不能证明跨越。检查不占动作名额，也不直接变更既有命令；待决事件仍按原流程处理。已取得的观察按国回到下一轮 `own_change_review`，不进入别国提示。

### 战斗结束后，让玩家决定要不要再盯

新开发场在 v6 的 `show` 设 `command_review_version: "v2"`。战术简报把本国目标、交战变化、相关部队和当地控制方放在同一处。看到“战斗结束、549 仍由法国控制”，可以判断德国没有拿下549；不能据此断定敌方伤亡或谁赢了全部交战。相关现成命令优先显示，完整候选仍可查询。普通军令的执行回执按国进入下一轮：铁路是否建成看实际等级；空域设置已生效不等于已经支援。

在启用私人时钟的复核中，玩家可以独立决定下一次何时再看。在密令顶层选择一项：

| 想怎么盯 | 填什么 | 本国下一次私人复核 |
|---|---|---|
| 两小时后再看，变化时可以更早 | `"review_after_hours": 2`（可选 `"review_on": "timed"`），也可附一条 `wait_condition` | 到期或所选条件触发 |
| 不设时间，只等一个变化 | `"review_on": "change_only"` 加一条本轮可选的 `wait_condition`，不填小时数 | 仅当该条件触发 |
| 此事先收束 | `"review_on": "next_table"`，不填时间或条件 | 不再为旧事项叫回，到节目边界或共同事件时与全桌复议 |

后两项取消的是本人的旧闹钟，不撤军令，也不影响盟友。只省略 `review_on` 仍按原计时规则；程序不从空动作、理由文字或战斗结束推断玩家已经收束。此前冻结的场次按各自原有提示和协议接续。

`clock_policy.province_change_interrupt=false`让普通省份易手仅保留事件记录，不截断本轮预算，也不触发下一轮关键短预算。战争改变、明确关键事件和待决选择仍及时停钟。省略此字段保留旧行为。游戏仍每至多6小时检查一次。

每轮`result.json`的`military_report`是赛后观众用战报，含本国活动战斗和刚结束战斗的部队状态；不送回公开外交。后期可引用`TNNN-evidence-military`，GLM解说必须区分“正在交战”“战斗结束”和已经证实的战果，不把结束自动判成胜负。

为兼容已有审计消费者，历史检查键`native_five_country_bounded_campaign_contract`仍保留名称，当前人数含义为2–5，不表示本场实际有五位玩家。

## 重开游戏后先核对再录

1. **先认场，再选档。** 从本场接续点核对场名、存档、最后一句公开发言和最后一个有执行回执的回合。若只完成了选国，直接使用这一桌已生成的 `runs/<场名>/campaign.json` 和席位，从原生第 1 回合开始，不带 `--resume`。已有原生回合的场次先核对存档与执行回执，尤其是已提交但结果未知的指令；不要从第 1 回合重放。
   游戏已关闭时，核对用户目录`continue_game.json`指向本场末档后，可用游戏原有`-continuelastsave`参数启动；`-continue`不会载入该档。载入后仍须用新进程查询日期，不能把启动成功当作续局成功。
2. **判断桥是否接通，看新进程的回执。** 游戏退出后，上一个进程里的桥也随之退出。`Start-IRON.cmd` 是对局客户端，不负责让新进程提供接口。用当前 PID 查询只读 `main_status`，再核对原生时钟已暂停、游戏日期和开局局势与接续点相符。可对照本机上次成功录制的 `runs/tyrol_official_20261109/preflight_requests/tyrol-main-01.json` 和 `tyrol-clock-01.json`；旧回执只作样例，不能当作本次成功。
   **玩家AI覆盖不随存档重启保存。** 新场可设`prepare_players:true`：在正确暂停日期、当前玩家属于参赛国且全局AI开启后，仅恢复参赛国AI关闭状态，并读回确认；旁观国只读不改。在录制之外可执行`python tools/native_session.py --pid <PID> --journal runs/<NAME>/preflight --countries GER ITA --expected-date 1939.11.15.14 --observers FRA ENG`。日期应换成本场检查点日期，不能照抄示例。此步骤不切国家、不发军令、不推进。
3. **分别验游戏控制与画面。** 若只读查询返回 `pipe connection failed (2)` 且结果为 `not_sent`，说明这次查询没有送达。保留接续点，不推进、不启动正式对局录制，也不改用鼠标键盘。原生接口可用后，通过[净地图与镜头 API](NATIVE_API.md#净地图与镜头)读取 HUD 与镜头锁定状态。优先保留部队计数器、编制及状态；只有整层 HUD 开关时保留 UI。独立净地图镜头另按已定用途隐藏，不把“全界面消失”当作战争录制默认验收。录制时按需锁镜头并核对实际画面。

### 在新进程重挂已完成的回合

如果原游戏在回合已保存、尚未开始下一回合时关闭，先将原 `execution/result.json` 里的正常文本末档**以原文件名**复制到新隔离实例的 `save games`。在新进程已加载前端桥且停在原版主菜单时执行：

```powershell
python tools/native_session.py --pid NEW_PID --creation-time CREATION_TIME --userdir PRIVATE_USERDIR --journal NEW_JOURNAL --reattach-completed-turn OLD_EXECUTION
```

工具用原密令、Post／回执、时钟及保存记录核对旧回合；文件内容必须与原末档一致，同名同日的另一份存档不能代替。原版菜单只载入一次，随后确认当前玩家与暂停时刻，并按存档重新绑定本国陆师的 ID、现位置和路线。验证结果写入 `NEW_JOURNAL/reattachment.json`。下一步按上文恢复本场玩家 AI，再以新进程重新采集，不复用旧句柄或密令。这条入口只处理已完全结算的回合；它不更改旧场次的 `--resume` 绑定，也不自动处理未完成或结果未知的命令。

实机将已停止陆军演习的意大利末档从 PID 25300 重挂到 43464；73 个本国师和路线一致，1662 军仍停止演习，未重发旧令或走钟。[读回证据](../runs/api_completion_20261126/cross_process_reattachment/retention_acceptance.json)

### 换游戏窗口后继续同一场次

常规回合已经全部结算，且下一回合还没有准备或执行记录时，可以用原文件名把正常末档复制到新的隔离用户目录，从该实例的原版主菜单绑定同一个场次：

```powershell
python tools/native_campaign.py --name MATCH --resume --pid NEW_PID --creation-time CREATION_TIME --reattach-userdir PRIVATE_USERDIR --save-dir "PRIVATE_USERDIR/save games"
```

这一步只载入并核对回合末档、恢复参赛国 AI 覆盖、重采新进程的开局状态，不调用模型或推进。成功后去掉 `--reattach-userdir` 和 `--creation-time`，仍用新 PID 和同一私有保存目录执行 `--resume`。原进程的回合和订单记录保留；新进程的接续记录在场次 `session_epochs/before_NNN`。若载入的结果不明确，核对该目录中的回执，不再次载入。进行中的回合不适用；已结束的分段私人复议只用最后一段的正式存档。

[常规回合实机](../runs/api_completion_20261126/campaign_game_epoch/live_acceptance.json)：换进程重采时第 1090 师原路线仍在，第 2 回合正常结束，整场只出现原来的一个 Post。[分段私人复议实机](../runs/api_completion_20261126/private_campaign_game_epoch/live_acceptance.json)：首轮和次轮各包含两段，确切选择首轮最后一段末档，接续后原 Post 没有重发；那次移动有回执，但未观察到移动效果。两次验收使用本地固定回应，无外部模型或观众制品核验。

### 从独立主菜单载入指定本地存档

开发副本可从主菜单载入明确命名的普通本地存档。启动时指定独立 `-userdir`，不要加 `-continuelastsave`。对同一 PID 加载 `build.ps1 -FrontendPump` 构建的桥、`build-frontend.ps1` 构建的 `iron_frontend_v1.dll`，以及原有 control/clock 模块。启动绑定 JSON 包含 `Id`、`CreationTime`（Windows UTC FILETIME）和 `Userdir`。

```powershell
python tools/native_frontend.py --binding "runs/<NAME>/launch.json" --journal "runs/<NAME>/load" load-and-start IRON_sandbox_start.hoi4 --country ENG --date 1939.12.21.3
```

接口走原版单人菜单、本地文件列表、读档和开始回调。云端「继续游戏」不作为文件来源。开始前核对设置界面的存档名、日期和玩家身份，开始后独立读回实际当前国家与暂停时钟。游戏界面和文本存档使用一基小时；`1939.12.21.3` 对应原生回执 ISO 02:00。结果未知时保留 journal，核对现状再接续。完成后按上文运行 `native_session.py`，仅恢复本场参赛国 AI 覆盖。普通 `HOI4bin` 档加 `--save-format binary`；程序先核对文件头、再核对原版载入设置中的玩家与日期。铁人、压缩包和云端存档未在此入口开放。

加载 `build-session-exit.ps1` 构建的 `iron_session_exit_v1.dll` 后，可用同一入口退出到主菜单：将子命令换成 `save-and-exit --country ENG --date 1939.12.21.3`。程序先在绑定目录正常保存和核对检查点，再走原版返回菜单的确认流程。私有游戏设置为 `save_as_binary=yes` 时，同样加 `--save-format binary`；对局回合的共享存档解析仍需要文本格式。用新建的独立 userdir 做对局验收时，在启动该副本前核对其 `settings.txt` 含 `save_as_binary=no`；不用更改安装目录、Steam 设置或用户原目录。只有同一进程实读到主菜单才算返回成功；场景更换时取消的只读轮询可以继续观察，不重发退出。

同一入口用 `new-and-start GATHERING_STORM_NAME --country ENG --date 1936.1.1.12 --historical-ai off --difficulty veteran` 可从主菜单新建当前原版书签的普通对局。默认从书签面板选国；面板未列目标时用 `new-and-start BLITZKRIEG_NAME --country NEP --date 1939.8.14.12 --map-country`，走原版「其他国家」地图，核对目标标签、可选陆地省份和书签日期。若已在匹配的选国面板或未指定国家的地图，可加 `--from-picker` 接续，不重发书签。

省略设置保持当前原版默认；显式设置会在开局后再次从游戏配置读回。加 `--rule RULE_ALLOW_MILITARY_ACCESS=RULE_OPTION_SAME_IDEOLOGY` 可选择原版自定义规则；键与选项用 `custom-rules --key RULE_ALLOW_MILITARY_ACCESS` 查询正常设置或已开局的实际目录。

### 《蒂罗尔的两面旗》新桌：七日实录完成（2026-11-10）

本机场次为 `tyrol_new_table_20261110`，交接记录在 `runs/tyrol_new_table_20261110/录制接续点.json`。本次关游戏前已录到公开原话 **P19**，五国已选定：克莱德／瑞士、千问／意大利、DeepSeek／德国、基米／奥地利、GPT／法国。保留旧讲课片头和本桌 19 段原话，不再抽国或重做开场。

本桌已完成 **7 回合、168 游戏小时**，从 1936 年 9 月 4 日 22 时录到 **9 月 11 日 22 时**。终局仍为 671 奥控、6673 意控。原生检查点、原话和回执在 `runs/campaigns/tyrol_new_table_20261110/`，终局存档路径在本桌接续点里。起始档 `IRON_tyrol_new_table_20261110_start.hoi4` 只用于还原开场；上一桌的 9 月 5 日存档不属于本桌。

第 1 天保留中欧总览；从第 2 天起使用省份 671、高度 90 的山口近景，原生隐藏 HUD 并锁定镜头，全程未使用鼠标或快捷键。5 段正式录制原片的起止时间见 `runs/tyrol_new_table_20261110/recordings_inventory.json`，其中也保留了格式校验中断前的素材。开场约 10 秒净地图另存，不计入游戏推进。

智谱娘与五位玩家已生成 **13 段本桌公开收尾原话**，逐字稿、公开引用和配音清单在 `exports/tyrol_new_table_20261110/公开总结大会/`。只使用本桌公开台词与终局控制权；本桌的配音、正片剪辑及赛后全知采访／解说尚未制作。

## 开始与恢复

节目桥段由用户与 Codex 共同策划，GLM 饰演智谱娘，负责现场主持。五国录制配置在新建对局时，把两份导演技能里关于人物关系和对白的选段存入本局配置。桌边主持会读到这份备课材料；使用该配置制作片头、公开总结大会时，也会交给智谱娘。旧对局沿用其冻结的配置。技能来源见 [第三方说明](../NOTICE.md)。

商定的公开桥段可填到场景配置，例如 `"public_host_cues": {"1": "听完各方第一轮公开发言，若有人请另一位出面，给被点名的人一个当面回答的机会。"}`。键是回合号。主持从玩家当轮已说过的话里挑话头并给出来源，现场没有对应材料时可跳过。场景里的私有国家目标另行发给各自的玩家。

首场《蒂罗尔的两面旗》使用 `configs/campaign.tyrol.json`。它沿用五国录制配置，起点为 1936.9.4.22 的备份存档，奥意已交战，671 号省由奥地利控制、6673 号省由意大利控制。开始前会核对这四项条件。每国收到同一张开局地图的文字说明和自己的目标，七个游戏日后按实际控制色收场，中间允许提前复议。使用新的对局名称，录制命令中的 `--config` 指向该文件。

新的五国录制配置让大狐狸在第一轮公开发言之后插话。她可以拿公开原话故意拱火，第二轮各国可以当场回应或略过。观察席的“桌边主持”可查看这段发言。“观众解说”在赛后生成，智谱娘结合本轮意图、密令、执行结果和地图给观众讲解。点开“观众密档”可阅读，解说不进入玩家上下文。裁判使用独立的规则审核请求。

先按 [原生 API](NATIVE_API.md) 构建并加载核心、clock、control、diplomacy-v2、air-navy-v2。游戏应暂停，当前玩家须包含在参赛国中，参赛国原版 AI 已关闭。只支持已验收的 Windows 游戏版本。

```powershell
python tools/native_campaign.py --name native_show --pid YOUR_PID --save-dir "YOUR_SAVE_DIRECTORY" --prompt-key --provider-check
# 继续未完成对局，复用原配置及已保存模型响应
python tools/native_campaign.py --name native_show --pid YOUR_PID --save-dir "YOUR_SAVE_DIRECTORY" --resume --prompt-key
```

密钥可隐蔽输入，也可预先设置模型配置中的环境变量。Windows 运行入口会读取当前用户持久环境变量，已有进程无需重启桌面应用即可使用新保存的令牌。每国、裁判和解说的模型覆盖配置沿用 `campaign.py` 的配置格式。默认 `configs/campaign.native.example.json` 为 GER、FRA、ITA、AUS、SWI 五国，五回合，每国至多两个动作。

新对局使用事件触发的自适应时间：和平720小时（约30天）、战争24小时、关键事件6小时。720小时是上层共同预算，原生桥仍分成至多6小时的小段推进并检查事件；宣战、控制权变化或待处理事件会提前返回观察/决策，不会无条件跳过整月。已冻结的旧对局保留原来的时间配置。

`show.quiet_interludes=true` 时，若没有新增公开局势事件，第二轮公开互动可用简短的关心、调侃或回怼表现角色关系；仍先回应有意义的提议。没有公开事件不等于没有战斗。这复用原有讨论调用，不增加额外聊天轮次，不向其他国家公开私信/密封命令，也不强制为了节目效果改变策略。

正式录制配置为 `configs/campaign.recording50.json`：50回合，五国分别使用 `model.cast.gpt/claude/gemini/deepseek/qwen.json`，GLM承担公开主持、裁判和赛后导演。各配置只保存环境变量名；连通性结果不能替代完整对局验收。

使用该配置**新开录制局**时，战争期可在密封决定顶层填写 `review_after_hours`，选择 24、48 或 72 小时后再次决策。所有国家共用最早的选择，省略按 24 小时，公开局势变化及待处理事件仍可提前中断。和平预算 720 小时、关键事件预算 6 小时。每国最多可看到 8 条合格的相邻移动候选，每轮仍只准提交 2 个动作。原生通用示例及旧局按自己的冻结配置运行。

新录制局按实际请求的玩家模型选择固定 UTF-8 正文字节预算。依据前八回合 226 份请求的正文大小和服务商输入 token 数，GPT、Claude、Gemini、DeepSeek 的上限分别为 1,480,000、1,130,000、1,420,000、1,600,000 字节，其他型号回退到 1,100,000 字节。换算用于估计，运行时只统计正文的 UTF-8 长度。

千问超过 600,000 字节先移除最老的可选私有记忆，当前动作候选、私信和承诺可以使用余量，到 735,000 字节封顶。按本场千问的输入比例，两道线约为 183k 和 224k 输入 token，输出上限另设为 8192。其他玩家到各自上限才做这一步。谈话仍使用短指南，意图和决策保留完整知识，未到期承诺单独提供。精简后必要材料仍超上限时，系统在付费调用前报告字节数。

千问录制默认使用 medium，输出上限 8192。已有录制局如需只切换瑞士模型，在原录制恢复命令后追加 `--switch-country-model SWI configs/model.cast.qwen.json`。切换随下一次恢复记入模型台账。

`--turns 1` 表示先完成整个对局中的第一回合；随后 `--resume` 继续剩余回合，不重做已完成回合。配置、身份和模型请求被冻结。游戏重启或执行记录未确认时停止，不能换新请求 ID 重发命令。

若原生时钟已结束，但写 `native_turns/turn_NNN/result.json` 前中断，保持原进程暂停在原日期后用相同 `--resume`。系统根据原日志完成剩余效果读回、恢复控制国和存档核对；已确认的保存不会重发，结果未知的保存或命令继续停在原请求。单独执行 `native_turn.py` 的调试局可对原输出目录使用 `--execute --resume-clock`。

## 观察与能力

原生只读内存采集当前州/省控制权，原生接口读取师、联队、特遣队和参赛国交战关系。所有观察在同一暂停日期冻结；日期、进程身份和构建版本都必须匹配。静态邻接与不可通行地形复用已有地图模块。

候选是完整的 `{id,type,args}`，模型原样选择，软件再次校验归属、观察哈希和参数，裁判审核密封请求哈希，执行前再检查实际状态。动作按已加载能力和本轮具体候选开放；旧普通移动入口保持邻接候选，新战略机动及海空地区建议以各自依据和实际引擎读回判断，不把命令分配当成抵达或战果，不把未采集的经济数据解释为零。

聊天只路由规定字段，附加注释保留在原始响应中，不会执行为动作。逐字承诺引用和最多三条承诺的提取错误，允许一次有具体错误反馈的标注修复，每回合至多两次；发言正文不得改变，期限/对象/条件不得改写，不重新采样游戏决定。

默认示例启用 `compact_native_context`：完整审计记录不变，提示中删除重复承诺的来源路径及历史聊天重复标注，保留原话、承诺条件/期限、当前候选和本国实际结果。已有冻结对局保持原提示格式，恢复时不会因压缩设置重付模型调用费用。

## 结果与视频素材

打开 `runs/campaigns/NAME/index.html`。每回合导出 HTML、SRT、CSV、JSONL、旁白和镜头素材；私密意图是事前摘要，不是隐藏思维链。解说只对观众可见，不进入玩家下一回合上下文。

新建原生对局默认 `audience_timing: "postmatch"`：赛中保留两轮公开讨论、私聊、密封决策、裁判审核和公开主持；观众专属采访及全知导演点评延后生成，不阻塞下一回合。需要原有同步生成行为时可设为 `"inline"`。已有冻结对局未记录该字段时继续沿用原行为，不更改历史配置。

赛后可在没有游戏进程的情况下补齐已完成回合：

```powershell
python tools/native_campaign.py --name native_show --postmatch --prompt-key
# 也可只补齐前五个已完成回合
python tools/native_campaign.py --name native_show --postmatch --turns 5 --prompt-key
```

该入口复用各回合当时的观察、人设、密封决定及已记录的模型切换，不读取之后的局势给采访对象。公开主持原文保留，采访不回写玩家观察、记忆或命令。新增模型调用仍记录实际 token 用量；失败后重跑复用已成功的调用。补齐后的观众素材另存 `episodes_postmatch/turn_NNN/`，原 `episodes/` 导出包保留。此步骤需要可用的模型接口，会产生模型调用费用；不会合成语音或启动剪辑软件。

`manifest.json` 记录每轮开始/结束时间、模型和原生阶段耗时、实际 token 用量。`native_requests/` 与 `native_turns/` 保留意图、回执和效果；移动路径与实际抵达分开标记。完整原文、密封决定、原生存档均留在本机，不上传 GitHub。

```powershell
python tools/verify_native_campaign.py --name native_show
```

离线核验覆盖同步讨论与私信边界、25 份密封请求及裁判哈希、执行计划、原生回执、累计小时、存档哈希和回看素材。实局结果见 [五回合验收](NATIVE_CAMPAIGN_VALIDATION.md)。

## 新场显式启用国家经营

`native_country_management: true` 采集本国经营投影；`enable_management_actions: true` 额外采集原生槽／生产线／法律身份，并将 `management_proposals` 中通过本轮引擎 build 的提议封为候选。经营动作在原密封决定、裁判及 `NativeTurn` 路径执行，默认关闭，旧场次不会自动升级。每国最多24项提议，实际选择仍受每轮动作数量及同对象冲突检查约束。

阅读建议使用 `show.native_projection_version: "iron.native-brief.v5"`，摘要仅提供经营问题与查询索引；完整科技／国策目录、建设队列、生产及法律明细在本人冻结查询中展开。静态定义不是合法动作；提议覆盖显式标为子集，尚不支持玩家任意新提案的动态再规划。格式、权限与验收见[国家经营接口](../native/iron_bridge/COUNTRY_MANAGEMENT.md)。已冻结场次的配置与缓存保持原样。

## 新场显式启用顾问任免

`native_advisors: true` 配合 `show.native_projection_version: "iron.native-brief.v6"`，使用独立正式9模块，不依赖经营动作开关。当前冻结采集army_chief；玩家查 `native_advisor_candidates/native_advisor_roles`，只提议 `advisor.change {role,old,new}`。软件原生报价、build-only后新增候选，再密封执行，不由模型估算费用。

完整PP、一次性CP、signed分配与上限截断分别验收，同批共享PP/CP的动作冲突拒绝。未采集role或未支持脚本/资源相关traits返回具体原因。未知Post停在原请求；clock恢复不重放。模块、历史反证与真实覆盖见[顾问正式9](../native/iron_bridge/ADVISORS_V9.md)。

`native_diplomacy_send` 与 `native_diplomacy_reply` 是独立的场次 opt-in；不会由旧 `native_diplomacy_requests` 推导。二者采用 v6 提议／修订观察／精确密封流程，并冻结当前进程身份。发送的兼容结果是 `submitted` 而非 `applied`，只允许在本 DLL 提交记录已核对后继续时钟；投递和对方决定仍未知。中断接续只补剩余时钟，不重新发送。底层字段与结果语义见 [PLAYER_PROPOSALS](../native/iron_bridge/PLAYER_PROPOSALS.md#explicit-player-send-and-reply-v5-backend)。

## 现役师更换编制（1.19.5.0）

加载 `build-division-template-assignment-v1.ps1` 生成的原生模块，显式开启 `native_division_template_assignment: true`。查询 `native_division_assignment_units` 和 `native_division_assignment_templates`，提议 `division.template.assign {unit_handles,template_handle}`。选择的师必须现役且属于当前玩家，目标必须是本国已有模板；按同一批正规命令为一支或多支师换用目标。

正常命令当刻独立核对各师的主模板关联，原模板本身不被编辑。存档和推进可核对持续采用；装备、人力和训练按原版重新计算。

## 陆军限时指挥能力（1.19.5.0）

加载 `build-army-command-ability-v6.ps1` 构建的 `iron_army_command_ability_v6.dll`，显式开启 `native_army_command_ability: true`。从 `native_army_command_ability_armies` 选有将领的普通军队，从 `native_army_command_ability_catalog` 选原版技能键，提议 `army.command_ability.activate {group_handle,ability}`。目录是原版定义；是否可用和实际指挥点由当前将领、部队和国家的原版报价决定。

一次性扣点的限时技能走原版将领命令。核实指挥点变动后，在 `native_army_active_abilities` 查看已生效的将领、起始时间和剩余小时。当前不开放集团军批量施放、取消持续型技能或长期占用指挥点的开关。

## 后撤线（1.19.5.0）

在独立开发进程加载 `build-army-fallback-v1.ps1` 构建的 `iron_army_fallback_v1.dll`，开启 `native_army_fallback: true`。查 `native_fallback_candidates` 和 `native_fallback_plans`，按地图顺序指定相邻的本国控制陆地省份。查询模块的 `neighbors TAG date_raw province_id` 可确认某省的本国控制陆地邻省。

- `army.plan.fallback.create {group_handle,province_ids,unit_handles}`：画一条新线。可同时分配当前候选师，也可用空 `unit_handles` 只画线。
- `army.plan.fallback.replace_group {group_handle,old_root_ids,province_ids,unit_handles}`：用一条新线替换该军队的所有旧后撤线。只有候选标记 `may_replace_all_lines` 为真且传入全部旧根 ID 时才可提交。提交后读回新的根 ID。
- `army.plan.fallback.delete {group_handle,order_id}`：取消指定根及其线段，不撤销其他订单。

回执核对新的根、原版划分的线段和所分配的师。该回执只证明后撤线变更；部队是否真正移动由部队位置另证。

## 两栖登陆计划（1.19.5.0）

在独立游戏加载 `build-army-amphibious-v1.ps1` 构建的 `iron_army_amphibious_v1.dll`，显式启用 `native_army_amphibious: true`。查 `native_amphibious_candidates` 选择本军师与原版认可的出发港，提议 `army.plan.amphibious.create {group_handle,source_port_id,unit_handles}`。独立读回新计划 ID 后，用该 ID 执行其余动作。

- `army.plan.amphibious.source.set {group_handle,order_id,source_port_id}` 换起点。
- 查 `native_amphibious_targets`，用 `army.plan.amphibious.target.add {group_handle,order_id,target_province_id}` 增加一个落点；同字段的 `army.plan.amphibious.target.remove` 撤掉已选落点。后续目标依照当前路线重新列出。
- `army.plan.amphibious.execution.set {group_handle,order_id,enabled}` 启停原版执行开关。先停止再编辑，或用 `army.plan.amphibious.delete {group_handle,order_id}` 精确撤销。

`native_amphibious_plans` 显示已登记的师、港口与落点。提供同小时正常保存时，还可显示与该计划匹配的航线记录、运输船需求和已登记的运输对象。运输对象需同时对应同一支师与计划目标。

要看出航条件，另加载 `build-army-amphibious-readiness-v1.ps1` 构建的模块，开启 `native_army_amphibious_readiness: true`，查 `native_amphibious_readiness`。该集合分开显示原版已准备／所需游戏小时、预留／需要的运输船、选定师到港状态、海区门和原版总判定。启用执行开关不等于满足这些条件，也不表示已经出航或登陆。

## 空降计划（开发线，1.19.5.0）

用 `build-army-paradrop-v1.ps1` 构建 `iron_army_paradrop_v1.dll`，在独立开发进程加载并显式开启 `native_army_paradrop: true`。查询 `native_paradrop_candidates` 选择本国普通军队、该部队的伞兵师与原版起飞机场省份。

- `army.plan.paradrop.create {group_handle,source_province_id,unit_handles}` 在起点新建计划。读回后再使用新计划 ID。
- `army.plan.paradrop.target.set {group_handle,order_id,target_province_id}` 对同一未启动计划设定原版认可的目标省，填 0 清除目标。
- `army.plan.paradrop.delete {group_handle,order_id}` 取消同一未启动计划，不会按所选师批量撤销其他路线。
- 新构建的模块另提供 `army.plan.paradrop.execution.set {group_handle,order_id,enabled}`，只开关所选完整计划的原版执行状态。旧模块仍可查询和编辑计划，不显示此动作。

查询 `native_paradrop_readiness` 区分「有可选伞兵但原版未提供起点」和可展开起点。实机已验证英国现役第 74 师可选，但原档没有英国运输机与可选起点，尚未发送空降写令。执行开关已编译，未实机提交；打开开关不等于起飞、落地或夺取目标。

## 海空策略与同日联队库存验收

显式启用 `native_air_operations=true`（时段）、`native_navy_operations=true`（自动补充／非即时维修策略）、`native_air_lifecycle=true`（同库联队拆并）。加载对应正式 air5／navy6b／airlife2 新 DLL；不覆盖进程内已加载的实验 DLL。默认场次不调用新增模块。

联队拆并需要显式 matching-save：capture 复用这一次解析，私存本国完整航空与 `production.equipments` 基线，模型只看到冻结句柄、数量、规则和不含 stock 的证据引用。NativeTurn 要提供 `save_dir`。Post 后先独立读取，再暂停同日正常保存一次，核对所选型号／人数与整库存守恒；通过后才推进 clock。库存不一致或副作用结果 unknown 时停在原请求，不重发。推进后允许正常生产和补充改变库存，只继续核同一实例、成员和规则。

查询 `native_air_operations`、`native_air_lifecycle`、`native_navy_operations`，提议字段见[玩家目标协议](../native/iron_bridge/PLAYER_PROPOSALS.md#explicit-seaair-policy-and-wing-lifecycle-targets)。`stock_save_verified` 只来自同日真实 save 解析，不由 queue 或 count 字段推导。

开启 `native_air_merge_experience: true`（同时开启 `native_air_lifecycle`），并加载带 `native_air_merge_experience_v1` 的 1.19.5.0 空军模块。查 `native_air_lifecycle` 中的 `stock_merge`，用 `air.wings.consolidate {wing_handles}` 整并两支同一地面机场、同库的非空联队；第一支保留，总架数必须不超过原版容量。同小时正常存档按两队飞机数加权核对经验，并核对型号、总机数、人力和库存。已有同经验合并不需要新增开关。

### 空军转场后分配任务

此流程已在 1.19.5.0 的独立实机验证：意大利一支 80 架战斗机的联队从拉齐奥转往西西里，确认落地后分配意大利空域 23，再启用制空。三条指令各一次，末档读取同一联队、目标机场、空域和任务开关。

启用 `native_air_transfer=true` 的新冻结回合，查询 `native_air_transfer`（联队、当前机场和转场目的地）及 `native_air_transfer_bases`（本国可用机场）。联队的 `ground_orders_ready` 表示新冻结已确认到达本国机场；具体动作仍需原版资格检查。先用 `air.base.transfer {wing_handle,target_state_id}` 正常转场。任务和空域动作必须等同一联队抵达、仍有飞机，且新冻结的同小时存档确认它停在本国可用机场；在途的提交回执不是到达证据。

Steam **1.19.5.0** 用 `build-air-operations-v6.ps1` 构建当前原生模块时，`native_air_transfer_bases` 还显示原版机场容量、计入面板的在驻飞机合计、本国已在途架数及当前余位。伪装成其他国家的请求不能读取。转场提案显示加入所选联队后预计超额多少；这是拥挤风险，不是禁令，提交仍由原版资格判断。预计负载不包括尚未到达的其他国家联队，也不承诺抵达时其他联队的数量没变。

到达后先提议 `air.region {wing_id,target_region}`，下一次冻结后再提议 `air.mission {wing_id,mission_bit,enabled}`。常用原版位 1 为制空、2 为近距支援、4 为拦截。系统在构造和提交前重新核对该联队及机场，拒绝同一批次对同一联队既转场又下任务，或同时改空域与任务。读回确认的是原版任务开关和地区登记，不是航程、真实出击或制空结果。未启用转场查询的旧场次保留原海空入口。

**可达空域**：以 `build-air-navy.ps1 -RegionCoverage` 构建并加载 `iron_air_region_coverage_v1.dll`，配合同日正常存档及 `native_country_systems: true`。例如 `native_information_queries: {"ITA":{"air_region_wings":[106]}}`；冻结查询 `{"collection":"native_air_region_coverage","ids":[106]}` 列出该联队从当前基地可达的空域及每区覆盖省份数。已查询联队的默认建议优先用原版目录；显式提案对目录外目标先拒绝，保留原版命令在构造和提交时的检查。演习等原版阻挡或不支持的基地会显示状态，不给可达建议。覆盖数不是任务效率，分配空域不会自动启用作战任务。

### 按需读取本国军情和补给

可选 `native_information_queries={TAG:{tactics:true,railway_provinces:[IDs],supply_provinces:[IDs],supply_hubs:[IDs],supply_availability:[IDs],equipment_model_handles:[完整句柄],equipment_divisions:[师ID],air_regions:[IDs],land_contact_provinces:[IDs]}}`，每个目标列表至多 16 项；需同时 `native_country_systems=true` 和同小时正常文本档。所有目标先验证；tactics 目录可在同一冻结日期复用。只采当前玩家可读取的相应国家范围，缺省不产生额外调用。

查当前本国控制范围的实体铁路网，设 `native_information_queries: {"GER":{"railway_network":true}}`，并加载 `build-own-railway-topology-v1.ps1` 构建的模块。冻结查询 `{"collection":"logistics_railway_network","province_id":375,"limit":20}` 可按任一端点筛选；省略 `province_id` 可分页取全部。本国两端的已铺等级和独立同小时存档完全一致才给出该图；不包含跨境铁路、容量、流量或利用率。[接口与实机证据](../native/iron_bridge/OWN_RAILWAY_TOPOLOGY_V1.md)

例如 `native_information_queries: {"ENG":{"air_regions":[21]}}`。意图和决策简报给出该区当前友侧份额；冻结查询用 `{"collection":"native_air_superiority","ids":[21]}` 获取双方汇总值与分母。口径与原版空域提示一致：友侧（含盟友）的有效空中力量除以双方合计，不是飞机数；两侧合计为零时份额为 `null`。没有逐国、逐联队敌情。

**实际出击与空战结果（1.19.5.0）**：用 `build-air-combat-report-v1.ps1` 构建并加载 `iron_air_combat_report_v1.dll`，启用 `native_country_systems: true`，配置 `native_information_queries: {"GER":{"air_combat_regions":[21]}}` 并提供同小时正常存档。查询 `{"collection":"native_air_combat_reports","ids":[21]}` 读取原版「天、月、年」图表的 24 项累计（按各自保存的统计桶合计，不把三组相加），以及正常存档中该区最近一批本国出击记录。友敌两侧是原版在当前玩家视角展示的汇总，不公开外军联队；出击条目所列是编队记录架数，不是架次。没有图表记录时是 `no_history`，不是零损失。

**本国联队的当前任务效率**：用 `build-air-navy.ps1 -Telemetry` 构建并加载 `iron_air_telemetry_v1.dll`。在同日已确认的正常存档上启用 `native_country_systems: true`，例如 `native_information_queries: {"ITA":{"air_wings":[101,104]}}`。用 `{"collection":"native_air_telemetry","ids":[104]}` 按联队编号查询原版当前计算的效率百分比和有效飞机数。限本国陆基区域任务；无任务、演习、转场或不满足原版条件时保留原因，读数为 `null`。有效飞机数是原版按当前条件算出的任务规模，不是已出击架数。旧 `air` 冻结集合只报告明确标记的上次存档计算值；无可归属任务时不显示缓存。

`equipment_divisions: [81,84]` 请求本国现役师的装备缺编。查询 `{"collection":"native_division_equipment","ids":[81]}` 可取得按装备类别的现有数量、当前编制需求及缺口；现有数量逐型号与同日存档核对，需求取原版当前编制面板。它和 `equipment_model_handles` 的产线需求不是同一指标。没有确认是本国现役师，或现有数量无法与同日档核对时，不显示缺编数值。

`supply_availability: [2038]` 查询 `logistics_native_supply_availability`：取本国受控省份的原版「省份剩余补给」，含当前视角允许的盟友贡献，只给汇总。它不是师补给率，也不是 `supply_provinces` 的本国来源列表。`supply_hubs: [385,1269]` 查询 `logistics_native_supply_hubs`：取原版中心／港口的首都连接供给及并列铁路、河流、海运瓶颈。没有中心时 `hub:null`，中心断开时连接和瓶颈数值为 `null`。两者均可按省 ID 查询。同日重载后实时分配可由引擎重算，冻结读数绑定当次观察，不沿用上次缓存。

采集上述两项前，在独立游戏加载由 `native/iron_bridge/build-supply-flow-v1.ps1 -ProvinceAvailability` 和 `-HubQuery` 分别构建的 `iron_supply_availability_v1.dll`、`iron_supply_hub_v1.dll`；只请求其中一项时只需该模块。旧 `iron_supply_flow_v1.dll` 已有用法不变。

`land_contact_provinces: [1130,12723]` 查询 `native_visible_land_contacts`。只统计当前玩家迷雾内、原版计数器已识别、与该国实际交战的可见陆师下限；不返回敌方身份、编制、战力或隐藏兵数。没有确认的接触时下限为 `null`，不代表清空。`last_confirmed` 可保留同一国家、同一省此前确认的下限和日期，不代表当前仍在原处。采集前加载 `native/iron_bridge/build-visible-contacts-v1.ps1` 生成的 `iron_visible_contacts_v1.dll`。迷雾关闭或缓存属于另一视角时拒绝采集。

### 飞行员演习

以 `build-air-navy.ps1 -Training` 构建并加载 `iron_air_training_v1.dll`，开启 `native_air_training: true` 并提供同日存档。查询 `native_air_training` 后用 `air.training.set {wing_handle,mode}`：`continuous` 持续演习，`until_trained` 练满自动停止，`stop` 停掉当前演习。开启任一演习都会清掉该联队的旧任务，提案列出将清掉的任务掩码；停止演习不会恢复旧任务。

只接受有飞机且未转场的当前本国陆基联队；原版经验已到上限时不会接受自动训练。动作单独冻结，不和其他空军操作混提。正常队列回执只说明入队；同小时原生及存档另核本国联队和实际任务模式，下一小时读回复核设置。

### 空军联队补充设置

Steam 1.19.5.0：用 `build-air-navy.ps1 -Reinforcement` 构建并加载 `iron_air_reinforcement_v1.dll`，开启 `native_air_reinforcement: true` 并提供同小时正常存档。查询 `native_air_reinforcement`，选本国联队的 `wing_handle` 和不同于当前值的选项。

- `air.reinforcement.priority.set {wing_handle,priority}`：`low` 低、`medium` 中、`high` 高，调整该联队的补充顺序。
- `air.reinforcement.preference.set {wing_handle,preference}`：`outdated_only` 只用过时机型、`any` 任意可用机型、`current_only` 只用现役设计、`same_models` 只用该联队已有的机型。

在一个冻结批次中只提一项空军操作。原版资格通过后走正常队列，同小时正常存档独立核对只改变目标联队的所选设置。这两个入口不是机场或全国优先级，也不代表飞机已经补入。

### 战略轰炸优先目标

Steam 1.19.5.0：用 `build-air-bombing-priorities-v2.ps1` 构建并加载 `iron_air_bombing_priorities_v2.dll`。原版已启用该功能时，开启 `native_air_bombing_priorities: true` 并提供同小时正常存档。查询同名集合，根据本国联队的 `categories` 选择 `category_id`，提议 `air.bombing_priority.set {wing_handle,category_id,enabled}`。

同一原版分类可能包括多个建筑定义，查询显示 `enabled`、`disabled` 或 `mixed`；设为真或假只改变需要切换的定义。一批只提一项空军操作。普通命令回执区分实际入队数量和效果，后者由同小时正常存档和下一小时读回核实。这个设置不改变已有任务、目的地或飞机数，也不等于出击或命中。要启用任务本身，用已落地联队的普通 `air.mission {wing_id,mission_bit:8,enabled:true}`；原版资格和空域要求仍适用。

### 普通海军编组

Steam 1.19.5.0：用 `build-navy-organization-v6.ps1` 构建并加载 `iron_navy_organization_v6.dll`，开启 `native_navy_organization: true`，提供同小时正常存档。查询同名集合查看本国舰队和各自可选的特遣舰队。

- `navy.fleet.reassign {source_fleet_handle,destination_fleet_handle,task_force_handles}`：把选中的特遣舰队调入另一支现有舰队。只选 `accepts_task_forces: true` 的目的地；原版执行会拒绝预备舰队作目的地。
- `navy.fleet.create {source_fleet_handle,task_force_handles}`：在来源的海军战区内，用所选特遣舰队新建舰队；实际新编号从命令后的独立读回取得。

两项各在一个冻结海军批次执行。它们改变特遣舰队归属，舰只仍随原特遣舰队，不是逐舰转移、航行或抵达命令。

### 海军接战规则与立即维修

启用 `native_navy_engagement: true`（默认关闭），加载 `build-navy-operations-v6b.ps1 -Engagement` 构建的 `iron_navy_engagement_v2.dll`，并提供同日存档。查询 `native_navy_engagement`，从本国特遣舰队的 `selectable_rules` 选择，提议 `navy.engagement.set {task_force_handle,rule:1}`。0 不接战、1 低风险、2 中风险、3 高风险、4 总是接战。分离维修和正在执行立即维修的特遣队不能改；原版任务还可限制最低档。核验同一特遣队的规则，不等于已接战，也不改变任务或成员。

启用 `native_navy_repair_order: true`（默认关闭），加载 `build-navy-operations-v6b.ps1 -RepairOrder` 构建的 `iron_navy_repair_order_v2.dll`，并提供同日存档。查询 `native_navy_repair_order`，提议 `navy.repair.order {task_force_handle,command:"start"}` 或 `"cancel"`。

- **开始**：只处理有维修需求、无现有移动路径的本国独立特遣队，按原版选择临近维修港。先确认维修订单、实际目的港和同日存档，不把订单当成到港或已修好。
- **取消**：只处理该特遣队现行整队立即维修订单。若仍有舰艇需要维修，原版会把该队自动维修策略设为 0；冻结候选会提示。取消后即时按原生状态和港口读回，即使内部覆盖字节尚未清除。

需要指定不同军港时，另启用 `native_navy_repair_port: true`，加载 `build-navy-operations-v6b.ps1 -RepairOrderPort` 的 `iron_navy_repair_port_v2.dll`。查询同名集合，提议 `navy.repair.order.start_at_port {task_force_handle,port_province}`。本国受损、未分配任务的独立特遣队可以有现行航线；原版检查目标是否为当前本国控制的可达维修港。接受时保留旧航线，推进后才改道，不保证一小时内离开、到港或修完。

单舰需要分离维修时，启用 `native_navy_ship_repair: true`，加载 `build-navy-operations-v6b.ps1 -ShipRepair` 构建的 `iron_navy_ship_repair_v2.dll`，并提供同日存档。查询 `native_navy_ship_repair`，从候选提议 `navy.ship.repair.detach {task_force_handle,ship_handle}`。原版只分离所选受损舰，不拆空父队；返回原父队、新子队与实际目的港。核对原生／存档的舰艇归属及当刻船体强度，继续跟踪同一子队，不把分离视为修毕或返队。

在本国控制的港口，启用 `native_navy_dock_queue: true` 并加载 `build-navy-operations-v6b.ps1 -DockQueue` 的 `iron_navy_dock_queue_v2.dll`。提供同日存档并查询同名集合，用 `navy.ship.repair.queue.set {task_force_handle,ship_handle,enabled}` 把整队维修中的指定舰加入或撤出实际船坞队列。撤舰会把该队自动维修策略设为 0；只有同队另有舰在该队列时才允许撤舰。该入口不处理分离子队或最后一艘待修舰。核验的是队列成员，不是已完成维修。

要撤下手动整队维修的最后一舰，另启用 `native_navy_dock_last: true`，加载 `build-navy-operations-v6b.ps1 -DockQueueLast` 构建的 `iron_navy_dock_queue_v5.dll`，并从 `native_navy_dock_last` 提议 `navy.ship.repair.queue.remove_last {task_force_handle,ship_handle}`。原版同时结束该队的维修指令，舰艇仍留在原队，损伤不消失。实机同日存档与推进后均读回原队、在港、无维修目标。原版下一小时清除旧手动标记，不能仅依赖它追踪状态。单舰分离维修的自然返队也已实测：舰 165 在 66 小时后满强度，返回原队，临时子队注销。

受损舰需要提前返队时，启用 `native_navy_dock_return: true`，加载 `build-navy-operations-v6b.ps1 -DockReturn` 生成的 `iron_navy_dock_return_v2.dll`。查询同名集合，再提议 `navy.ship.repair.dock.return {task_force_handle,ship_handle}`；`task_force_handle` 指同港的单舰维修子队，父队须停在同一自控港且无现行路线或任务。原版撤出维修队列并把父队自动维修档设为 0；不恢复舰体强度。先核对同日维修终止，再在推进后核对舰艇回到原父队、子队注销。

接战、定位维修港或维修订单会核对本国特遣舰队清单和范围外状态，与同国其他海军动作分开冻结执行。

### 海军特遣舰队航线

启用 `native_navy_movement: true`（默认关闭），加载 `build-navy-operations-v6b.ps1 -Movement` 构建的 `iron_navy_movement_v3.dll` 并提供同日存档。查询 `native_navy_movement` 取得本国单支特遣舰队的位置与原版航线，再提议 `navy.task_force.route {task_force_handle,mode,destination_province_id}`。

- `replace` 设置或替换航线，可选原航线上某一点缩短航线。
- `append` 在现有航线上追加新航点；旧航点拒绝，因为原版对它会截短既有路线。
- `stop` 取消现有航线，`destination_province_id` 须为 `null`，不取消舰队任务。

分离或处于维修状态的队伍不在此动作范围。所有新目的地由原版门禁判断，Post 后先对照同日原生／完整存档路径，推进后再读实际位置和剩余航线。入队不等于到达。

在 **1.19.5.0**，追加使用原版 `CNavalMoveCommand`，从现有航线末点计算新航段并保留整条旧路线。暂停时正常构造和实际提交回执各给出 `route_preview`；需要旧路径、任务及位置仍匹配，目标在现有路线中或原版不允许航行时拒绝。新版停泊任务前往非港口会被原版清除，先显式改任务再设线。取消只清除明确绑定的旧航线；原有巡逻任务可以在推进后生成另一条。旧版入口和合同不变。

**驶回母港**：从同小时的 `native_navy_home` 查母舰队当前母港，再将它作为 `navy.task_force.route` 的 `replace` 目的地。停任务的 `navy.mission`（`mission_type:0`）与实际返航分开：1.19.5.0 实机只下达任务 0 后，编队仍在海上；单独设原版航线到现有母港后，才看到同一编队实际进入拉斯佩齐亚。

### 普通海军演习

加载 `build-navy-exercise-v1.ps1` 构建的 `iron_navy_exercise_v1.dll`，启用 `native_navy_exercise: true` 并提供同日存档。查询 `native_navy_exercise` 选择可演习的己方特遣舰队，再提议 `navy.exercise.start {task_force_handle}`；已在进行的普通演习用 `navy.exercise.stop {task_force_handle}` 下达 Hold。1.19.5.0 可直接从己方军港的普通停泊状态开启，不用先提交临时待命。仍要求舰船健康、没有维修或既有航线、母编队未分配海区。正常存档核对同队和任务，不把启停当作经验增加、出航或返港。

### 补给节点盟友访问

启用 `native_supply_allies: true`（默认关闭），提供当前同日存档并加载用 `native/iron_bridge/supply_motorization_build_v2.ps1 -AlliedAccess` 构建的 `iron_supply_allies_v1.dll`。从私有 `native_supply_allies` 查本国实际控制的补给中心／港口键，提议 `supply.allies.set {node_key:[385,2],enabled:false}`，用 `true` 恢复允许。正常构造和 Post 后，分别读回节点状态和同日存档，再核对时钟推进后仍有效。状态只证明允许／禁止盟友供给，不代表某支部队已经取得或失去补给。对同一节点的盟友访问和机动化提议须分开冻结执行。

### 运输、装备及军队机动化设置

每项单独启用（默认关闭），需当前同日存档。本国查询给出精确候选；只有正常 Post、即时原生读回和同日原版存档吻合，才进入原钟的推进及留存核验。

| 配置和冻结查询名 | 玩家提议 | 构建入口（目录 `native/iron_bridge`） |
| --- | --- | --- |
| `native_supply_transport_priority` | `supply.transport.priority.set {priority:2}`：全国补给卡车库存的补充优先级 | `supply_motorization_build_v2.ps1 -TransportPriority` |
| `native_country_equipment_priorities` | `equipment.priority.set {setting:"upgrades",priority:2}`：`reinforcement` 补充或 `upgrades` 升级，两项独立 | `supply_motorization_build_v2.ps1 -EquipmentPriority` |
| `native_land_equipment_priorities` | `land.equipment.priority.set {setting:"theater",handle,priority:2}`：`theater` 陆军战区或 `recruitment` 征募项目，须用对应对象的完整句柄 | `supply_motorization_build_v2.ps1 -LandEquipmentPriority` |
| `native_army_motorization` | `army.motorization.set {group_handle,level:2}`：本国军队／集团军。选集团军时同步设置冻结列表所列直属军队 | `build-army-motorization-v1.ps1` |

优先级的 0/1/2 为低／中／高，机动化的 0/1/2 为原版三个档位。命令核验设置本身，不把库存、卡车缓冲、路线容量、部队补给改善或装备流入视作已证结果。铁路节点的火车优先级不是全国卡车补充设置。

## 扩展生产17

场景显式`native_production_extended:true`，默认关闭，保留旧8路径。`enable_management_actions:true`允许17提议写入；hold-only仍无需新增写前提。完整读数经冻结query，不用摘要预览充当全集；同一生产batch只允许一个生命周期动作。实际clone三phase入口、最新存档缓存接续与no-retry恢复见[17玩家链](../native/iron_bridge/PRODUCTION17_PLAYER.md)。

## Active no-MIO舰线

`native_production_active_naval`是独立default-off开关，需要enabled-management既有三模块及19 build2。完整冻结读数、目标提议、即时真实work损失/queue/PP、同实例clock/save与双审计见[19玩家链](../native/iron_bridge/PRODUCTION19_PLAYER.md)。准备好独立样本后只Root运行`native_production_active_naval_acceptance.py`两phase；原convoy请求恢复由Root负责。

普通活跃舰线还可分别启用 `native_production_naval_amount=true` 调整 [剩余生产数量](../native/iron_bridge/PRODUCTION_NAVAL_AMOUNT_V1.md)，或启用 `native_production_naval_deployment=true` 更换 [已指定的部署港](../native/iron_bridge/PRODUCTION_NAVAL_DEPLOYMENT_V1.md)。查询 `native_naval_deployment_lines` 和 `native_naval_deployment_ports` 后，提议 `production.naval_deployment.port {line_handle,province_id}`。首版只在本国两个合法港口之间改指定目标，不处理 Auto、现役舰调动或完工舰交付。

## 自然事件暂停：显式处理后续原回合

新场显式`native_event_review=true`后，主流程已自动路由限定本国事件并恢复原剩余时钟；协商前事件处理后会正常保存、重采集，不重用事件前军情。开关省略仍走下述显式处理流程。配置`native_ending`可按约定的公开控制权、原版投降状态或截止时间提前结束，完成后不再开新轮或重放续跑，见[结束条件](原生对局结束条件.md)。当前原生5没有被宣称为通用全事件ready，未知scope仍停止。

### 按投降状态结算新场

将目标国加入参赛名单或 `observer_countries`，设定约定胜者，例如：

```json
{
  "observer_countries": ["POL", "ENG"],
  "native_ending": {
    "capitulations": [
      {"id": "opponents_surrendered", "winner": "GER", "country_tags": ["POL", "ENG"]}
    ]
  }
}
```

`winner` 必须参赛。开场和完整轮末用同日期正常存档确认 `country_tags` 中的每个国家是否已投降；缺失证据不算达成。此规则结算对局，不操作和平会议或领土划分。

待决registered窗口会阻断时钟。当前操作国可用 `tools/native_event_review.py` 查询实际eligible且Can的选项，明确选择后独立核pending消失，并正常关闭fresh resolved窗口；已经resolved的窗口可单独close-resolved。`continue`只接续同一事务，不重发已确认或结果未知的选择；处理完后用`resume`续原NativeTurn剩余预算，不重跑原军令。

已注册且显示的本国事件直接读取原版已经本地化的标题、正文和可见选项；否则可查询安装的静态文本，未展开的动态内容保留原标记。待处理记录与已注册窗口的原版计时字段一致时，`deadline` 给出原始截止小时、剩余小时及是否已到点。到点表示已达到原版自动选择的时间阈值，不表示事件已经解决；接口停止发送选择。无窗口的单记录仅供参考，不据此推断自动处理；完整队列仍未知。独立开发局实测普通事件 `ace_promoted.1` 正常选择、关闭，并完成原回合剩余的 61 小时（本地选择器取唯一合法选项）。更多接口见[普通事件接续](普通事件原生处理接续.md)。

### 无窗口国家事件（实验）

在新场同时启用 `native_event_review: true` 和 `native_event_record_scope: true`，并加载 `native_events_v5`，才会尝试接续无窗口的已知国家 scope。独立 CLI 需在子命令前加 `--record-scope`。仅将当前国家、引擎已明确判为可选且不依赖窗口模式的选项交给本人；独立确认 pending 消失，不调用关窗。未知作用域、依赖未提供窗口模式、结果未知均停止该事件事务。无窗口接线已通过模拟检查，仍缺自然发生的实机正例，不作正式录制默认项。 1.19.5.0 的 v5 限定已注册窗口，拒绝无窗口执行。

### 撤回已授予的军事通行权

显式启用 `native_military_access_granted_revoke: true`，加载 `build-military-access-revoke-v2.ps1 -Granted` 构建的 `iron_military_access_granted_revoke_v2.dll`。从同名本国冻结集合选择对方，提议 `diplomacy.access.revoke_granted {recipient}`。仅处理配置参赛方之间由对方申请而获批的许可。收到本国授权、暂停日期、原关系句柄和开始小时后，原版判断可撤销并正常提交。撤回的是「对方进入本国」；`diplomacy.access.renounce` 才是放弃「本国进入对方」。原生状态与同一对国家的正常存档同时用于对账，不用换国来冒充对方接受。

### 撤回本国提供的独立保障

显式启用 `native_diplomatic_guarantee_revoke=true` 并提供本场同小时正常文本档。查询 `native_diplomatic_guarantee_revoke`，仅可针对原版确认可撤销的本国对同桌国家的保障提议 `diplomacy.guarantee.revoke {recipient}`。它独占一个密封回合，因为原版报价绑定政治点和全局紧张度。对方给本国的保障、第三国的保障及新建保障不在作用域内。

英国撤回对立陶宛的保障已通过 78 项实机审计：实扣 15 政治点，法国对立陶宛的保障保留。同小时普通档的紧张度账本新增 0.20395；原生总量 54132→54335 为另一原值口径，不直接拿报价换算成世界紧张度百分点。[实机证据](../runs/api_completion_20261126/diplomatic_guarantee/H_GUARANTEE_REVOKE.md)

### 改善关系

显式启用 `native_diplomatic_improve_relations=true` 并提供同小时正常文本档。查询同名集合，按原版候选提议 `diplomacy.improve_relations.start {recipient}` 或 `diplomacy.improve_relations.stop {recipient}`。仅操作本国对同桌国家的原版关系；一次性费用与每日原版报价分开返回，不能用发起回执推断即时意见变化。

意大利对匈牙利实机启动扣 10 政治点，推进一小时后关系仍存；停止精确移除同一实例，不扣费或退款。该例日费报价 0.15 政治点，未跨日，不据此断言日扣费或意见增长。[接口与独立验收](../native/iron_bridge/DIPLOMATIC_IMPROVE_RELATIONS_V1.md)

### 现代学说解锁

显式启用 `native_doctrine_actions: true`，加载 `build-doctrine-actions-v2.ps1` 构建的 `iron_doctrine_actions_v2.dll`，提供同日正常存档。查 `native_doctrine_status` 看当前总学说、子学说、熟练度和已有奖励；查 `native_doctrine_choices` 只取空位且当前合资格的候选。提议：

- `doctrine.grand.unlock {doctrine_key}`：解锁该分类的空总学说。
- `doctrine.sub.unlock {folder,track_key,doctrine_key}`：在已启用总学说的真实空槽解锁子学说。

原版报价决定消耗哪种经验，不能从学说名字推断。用正常命令提交，独立核对原生与同日存档的准确经验差额、其余经验池及学说状态；推进后检查所选项仍生效。不替换已占槽，不手改熟练度或领奖。


### 本国科研设施、科学家与项目

显式启用 `native_country_systems=true`、`native_scientific_programs=true`，并提供本场同小时正常文本档。玩家简报给本国设施数和已绑定的活动项目数；按需查询：

- `systems_research_facilities`：设施、省份、建筑等级与保存的科学家／项目关联。
- `systems_scientists`：本国已登记的科学家及与设施互相对应的记录。
- `systems_special_projects`：已启动或完成的本国实例和阶段进度原值；不把未启动的定义目录当成可选列表。
- `systems_research_breakthroughs`：按专精读取存档原值，不擅自折算点数。

英国活跃样本确认海军设施 83:3、科学家 73:1467 和巡洋潜艇项目 86:19 正常绑定，进度原值为 96；德国读取同一场次不会得到该项。另有意、德完成样本。见[活跃实例](../runs/api_completion_20261126/scientific_programs/active_frozen_acceptance.json)。

另可显式启用 `native_scientist_assignment=true`，查询 `native_scientist_assignment`，再提议 `research.facility.scientist.assign {program_handle,scientist_handle}` 或 `research.facility.scientist.remove {program_handle,scientist_handle}`。仅处理本国完好、空闲设施的首席；可任命名册由原版资格检查确定。意大利设施 83:9 的撤任和换任均由独立同小时存档及推进一小时后的状态确认，原首席已恢复。[正式验证](../runs/api_completion_20261126/scientist_assignment/K_SCIENTIST_ASSIGNMENT.md)

启动特殊项目需单独启用 `native_scientific_project_start=true`，查询 `native_scientific_project_start`。从实际原版项目选单的可开项提议 `research.special_project.start {program_handle,project_handle}`；设施必须本国控制、完好、空闲且已有首席。正式结果返回原版报价、同小时实际扣除的各专精突破点、起始阶段及推进后正常档的项目绑定。德国实机启动「军事工程车辆」，扣 1 点陆研突破，其余项目、首席和政治点同小时无变化。项目启动不申请完工或奖励；活跃项目换人、支援角色、停止／继续研究及领奖是独立操作。[原版启动验收](../runs/api_completion_20261126/scientific_project_start/K_SCIENTIFIC_PROJECT_START.md)

停止／继续需另启用 `native_scientific_project_stop_restart=true`，查询同名集合，按原版实际按钮提议 `research.special_project.stop {program_handle,project_handle}` 或 `research.special_project.restart {program_handle,project_handle}`。停止先进入「停止中」，不解除项目、设施或首席的绑定；当原版提供继续时可恢复同一项目的原型阶段。德国同一项目两个方向分别通过 109 项检查：停止进入 10 日原版计时，继续不再扣突破点；同小时无退款或政治点变化，原型进度保留。未开放已彻底停止的项目重启或解除绑定。[阶段验收](../runs/api_completion_20261126/scientific_project_stop_restart/formal_phase_lifecycle.json)

## 有条件投降

在独立游戏进程加载 `build-diplomacy-requests-v5.ps1 -ConditionalPeaceSend` 产出的 `iron_conditional_peace_v1.dll`，并加载正式和平会议模块。场景启用 `enable_management_actions: true`、`native_peace_review: true`，逐国配置对手方，例如 `native_conditional_peace: {"GER":["ENG"],"ENG":["GER"]}`。未配置的国家不读取来件，也不能提议这两项动作。

| 玩家提案 | 查询与参数 |
| --- | --- |
| `conditional_peace.send` | 查 `native_conditional_peace_state`；填 `peer`。须与该政府有一场可明确识别的战争，并取得原版可执行报价。 |
| `conditional_peace.reply` | 填 `peer`、本人收件箱中的 `request_key`，以及 `decision`（`accept` 或 `reject`）。接受是该回合唯一动作。 |

软件密封原请求、双方、条款、日时与进程身份。 `recipient_fraction_raw` 以 100000 为满值，表示引擎当前报价，不是结算后的单国得分。发送只确认本地提交；拒绝清除来件并保留原战争。接受先开启原版和会，不等于停战：回合不先发步进命令，处理该场会议后才用原计划继续时钟，已提交的回复不重发。

独立实机中，德国提交的报价为 raw 1717；英国下一回合接受，正常保存确认和会的 17 个胜方与 4 个败方。英国实际获 19 分，在原版议程 Done 后才确认英德战争关系清除；原回合剩余 1 小时随后正常完成。

## 和平会议查询

用 [native_peace_conference.py](../tools/native_peace_conference.py) 查询当前控制国或从同日期正常存档读取：

```powershell
python tools/native_peace_conference.py --country GER --save "PATH_TO_SAVE" --expected-date 1939.12.18.24
```

结果区分未参会、无会议、活动与已完成记录，并给出本方分数、已存竞价记录数及是否已提交 Done。已完成的会议仍可能留在游戏管理器登记表；以完成状态为准。其他国家只显示参会身份，不给出其分数或竞价。

实时查询另外显示本方是否有等待其他参与者的已提交竞价；这个阶段不会立刻写进正常存档，也不代表已经扣分或取得领土。会议竞价只有归档到本方记录时才为 `committed`。

### 正式局中议程

场景设置 `native_peace_review: true`，用 `build-peace-conference-exp-v1.ps1 -PlayerRounds` 构建并加载 `iron_peace_conference_v1.dll`，与正常的 bridge、control、clock 一起使用。每位参赛国只看到自己的分数、竞价和争议诉求；可在引擎队首会议的当前轮次做以下选择：

| 动作 | 参数和效果 |
| --- | --- |
| `bid_state` | `giver` 和 `state_id`，经原版资格和费用核对后提交单州诉求。 |
| `bid_states` | `demands: [{giver, state_id}, ...]`。将 2–24 个不同州作为同一轮提交；锁定逐州报价与原版总价。 |
| `bid_puppet_state` | `giver` 和 `state_id`。竞标让州留给战败国、由我方使其成为附庸；构建时需加 `-PuppetDemand`。 |
| `bid_liberate_state` | 从 `liberation_targets` 选择 `giver`、`state_id`、`recipient`。竞标恢复当前未建国的领土核心国的独立；构建时需加 `-LiberateDemand`。 |
| `bid_government` | `giver` 和 `state_id`。竞标为该州建立与竞价国执政意识形态相同的政府；原版可能另建国家并分配该州。构建时需加 `-GovernmentDemand`。 |
| `bid_demands` | `demands: [{kind, giver, state_id}, ...]`。2–24 个不同州，`kind` 为 `take`、`puppet` 或 `liberate`；`liberate` 另需 `recipient`。构建时同时加 `-PuppetDemand -LiberateDemand`；加 `-GovernmentDemand` 后也支持 `government`。 |
| `pass` / `done` | `args: {}`。分别提交空轮、结束本人参与；Done 不直接表示领土归属。 |
| `forfeit_state` | `giver` 和 `state_id`；仅撤回本人当前争议诉求。 |

引擎等待其他参会方时不重发，也不切回仍有未归档竞价的玩家。若和会在推进中卡住游戏日期、暂停标志却仍显示运行，议程先用正常游戏命令暂停，再处理谈判。会议结束后，如果旧计时器仍有余量，先继续原计时器，然后补到原回合预算；已提交的普通订单不重发。复核使用原请求 ID、真实轮次和同日正常存档。

独立实机验证了竞价等待、其他参会国 Pass 后归档及 Done 后继续推进。一次混合报价以 276 分提交三个诉求：RHI 独立并获州 8，LUX 保留州 27 并成为 GER 附庸，GER 获州 28。所有权、控制权和宗主关系分别核验。中途和会实测在 29 小时预算的第 21 小时自动暂停，结束后继续原计时器的 3 小时、再推进 5 小时；之前的一条陆军移动命令只发了一次。验收模型是本地测试选择器。

强制政府与附庸是不同诉求。独立实机中，英国先以 170 分竞标德国州 64，下一轮同批竞标在意大利州 2 强制政府（78 分）及接收德国州 63（101 分）。Done 后州 64、2 分别由新建 D02、D03 所有并控制，两个新政府均为民主主义；德国和意大利保留原执政意识形态，州 63 归英国。议程按正常存档和实际控制值报告每州结果，不把归档竞价当成已经建国。该验收存档预置了英国竞价积分。

### 独立 SDK

`native_peace_conference.py` 的 `--quote-state ID --giver TAG` 取得正常引擎单州报价，`--submit-quote FILE --request-id ID` 提交。争议项用 `--quote-forfeit ID --giver TAG` 和 `--submit-forfeit FILE --request-id ID`。报价和提交需 v2（`-StateDemand`），撤回需 v3（`-StateForfeit`）。这些旧独立入口保留原先的单轮调试契约。

独立实机验收：GER 对 LUX 州 8 报价 61 分，提交扣 61 分；正常 Done 后同一会议结束、双边战争结束，州的所有权和控制权均从 LUX 转给 GER。另一分支里，SLO 对同一州的出价先等参会方再正常归档，争议时双方分数均恢复；GER 正常 Forfeit 后自身状态从争议（3）更改为放弃（4），SLO 的同州争议状态未变。Pass 增加的是空竞价记录。这里的 Forfeit 不会撤销已经生效的领土分配。

## 占领政策与驻军

`native_country_systems: true` 的 `systems_occupation` 提供本国正在占领的州、州级已记录政策及可用驻军数据。州由本国控制且正常存档的占领来源一致时，`state_rows[].resistance_compliance` 提供实际抵抗、目标、顺从和变化速度。它们和驻军需求都保留存档原值；没有记录时不补零。`systems_garrison_policy` 提供本国优先级和模板标识。

新场要让玩家主动管理，先用 `build-occupation-policy-exp-v1.ps1 -PlayerManagement -GarrisonTemplate` 构建并加载 `iron_occupation_v1.dll`。场景设置 `enable_management_actions: true` 和 `native_occupation_targets: {"GER":["LUX"]}`。未配置的玩家不启用；玩家配置空名单 `[]` 时只可更改自己的驻军优先级和默认模板。列出的国家仍须是引擎确认正在占领的目标。占领政策键见 `native_occupation_policy_keys`，具体领土见 `native_occupation_targets`、`native_occupation_states`，本国模板见 `native_garrison_template_candidates`。

| 玩家提案 | 参数 |
| --- | --- |
| `occupation.country_law` | `target`、`law` |
| `occupation.state_law` | `target`、`state_id`、`law`；`law:null` 清除逐州覆盖 |
| `occupation.garrison_priority` | `priority`：0、1 或 2 |
| `occupation.garrison_template` | `target:null, state_id:0` 为本国默认；`target:TAG, state_id:0` 为某占领国；正 `state_id` 为单州。`template` 填完整句柄，如 `{"type":52,"id":705}`；后两种可填 `null` 清除覆盖。 |

仅 `-PlayerManagement` 的 DLL 支持占领国政策与本国驻军优先级。在独立游戏，正式回合执行过上述四类动作；三种模板范围均有即时原生读回、同日存档和推进 1 小时后的核对。优先级 1 有时不写入存档，以该次原生读回为准。所有写操作由实际可执行性、当前控制国、密封基线和后续存档绑定；未知提交结果不重发。

### 驻军人力支援

用 `build-diplomacy-requests-v5.ps1 -GarrisonSend -OutputDirectory DIR` 构建并加载 `iron_garrison_support_v1.dll`。场景启用 `enable_management_actions: true`，配置各自可交互的对手方，例如 `native_garrison_support: {"GER":["ROM"],"ROM":["GER"]}`。这是独立权限，不开启军事通行写操作。

`native_garrison_support_state` 查询本国参与的双边合同、可以向对方提出的原版建议量，以及本人收到的待处理请求和调整上限。只向收件方提供请求键和待处理数量。若只需读存档，`native_country_systems: true` 提供 `systems_garrison_support`：接收方的记录含准确数量，提供方的记录只含去向和开始日期。

| 玩家提案 | 参数 |
| --- | --- |
| `garrison_support.request` | `peer`：支援国；使用正常引擎报价，无报价时不可提交。 |
| `garrison_support.amend` | `peer`、本国待处理的 `request_key` 和 `manpower`；金额可以增减，须为 1,000 的正整数倍且不超过本国 `amendment_max`。调整后请求仍待回复。 |
| `garrison_support.reply` | `peer`、`request_key`、`decision: accept\|reject`。 |
| `garrison_support.cancel` | `peer`：正在接受本国人力的国家。 |

提交申请只能确认 `submitted`，不代表投递、接受或收到人力。收件方回复和支援方取消用实时合同、同日正常存档及步进后读回核验；未知提交结果不重发。独立实机正式链路验证了申请 52,046 人、减为 45,000、接受和取消；另两份隔离副本验证拒绝无合同，以及从 52,046 增至 53,000 并在正常存档中生效。

### 释放国家与附庸自身晋级

用 `build-occupation-policy-exp-v1.ps1 -PlayerManagement -ReleaseOptions` 构建同名 `iron_occupation_v1.dll`，一个进程只加载一个版本。场景设置 `enable_management_actions: true`，并按操作者配置 `native_subject_actions: {"GER":{"release":["LUX"]},"SLO":{"overlord":"GER"}}`。此范围与占领政策范围独立。配置的国家仍须通过原版资格检查；无可用转让领土、没有当前宗主或引擎拒绝时，不会产生可执行候选。

| 玩家提案 | 查询与参数 |
| --- | --- |
| `occupation.release_country` | `native_release_targets` 查可划出及保留的州；提案填 `target` 和布尔值 `puppet`、`retain_cores`。 |
| `occupation.promote_autonomy` | `native_own_autonomy_promotion` 查自身当前等级、下一等级与政治点报价；提案填 `overlord`。启用终点转换后，`next_level: independent` 表示本次会脱离宗主。 |
| `occupation.reduce_autonomy` | `native_overlord_autonomy_reduction` 查本国附庸、下一等级、费用与州名单；提案填 `subject` 和布尔值 `annex`。只有引擎的下一步为 `annexed` 且确实要并吞时才填 `true`。 |

宗主降级、并吞与附庸最高级独立，构建时再加 `-AutonomyTransitions`。为宗主设置 `native_subject_actions.GER.subjects: ["LUX","RKH"]`，使其可以从当前仍归自己的指定附庸中选择。附庸自身晋级仍使用 `overlord`。

独立实机验证：德国释放卢森堡为附庸时保留共同核心州 64；斯洛伐克自付 50 政治点晋为卫星国。另一组正式回合中，德国付 300 并吞卢森堡并接管州 27、斯洛伐克自付 300 独立；下一回合德国付 50 将 RKH 降为专员辖区，RKH 保持原领土和主从关系。同日存档和各回合推进一小时后均已核对。起始自治进度、政治点和重叠核心来自隔离测试存档。

### 独立调试入口

独立暂停游戏的实验写入口为 [native_occupation_policy.py](../tools/native_occupation_policy.py)。v1 的 `--quote LAW --actor TAG --target TAG` 和 `--submit FILE --request-id ID` 更改本国对一个占领国的默认政策；不是逐州覆盖。实际副本中通过原版命令把 LUX 的政策先设为 `local_police_force_garrison`，再经 SDK 改为 `foreign_civilian_oversight`，均由独立原生读回和正常存档确认。

v2（编译参数 `-GarrisonPriority`）的 `--quote-priority 0/1/2 --actor TAG` 和 `--submit-priority FILE --request-id ID` 管理本国驻军补充优先级。实机原生读回验证 2→1；该份正常存档省略了值 1，因此这次结果的 `save_verification` 为 `null`。

v3（编译参数 `-StatePolicy`）在政策报价中接受 `--state-id ID`，仅调整该州覆盖；`--quote clear --state-id ID` 取消覆盖。LUX 州 8 独立实机设置和清除均在原生状态、正常存档可见，占领国的默认政策不变。

v4（编译参数 `-GarrisonTemplate`）的 [native_garrison_template.py](../tools/native_garrison_template.py) 用 `--quote TYPE:ID` 选本国完整师模板。省略 `--target` 改本国默认模板，提供 `--target TAG` 改指定占领国，再加 `--state-id ID` 只改一州；后两种范围支持 `--quote clear`，恢复继承上一级。实机通过本国默认、占领国、单州三种设置，以及清除后两种覆盖，均由正常存档和原生状态独立确认。

v5（编译参数 `-ReleaseCountry`）的 [native_country_release.py](../tools/native_country_release.py) 支持 `--actor TAG --target TAG --quote`，按原版释放规则绑定已吞并国家的精确领土，再用 `--submit FILE --request-id ID` 释放为独立国家，不切换操作者。实机校验：错报州拒绝，LUX 独立释放后仅取得州 8，原生所有权和控制权及正常存档一致，并且没有宗主国记录。

v7（编译参数 `-ReleaseOptions`）为同一独立工具增加 `--puppet`（释放为本国附庸）和 `--retain-cores`（保留操作者自身的核心州）。选项在报价时指定，提交时只使用确认的报价。同一独立副本设置了重叠核心用于验收：LUX 获州 8 并归属 GER，双方共有核心州 64 保持 GER 所有和控制；原生状态和正常存档一致。

`systems_subject_relations` 可查询与本人相关的宗主／附庸关系和当前自治级别。仅附庸本人能看到自己的自治进度和相邻等级。自治级别取附庸的当前自治字段，不用可能滞后的关系记录值。实机存档核对 SLO 与 GER 双方视角，均显示变更后的当前级别，只有 SLO 看得到本国进度。

v6（编译参数 `-AutonomyPromotion`）的 [native_autonomy.py](../tools/native_autonomy.py) 支持当前控制的附庸使用 `--subject TAG --overlord TAG --quote` 查本国晋级及政治点成本，再用 `--submit FILE --request-id ID` 确认。独立副本预置合法自治进度和政治点，原版命令让 SLO 从 `autonomy_reichsprotectorate` 升至 `autonomy_satellite`，政治点从 200 扣至 150；原生状态和正常存档一致。自然低余额样本返回不可执行。
