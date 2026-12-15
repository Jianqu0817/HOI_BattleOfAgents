# 原生 API（当前阶段）

IRON 的 Windows 原生桥通过本地命名管道收发请求，由 HOI4 主线程在原版 Tick 返回后派发。Python 客户端是 `tools/native_rpc.py`；桥接协议和可用操作见 `native/iron_bridge/README.md`。

## 构建与版本

- Windows x64；Visual Studio 2022 的 MSVC x64 C++ 工具和 Windows SDK。构建脚本通过 `vswhere` 定位 Visual Studio，并调用 `vcvars64.bat` 与 `cl.exe`，使用 C++20。
- 本机当前 MSVC 工具集为 `14.44.35207`；构建脚本不把该次要版本硬编码为唯一允许版本。
- MinHook 源码位于 `.deps/minhook`，固定 revision `c3fcafdc10146beb5919319d0683e44e3c30d537`。
- 首次运行 `pwsh -File native/iron_bridge/setup-dependency.ps1` 获取该版本；已有其他版本会拒绝覆盖。
- 桥接支持 HOI4 1.19.4.2（`6ae9f874_35ea878`）和 1.19.5.0（`6aec984b_35ea878`）的[精确 Windows 构建](../native/iron_bridge/game_build.hpp)。旧版仍走窗口 Tick；新版走活跃游戏 idler。原版主菜单需要构建时启用 `-FrontendPump`。不匹配的可执行文件不安装 hook；桥接通过不等于所有模块都支持该版本。
- 1.19.5.0 已迁入前端（含保存并返回主菜单）、控制与时钟、公用观察、普通陆师停令／改令及符合原版条件的战略调动、直属普通军自有前线的创建／删除／启停、普通陆军将领任免、普通集团军转隶和删除、普通陆军建军／分离／解编／调师、常规进攻线创建及启停和删除、普通师征募入队／选点／取消、普通空军转场及取消／空域／任务／时段及强度、同装备池联队拆并、库存建队／解散及联队附属本国陆军，以及特遣舰队任务和母编队海区分配。普通无 MIO 军工产线可新增、换型、增减请求工厂并移除。外交、内政、科研与国策仍限已接入的读接口；海运及海军专用航线和维修未在新版开放。原 1.19.4.2 权限不变。
- `pwsh -File native/iron_bridge/build.ps1` 只编译，输出默认在 `runs/native-build`；不会连接或注入游戏。`python tools/test_native_rpc.py` 使用自有合成测试宿主。

## 请求和回执

管道名为 `\\.\pipe\iron-native-<PID>`，每连接发送一行 UTF-8：`request_id<TAB>operation<TAB>payload<LF>`。ID 限 1–64 个 ASCII 字母、数字、`-`、`_`、`.`。同一桥接进程内，相同 ID 与内容重取原回执；相同 ID 改内容会拒绝。Python 客户端不自动重试。传输超时表示结果未知；保留原 ID 查询回执，不要换新 ID 重发动作。

顶层 JSON 的 `ok` 表示 RPC 是否成功派发；`native_move` 的 `result` 是嵌套 JSON，必须再检查其中的 `ok`。回执文本层强制 JSON 可读：桥接和事件 sidecar 拼接回执前校验 UTF-8，非法字节（如 cp1252 模组文本）按字节转义为 `\u00xx`，合法 UTF-8（含中文）原样通过；校验只保护回执可解析，不修复文本语义。worker 线程的派发或拼装异常不终止游戏进程，改为回 `native_exception` 错误回执。`build_unit TAG UNITID FROM TO` 只构造、核验并销毁命令，不提交。`post_unit ...` 提交普通移动命令，队列接受回执只说明命令被接受。单位后续路径和位置变化需另用 `inspect_unit TAG UNITID` 读取；当前位置等于目标省份才证明到达。若仍有路径，应继续记录后续行军，不能标为停留。`units TAG` 列出当前控制国家的单位快照。

