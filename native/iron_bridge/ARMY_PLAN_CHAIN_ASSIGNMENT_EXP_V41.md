# 普通offensive链分配41：child selection与组相关计划撤分配

## 可消费包

- DLL：`runs/full_api_20261112/army_organization/build_plan_chain_assignment_exp_v41/iron_army_plan_chain_assignment_exp_v41.dll`
- op：`native_army_plan_chain_assignment_exp_v41`，ready=false、experimental=true。
- Native/source/host/builder：`army_plan_chain_assignment_exp_v41_sidecar.cpp`、`army_plan_chain_assignment_v41_engine_test.cpp`、`build-army-plan-chain-assignment-exp-v41.ps1`，均在本目录。
- 纯SDK `tools/native_plan_chain_assignment.py`；Root完整消费入口 `tools/native_plan_chain_assignment_acceptance.py`。
- actual PE pins／included host通过：`runs/full_api_20261112/army_organization/build_plan_chain_assignment41.log`。5项SDK/consumer测试通过：同目录`plan_chain_assignment41_tests.txt`。未跑全集，未修改已载33/35/38/39/40及SDK，未写shared。

目前只有离线/host证据，待Root真实NewSource＋NewChild专用样本的正常Post／完整独立读回；不把host当实机通过。

## 正常routing决定public含义

使用已经真实验证ABI的COrderAssignCommand：ctor18c7860(this,NativeArray<CArmy*>*,group,**requested logical target ID**,0)、Can18de970、Exec18d4220、正常queue22c4250。Ctor过滤c50dc0，保留c56f50可控资格；所有unit_handles必须是当前own army成员，显式selection不是CArmy+0xc UI选择位。

**requested child不是“只改这个节点”。** 正常Exec经过source/root选择，再10c36b0构造ancestor集合、保留相关child assignment、正常清理不兼容assignment；single-child路径10b0440→10b0c10递归。对于本包唯一source→arrow→endpoint链，选择source、arrow或endpoint，预期作用都是正常整链成员关系，auxiliary geometry不分配单位。没有直接调用这些assignment/effect helper，实际写仍是正常command queue。

Unassign使用正常ctor18cb040(array,group,**keep army=0**,include parent=1)、Can18e0240、Exec18db0c0。它遍历group roots+98/+b0，再18e7880→10cbeb0递归普通children，因而语义是**从该组所有相关普通计划撤所选成员**，不是任意单节点remove。当前group必须unparented，仅一条完整offensive链、无其他roots；范围因此准确有界为source/arrow/endpoint三节点。

正常10ce8f0自动清理路线要求owner为armygroup（+39非0），ordinary owner直接退出；f70840仅在army成员数+5c=0时清理组，keep-army撤分配不改变该数。因此本scope预期即使last/all-assigned撤至三节点assigned=[]，原图及army仍注册、旧ID保留。消费入口仍要求独立完整目录确认，若真实反证出现注销/拓扑变化，就停止，不raw恢复、不自动重造旧ID。

PE证据：`runs/full_api_20261112/army_organization/F_child_assignment_routes_20261113.txt`、`F_child_assignment_semantics_20261113.txt`，以及前序`F_assignment_recursive_20261113.txt`／`F_assign_ctor_exec_20261113.txt`。实际Windows PE路线，未复制第三方实现。

## 有界scope、目标与完整guard

仅own非空普通unparented army、唯一停止source＋一条普通offensive child、同一实际aux/arrow/endpoint关系；排除special、parented、多root/多分支。所有正常节点停止、aux无division assignment，activation dates保持原值。selected成员须在整条三节点上uniformly present（撤分配）或uniformly absent（分配），不在此次发布任意部分祖先关系的重路由。

