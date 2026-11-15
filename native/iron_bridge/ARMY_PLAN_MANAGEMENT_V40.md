# 正式普通计划管理40

## 交付与实机依据

- DLL：`runs/full_api_20261112/army_organization/build_plan_management_v40/iron_army_plan_management_v40.dll`
- op：`native_army_plan_management_v40`；builder：`native/iron_bridge/build-army-plan-management-v40.ps1`
- 纯adapter：`tools/native_plan_management_actions.py`；tests：`tools/test_native_plan_management_actions.py`
- 基础读取依赖7/8与完整native_move。35/38只是正常准备/清理source和offensive样本的既有能力，不是40读取的新增前置。

40构造/资格/Can/queue/执行实现与实际39相同，仅新op与正式metadata：ready/abi_ready/live_validated=true，experimental=false；scope仍为stopped sole-leaf front的own subset assignment及普通source＋一条offensive child子图的whole execution/stop。39/38/35/33源码、已载artifact和SDK入口冻结。

Root真实39证据均在`runs/full_api_20261112/resume_20261113_night/`：

| 样本 | 结果 | 精确影响 |
|---|---|---|
| `manage39_assignment/live_acceptance.json` | accepted=true | source64 subset撤／还；完整原图、编制、全部units/path精确恢复 |
| `manage39_execution/live_acceptance.json` | accepted=true | source64及新arrow67／endpoint66正常执行／停止；aux65不执行；normal inverse核验通过，first-activation date正常保留 |
| `manage39_cleanup/live_acceptance.json` | accepted=true | 正常38删除aux65及对应arrow67／endpoint66，再35删除source64；所有其他计划/编制/units/path保持，pending_cleanup=null |

以上均paused/raw60793855，无clock/provider调用。40已由Root单次加载并status/list ITA通过，证据`next_batch_reads/manage40_{status,list}.json`（3groups、无临时plans）。共享接线与正式四phase玩家实机链已通过，40的clock证据见末节；39仍是历史无clock依据。

## Scope与普通目标形状

- `army.plan.assignment.set`：`{group_handle,root_order_id,unit_handles:[typed_handle,...],assigned:bool}`。false正常撤分配，true正常分配回。目标是唯一停止的普通leaf front；selection是非空distinct当前own army成员subset，不是必须全members，也不是UI选中状态。已达到该assignment状态的单位拒绝，不隐式跳过。
- `army.plan.graph.execution.set`：`{group_handle,root_order_id,enabled:bool}`。normal whole-group command递归普通children；支持sole front leaf，或已验source→arrow→endpoint＋对应aux四节点图。root/arrow/endpoint executing一起变化，geometry aux不执行。整个可执行图已达到目标flags时拒绝。
- ordinary unparented army、own注册图、完整frozen source/geometry/assigned/inventory与7/8编制、native_move全部单位/path始终核验。特殊两栖/空降/spearhead、parented、任意多root/多分支及复杂child assignment未发布。

准确GUI／Ctor／Can身份沿用[39 PE与协议证据](ARMY_PLAN_MANAGEMENT_EXP_V39.md)：Assign ctor18c7860/Can18de970，Unassign ctor18cb040/Can18e0240，Execute ctor18c8c50/Can18defb0，正常queue22c4250。保留c56f50及c50dc0正常单位门；显式unit_handles表达selection intent，不读写CArmy+0xc。

## Activation date是正常保留的玩法状态

39/40 reader输出order+60的`execution_activation_date_raw`。正常执行helper10cd7b0／10cd510在开启且该字段等于固定PE unset常量**43808760**时，将它设为**原Post当日**；已有非unset值不变，Stop不回滚。SDK显式常量`UNSET_ACTIVATION_DATE_RAW`与native PE pin对应。

因此执行→停止后，executing恢复false而first-activation date可以与执行前不同。`original_full_snapshot_restored=false`与`normal_inverse_full_snapshot_verified=true`可同时成立；这正是39实机样本，不需要也不允许raw写日期“恢复”。clock后仍核最初Post日期，不能把activation date滚动改成后续观察日期、清回unset，或借clock放宽其他source字段。

## 纯adapter与冻结collection合同

