# 工具目录

2026-11-14新版部署协同四回合已录完：1939.8.14.12→8.26.12，22项指令，其中8项师级调防；[原片与实际效果](D:/DS_workspace/IRON-recording/runs/axis_muster1939_20261114_take4/试录结果.md)。本批修改已冻结到录制线，当前进程与末档见该场session.json。以下旧场记录保留作历史。

部署与协同新场使用 `configs/campaign.axis-muster.example.json`：带期限的本国真实师部署目标、军事协同三轮谈判、1游戏小时边界采样与可选Tooltip净屏。开局限定1939.8.14.12，不升级旧场；用法和验收见[部署协同新场接续](../docs/部署协同新场接续.md)。已在新版四回合试录采用，具体版本与接续见上方结果。

2026-11-14四回合实录已完成：`axis_merged1939_20261114_pilot4`，1939.8.14.12→1939.10.1.12，23项密封操作。模型输出纠错、正常资格拒绝反馈与跨片段素材索引的增量修复已同步；原完整审计的两项历史问题及复核见 [试录结果](D:/DS_workspace/IRON-recording/runs/axis_merged1939_20261114_pilot4/试录结果.md)。当前游戏暂停，不自动续第5回合。

2026-11-14合并入口：新德意局用 `configs/campaign.axis-merged.example.json`，仍由 `native_campaign.py` 驱动。玩家主动工具、独立攻略顾问、三轮协商、私有议程与新战斗边界检测，已与本国事件接续、建设完工和结束条件合并；只刷新源码，不自动开局。见 [合并记录](../runs/merged_release_20261114/合并结果.md)。

主流程收尾（2026-11-14）：`native_campaign.py` 的 `native_event_review=true` 可路由本国事件并续原回合；`native_ending` 按约定公开目标或到期停止。`native_checkpoint.py` 用正常保存和原请求身份保留事件后的同日期检查点。配置与边界见 [普通事件接续](../docs/普通事件原生处理接续.md)、[对局结束条件](../docs/原生对局结束条件.md)；独立验证记录在 `runs/native_resume_20261114/`。

双线准备工具：`prepare_dual_track.py` 离线复制冻结录制源码（含未提交文件）、准备两套私有用户目录及 v6 opt-in 候选配置；不启动游戏或 OBS。已有目录拒绝覆盖，具体参数与两线开工入口见 [双线开工接续](../docs/双线开工接续.md)。

从仓库根目录按任务选择入口。未列出的文件包括被入口导入的模块、专项检查和测试；遇到缺少的游戏动作，先查对应版本的原生动作说明。

近期七项默认关闭能力的玩家query／propose字段、信息分配、正式实证与限制见[近期功能与玩家接口](../docs/近期功能与玩家接口.md)；冻结录制与开发环境的开工边界见[双线开工接续](../docs/双线开工接续.md)。

