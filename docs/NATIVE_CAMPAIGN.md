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

## 海空策略与同日联队库存验收

显式启用 `native_air_operations=true`（时段）、`native_navy_operations=true`（自动补充／非即时维修策略）、`native_air_lifecycle=true`（同池同经验拆并）。加载对应正式 air5／navy6b／airlife2 新 DLL；不覆盖进程内已加载的实验 DLL。默认场次不调用新增模块。

联队拆并需要显式 matching-save：capture 复用这一次解析，私存本国完整航空与 `production.equipments` 基线，模型只看到冻结句柄、数量、规则和不含 stock 的证据引用。NativeTurn 要提供 `save_dir`。Post 后先独立读取，再暂停同日正常保存一次，核对所选型号／人数与整库存守恒；通过后才推进 clock。库存不一致或副作用结果 unknown 时停在原请求，不重发。推进后允许正常生产和补充改变库存，只继续核同一实例、成员和规则。

查询 `native_air_operations`、`native_air_lifecycle`、`native_navy_operations`，提议字段见[玩家目标协议](../native/iron_bridge/PLAYER_PROPOSALS.md#explicit-seaair-policy-and-wing-lifecycle-targets)。`stock_save_verified` 只来自同日真实 save 解析，不由 queue 或 count 字段推导。

### 显式 I 类小范围读取

可选 `native_information_queries={TAG:{tactics:true,railway_provinces:[IDs],supply_provinces:[IDs],equipment_model_handles:[完整句柄]}}`，每集合至多16个显式目标；需同时 `native_country_systems=true` 和当前同日 matching-save。完整目标在任何 RPC 前验证；tactics 目录可在本次冻结日期跨本国查询复用一次。只在当前 tag 已切到本国时采集，inputs 保留到私有 snapshot，再交同次 save 解析投影，不扫描全图或读取敌方军队。缺省不产生额外调用。

## 扩展生产17

场景显式`native_production_extended:true`，默认关闭，保留旧8路径。`enable_management_actions:true`允许17提议写入；hold-only仍无需新增写前提。完整读数经冻结query，不用摘要预览充当全集；同一生产batch只允许一个生命周期动作。实际clone三phase入口、最新存档缓存接续与no-retry恢复见[17玩家链](../native/iron_bridge/PRODUCTION17_PLAYER.md)。

## Active no-MIO舰线

`native_production_active_naval`是独立default-off开关，需要enabled-management既有三模块及19 build2。完整冻结读数、目标提议、即时真实work损失/queue/PP、同实例clock/save与双审计见[19玩家链](../native/iron_bridge/PRODUCTION19_PLAYER.md)。准备好独立样本后只Root运行`native_production_active_naval_acceptance.py`两phase；原convoy请求恢复由Root负责。

## 自然事件暂停：显式处理后续原回合

新场显式`native_event_review=true`后，主流程已自动路由限定本国事件并恢复原剩余时钟；协商前事件处理后会正常保存、重采集，不重用事件前军情。开关省略仍走下述显式处理流程。配置`native_ending`可按约定公开目标／截止时间提前结束，完成后不再开新轮或重放续跑，见[结束条件](原生对局结束条件.md)。当前原生5没有被宣称为通用全事件ready，未知scope仍停止。

待决registered窗口会阻断时钟。当前操作国可用 `tools/native_event_review.py` 查询实际eligible且Can的选项，明确选择后独立核pending消失，并正常关闭fresh resolved窗口；已经resolved的窗口可单独close-resolved。`continue`只接续同一事务，不重发已确认或结果未知的选择；处理完后用`resume`续原NativeTurn剩余预算，不重跑原军令。

正文来自本地脚本/本地化，未展开动态内容保留原标记；期限和完整队列仍未知。新组合入口的首次选择/关闭live验证留给下一次自然实例，不为取样人为触发事件。API、CLI参数、15项stateful与已有news.12正常选择/关闭证据见[普通事件接续](普通事件原生处理接续.md)。