- `ready(status)`：要求op40、正式scope与activation-date capabilities。
- `state(block,tag,date=None)`：block包含`capabilities`、完整40 `state`、`army_state:{membership:7,hierarchy:8}`及完整`units`。要求每个实际order有int activation date。派生显示cache不进入source。
- `collections(block,tag,date)`：`native_army_plan_management`为完整own group rows；`native_army_plan_management_targets`为结构上可提议source的冻结行。
- `targets(current)`：每行`id=GROUP:ROOT_ID`、`group_handle`、`root_order_id`、精确`executable_order_ids`、`execution_enabled_choices`。停止sole leaf另有`assignment_candidates:[{unit_handle,currently_assigned}]`，当前已分配可提议assigned=false，未分配可提议assigned=true。它是结构性输入，不冒充已通过native GUI/Can；行中明确`normal_qualification=native_constructor_and_can_required`。无额外target RPC或quote。
- `bind(kind,target,block,tag,date)`：冻结完整`before:{orders,army,units}`和`expected_date`；`payload(...,build=False)`产生准确normal40 wire。完整source JSON超65536bytes拒绝，不截断/减guard；source schema组装不依赖字典key顺序。
- `baseline(kind,args,current)`：build/Post前完整source/编制/units/path相等。
- `effect(kind,args,current,before=None,after_clock=False)`：即时只允许选择的assigned集合差分，或root/arrow/endpoint executing与正常首次activation-date差分；全图、几何、其他assigned/实例、编制及单位/path保持。
- `effect(...,after_clock=True)`：只更新观察date并允许正常units/path随时间演进；完整计划图/实际ID、几何、assignments、activation dates与组织继续精确匹配。不是单位进攻/到达结果。
- `retention_target(kind,args)`：从冻结输入确定的实际group/root和预期完整source group orders，可供后续NativeTurn/执行审计持久记录；40不创建任何order ID，不猜或重新定位替代实例。目标中的activation date用原Post日期计算。
- `resources`：全局`army.organization`与`army.plan`，与成员/树/其他计划动作互斥。
- `build_ready`/`receipt_ready`：检查op40、experimental=false、normal constructor/GUI selection、Can与queue acknowledgment；异步Post effect=false不重发，实际效果只认下一次独立全量read。费用/实际进攻推进不从此回执推断。
- `collect`：NativeGame便利组合读取；没有Post、UI、tag、clock、save或provider动作。

native wire保持39准确ABI，仅op变为40：

```
status
list TAG
build_manage DATE TAG UNITCOUNT GROUPCOUNT GROUP MODE ROOT_ID ENABLED SELECTCOUNT SELECTED_HANDLES... SOURCE_JSON
post_manage 同上
```

## 当前检查与下一消费点

actual PE pins、40 DLL编译与included host通过，日志`runs/full_api_20261112/army_organization/build_plan_management40.log`。39/40相关纯测试共14项通过（冻结39入口5，40adapter9），日志`plan_management40_adapter_tests.txt`同目录。40增加collections/结构目标、正式回执、clock原实例与subset保持、正常first-activation epoch保留、错误日期/替换ID拒绝等检查；未重跑全集。

Root已完成40单次加载/status/list smoke，不重复注入或覆盖已载artifact。四phase真实玩家链按正常专用样本进行：正常35新专用source→40撤subset→40分配回→正常38创建新child→40执行整图→40正常停止。每phase fresh capture/query、正常build、revision/seal、独立即时效果、clock/save与原journal两审计；最后38/35正常清理。39旧source64和aux65/66/67已清理，不能复用。39样本历史save/cache指针为`manage39_cleanup/live_acceptance.json`；Root后续H正常任务创建/取消已完成，当时完整matching save/cache指针为`justification1_native/live_acceptance.json`，raw60793855；Root随后Edit5玩家phase已推进至60793856。不要将这份历史缓存当作新source/child样本的输入。后续实际执行以Root届时fresh状态和精确匹配缓存为准，不用同日旧缓存替换，也不重置已正常消耗的PP/XP。

共享接线已完成：独立default-off `native_army_plan_management`，block `army_plan_management_native`，沿既有E/F dispatcher及共用acceptance runner接入两种目标、capture/query、v6提议/build/revision/seal、NativeTurn/clock与原journal两审计。旧33、35、38及其他flags合同不升级；40不能被旧开关隐式启用。


## 四phase玩家消费与恢复入口

`tools/native_plan_management_player_acceptance.py`复用`native_army_ef_acceptance.run_fixture`，每次只跑**一个**fresh phase。Root在正常35创建的专用leaf source上先撤subset／分配回；再以38正常添加一条新offensive child后，跑整图enable／stop。不自动造样本、切换计划类型或调用其它写模块。40不创建order ID，source root和全部子图ID均从fresh capture冻结。

每phase统一CLI：

```
D:/conda/python.exe tools/native_plan_management_player_acceptance.py --pid CURRENT_PID --creation-time CURRENT_CREATION --participants GER,ITA --country ITA --matching-save EXACT_FRESH_SAVE --parsed-cache EXACT_MATCHING_CACHE --save-dir PRIVATE_SAVE_DIRECTORY --group-handle OWN_GROUP --root-order-id FRESH_SOURCE_ROOT --mode assignment --desired false --unit-handles OWN_UNIT_HANDLE --output NEW_PHASE_DIRECTORY --execute
```

