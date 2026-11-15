# Production17 玩家链：独立开关，正常生命周期

## 开启17，不改变旧8

配置 `native_production_extended: true`，默认false。`native_production_lifecycle`仍选择旧军工8，旧开关无需17模块，也不会因代码升级改走17。17不依赖旧8开关。经营动作仍需`enable_management_actions:true`；hold-only密封计划不会因捕获了17读数而新增写入前提。一个密封turn不混用8/17生产动作。

玩家capture沿原enabled-management合同还需既有三个基础模块：`native_research_focus_v2`、`native_production_v1`、`native_politics_v2`，并且它们各自status ready。只加载17足以直接读17，但不足以运行原玩家capture入口。缺模块时保留unsupported/refusal与原目录，不忽略失败、不假装runtime0、不自动重载/重试。Root首个production17_player尝试正是在此处停止，无Post/clock；加载既有正式模块后使用新的输出目录接续。

完整ABI与实际范围见[PRODUCTION_V17.md](PRODUCTION_V17.md)。17新op的status/list/models/mios/efficiency已由Root实际smoke通过：`continuous_20261113/production_v17_formal/live_smoke/acceptance.json`。正式玩家三phase也已通过：`continuous_20261113/production17_player_after_management_load/live_acceptance.json`，同一新增舰线Add→Set→Remove，各自fresh capture/query、build/revision/seal、NativeTurn、完整独立effects、1h/save及两审计；provider_calls=0。原舰线请求量与已有生产正常进展保留，不回滚时钟。

## 玩家取得什么、可以提议什么

capture保留17 status、完整list、独立models、own runtime MIO池/逐槽assignment、真实current/cap。`management_native.production_lifecycle.state.production_backend`明确写native_production_v17。nullable type key仅影响标签，不影响原生身份。

短摘要只给计数和少量预览。完整冻结查询可分页：

- native_production_lifecycle_lines：完整56/57/71队列；
- native_production_models：正常own基础池，不是全部装备库；
- native_production_efficiency：军工current/cap正确单位，naval不挂军工getter；
- native_production_mios：完整own runtime组织，eligibility_variant_handle说明此次菜单资格针对的型号；当前实测为空池；
- native_production_mio_assignments：每槽known/unknown，unknown refit assignment不冒充none；
- native_production_refits：完整已证71及其源type51 ship，只读。

提议保持三个原有type和最小目标：

```json
{"type":"production.line.add","args":{"target_variant_handle":"完整type70句柄","manufacturer_selection":"none"}}
{"type":"production.line.model","args":{"line_handle":"完整type56或57句柄","target_variant_handle":"完整type70句柄"}}
{"type":"production.line.remove","args":{"line_handle":"完整type56或57句柄"}}
```

原生句柄从本次本国查询取。new naval Add实际requested=1、active=0；Set/Remove只要求no-MIO与active=0，精确绑定真实requested，不将它归零。active naval、非空MIO选择、refit写明确pending。玩家不能用71当普通Remove，也不能复制历史date/priority/model守卫。

## 执行与审计

目标→冻结bind→normal build（不Post）→修订观察→exact seal→NativeTurn。plan只有明确17候选时携带native_production_extended；所有构造/提交/读回都选17，旧8默认保持。native readiness必须与选定operation一致，无8 fallback。

立即effects核完整未受影响line字段与已知PP。Set只允许目标line的variant/军事效率改变，Remove仅正常priority重排；其余line不能被修改。随后按原clock推进与保存，跟踪Add创建的同一实例，绝不凭同型号替代实例。副作用unknown停在原request ID，不重发、不推进clock。audience facts和耐久transport journal分别保留，提议审计重建17 build，执行审计按密封flag重建17 posts及完整effects。

## Root可直接执行的无模型费入口

`tools/native_production_acceptance.py`使用实际NativeGame、正常capture、提议/revision/seal、NativeTurn、1h与验证save、两审计。默认仅预览；只有`--execute`真正执行。

三phase模式参数：

```text
--naval-variants FIRST_OWN_NAVAL_VARIANT SECOND_OWN_NAVAL_VARIANT
--player ITA --participants GER,ITA
--output NEW_DIRECTORY
--matching-save EXACT_LATEST_SAVE
--parsed-cache EXACT_MATCHING_PARSED_WRAPPER
--save-dir GAME_SAVE_DIRECTORY --pid VERIFIED_PRIVATE_PID
--step-hours 1 --execute
```

同一first variant Add→同created_line_handle换成second→Remove。每phasefresh capture，并自动接上一phase正常save和解析缓存；遇到active非0或任何refusal就停止，不启动后续phase。构造前正常切target，finally先查询played再恢复initial；不是让用户代按界面。CLI的durable journal默认新output同级`<output名>.rpc_requests`，避免先建journal使新fixture目录自拒。

单phase可用`--proposal-file`，文件形状为{country,type,args}；与--naval-variants二选一。`run_fixture`是同名Python接口。已完成动作/clock而后投影失败时，使用`finish_fixture_postprocessing`只接capture/audits，不重发；未完成/unknown动作仍由原NativeTurn journal恢复机制处理。

Root输入要对应最近实际存档，不使用本文记录日期。最近已知为`continuous_20261113/production17_player_after_management_load/3/native_result.json`中的save.path及其after/parsed_matching_save_private.json wrapper；运行前仍由Root核对当前进程身份、暂停和存档对应关系。

## 离线接受证据

- test_production_extended_execution：三种动作的冻结query、build/revision/seal、完整立即effect、clock、正常save与两审计；manual入口全链；unknown Post不重试/不clock；hold-only与独立默认开关；无关line变更拒绝。
- test_native_production_acceptance：非initial target切换/恢复、build失败只恢复不重试、三phase身份与fresh save/cache接续、refusal停止、CLI journal不预建output。
- test_native_production_v17_host：实际included-sidecar host的req1 Add→Set→Remove、refit只读及独立pool；CI独立编译build-production-v17.ps1并设置IRON_PRODUCTION_V17_HOST。
- 旧8 test_production_lifecycle_execution与旧经营链保持回归；本次受影响的军队E/F、trade7与capture测试通过。最终整合全集由Root执行一次。