2026-11-08 已在当前 Windows 游戏中验证普通移动、控制国与 AI 切换、存档、宣战目标提交，以及空军任务与海军区域命令。回执只说明原版命令队列接受；效果需另行读取游戏状态。详情见 [NATIVE_ACCEPTANCE.md](NATIVE_ACCEPTANCE.md)。此 API 不提供 UI 或控制台回退路径。

新增陆军扩展用`native/iron_bridge/build-army.ps1`构建，向当前进程加载后查询`native_army_v1 status`。它提供正常队列停令、批量停令、改令和港到港海运，并以游戏完整句柄解析支持新征师。CLI入口为`army-stop`、`army-replace`、`army-transport`、`army-redeploy`；详见[调用契约、恢复与实局证据](../native/iron_bridge/ARMY_ORDERS.md)。旧普通移动入口仍保持原有空路径契约。

`tools/native_game.py` 提供带本地执行记录的类型化入口，检查两层 `ok`，先写意图再提交，已收回执的请求不会重发。例如：

```powershell
python tools/native_game.py --pid <PID> --journal runs/native_trial --request-id observe_1 units AUS
python tools/native_game.py --pid <PID> --journal runs/native_trial --request-id build_1 build AUS 1001 688 3684
python tools/native_game.py --pid <PID> --journal runs/native_trial --request-id move_1 move AUS 1001 688 3684
```

示例中的单位和位置只对应验收时的局面，使用前必须重新读取。桥接回执缓存仅在本次游戏进程有效；重启游戏后不得用未解决的旧请求继续提交。

原生时钟扩展通过 `native/iron_bridge/build-clock.ps1` 单独构建，加载 `iron_clock_v1.dll` 后注册 `native_clock_v1`。`status` 读取暂停和剩余小时；`build_pause` 仅检查暂停命令构造；`step HOURS` 先设置引擎定时暂停，再提交普通取消暂停命令。日期原始值由 `native_control_v1` 的 `status TAG` 提供。

控制与存档 sidecar 通过 `build-control.ps1` 构建，注册 `native_control_v1`；外交通过 `build-diplomacy.ps1` 构建，注册 `native_diplomacy_v2`；海空军通过 `build-air-navy.ps1` 构建，注册 `native_air_navy_v2`。加载 sidecar 后先查询 `main_status` 和对应操作的只读状态，再用唯一 request ID 执行。必须显式选择正在运行的游戏 PID 并使用 injector 加载 DLL；加载成功不等于注册就绪，需查询操作确认。可用 payload 与验收范围见 [桥接说明](../native/iron_bridge/README.md)。

控制验收中，AUS、GER、FRA、ITA、SWI 的控制权依次切换，五国 AI 均关闭且逐国读回；全局 AI 标志仍为开启。另验证 AUS 存档请求并独立确认生成的 51 MB 文件。日期原始值 `60762794` 解码为 `1936-05-24T02:00:00`；存档文本为 `1936.5.24.3`，其小时字段采用不同编号，回合推进按原始小时差核对。

五国批量执行入口及视频事实记录见 [NATIVE_TURN.md](NATIVE_TURN.md)。空军效果核验检查请求的任务位是否启用或停用，并保留完整实际掩码；游戏可以自动取消互斥任务。

五国模型聊天、密封决策与裁判现已接入 `tools/native_campaign.py`，并完成五个 360 小时回合，见 [使用说明](NATIVE_CAMPAIGN.md) 与 [实局验收](NATIVE_CAMPAIGN_VALIDATION.md)。旧 UI 执行器已移除。本次未把任务设置验收等同于真实海空战。

## 净地图与镜头

`pwsh -File native/iron_bridge/build-view.ps1` 构建独立的 `iron_view_v3.dll`。
向当前游戏 PID 加载后，用 `tools/native_view.py` 读取状态、隐藏 HUD、锁住镜头和定位省份。
它通过主线程调用游戏自身的显示／相机函数，不发送按键、不移动鼠标、不抢焦点。