- `army.plan.chain.assign` target `{group_handle,root_order_id,target_order_id,unit_handles}`。target_order_id是实际own source/arrow/endpoint之一，不能是aux；正常effects为整条链，不承诺单节点assignment。
- `army.plan.group.unassign` target `{group_handle,root_order_id,unit_handles}`。root_order_id只冻结source身份，正常Unassign constructor本身没有order ID参数。target中不接受target_order_id，不能把group-all-related撤分配伪装成单节点remove。

native协议：

```
status
list TAG
build_chain DATE TAG UNITCOUNT GROUPCOUNT GROUP ROOT TARGET MODE COUNT MEMBERS... SOURCE_JSON
post_chain 同上
```

MODE=assign/unassign；assign TARGET是实际requested normal node ID，unassign TARGET必须0。ROOT是source guard，不改变Unassign语义。完整SOURCE_JSON沿用40准确own graph＋activation-date reader；SDK按固定schema组装，超过bridge65536bytes拒绝而不截断。正常Ctor/Can前后完整source不变；完整unit/group库存、own成员、正常资格、重复/错误target、已有assignment状态均在allocation前拒。

SDK `state/chain/bind/payload/baseline/effect/collect`冻结完整all-own source图、source/front/range/ordered geometry、每个assigned集合、activation dates、7/8全编制及完整native_move units/path。即时effects只允许所选成员在三个normal节点同时移除/加入，aux/所有其他图/编制/全部单位和path保持。正常queue回执effect=false不重发，只认下一RPC实际完整读回。

## Root直接消费：subset与last/empty两轮

先用35正常创建新专用source，再38正常创建新offensive子图。40旧source68及aux69/endpoint70/arrow71已清理，不复用；不动GER原250/252/253。推荐ITA67e的两个现own成员，实际source/front/target均以fresh35/38资格为准。

41单次load/status/list smoke后：

```
D:/conda/python.exe tools/native_plan_chain_assignment_acceptance.py --pid CURRENT_PID --creation-time CURRENT_CREATION --country ITA --group-handle 0x67e00000035 --root-order-id FRESH_ROOT --output NEW_OUTPUT_DIRECTORY --execute
```

可选`--subset-handles HANDLE...`，省略选第一当前member。此四动作consumer要求fresh sample三normal节点都assigned全部本army成员，便于完成明确的subset与last/all闭环；native/SDK本身不要求每次全members，只要求所选subset的uniform状态。

1. 正常group-related-plan unassign selected subset → 独立三个normal节点移除所选、其他成员/图/组织/路径保持。
2. 以实际arrow ID正常Assign同subset → 独立整链关系恢复，不能只更新arrow。
3. 正常Unassign全部当前members → 独立三节点assigned=[]且原四节点/army完整注册、同ID、组织/path保持。
4. 以实际endpoint ID正常Assign全部members → 独立原完整source/编制/units/path snapshot恢复。

每动作都是fresh source guard→normal build→独立完整无变→单次Post→独立完整效果，四个实际既有ID从before图关系定位写入`existing_order_ids.json`，不猜连续值。目录含各phase args/build/after_build/post/after及最终`live_acceptance.json`。没有clock/save/provider、tag、UI或inject。结束保留原专用source/child供Root正常38/35清理。

未知Post或任何效果/注册反证立即停止，保留原journal，不重发、不自动inverse、不重建实例。host与SDK反例覆盖意外last注销后停在第3次Post，不执行第4次假恢复。输出目录已存在拒重放。

## 当前验证与后续

native host覆盖准确child-target ctor、group全相关计划撤、subset还原、last/all-empty原注册保留、endpoint正常分配还、完整source stale guard、duplicate、aux target拒及不能伪单节点remove。5项纯测试覆盖四动作真实消费形状、非连续实际ID定位、完整差分／单位路径guard、错误/混合assignment状态、未知Post不重发及意外注销不重造ID。

41没有复制40成熟wholegraph execute/stop写能力，也不接shared flags。Root实际验收这一条完整链后，再决定正式metadata/adapter/shared；复杂child不对称assignment、parented、多分支及special仍是后续独立缺口。