四次参数分别为：

| phase | 必要准备 | mode／desired | selection |
|---|---|---|---|
| 1 撤分配 | 正常35新建leaf front，所选成员确在source上 | assignment／false | 明确own subset |
| 2 分配回 | 上phase完整效果/save/cache通过 | assignment／true | 同subset |
| 3 执行 | phase2后Root38正常创建新child并正常另存/匹配parse | execution／true | 不传unit-handles |
| 4 停止 | 上phase完整效果/save/cache通过 | execution／false | 不传unit-handles |

每次正常build→独立完整无变→单次Post→独立即时完整效果→1h→verified save→fresh capture→原build journal重构＋执行审计。输出包含`live_acceptance.json`、`native_result.json`、`after/parsed_matching_save_private.json`、所有原RPC journals。phase2／4使用上phase报告的`save.path`和`parsed_cache`；**正常38插入child之后必须用新的matching save/cache**，不能因日期相同或root ID没变复用child创建前的缓存。任何Root其它已成功动作、费用和clock不回放。

结构性targets直接由冻结图导出，不新增target/quote RPC，`proposal_request_ids`仍收实际builder journal。即时事件与afterclock结果均持久`verified_plan_management_target={group_handle,root_order_id,orders}`；执行审计从密封输入重建完整预期orders，核group/root/实际ID、assignment和first-activation epoch。丢失映射、任一activation date或ID篡改均拒。Post effect=false不触发重发。

输出目录已存在一律拒。若`native_result.json`已completed且save.file_verified=true，但after capture／审计失败，只续后处理：

```python
from pathlib import Path
from native_game import NativeGame
from native_army_ef_acceptance import finish_fixture_postprocessing
report = finish_fixture_postprocessing(
    NativeGame(CURRENT_PID, Path(PHASE_DIRECTORY) / 'rpc_requests'),
    Path(PHASE_DIRECTORY),
    matching_parsed_save=EXACT_NATIVE_RESULT_SAVE_CACHE,
    after_directory='after_recovered_01',
    fixture_label='manual-plan-management40',
)
```

该入口不重发原Post/clock。未知Post或未完成执行必须核原journal/既有NativeTurn恢复记录，不能将整个phase换目录再跑。最终正常38删除同新aux子图、35删除同新source由Root独立完成。

## 共享候选检查

18项40/冻结39相关测试通过：纯adapter/clock9＋旧39入口5＋新四phase整链/双审计及opt-in capture2＋共用runner CLI路由/不重试2，日志`runs/full_api_20261112/army_organization/plan_management40_shared_tests.txt`。四phase fake使用非连续子图ID，并验证first enable日期不会变成clock后日期、Stop不清回、原source JSON journal篡改与persisted target篡改被审计拒。

61项受影响回归通过，日志`plan_management40_affected_regression.txt`同目录，覆盖原E/F、35/38、common fixture、Edit5、H撤销玩家链、信息query/config。没有重跑全集，没有改已载40/39/38/35/33 native artifact。正式40实机四phase已由Root验收，见下节。


## 正式40实机四phase与正常清理

证据根目录`runs/full_api_20261112/resume_20261113_night/manage40_player`：

| phase | 动作 | 两审计 | 时钟 |
|---|---|---|---|
| `1_unassign` | source68 selected subset正常撤分配 | 78／78通过 | 1h |
| `2_assign` | 同subset正常分配回source68 | 78／78通过 | 1h |
| `3_execute` | source68＋新arrow71／endpoint70整图正常执行，aux69不执行 | 78／78通过 | 1h |
| `4_stop` | 同图正常停止，first-activation date正常保留 | 78／78通过 | 1h |

四份`live_acceptance.json`均accepted=true，共312项审计通过，各phase fresh capture/query、build/revision/seal、独立即时全图/编制/units/path、clock同group/root及完整预期图/assigned/activation date、save与原journal两审计通过。first-activation date始终是正常首次Post日期，Stop不清回；不称所有源字段完整回滚，也不把执行flags验证称为单位进攻推进。

`runs/full_api_20261112/resume_20261113_night/manage40_cleanup/live_acceptance.json`记录Root以38正常删除同aux69／endpoint70／arrow71，再35删除source68。完整其他计划、编制及units/path保持，pending_cleanup=null，末raw60793861/date1939.12.9.14。最终save为`runs/full_api_20261112/sandbox/userdata/save games/IRON_F40_player_normal_cleanup_20261113.hoi4`，匹配cache为cleanup目录`parsed_clean_private.json`；不复用前phase同日旧缓存或旧实例ID。