```powershell
python tools/native_view.py --pid YOUR_PID --journal runs/YOUR_MATCH/view --request-id view-status status
python tools/native_view.py --pid YOUR_PID --journal runs/YOUR_MATCH/view --request-id view-lock lock_camera 0 1
python tools/native_view.py --pid YOUR_PID --journal runs/YOUR_MATCH/view --request-id view-frame frame_province 671 90
python tools/native_view.py --pid YOUR_PID --journal runs/YOUR_MATCH/view --request-id view-hide hud 0 1
```

以上状态参数须以本次读回为准；`hud` 的 `1` 表示隐藏。修改要求游戏暂停。
定位请求返回后，等镜头停稳，从 OBS 预览确认拍到目标区域，再启动录制。
蒂罗尔军事镜头用高度 90：山口、前线和部队活动占据主要画面。高度 310 的中欧全景只用于交代五国位置，不代替战场近景。
恢复手动观看时，先查询状态，再用 `hud 1 0`、`lock_camera 1 0`。

另用 `build-map-view.ps1` 构建并加载 `iron_map_view_v1.dll`，可原生读取、切换地图模式。先运行 `map_status`，用读到的旧模式、`date_raw` 和 `country_index` 执行切换，例如：

```powershell
python tools/native_view.py --pid YOUR_PID --journal runs/YOUR_MATCH/view --request-id view-map-read map_status
python tools/native_view.py --pid YOUR_PID --journal runs/YOUR_MATCH/view --request-id view-map-supply map_mode default supply 60791051 2
```

接口用独立读回核对地图模式、日期、玩家与暂停。默认、补给、空军和海军模式均已核对原版实画面。空军模式突出空区／机场／联队，海军模式突出战区舰种、港口和航线；原版会按模式淡化部分其他计数器。需展示陆军编制时用默认模式并保持完整 HUD。见[同镜头对照](../runs/api_completion_20261126/recording_view/mediterranean_modes/visual_acceptance.json)。