| 任务 | 维护入口 | 输入或产物 |
| --- | --- | --- |
| 环境初始化 | [setup.py](setup.py) | Windows 本机环境、共享地图依赖和路径配置 |
| 对局与赛后解说 | [native_campaign.py](native_campaign.py) | 指定场次、模型配置、检查点。赛后模式读取已结束的回合 |
| 暂停后的普通事件处理 | [native_event_review.py](native_event_review.py) | 本国已注册事件查询（含原版截止小时）／明确选择／已解决窗口关闭／原事务与原回合接续；完整队列仍未知，见[事件接续](../docs/普通事件原生处理接续.md) |
| 主菜单载入、新建与退出 | [native_frontend.py](native_frontend.py) | 绑定独立 PID、创建时间及 userdir；通过原版本地列表选档，或按书签／国家及显式设置开始；正常存档后可退回主菜单。见[原版会话操作](../docs/NATIVE_CAMPAIGN.md#从独立主菜单载入指定本地存档) |
| 跨进程重挂已完成回合 | [native_session.py](native_session.py) | 给定原回合 execution 与新隔离进程，核对原末档和既有回执，原版载入并重新读取本国师；不重放旧令。见[重挂操作](../docs/NATIVE_CAMPAIGN.md#在新进程重挂已完成的回合)。 |
| 重启后玩家AI准备 | [native_session.py](native_session.py) | 核对暂停日期与参赛国，仅恢复玩家AI覆盖，保留旁观国AI并读回确认 |
| 原生陆军命令 | [native_game.py](native_game.py) | 正常停令、批量停令、改令、跨盟友陆路调防及港到港海运；见[契约与验收](../native/iron_bridge/ARMY_ORDERS.md) |
| 本国军队创建 | [native_army_organization.py](native_army_organization.py)、[native_organization_actions.py](native_organization_actions.py) | 显式开启 `native_army_organization=true`，使用正式v4从未编组师创建军队；冻结查询／玩家提议／密封执行与完整成员读回，见[范围](../native/iron_bridge/ARMY_ORGANIZATION_V4.md) |
| 本国海空语义与地区建议 | [native_force_context.py](native_force_context.py) | 复用同日期存档解析；命名部队/基地/地区，显式启用有界地区建议，未知航程不伪装成已验证覆盖 |
| 本国军情摘要与冻结查询 | [native_information.py](native_information.py) | 按国家、观察ID与日期读取本轮冻结信息；战斗、单位与资源明细可分页，不读他国秘密，不推进或发令 |
| 本国外交来件 | [native_diplomacy_context.py](native_diplomacy_context.py)、[native_diplomacy_requests.py](native_diplomacy_requests.py) | `native_diplomacy_requests=true` 开启正式v5收件方冻结查询与短摘要；底层通行请求与回件单独调用，不将入队等同投递 |
| 既有手动资源进口调整 | [native_trade_actions.py](native_trade_actions.py)、[native_resource_trade.py](native_resource_trade.py) | 显式 `native_resource_trade=true`，正式v4；当前selected-resource既有合同正总量调整，完整合同／原生CIC报价读回，默认旧场无新依赖；[接线与已验范围](../native/iron_bridge/RESOURCE_TRADE_V4.md) |
| 本国顾问任免 | [native_advisor_actions.py](native_advisor_actions.py)、[native_advisors.py](native_advisors.py) | 显式 `native_advisors=true`，正式9；当前采集army_chief，玩家只给role/old/new，原生完整PP及signed CP分配／上限截断报价，正常命令与独立读回；[范围与接线](../native/iron_bridge/ADVISORS_V9.md) |
| 玩家自主查询与目标提议 | [native_proposals.py](native_proposals.py)、[native_campaign.py](native_campaign.py) | 场次显式选择 `iron.native-brief.v6`；旧场保留单轮；`show.active_player_tools=true` 时最多4轮查询/咨询交互、一批最多6项原生提议，再密封执行；见[主动工具与顾问](../docs/玩家主动性与攻略顾问.md)及[原生提议协议](../native/iron_bridge/PLAYER_PROPOSALS.md) |
| 当前能力发现 | [native_capabilities.py](native_capabilities.py) | 离线读取冻结观察，分别列出软件动作、实际模块status、候选子集和可读集合，不把处理器存在当作已加载或合法 |
| 独立实机副本准备 | [native_sandbox.py](native_sandbox.py) | 将指定文本存档、设置和生效Mod描述准备到全新私有用户目录；不自行启动游戏，启动后仍须核对进程身份及私有保存路径 |
| 本国省份建筑 | [native_province_construction.py](native_province_construction.py)、[玩家接口](../native/iron_bridge/PROVINCE_CONSTRUCTION_V1.md) | 默认关闭；本国陆上和海岸要塞入队、增量、减量及取消，正常存档和推进后核验；原版资格由引擎检查。 |
| 本国港口与铁路建设 | [native_logistics_construction_actions.py](native_logistics_construction_actions.py)、[native_logistics_construction_acceptance.py](native_logistics_construction_acceptance.py) | 默认off `native_logistics_construction=true`；本国已有港口排一级、真实既有铁路边+1及各自正常取消，完整队列/独立保存与玩家链；[范围与入口](../native/iron_bridge/logistics_construction_v3.md) |
| 本国社会与兵力系统查询 | [country_systems.py](country_systems.py) | 显式 `native_country_systems=true`，共享一次同日期解析；本国编制／军队成员、征募、角色、占领、机构及新版学说；[集合与语义](../native/iron_bridge/COUNTRY_SYSTEMS.md) |
| 本国师模板复制／删除 | [native_division_template_actions.py](native_division_template_actions.py)、[native_division_template_acceptance.py](native_division_template_acceptance.py) | 独立默认关闭 `native_division_templates=true`，正式3；正常默认中文名／真实XP报价，unused正常Delete，完整同日保存与精确Q15守恒；[接线、CLI与范围](../native/iron_bridge/DIVISION_TEMPLATE_V3.md) |
| 本国 unused 师模板支援连编辑 | [native_division_template_edit_actions.py](native_division_template_edit_actions.py)、[native_division_template_edit_acceptance.py](native_division_template_edit_acceptance.py) | 独立默认关闭 `native_division_template_edit=true`，正式5；正常独立draft移除现有支援连、同ID Update与真实XP报价；[范围与验收](../native/iron_bridge/DIVISION_TEMPLATE_EDIT_V5.md) |
| 本国正常师模板编辑（含在用） | [native_division_template_in_use_actions.py](native_division_template_in_use_actions.py)、[native_division_template_in_use_acceptance.py](native_division_template_in_use_acceptance.py) | 独立默认关闭 `native_division_template_in_use=true`，正式10；正常营remove/add同组、支援add/replace/remove；完整三grid/单位关联/精确XP与装备逐model ledger、MP freepool未知分开报告；[合同与两phase](../native/iron_bridge/DIVISION_TEMPLATE_EDIT_V10.md) |
| 本国经营投影与静态目录 | [country_management.py](country_management.py)、[country_management_static.py](country_management_static.py) | 复用同日期解析，提供政治、科技、国策、生产、建设和资源摘要／分页集合；未知不补零，静态树不等于合法候选 |
| 正常经营动作与候选 | [native_game.py](native_game.py)、[management_candidates.py](management_candidates.py) | 显式开启科研／国策选择、现有产线请求量／排序、经济／贸易／征兵法律切换；原生build→密封选择→执行读回，见[能力与接入](../native/iron_bridge/COUNTRY_MANAGEMENT.md) |
| 建设队列排序与取消 | [native_game.py](native_game.py)、[management_candidates.py](management_candidates.py) | 显式 `enable_management_actions=true,native_construction=true`；完整队列身份、旧值及同日保护；[原生队列契约](../native/iron_bridge/CONSTRUCTION_EXPERIMENT.md)，州建筑入队走下列独立v5模块 |
| 普通决议选择 | [native_game.py](native_game.py)、[management_candidates.py](management_candidates.py) | 显式 `native_decisions=true`，从本国原生候选池查询、绑定实际报价并选择非目标／非任务决议；[正式v5契约](../native/iron_bridge/DECISIONS.md)。`native_decisions.py`保留旧实验客户端 |
| 持续国策选择与取消 | [native_game.py](native_game.py)、[management_candidates.py](management_candidates.py) | 显式 `native_progression=true`；原生基础日费、available／enabled／CanExecute，选择会取消普通国策，取消不会恢复旧国策；[v4契约](../native/iron_bridge/CONTINUOUS_FOCUS_EXPERIMENT.md) |
| 州建筑入队 | [native_game.py](native_game.py)、[management_candidates.py](management_candidates.py) | 显式 `native_construction_enqueue=true`；原生建筑目录／完整目标读回，队列数量与同目标amount双守卫；仅州建筑单级，入队不等于建成；[v5契约](../native/iron_bridge/CONSTRUCTION_ADD_EXPERIMENT.md) |
| 替换占用中的科研槽 | [native_game.py](native_game.py)、[management_candidates.py](management_candidates.py) | 显式 `native_research_replace=true`；精确旧科技与槽号、normal CanExecute；不改变旧空槽选择合同；[v2契约](../native/iron_bridge/RESEARCH_REPLACE.md) |
| 军情增强离线验收 | [verify_native_information.py](verify_native_information.py) | 用同日期及连续存档核对战斗分层、变化与摘要，比较旧／新提示字节；不调用游戏或付费模型 |
| 4Router入口评测 | [router_benchmark.py](router_benchmark.py) | 指定入口的有界多轮网络和真实模型API测试，记录可用率、响应延迟与所选路由；会产生少量API调用费用 |
| 对局录制 | [record_session.py](record_session.py) | 协调原生对局和 OBS，生成录像与录制回执 |
| 战争局多尺度实录 | [record_war.py](record_war.py) | 同日期本国战斗优先；`--follow-deployments` 按真实师位置每6游戏小时跟拍，首次观测新战斗可提前切镜，保存原生请求与OBS时码，见[行军保障与跟拍](../docs/行军保障与跟拍.md)。`--suppress-tooltips` 需已加载v2，保留完整HUD，结束或失败后恢复原enabled；旧流程默认不增加依赖 |
| 战争录屏索引 | [war_recordings.py](war_recordings.py) | 暂停地图以同日期实际截图为准，保留原片范围作来源，避免OBS编码时码滞后错配；推进片按真实step/chunk绑定OBS原片，支持同回合跨录制段；`--shots`传map_shots.jsonl文件，`--out`传索引jsonl。补镜条目可用`camera_request`指向其真实原生回执，按同日期校验；保留原速范围与请求镜头证据，不把请求等同逐帧校准 |
| 行军跟拍索引 | [war_recordings.py](war_recordings.py) | 显式 `--camera-track deployment_camera.jsonl` 核验各镜头请求、到位回执与本场进程身份，保留变化轨迹；不把一个省份误标为整段位置 |
| 高维GM六回合场 | [show_context.py](show_context.py)、[scenario_war.py](scenario_war.py) | [当前配置与接续](../docs/高维GM六回合接续.md)：真实后台裁决、公开[报价与议题收束](../docs/报价与流拍.md)、行军保障、弹性日历；正常宣战导演预设独立记账，不算AI自主动作 |
| 战争局后期 | [war_episode.py](war_episode.py) | 从本场公开记录与真实地图生成配音稿、MiniMax音轨及成片；`prepare → voices → render`。润色稿可显式启用表现标签字幕、逐句音色参数、三人桌景与报价卡，见[润色稿视频制作](../docs/润色稿视频制作.md)；旧默认等长字幕合同不变 |
| HUD与镜头 | [native_view.py](native_view.py) | 原生整层 HUD、镜头锁定与定位；可选地图模式查询和切换。战争录制保留完整 UI，见[原生 API](../docs/NATIVE_API.md#净地图与镜头) |
| 原生悬浮提示抑制 | [native_tooltip.py](native_tooltip.py) | `--version v2` 查询／关闭并清除已有提示／恢复enabled，不隐藏HUD、不强行show旧文本；v1默认兼容保留；[方法、接线与实机证据](../docs/原生悬浮提示抑制.md) |
| 本地观察 | [observer.py](observer.py) | 按场次查看公开发言、进度和最近确认日期 |
| 离线核验 | [verify_native_campaign.py](verify_native_campaign.py)、[parse_save.py](parse_save.py) | 原生对局审计、游戏文本存档 |
| 和平会议 | [native_campaign_peace.py](native_campaign_peace.py)、[native_peace_round.py](native_peace_round.py) | [正式局中议程](../docs/NATIVE_CAMPAIGN.md#正式局中议程)：本人轮次、竞价、等待、撤回、Pass／Done 和原计时器续接。独立查询与旧 CLI 保留在 [native_peace_conference.py](native_peace_conference.py)。 |
| 有条件投降 | [native_conditional_peace_actions.py](native_conditional_peace_actions.py) | [配置与提案](../docs/NATIVE_CAMPAIGN.md#有条件投降)：原版报价、本国来件、回复，以及接受后进入真实和会再恢复本回合。 |
| 占领政策与驻军 | [native_occupation_actions.py](native_occupation_actions.py) | 正式玩家入口：占领国默认法、逐州政策覆盖、本国驻军优先级与三级模板。独立 SDK 为 [占领政策](native_occupation_policy.py) 和 [驻军模板](native_garrison_template.py)；见[配置与提案](../docs/NATIVE_CAMPAIGN.md#占领政策与驻军)。 |
| 释放国家与附庸自身晋级 | [native_subject_actions.py](native_subject_actions.py) | [正式玩家入口](../docs/NATIVE_CAMPAIGN.md#释放国家与附庸自身晋级)：独立／附庸、保留本国核心及附庸晋级。保留 [释放](native_country_release.py)、[自治](native_autonomy.py) 的独立调试 CLI。 |
| 驻军人力支援 | [native_garrison_support_actions.py](native_garrison_support_actions.py) | [正式玩家入口](../docs/NATIVE_CAMPAIGN.md#驻军人力支援)：申请、本人待处理请求、额度调整、接受／拒绝、取消；发送只记提交。 |
| Windows ABI离线定位 | [native_pe_inspect.py](native_pe_inspect.py) | 反汇编、含高寄存器LEA的RIP引用和源码literal pin核对；未被unwind覆盖的leaf从实际地址展开，不访问游戏进程；开发时需要pefile/capstone |
| 当前合照局开场 | [opening](tyrol/opening/) | 讲课、入场与选国、合并开场 |
| 新桌入场和选国 | [preshow.py](tyrol/opening/preshow.py) | 六位模型依次发言；按场名保存公开原话、选国结果和对局配置 |
| 七日场与配音交付 | [tyrol](tyrol/) | 七日实录的选段、公开总结大会、配音与合片，各脚本使用对应场次的台本和素材 |
| 按场次剪辑新桌 | [session_edit.py](tyrol/session_edit.py) | 校验公开选段，复用现有立绘／参考声线／字幕对齐，合成无 BGM 配音版 |
| 自我介绍音高与语速试听 | [voice_preview.py](tyrol/voice_preview.py) | 对既有五人介绍制作 A/B 对比；支持语速增量或绝对字速、分角色基频目标，独立导出而不改整片 |
| 角色表演指令合成试听 | [voice_instruction_trial.py](tyrol/voice_instruction_trial.py) | 用角色专属 instruction 重新合成六段短句；复用原台词与已注册声线，单独保存请求、小样和旧／新对比 |
| 少女指令与参考声线 A/B | [voice_reference_ab.py](tyrol/voice_reference_ab.py) | 3路并发新合成六人双版本；角色复刻 ID 对照同一系统女声，无参考版不提交角色参考或复刻身份 |
| 参考声线指令迭代试听 | [voice_expression_trial.py](tyrol/voice_expression_trial.py) | 以已交付小样为基线，按 profile 修改 instruction 和明确指定的合成参数，六段并发重合成并逐人对照 |
| MiniMax 配音小样 | [minimax_audio.py](minimax_audio.py) | CLI默认 `speech-2.6-turbo`；本节目当前显式指定2.8 Turbo，使用 `configs/tts.minimax.cast.json` 的新音色；配置样例为 `configs/tts.minimax.cast.example.json`，账户专属配置不分发 |
| MiniMax 六角色全参考克隆与重建 | [minimax_rebuild_cast.py](minimax_rebuild_cast.py) | 全部参考录音、不传 `clone_prompt`、2.8 Turbo；用户授权释放后按固定计划删除旧ID并重建六角色，保留逐步回执和配置备份 |
| v3开场配音接回视频 | [integrate_v3_opening.py](tyrol/integrate_v3_opening.py) | 离线复用已审音轨；`--revision v3_3` 含最新节奏、逐位亮相及抽卡后的电视无信号转场，导出开场和整期接入版 |
| v3.1开场台词与字幕修订 | [revise_v3_opening.py](tyrol/revise_v3_opening.py) | 应用用户逐句修改，仅重合成受影响段；保存TTS原生字级字幕，再用上一入口的 `--revision v3_1` 接回视频 |
| v3.2节奏留白与逐位入场 | [pace_v3_opening.py](tyrol/pace_v3_opening.py) | 补战略／供给前导句，其余配音复用；接片入口用 `--revision v3_2` 加五次留白、选手席转场及累计亮相 |
| v3.4开场配乐混音 | [add_opening_bgm.py](tyrol/add_opening_bgm.py) | `--music` 指定本地配乐；无信号短哔后低音量进入，选手入场转场前淡出，保留v3.3画面、字幕与人声 |
| v3.5全片续制 | [continue_v3_episode.py](tyrol/continue_v3_episode.py) | 保留v3.4开场；后半段按v3稿重配，句末留白、七回合转场及第3／5／7回合局势讲解；可分 `prepare`、`voices`、`render` 阶段续做 |
| v3.6后半段轮播配乐 | [add_episode_bgm.py](tyrol/add_episode_bgm.py) | `--music` 按顺序传入本地曲目，播完列表循环；从选国开始低音量铺到片尾，曲间2秒交叉淡化，保留开场混音、画面及对白节奏 |
| v3.7二十段GLM内心解说 | [insert_glm_inner.py](tyrol/insert_glm_inner.py) | `--script` 读取已审核的20段MD；只配新增解说，居中明亮GLM与轻压暗底图，三段地图讲解替换旧稿并留全图回看，四曲BGM连续轮播 |

`campaign.py` 提供共享配置等函数，`model_trial.py` 实现模型沟通与决策。旧名 `run_turn.py`、`recover_clock.py` 保留了读取或核验历史检查点的函数。桌面版历史资料见[归档](../docs/archive/ui/)。

`runs/` 和 `exports/` 用作数据输入和交付目录。新增可复用脚本放入 `tools/`，更新本表和对应工作流。历史发布快照、临时试验脚本和旧交接记录仅供溯源。

### 已有军队改编与完整登记目录

- `native_army_actions.py`：新 `army.reassign` 冻结绑定、wire、冲突、全目录效果和查询；独立于旧create4。
- `native_army_reassignment=true` + 正式7/只读8；`native_army_hierarchy=true` 只公开完整登记目录。原create flag无新增模块要求。
- `native_army_lifecycle=true`：正式11撤出师／删除普通顶层军队；最后成员撤出自动注销source。exp10三类实机效果已验收，旧9撤回，11是相同代码metadata晋升；真实玩家改编→撤出→改编恢复→删除四阶段均已完成，独立副本每阶段1h+存档；见[正式11](../native/iron_bridge/ARMY_LIFECYCLE_V11.md)。

军事通行权玩家写链使用 [native_diplomacy_actions.py](native_diplomacy_actions.py)：`native_diplomacy_send`、`native_diplomacy_reply` 分别授权发送和回复，原 `native_diplomacy_requests` 保持纯读。v5 底层 DLL 不改；发送只验证提交里程碑，不证明投递。详见 [PLAYER_PROPOSALS](../native/iron_bridge/PLAYER_PROPOSALS.md#explicit-player-send-and-reply-v5-backend)。

正式ArmyGroup树使用 [native_army_tree_actions.py](native_army_tree_actions.py) 和独立 `native_army_tree=true`；7/8/14 backend，不改变旧create4条件。支持同战区创建父组、添加未隶属army、撤出children；最后child撤出注销父ID。见[正式树14](../native/iron_bridge/ARMY_TREE_V14.md)。

常规贸易新建/取消须同时 `native_resource_trade=true`、`native_resource_trade_lifecycle=true`；旧开关仍是4正量调整，新动作显式5，Root完整玩家链已验。见[贸易5](../native/iron_bridge/RESOURCE_TRADE_V5.md)。

### 海空策略与联队拆并

- [native_air_navy_actions.py](native_air_navy_actions.py)：正式 air5／airlife2／navy4 的冻结绑定、wire、冲突、独立效果和查询；三个显式开关为 `native_air_operations`、`native_air_lifecycle`、`native_navy_operations`，默认均关闭。
- 时段、自动补充、维修优先级与自动分离维修是配置状态，不代表到达、支援或已经修好。
- 拆并使用 matching-save 同一次解析生成的私有基线引用；Post 后、clock 前一次正常存档验证型号数量／人力与整库存；不将完整 stock 放入模型。
- [native_information_requests.py](native_information_requests.py)：可选每国少量显式 I 类原生查询，配置 `native_information_queries`；需要 `native_country_systems` 和显式 matching-save，默认不调用额外接口。
- [native_air_superiority.py](native_air_superiority.py)：`native_information_queries: {"ENG":{"air_regions":[21]}}` 冻结当前玩家的原版空域汇总和制空份额，集合 `native_air_superiority` 可按地区 ID 查询。
- [native_air_telemetry.py](native_air_telemetry.py)：`native_information_queries: {"ITA":{"air_wings":[104]}}` 按联队冻结本国当前原版任务效率和有效飞机数；集合 `native_air_telemetry`。
- [native_division_template_assignment.py](native_division_template_assignment.py)：显式开启 `native_division_template_assignment`，查询现役师、选择已有模板，提议 `division.template.assign`。
- 另启用 `native_air_merge_experience` 后，`native_air_lifecycle` 提供原版合并容量和经验；支持两支同机场同库、不同训练经验的普通联队整并。详见[海空策略](../docs/NATIVE_CAMPAIGN.md#海空策略与同日联队库存验收)。
- [native_army_command_ability.py](native_army_command_ability.py)：普通军队限时指挥技能。`native_army_command_ability` 启用原版资格、逐军报价、施放及生效查询。
- [native_air_combat_report.py](native_air_combat_report.py)：本国视角 `native_information_queries.<TAG>.air_combat_regions`，给出原版空域 24 栏战果、损失和同小时存档中最近的本国出击记录。
- [native_fallback_actions.py](native_fallback_actions.py)：`native_army_fallback`，查询 `native_fallback_candidates`、`native_fallback_plans`；支持按相邻本国控制陆省绘制、显式整军后撤线替换、按根精确取消。构建和动作字段见[后撤线](../docs/NATIVE_CAMPAIGN.md#后撤线11950)。
- [native_amphibious_actions.py](native_amphibious_actions.py)：显式开启 `native_army_amphibious`。查询 `native_amphibious_candidates`、`native_amphibious_plans`、`native_amphibious_targets`；普通计划创建、换港、增删落点、原版启停和精确撤销。另启用 `native_army_amphibious_readiness` 查询 `native_amphibious_readiness` 的原版准备、到港、运输船和海区状态。
- [native_paradrop_actions.py](native_paradrop_actions.py)：开发线显式开启 `native_army_paradrop`；查询 `native_paradrop_candidates`、`native_paradrop_plans` 和 `native_paradrop_readiness`。原版空降计划新建、选/清目标、ID 撤销以及执行开关已接线，待运输机与伞兵齐备后实机写入。
- [native_air_region_coverage.py](native_air_region_coverage.py)：`native_information_queries: {"ITA":{"air_region_wings":[106]}}` 给当前本国联队的原版可达空域和覆盖省份数，并约束空域候选。
- [native_air_transfer.py](native_air_transfer.py)：`native_air_transfer_bases` 在 1.19.5.0 给出原版机场可用状态、容量、在驻及本国在途架数；`air.base.transfer` 提案预告拥挤，原版 Can 仍判是否可转。
- [native_air_reinforcement.py](native_air_reinforcement.py)：显式开启 `native_air_reinforcement`，查询同名集合，提议更改本国联队的补充优先级或可接受机型。两项各走其原版指令，不等于飞机已补入。
- [native_air_bombing_priorities.py](native_air_bombing_priorities.py)：开启 `native_air_bombing_priorities`，按本国联队和原版建筑分类设置或取消战略轰炸优先目标；同小时存档核对设置，不能据此推断出击。
- [native_navy_fleet_actions.py](native_navy_fleet_actions.py)：`native_navy_organization` 的正式提案、原版普通换编／新建舰队、独立读回与正常存档核对。旧 `native_navy_organization.py` 仍为旧版实验 SDK。
- [native_division_equipment.py](native_division_equipment.py)：`native_information_queries: {"ENG":{"equipment_divisions":[81]}}` 冻结该国正常现役师的装备现有量、编制目标与缺额。查询集合 `native_division_equipment`。

- [own_native_logistics.py](own_native_logistics.py)：`supply_availability` 和 `supply_hubs` 分别冻结省份剩余补给与中心／港口首都连接及实际瓶颈。[own_railway_topology.py](own_railway_topology.py) 另读本国控制区内的实体铁路和已铺等级。见[按需读取本国军情和补给](../docs/NATIVE_CAMPAIGN.md#按需读取本国军情和补给)。

- [native_visible_contacts.py](native_visible_contacts.py)：`land_contact_provinces` 冻结当前迷雾下的交战方陆师下限；`native_visible_land_contacts` 可按省查同国当前与上次确认。不开启则无额外调用。

- [native_supply_allies_actions.py](native_supply_allies_actions.py)：`native_supply_allies:true` 为本国普通中心／港口开放 `supply.allies.set {node_key,enabled}`。构建与存档范围见[补给节点盟友访问](../docs/NATIVE_CAMPAIGN.md#补给节点盟友访问)。

人工海空实链验收使用 [native_air_navy_acceptance.py](native_air_navy_acceptance.py)：显式当前副本 PID、同日 save／可复用解析 cache、人工目标 JSON、新目录和 `--execute`；不调用模型。输出 `live_acceptance.json` 包含 proposal／execution 两类审计及同日库存层。

### 正式7全资源贸易

独立flag `native_resource_trade_all_resources=true`，默认关闭且不与旧4/5 flags混用；[native_trade_backend.py](native_trade_backend.py) 按冻结block或显式plan选择ABI，[native_trade_actions_v7.py](native_trade_actions_v7.py) 实现纯适配规则。完整离线玩家链与双审计：`python -m unittest discover -s tools -p test_trade_all_resources_execution.py -v`。实际私有clone的参数化入口 [native_trade_acceptance.py](native_trade_acceptance.py)，fixture [trade.all-resources.acceptance.example.json](../configs/trade.all-resources.acceptance.example.json)。没有provider调用；由实机owner核对目标并显式运行。


## 军队正式扩展：21／24／33（默认关闭）

三个独立场景开关，不增加旧create4/reassign7/lifecycle11/tree14调用的前置条件：

| 开关 | backend | 玩家提议 | 冻结查询 |
|---|---|---|---|
| `native_army_commanders` | `native_army_commanders_v21` | `army.commander.set {group_handle,leader_handle}`；null解除 | `native_army_commanders`、`native_group_commanders` |
| `native_army_tree_extension` | `native_army_tree_extension_v24` | `army_group.delete {group_handle}`、`army_group.reparent {target_group_handle,army_handles}` | `native_registered_army_groups/theatres/units` |
| `native_army_plan_execution` | `native_army_plan_execution_v33` | `army.plan.execution.set {group_handle,enabled}` | `native_army_plans` |

需已加载7、8及所选backend。所有输入从本国fresh暂停capture绑定，提议build无玩法改变；正常NativeTurn在原请求journal中执行，独立全量读回后再推进／保存／审计。将领仅普通army正常任免，精确CPquote与扣费；1.19.5.0 已实机走通普通军任命与撤任，实际收费为 0，正费用仍未实测。树扩展仅同战区、父无将领/计划且所选child无计划，末child转出会注销空parent。计划仅普通顶层army全部直接leaf一起执行/停止，核对完整计划图、编制与立即完整unit/path；clock后跟踪相同对象和flags，不声称部队推进/攻击/到达。

计划33是已实测25的同正常命令实现，仅正式metadata晋升；已加载32的status曾正式，但命令回执保留旧ready:false，故玩家统一新op33。25实际样本为`0x5f300000035`/order225，不能沿用早期22/7举例。29/30/31的绘线/删除实验不接入软件玩家，不代表F完整。

实际游戏owner可运行 `tools/native_army_ef_acceptance.py`：与海空验收入口同参数，`--proposal-file`为显式`{country,type,args}`，`--matching-save`/`--parsed-cache`必须对应最新私有保存，`--output`须新目录，`--execute`才执行；各phase重新fresh capture、提议/build、revision、exact seal、NativeTurn、1h与验证保存、两审计。若动作已成功而后处理失败，用该模块`finish_fixture_postprocessing`，不重发Post或clock。详细边界见native/iron_bridge/ARMY_EF_PLAYER.md。

新建／解散普通地面联队：启用 `native_air_lifecycle`；在 1.19.5.0 中从 `native_air_deployment_bases` 和 `native_air_deployment_aircraft` 查询本国目标后，提议 `air.wing.deploy {target_state_id,equipment_variant_handle}`。原版根据该机型所属类别从库存配机；解散用 `air.wing.disband {wing_handle}`，目标来自 `native_air_lifecycle`。两项均用独立同小时存档核对实际飞机出入库。

联队附属本国陆军：1.19.5.0 加载 `iron_air_army_attachment_v1.dll`，启用 `native_air_army_attachment` 并提供本回合的同日期存档。从 `native_air_army_attachment_wings` 选已落地且有飞机的联队，从 `native_air_army_attachment_armies` 选普通陆军，提议 `air.wing.attach_army {wing_handle,army_handle}`；解除用 `air.wing.detach_army {wing_handle}`。附属是编制关系，不表示已经转场或出击。

取消在途转场（1.19.5.0）：加载 `iron_air_transfer_cancel_v1.dll`、启用 `native_air_transfer_cancel`，使用同小时存档，从 `native_air_transfer_cancel_wings` 选未附属陆军的本国在途联队，提议 `air.base.transfer.cancel {wing_handle}`。结果是 `cancel_pending` 时不要重发，等正常步进；仅 `cancelled_at_source` 表示目的已清除、联队留在原机场。

单师战略调动（1.19.5.0）：使用报告 `strategic_full_route_guard` 的 `iron_army_v1.dll`，启用 `native_army_orders`，提议 `division.strategic_redeploy {unit_id,target}`。原版 Can 验证路线；命令生效必须看到原版战略模式及路径末端等于目标。抵达另看实际所在省。旧 `army.redeploy` 不改含义。

## 正式17扩展生产（独立默认关闭）

`native_production_extended=true`选择[正式17玩家链](../native/iron_bridge/PRODUCTION17_PLAYER.md)，旧`native_production_lifecycle`仍为8。完整读数、分页、正常no-MIO Add/Set/Remove、req1/active0精确guard与两审计已接通；refit只读。无模型费三phase实机owner入口[native_production_acceptance.py](native_production_acceptance.py)，不带--execute仅预览；用最新matching save和解析wrapper，自动接Add创建的同一舰艇线。


## 整section前线生命周期35（显式opt-in）

`native_army_plan_lifecycle=true`默认关闭，backend `native_army_plan_lifecycle_v35`，基础读源7/8/front26。玩家目标`army.plan.front.create {group_handle,front_handle,section_id}`、`army.plan.front.delete {group_handle,order_id}`；查`native_army_fronts/native_army_plan_lifecycle`。Create 要求普通军无旧计划、全部成员及本国前线完整 section（0..100000）；Delete 要求唯一停止的 type2 叶节点、实际区段及全成员绑定，不另要求完整区段。报告 `direct_subordinate_front_lifecycle` 的 1.19.5.0 构建也支持同战区、直属集团军的普通军自有前线，不适用于元帅共享前线。标准旧版保持顶层独立军范围；type5 和进攻线不在 35 范围，33 启停及独立 38 入口不变。

35已过正式玩家create/delete两phase：`continuous_20261113/plan35_player/live_acceptance.json`，同一新order56被正常创建并删除，各1h/save与两审计通过。异步Post的effect=false/created_order_id=0不重发，用独立全量读回定位新ID，核完整图/编制/立即unit/path，再跟踪clock同实例。详[35合同与最新save/cache验收](../native/iron_bridge/ARMY_PLAN_LIFECYCLE_V35.md)。

闲置独立普通军的[双州区域防御](../native/iron_bridge/ARMY_AREA_DEFENSE_TWO_V1.md)另以 `native_army_area_defense_two=true` 启用，复用单州创建，再在唯一计划上增补第二州或精确撤销。

活跃舰线另用独立默认off `native_production_active_naval`，详见[19完整玩家链](../native/iron_bridge/PRODUCTION19_PLAYER.md)。正常active no-MIO跨definition Set/Remove、精确work/crew guard和真实损失审计；Prepared-source两phase入口`native_production_active_naval_acceptance.py`，不含Add或donor恢复。改 [剩余数量](../native/iron_bridge/PRODUCTION_NAVAL_AMOUNT_V1.md) 或 [指定部署港](../native/iron_bridge/PRODUCTION_NAVAL_DEPLOYMENT_V1.md) 使用各自独立开关。

验收入口的构造国切换共用[native_acceptance_control.py](native_acceptance_control.py)：海空、军队与生产fixture先正常切到目标国build，再恢复初始国进入执行；构造异常只恢复，不重发请求。

换本国机场：`native_air_transfer=true`，查`native_air_transfer`／`native_air_transfer_bases`，提交`air.base.transfer {wing_handle,target_state_id}`。沿用海空fixture与玩家入口，分别报告调动设置、在途和已抵达，详见[空军6](../native/iron_bridge/AIR_TRANSFER_V6.md)。普通事件注册窗口helper可显式选择原生5 backend，旧默认4不变；真实news.12的正常选择／关闭及续钟见[事件接续](../docs/普通事件原生处理接续.md)。

本国实际战斗宽度：`native_information_queries: {"ITA":{"battle_widths":true}}`使用[own_battle_information.py](own_battle_information.py)的正常只读v2，冻结分页集合`native_battle_widths`；默认无额外RPC或摘要字段，见[信息接续](../docs/I_后勤与作战观察接续.md)。


### 军事通行权放弃（H2）

`native_military_access_revoke_acceptance.py` 复用正式fixture入口，显式 `--participants SWI,ITA`、`--prepare-ai SWI`、`--execute` 才由游戏owner运行；默认dry-run。只放弃本国进入对方的许可，不撤回授予对方的许可。完整CLI、原journal后处理恢复、AI恢复与费用未知语义见 `native/iron_bridge/MILITARY_ACCESS_REVOKE_V2.md`。SDK旧exp1默认不变，正式backend显式 `native_military_access_revoke_v2`；campaign独立flag默认false。

## 普通进攻子图38（显式opt-in）

`native_army_offensive=true`默认关闭，backend `native_army_offensive_v38`，基础读源7/8与完整native_move；旧35/33不升级。Create目标`army.plan.offensive.create {group_handle,parent_order_id,province_ids:[ID]}`：仅普通顶层army唯一停止front、全members、无旧child，目标从fresh `native_army_offensive_targets`中选择一个正常合格相邻land省。Delete目标`army.plan.offensive.delete {group_handle,parent_order_id,auxiliary_order_id}`：正常删除对应aux/arrow/endpoint三实例，保留source front；查询完整`native_army_offensive`图。不含spearhead/空降/两栖和任意多段编辑。

正常队列Post不等于效果：独立全图定位实际三ID，冻结完整own图/编制/立即units/path。三ID映射持久写入即时事件、clock效果与原journal审计，不用连续ID猜测；clock后允许正常单位路径演进，仍精确核同图/实例/assigned。37已实际Create→Delete无clock恢复，38正式status/list/targets已smoke；38完整玩家两phase由Root验收。详见[38完整合同与两phase入口](../native/iron_bridge/ARMY_OFFENSIVE_V38.md)。

H2非参与者目标首次提议会补v5公开country_identity与H2定向pair读，明确写入提议修订；仅这个新usage需要已载v5。原participants H2调用依赖不变。`--proposal-only --execute`仅capture/补读/build/修订/原journal审计，没有Post/clock执行路径；无许可真实拒例见H2文档。


## 本国视角的国家情报账本

`native_information_queries: {"ITA":{"country_intelligence_targets":["ENG"]}}` 显式读取正常账本允许的陆军情报比例／师数区间，冻结集合 `native_country_intelligence`；沿用匹配存档与country_systems开关，默认不增加RPC。数值属于本国视角，不公开外国真值或逐师信息。SDK `country_intelligence.py`、原生v2与实际双视角证据见[接续文档](../docs/I4_本国视角情报估计接续.md)。

## 普通计划分配与整图执行40（显式opt-in）

`native_army_plan_management=true`默认关闭，backend `native_army_plan_management_v40`，读取依赖7/8＋完整native_move，不强引management/army1，也不改变33/35/38旧合同。动作`army.plan.assignment.set {group_handle,root_order_id,unit_handles:[own handle,...],assigned:bool}`限唯一停止leaf front的当前成员subset；`army.plan.graph.execution.set {group_handle,root_order_id,enabled:bool}`正常执行/停止sole front或source→arrow→endpoint＋aux真实图，aux不执行。查`native_army_plan_management`与`native_army_plan_management_targets`；targets是结构性输入，正常Ctor/Can仍由builder核验。加载报告 `direct_subordinate_execution` 的构建后，也可执行／停止本国同战区、直属集团军的普通军自有计划；不适用于元帅的共享前线、跨军成员或会连带更改父计划的命令。1.19.5.0 已实机验证同一子军的自有前线先执行、再停止（各推进 1 小时），父集团军、其他编组和本军师编制不变；这只证明执行状态，不代表已经行军。

`native_army_plan_chain_assignment=true`通过同一玩家入口补已有普通进攻链的成员分配／撤回。先查`native_army_plan_chain_assignment_targets`获取实际计划角色、师ID／当前位置和可分配／可撤名单，再提议`army.plan.chain.assign`或`army.plan.group.unassign`；不填全快照／底层守卫。42＋7/8目录即可，不要求打开旧management或组织flag。已有`native_army_ef_acceptance.py`复用为验收入口，详见[计划分配42](../native/iron_bridge/ARMY_PLAN_CHAIN_ASSIGNMENT_V42.md)。

首次enable只将unset activation date设为原Post日期，Stop不回滚；clock后保留同group/root/完整图实例、assigned与activation dates，仅单位/path允许正常随时间演进。即时/clock/执行审计持久`verified_plan_management_target`并核完整效果，不以queue ack代替效果。39已实际四次正常动作/清理，40已smoke；完整玩家四phase由Root执行。入口与恢复合同见[40玩家链](../native/iron_bridge/ARMY_PLAN_MANAGEMENT_V40.md)。


### 正常舰队母港（独立默认 off）

`native_navy_home.py` / `native_air_navy_actions.py` 的 `navy.home.set {fleet_handle,target_province_id}` 复用 sea_air 玩家 dispatcher 和 `native_air_navy_acceptance.py`。开关 `native_navy_home` 默认 false；capture 需要明确 matching save，查询 `native_navy_home` 与 `native_navy_home_ports`。港口是先按本国控制过滤的已知结构，提议时才走真实 normal gate/Can。设置母港不表示移泊，normal -1 range cache 不表示实际航程。独立 DLL 与完整验收、Root 接续见 [NAVY_HOME_V1](../native/iron_bridge/NAVY_HOME_V1.md)。

### 特遣舰队接战规则（默认关闭）

`native_navy_engagement.py` 复用冻结候选、同日存档和原钟核验。按本国任务选择原版有效档位；[配置与提议](../docs/NATIVE_CAMPAIGN.md#海军接战规则与立即维修)。`native_navy_repair_order.py` 管立即维修／取消，分别验证订单和同日目的港。新 `native_navy_movement.py` 通过原版选择、追加、取消单支队伍的航线；与旧桌面 `navy.move` 不同。参见[航线用法](../docs/NATIVE_CAMPAIGN.md#海军特遣舰队航线)。

### 全国补给、装备优先级与军队机动化（各自默认关闭）

沿用 `native_air_navy_actions.py` 的冻结提议和同日正式存档读回，查询名、配置与构建入口见[设置用法](../docs/NATIVE_CAMPAIGN.md#运输装备及军队机动化设置)。`native_supply_transport_priority.py` 管全国卡车补充，`native_equipment_priorities.py` 管装备补充和升级，`native_army_motorization.py` 管本国军队／集团军机动化，`native_land_equipment_priorities.py` 管本国征募项目和陆军战区装备优先级。

### 本国首都 hub 机动化（独立默认 off）

`native_supply_motorization=true` 启用 `native_supply_motorization_v2`；玩家只提交 `supply.motorization.set {node_key:[key0,key1],target:0|1|2}`。查询 `native_supply_motorization` 和既有 `logistics_supply_transport`；capture 要求 explicit matching save，单次 logistics parse 或完整 matching cache。完整当前值、缺项、日期和 played 由软件绑定。复用现有 `native_air_navy_acceptance.py` fixture/dispatcher，两类审计分别核原回执、同小时完整 native/saved countrymap，以及 clock 后目标保留；实际供给效果、成本、全国车辆需求单列。fresh DLL 与 Root 两 phase 步骤见 [supply_motorization_v2](../native/iron_bridge/supply_motorization_v2.md)。


## 本国基本征募正式3（默认关闭）

`native_recruitment=true` 使用 [native_recruitment_actions.py](native_recruitment_actions.py)：玩家仅给本国模板创建一条训练线、指定 conveyor 正常选合法位置／Remove／Deploy；amount raw 不解释循环次数，不改训练。`native_recruitment_templates` 提供本国模板，`native_recruitment`先给队列概览；按`lines_offset/line_count`分页查`native_recruitment_lines`的matching-save训练、人力、装备原始结构。正常同小时完整保存验证真实队列／生成师ID与装备跨库存／训练／师总账，freepool未知保留unknown；clock仅验证同实例。实机owner入口 [native_recruitment_acceptance.py](native_recruitment_acceptance.py) 复用成熟E/F fixture及双审计；未带`--execute`仅预览，详见[正式3接续](../native/iron_bridge/recruitment_v3.md)。
