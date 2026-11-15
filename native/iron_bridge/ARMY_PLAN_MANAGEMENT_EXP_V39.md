# 普通计划管理39：subset分配／撤分配与真实子图执行／停止

## 当前消费包

- **只加载这一份候选**：`runs/full_api_20261112/army_organization/build_plan_management_exp_v39_build3/iron_army_plan_management_exp_v39.dll`
- 新op `native_army_plan_management_exp_v39`；status ready=false、experimental=true。
- Builder `native/iron_bridge/build-army-plan-management-exp-v39.ps1`；源文件`army_plan_management_exp_v39_sidecar.cpp`及included host `army_plan_management_v39_engine_test.cpp`同目录。
- 纯SDK `tools/native_plan_management.py`；Root消费入口 `tools/native_plan_management_acceptance.py`。
- actual PE pins、DLL和included host通过：`runs/full_api_20261112/army_organization/build_plan_management39_build3.log`。首build因复制host中无关geometry函数残留未编过host，build2尚未加入activation-date完整合同；均不作为消费产物。没有加载旧39候选。
- 5项SDK/消费入口测试通过：`runs/full_api_20261112/army_organization/plan_management39_tests.txt`。不重跑其他成熟模块/全集。

仅离线与synthetic-host证据，Root尚需实际list/build/Post/独立效果。33/35/36/37/38及其SDK保持冻结；未接共享flag/pipeline。

## 决定路线的正常Windows证据

### 分配不是直接写assigned数组

RTTI `COrderAssignCommand`，vt `0x2a84ce0`、size0x50。正常GUI `fce282..fce2a6` 构造 `18c7860(this,NativeArray<CArmy*>*,COrdersGroup*,logical_order_id,0)` 后经queue `22c4250`。ctor对每个CArmy正常调用`c50dc0(unit,group,1)`过滤，再将CArmy+18 typed handle装入命令+28数组；group handle+40、logical order ID+48、auto-select flag+4c=0。Can `18de970(this,nullptr)`；Exec `18d4220`，正常调用分配路线`10c36b0`，不直接写玩法数组。

`c50dc0`检查当前army/组及特殊正在执行任务等正常约束；与c56f50可控资格一起保留。显式unit_handles表达selection intent，不读/改CArmy+0xc UI选择位，不要求用户先选单位。constructor输入是CArmy指针数组，不是IArmy指针或typed handle数组。

### 撤分配不是退出army

RTTI `COrderUnassignCommand`，vt `0x2a84da0`、size0x50。GUI `fd1256..fd1268`：ctor `18cb040(this,NativeArray<CArmy*>*,group,0,1)`；+48=0保留army成员，+49=1表示包含parent组计划来源。当前scope限unparented普通army，故不会改继承parent旧计划。Can `18e0240`检查正常group身份/禁止状态；Exec `18db0c0`遍历正常root arrays+98/+b0，`18e7880`确认selected unit当前组，调用`c50dc0(unit,group,0)`与`10cbeb0(order,IArmy*,1,1)`正常撤分配，并递归普通children。

**本次assignment消费先限唯一停止leaf front**。Exec会正常清理/选择source，复杂多root/child的重新分配还涉及normal routing，不用host猜全部分配影响；此包不宣称已提供任意child/多分支assignment。可先在新35 source上完成subset撤→还的真实闭环，不删原局计划造样本。

### whole-army执行/停止不要求all-leaf

继续使用正常COrderExecuteCommand：ctor `18c8c50(this,group,0,enabled,0)`、vt `2a85d60`、size38、Can `18defb0`、Exec `18d64a0`。order_id0走`18e5d50`，每个普通root调用`10cd7b0`，递归普通children+1f8。已证35+38链对应root、arrow、endpoint的executing一起变化；secondary geometry aux不在该递归路线，保持不变。39接受sole front leaf或一条完整root→arrow→endpoint＋对应aux图，解决33旧安全切片all-leaf限制；不覆盖33原合同。未发布parented/armygroup/任意多分支和特殊两栖/空降/spearhead。

**正常activation date不是可回滚flag**：`10cd7b0`／`10cd510`在开启且order+60等于PE常量`43808760`（固定RVA `30feb80`）时写当前game date；停止不恢复unset值。39 reader明确输出`execution_activation_date_raw`，完整source guard与SDK效果核对该正常副作用。已有非unset date保持。不能为了“恢复原样”raw写时间戳。