要打开本国省份面板，用 `build-map-view.ps1 -ProvincePanel` 构建并加载 `iron_map_view_v2.dll`。先查询 `province_panel_status`，再在暂停的默认地图上运行 `show_province OLD_OR_DASH NEW DATE_RAW COUNTRY_INDEX`。若面板未打开，旧省份参数用 `-`；否则用实际省 ID。命令核对最终省和州，不移镜头。见[桥接说明](../native/iron_bridge/README.md#map-modes-with-the-full-hud)。

## 模型输出与原始记录

私信回复若仅漏写顶层 `country`，严格聊天路由可从该次隔离请求绑定的国家补齐身份字段，记录 `bound_reply_author.v1` 回执；正文、收件人和原始响应保留。显式写错国家仍拒绝，密封动作不使用这项处理。

原生密封请求的身份字符串若被模型插入换行或空白，只有移除空白后与本次观察原值完全一致时才接受，并记录 `observation_identity_whitespace.v1`。旧日期、不同观察 ID 仍拒绝；动作、参数、理由和原始响应不改写，裁判审核的是规范化后实际执行的完整请求。离线审计会重新推导并核对这两类格式回执。

若仅场次号写错、其余四项身份均精确匹配本次观察，允许原模型做一次有缓存的场次号确认。确认只能替换 `match_id`，任何动作、理由或其他字段变化都拒绝；原响应、确认请求和裁判审核后的请求分别留档。

## 国家经营扩展

当前 Windows build 的基础经营 sidecar 为 `native_research_focus_v2`、`native_production_v1`、`native_politics_v2`，支持科研与国策选择、现有生产线请求量／绝对优先级、经济／贸易／征兵法律替换。另有显式开启的 `native_construction_v2` 建设队列排序／取消、`native_construction_add_v5` 州建筑单级入队、`native_decisions_v5` 普通决议选择和 `native_progression_v4` 连续国策选择／停止；先读各自 `status`，仅 feature 为 true 才使用。军工产线生命周期由正式LC8独立开启；资源贸易由下述正式v4独立开启，顾问任免由下述正式9独立开启。省建筑／铁路种类及目标决议／任务尚未在此基础经营入口开放。

连续国策通过配置 `native_progression=true` 接入冻结观察、v6 自主提议和密封执行。选择会按原版行为取消普通国策，停止不会恢复普通国策；原生定义的基础每日政治力费用与国家净政治力收入分别记录。本国模板、军队组和新版学说等读取由 `native_country_systems=true` 开启，同一次存档解析后仅投影本国详情。

占用中的科研槽可另外通过 `native_research_replace=true` 和 `native_research_replace_v2` 正常替换，动作绑定槽号、精确旧科技和新目标；旧科研选择仍保持“空槽选择”的合同。见[科研替换](../native/iron_bridge/RESEARCH_REPLACE.md)。

陆军编制创建通过 `native_army_organization=true` 和 `native_army_organization_v4` 单独开启，不依赖经济经营开关。玩家可提议 `army.create {unit_ids:[...]}`，从同一战区内未编组的本国师创建军队；实际句柄、成员和数量由冻结观察绑定。已过实际提议／build／密封／正常提交／成员与旧组保留读回／推进一小时／存档链路。当前读取覆盖所有受控师及其非空军队；空军队、集团军树、成员改编和删除不在此正式切片内。见[编制接口](../native/iron_bridge/ARMY_ORGANIZATION_V4.md)。

外交来件读取通过 `native_diplomacy_requests=true` 和 `native_diplomacy_requests_v5` 开启：各国只收到自己作为当前收件方的军事通行请求，简报显示数量，`native_diplomacy_inbox` 提供冻结分页明细。未知字面国家标签保留索引，不把本地化显示名当TAG；其他原生来件仅计数，不泄露未支持条款。发送／回复另以 `native_diplomacy_send`／`native_diplomacy_reply` 显式开启，原纯读开关不授予写权限；入队、投递和关系成立分别记录。见[外交切片](../native/iron_bridge/DIPLOMACY_REQUESTS_EXPERIMENT.md)。

原生槽号／完整生产线 handle 来自当前进程；`expected_date`、旧项目／请求量／优先级、政治力及费用作为提交守卫。新命令通过正常构造器、引擎 `CanExecute` 与主线程队列，不使用原始改值。选择科技／国策不等于完成，修改请求量不保证实际产能增加，法律恢复是再次付费。

Python 统一入口 `NativeGame.management_status / management_state / management_action`；动作默认拒绝，必须显式传 `enable_management_actions=True`。先 `construct_only=True`，再在有执行授权时提交；未知回执保留原 ID，停止而不换 ID 重发。完整配置、模块构建与实机证据见[国家经营接口](../native/iron_bridge/COUNTRY_MANAGEMENT.md)。

## 已有军队成员与登记目录（独立开关）

`native_army_reassignment=true` 开放 `army.reassign {target_army_handle,unit_ids}`；`native_army_hierarchy=true` 只公开本国完整登记目录。新链路需要正式7和只读8，旧 `native_army_organization=true` 的create4保持独立，不因此要求新模块。

冻结查询 `native_registered_army_groups` / `native_registered_army_theatres` / `native_registered_army_units` 合并正式7的师身份/backlink与8的完整战区登记数组；范围包含登记空组，不涵盖全局不可达heap。重编只支持同一战区的普通顶层军队，来源军队须保留成员。软件绑定完整before、日期、target全成员和每师旧parent；一个国家每轮只能有一个编制修改，且不能与所选师移动/停止冲突。效果核验比较完整本国登记结构和师成员，不把Can或队列accepted当成功。

`native_army_lifecycle=true` 使用正式11，开放 `army.detach {source_army_handle,unit_ids}` / `army.delete {source_army_handle}`；仅普通顶层军队。撤出最后成员或Delete会注销source原ID，重建会有新ID。exp9构造器崩溃版本已撤回，exp10修正CArmy*输入后已完成三类真实效果验收；11仅晋升metadata。真实玩家改编→撤出→改编恢复→删除四阶段已完成，每阶段capture/proposal/audit/seal/NativeTurn/1h/存档通过，证据`runs/full_api_20261112/resume_20261112/army_player_chain/live_acceptance.json`；见[正式生命周期](../native/iron_bridge/ARMY_LIFECYCLE_V11.md)。

## 既有手动资源贸易（独立开关）

`native_resource_trade=true` 独立启用正式 `native_resource_trade_v4`，不要求旧场增加模块或开启经济经营动作。v6玩家查询 `native_trade_contracts`（完整本国进口）及 `native_trade_candidates`（当前selected-resource正常行）；提议 `trade.import.quantity {resource_native_index,exporter_native_index,quantity}`。软件绑定本轮own native index、日期与现有合同e0，再做fresh正常gate/max/quote/budget和正常build；quantity是正的总资源量，不是CIC或增量。新建与归零不开放。

冻结 `trade_native` 块经修订观察、密封请求进入原有NativeTurn，不另设执行器。按(resource index, exporter index)比较完整合同，不能按会重新排序的ordinal绑定；原生费与合同e4核对，资源数量由匹配存档另验。正常调整重建对象，恢复经济量不恢复原合同ID或recalc元数据。

当前实机后端证据为ITA←GER coal16→8→16、CIC2→1→2和其他合同保留；formal4已在当前独立进程注册并status/inspect通过，新的完整玩家共享链实机证据由Root接续。国家／卖方／资源样本不是白名单；其他资源尚无本轮实机覆盖。trade wire使用完整nativeindex，可指向动态出口国；完整节目玩家标签仍沿用原控制接口三大写字母合同，D01玩家全链未验。接口、DLL、离线全链及验收范围见[RESOURCE_TRADE_V4](../native/iron_bridge/RESOURCE_TRADE_V4.md)。

## 顾问任免（独立开关）

`native_advisors=true` 独立启用 `native_advisors_v9`，默认关闭，不给旧场增加模块要求。冻结块 `advisor_native` 当前只采集army_chief；`native_advisor_candidates/native_advisor_roles` 提供本国候选与完整active set。v6协议提议 `advisor.change {role,old,new}`：Add old=`-`，Remove new=`-`。软件取真实 native quote 填入全部日期、余额、费用和 CP context 守卫，模型不能填费用；同批 PP/CP/角色冲突拒绝。

CP一次性费用、signed分配和中间上限截断分别保留；必须核对selected、完整PP、最终CP、signed总分配和上限，不能把queue accepted或零一次性CP当作效果。非空任免脚本或资源相关/动态traits明确拒绝；其他未采集role不自动改成army_chief。正式9已修复非目标role中文普通将领阻断；ITA生命周期和GER当前候选读证的范围见[顾问正式9](../native/iron_bridge/ADVISORS_V9.md)。

### 军事通行权玩家发送／回复

- 原 `native_diplomacy_requests=true` 保持纯读，不授予发送或回复权限。
- `native_diplomacy_send=true` 开启 `diplomacy.access.send {recipient}`；`native_diplomacy_reply=true` 开启 `diplomacy.access.reply {incoming_handle,decision}`，decision 为 accept/reject。仅支持军事通行权。
- 两者复用正式 `native_diplomacy_requests_v5`，从冻结查询进入原生 probe/build，再由修订观察中的精确候选密封。冻结 PID/creation_time、当前日期、本国与对方身份；回复额外绑定精确 wrapper/action/原始 action_date。跨日期 pending 需重新采集，重启需新观察，不复用旧 handle。
- 发送只以 `submission_verified` 确认本 DLL 的正常 Post 记录，`effect_verified=false`；兼容结果 `status=submitted`、`effect_status=unknown`。投递和对方决定始终 unknown。sender 不读取 recipient inbox，不从无关系推断拒绝；本地记录不是持久 outbox。
- 接受须 actor-owned 请求方向关系精确生效；拒绝须真实来件处理且双方向关系保持基线。费用／冷却 null。未知回执停在原步骤，不自动重发。

协议与离线全链测试：[PLAYER_PROPOSALS](../native/iron_bridge/PLAYER_PROPOSALS.md)、`tools/test_diplomacy_player_execution.py`。

未参赛国家也可作为 send 的原生TAG目标。软件仅在当前sender同日补采该单个目标的公开身份、本模块Post证据和定向关系，经journal审计纳入修订观察；不扩参赛名单、不切到目标、不动其AI、不读其inbox。clock期间合法出现effect_active不会使提交记录失效，也不会把send升级为外交效果已验证。

后续capture在native_diplomacy_send启用时复用现有NativeGame journal中本国已提交／未决post_access目标，保留未参赛目标的sender-only查询。outgoing_target_index版本为iron.diplomacy-own-targets.v1；query行以historical_submission_sources单列历史来源，和当前DLL本地Post证据分开。重启后仍可查旧目标，local证据缺失保持unknown且不允许自动重发；pending intent只记unknown，他国journal不进入本国观察。旧pure-read flag不扫描journal。

本轮实机玩家链：FIN→ITA接受与IRE→GER拒绝见 `runs/full_api_20261112/diplomacy_player_20261112/final_schema_chain/live_acceptance.json`；非参赛BEL→ENG及后续无重发结果查询见同目录 `outside_target_chain/live_acceptance.json`、`followup_acceptance.json`。全部选择为人工fixture、provider调用0；send保留submitted／unknown，reply按真实处理与方向关系验收。完整证据说明见[外交接口验收](../native/iron_bridge/DIPLOMACY_REQUESTS_EXPERIMENT.md#本轮玩家链实机验收)。

## ArmyGroup树：独立正式14

`native_army_tree=true` 加载正式7／只读8／正式14，开放 `army_group.create {army_handles}`、`army_group.assign`／`army_group.remove {target_group_handle,army_handles}`。同战区普通top-level army可创建父组／加入父组；只撤出当前children，最后child撤出自动注销父ID。全部师仍留在各自普通army，和移动／作战计划分开。旧create4及旧编制flags没有新增模块条件。

冻结查询沿用 `native_registered_army_groups/theatres/units`；正常build、修订观察、精确密封、NativeTurn整树效果、创建实例和clock后保留均已离线贯通。12/13对应底层已经Root实际验收，14合并metadata；真实玩家三phase已完成，证据army_tree_player_v14/live_acceptance.json。见[正式树14](../native/iron_bridge/ARMY_TREE_V14.md)。

## 常规贸易新建／取消：独立正式5

同时开启 `native_resource_trade=true`、`native_resource_trade_lifecycle=true`，加载原4观察和新5生命周期，才开放 `trade.import.create {resource_native_index,exporter_native_index,quantity}`／`trade.import.cancel {resource_native_index,exporter_native_index}`。只开旧flag仍使用原4正数量调整，不查询5。Root已完成两动作的完整玩家链及每阶段1h/存档/审计；仅正常已初始化出口候选与当前资源，不把合同创建当运输抵达。详[贸易5](../native/iron_bridge/RESOURCE_TRADE_V5.md)。

## 全资源贸易正式7（独立启用）

`native_resource_trade_all_resources=true` 选择 `native_resource_trade_v7`；旧 `native_resource_trade` 和 `native_resource_trade_lifecycle` 保持4/5，不能与新开关混用。冻结 `trade_native.backend` 明确记录7，修订与提议重构从冻结block选backend，密封计划携带新flag，执行与审计只按该计划选择operation，不从回执猜。查询 `native_trade_candidates` 使用 `RESOURCE:EXPORTER` ID，集合覆盖全部已初始化tab；取消按完整本国合同而非卖方候选绑定。正数量fresh gate/max/quote、零数量正常取消路由、完整独立经济目录效果及展示恢复分别核对。

私有进程验收用 `tools/native_trade_acceptance.py --pid PID --creation-time FILETIME --fixture configs/trade.all-resources.acceptance.example.json --output <全新目录> --save-dir <私有clone保存目录>`；参数例固定sample身份，执行前维护者核对当前合同与候选。脚本不注入、不操作前台、不调用模型，每phase走capture→proposal build→重构审计→revision/seal→NativeTurn→1h/保存→执行审计。已有完成phase只审计，不重发；不完整phase要求人工核对原request。详[正式7](../native/iron_bridge/RESOURCE_TRADE_V7.md)。


## 普通军队将领／集团军扩展／计划flags：21／24／33

默认关闭，分别启用`native_army_commanders`、`native_army_tree_extension`、`native_army_plan_execution`。加载7/8及相应21/24/33；旧create4、reassign7、lifecycle11、tree14无需新增模块。

- `army.commander.set {group_handle,leader_handle}`：null解除；仅普通army，正常GUI资格与原生CP报价/精确扣费。查`native_army_commanders/native_group_commanders`；实际费用样本0，正费用未实测。
- `army_group.delete {group_handle}`、`army_group.reparent {target_group_handle,army_handles}`：同战略战区，父无将领/计划、所选child无计划；查`native_registered_army_groups/theatres/units`。末child转出正常注销旧父ID，Delete保留普通children。
- `army.plan.execution.set {group_handle,enabled}`：仅普通顶层army全部直接leaf一起执行/停止；查`native_army_plans`。立即核对完整图、编制与unit/path；clock后核相同对象/flags和编制，允许路径正常演进，不代表进攻/推进/到达。

纯adapter→fresh capture/query→v6提议/build→revision/exact seal→NativeTurn→独立全效果→clock/save→原journal重构及执行审计均接通。33仅晋升已实测25正常命令路径，替代已加载但命令回执ready字面旧值的32；25实际样本5f3/order225。21/24/33正式玩家六phase已过，见`continuous_20261113/army_ef_player/commander_plan_acceptance.json`与`army_tree24_player/live_acceptance.json`。29/31保留实验入口，已验type2前线生命周期经正式35发布，见下节。

显式人工实机验收入口`tools/native_army_ef_acceptance.py`，参数与海空入口相同；后处理失败可调用`finish_fixture_postprocessing`续审，禁止重发已成功Post或clock。模块、费用、effects和具体运行合同见[军队玩家接线](../native/iron_bridge/ARMY_EF_PLAYER.md)。

## 生产正式17：独立opt-in玩家链

`native_production_extended=true`（默认false）选正式`native_production_v17`，不改变旧LC8开关。17的完整list/models/org/current-cap/refit只读进入短摘要和分页；玩家目标经normal build、revision、exact seal、NativeTurn完整立即effects、clock、save与两journal审计。new naval真实requested=1/active=0；不增加requested0前置，始终精确绑定请求量。非空MIO、active naval及refit写仍pending。接口、无模型费三phase实际验收参数与恢复边界见[17玩家链](../native/iron_bridge/PRODUCTION17_PLAYER.md)。


## 整section前线生命周期35（显式opt-in）

`native_army_plan_lifecycle=true`默认关闭，backend `native_army_plan_lifecycle_v35`，基础读源7/8/front26。玩家目标`army.plan.front.create {group_handle,front_handle,section_id}`、`army.plan.front.delete {group_handle,order_id}`；查`native_army_fronts/native_army_plan_lifecycle`。Create限普通顶层army无旧plan、全部成员、正常own front完整section 0..100000；Delete限唯一停止type2 leaf、精确实际range与全成员绑定，不额外要求full range。35不含type5/parented/进攻线，旧flags和33执行/停止不变；普通进攻子图由独立38开关提供。

35已过正式玩家create/delete两phase：`continuous_20261113/plan35_player/live_acceptance.json`，同一新order56被正常创建并删除，各1h/save与两审计通过。异步Post的effect=false/created_order_id=0不重发，用独立全量读回定位新ID，核完整图/编制/立即unit/path，再跟踪clock同实例。详[35合同与最新save/cache验收](../native/iron_bridge/ARMY_PLAN_LIFECYCLE_V35.md)。

## 活跃舰线19玩家接口

独立默认off `native_production_active_naval`，提议`production.naval.active.model`只给line/target、`production.naval.active.remove`只给line。冻结绑定完整真实work/crew/active/requested；零work合法，正常跨definition Set及Remove走19 op。query与双审计、完整Root入口见[19玩家合同](../native/iron_bridge/PRODUCTION19_PLAYER.md)。旧8/17不变，非空MIO/refit写仍pending。

## 普通进攻子图38（显式opt-in）

`native_army_offensive=true`默认关闭，backend `native_army_offensive_v38`，基础读源7/8与完整native_move；旧35/33不升级。Create目标`army.plan.offensive.create {group_handle,parent_order_id,province_ids:[ID]}`：仅普通顶层army唯一停止front、全members、无旧child，目标从fresh `native_army_offensive_targets`中选择一个正常合格相邻land省。Delete目标`army.plan.offensive.delete {group_handle,parent_order_id,auxiliary_order_id}`：正常删除对应aux/arrow/endpoint三实例，保留source front；查询完整`native_army_offensive`图。不含spearhead/空降/两栖和任意多段编辑。

正常队列Post不等于效果：独立全图定位实际三ID，冻结完整own图/编制/立即units/path。三ID映射持久写入即时事件、clock效果与原journal审计，不用连续ID猜测；clock后允许正常单位路径演进，仍精确核同图/实例/assigned。38完整玩家两phase已实测通过，各80项审计；实际aux61／endpoint62／arrow63按图定位并正常同aux删除，source57随后正常35清理。详见[38完整合同与两phase入口](../native/iron_bridge/ARMY_OFFENSIVE_V38.md)。


## 本国视角的国家情报估计

显式 `native_information_queries` 的 `country_intelligence_targets:["ENG"]` 读取当前玩家正常账本允许的陆军情报比例和师数区间，查 `native_country_intelligence`。默认不请求，不进入主持私有上下文；区间来自引擎及真实显示资格，不从外国存档真值生成。需已加载只读v2、匹配保存和country_systems。见[I4使用与真实双视角证据](I4_本国视角情报估计接续.md)。

## 普通计划分配与整图执行40（显式opt-in）

`native_army_plan_management=true`默认关闭，backend `native_army_plan_management_v40`，读取依赖7/8＋完整native_move，不强引management/army1，也不改变33/35/38旧合同。动作`army.plan.assignment.set {group_handle,root_order_id,unit_handles:[own handle,...],assigned:bool}`限唯一停止leaf front的当前成员subset；`army.plan.graph.execution.set {group_handle,root_order_id,enabled:bool}`正常执行/停止sole front或source→arrow→endpoint＋aux真实图，aux不执行。查`native_army_plan_management`与`native_army_plan_management_targets`；targets是结构性输入，正常Ctor/Can仍由builder核验。

首次enable只将unset activation date设为原Post日期，Stop不回滚；clock后保留同group/root/完整图实例、assigned与activation dates，仅单位/path允许正常随时间演进。即时/clock/执行审计持久`verified_plan_management_target`并核完整效果，不以queue ack代替效果。39已实际四次正常动作/清理，40已smoke；完整玩家四phase由Root执行。入口与恢复合同见[40玩家链](../native/iron_bridge/ARMY_PLAN_MANAGEMENT_V40.md)。