PE原始记录位于army_organization目录的`F_assign_ctor_exec_20261113.txt`、`F_assign_gui_unassign_20261113.txt`、`F_assignment_scope_20261113.txt`、`F_general_execution_recursion_20261113.txt`、`F_execute_group_recursion_20261113.txt`。来自本机固定Windows PE，无第三方代码复制。

## 协议、SDK与完整guard

```
status
list TAG
build_manage DATE TAG UNITCOUNT GROUPCOUNT GROUP MODE ROOT_ID ENABLED SELECTCOUNT SELECTED_HANDLES... SOURCE_JSON
post_manage 同上
```

MODE为assign/unassign/execute。assign/unassign的ENABLED=0，非空distinct当前own army subset；execute的SELECTCOUNT=0，ENABLED=0/1。ROOT_ID是本国实际source逻辑ID，不是typed handle。SOURCE_JSON为完整39 list reply的紧凑单token JSON；SDK `source_wire`按固定reader schema组装，独立于字典key顺序。完整guard超过bridge65536bytes则拒，不截断或降级。

native在任何分配前核paused/date、完整unit/group数量、own普通unparented非空army、source ID/graph拓扑、完整all-own source JSON、selected成员身份/重复、正常资格和停止source。正常ctor转译的array/group/order/flags必须逐项吻合；Can后全source图不变才允许正常queue。SDK另外冻结/核对7/8全编制及native_move完整units/path；任何其他图、成员、几何、assignment或path非合同差分均拒。

- `ASSIGN='army.plan.assignment.set'` target：`{group_handle,root_order_id,unit_handles:[typed_handle,...],assigned:bool}`。false撤分配、true正常分配回停止leaf；只改所选source assigned成员集合，编制和完整单位/path应保持。
- `EXECUTE='army.plan.graph.execution.set'` target：`{group_handle,root_order_id,enabled:bool}`。普通root+children执行/停止，aux/其余图不变；只允许上述executing差分及正常activation-date从unset到当日。
- `bind`冻结before/expected_date；`payload`完整guard；`baseline`全量源/编制/单位/path相等；`effect`核精确独立差分；`collect`组合39list、7/8和完整native_move。
- 正常Post回执effect_verified=false是异步queue协议；只认下一组独立读回，不重复Post。原Post未知时停止并保留journal，不自动inverse或盲清理。

## Root消费两条正常roundtrip

当前Root私有样本已全部清理。最新save/cache指针为`runs/full_api_20261112/resume_20261113_night/offensive38_parent_cleanup/live_acceptance.json`。Root先正常35创建新的ITA67e/source front（原b3/sec2/3943只是历史合法几何，以fresh35/26核验）。不用原GER250/252/253。

1. **source仍为leaf时**，39先status/list，正常subset撤→独立read→原member正常分配回；该source/all-other图/7/8/全部units/path精确恢复。

```
D:/conda/python.exe tools/native_plan_management_acceptance.py --pid CURRENT_PID --creation-time CURRENT_CREATION --country ITA --group-handle 0x67e00000035 --root-order-id FRESH_ROOT --mode assignment --output NEW_ASSIGNMENT_DIRECTORY --execute
```

可用`--unit-handles HANDLE...`明确subset；省略选第一条现assigned member。不是全members前置。任一Post/效果不明不自动恢复，原journal留给Root核对。

2. Root再用已验38正常创建该新source的一条普通offensive子图；完整39 fresh list定位source/aux/arrow/endpoint。然后39正常执行→独立全图/read→正常停止：

```
D:/conda/python.exe tools/native_plan_management_acceptance.py --pid CURRENT_PID --creation-time CURRENT_CREATION --country ITA --group-handle 0x67e00000035 --root-order-id FRESH_ROOT --mode execution --output NEW_EXECUTION_DIRECTORY --execute
```

该入口不inject/tag/clock/save/UI/provider。两个build各先独立核全量不变，再单次Post、独立核完整效果。最后`normal_inverse_full_snapshot_verified=true`；若正常首次执行更新activation date，`original_full_snapshot_restored=false`且`activation_dates_rolled_back=false`，它明确保留正常引擎时间戳，不伪报全部字段回滚。几何/拓扑/assigned/编制/units/path保持原样。

Root最后按已验38正常删除同新aux子图，再35正常删除同新source。39不开新计划、不分配新逻辑ID，也不代替正常cleanup。实机通过后再晋升metadata和shared；目前general child/multibranch assignment、parented及special路线仍是后续缺口。
