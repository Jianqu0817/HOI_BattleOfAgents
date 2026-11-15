# 把师分配到普通进攻计划，或撤回计划分配

在玩家当前回合启用`native_army_plan_chain_assignment:true`，先查冻结的`native_army_plan_chain_assignment_targets`。每行给出军队、前线根ID、实际source／arrow／endpoint角色，以及每师的`unit_id`、当前位置和当前能否分配／撤回。不需要填日期、全军快照或原生命令字符串。

例如，查询返回的计划根为76、终点为78、可分配师为以下两个handle时，正常提议是：

```json
{"type":"army.plan.chain.assign","args":{"group_handle":"0x67e00000035","root_order_id":76,"target_order_id":78,"unit_handles":["0x44200000033","0x44300000033"]}}
```

`target_order_id`可选查询返回的source、arrow或endpoint；游戏正常命令对这条普通进攻链整体分配，不是只改选中的一个节点。撤回用`army.plan.group.unassign`和`{group_handle,root_order_id,unit_handles}`，没有单节点target：它撤下该军队相关计划上的所选师，保留军队编制。后续仍用既有40执行／停止计划，不另造执行入口。

## 与现有玩家链共用

- op `native_army_plan_chain_assignment_v42`，独立默认关闭；block `army_plan_chain_assignment_native`。
- 正式纯合同`tools/native_plan_chain_assignment_actions.py`注册到既有`native_army_ef_actions.DOMAINS`。capture／冻结query／主动propose／正常build／新观察／密封／NativeTurn／回合后读回／两审计共用现有链。
- 正常Ctor/Can与完整来源守卫由软件填入。结构候选不代表引擎已经准许执行；不接受任意外国师、aux目标、混合已有分配或未知Post重发。
- 读取／分配已有图仅要求标准基础桥、42和7／8目录；35／38用于正常创建／删除前线和进攻图，不是此新读取入口的额外前提。旧33／35／38／40的入口、flags与含义不变。
- 作用范围限停止、无parent的普通军队，唯一source＋arrow＋endpoint＋aux图；特殊、多分支、复杂父子图不在本片。

## 原生与软件证据

42保持41已实际验证的正常Ctor/Can/队列与完整source reader；原41已载模块冻结，42未替换它。原始调用和last/all空集合仍同图注册的实机证据在`resume_20261113_night/chain41_native/live_acceptance.json`。42构建／host与pins记录在`army_organization/build_plan_chain_assignment42.log`。

新接线针对四种玩家选择（subset/all撤回、arrow/endpoint分配）验证query→propose→revision→seal→NativeTurn→clock及两审计；覆盖请求target篡改、原实例跟踪和默认off捕获。42的实际玩家验证与正常清理记录集中于`runs/full_api_20261112/priority5_20261113/chain42_player/`及`chain42_cleanup/`，以其中`live_acceptance.json`为准；没有外部玩家模型调用。

## 维护者复用同一个验收入口

使用既有`tools/native_army_ef_acceptance.py --proposal-file ... --output NEW_OUTPUT --matching-save ... --parsed-cache ... --save-dir ... --pid CURRENT --execute`即可做一个完整玩家phase，不为42新建另一套验证工具。失败只续原journal／已完成native_result的后处理，不重跑Post或clock。

源码：`army_plan_chain_assignment_v42_sidecar.cpp`；构建：`build-army-plan-chain-assignment-v42.ps1`。只编译／测试，不注入。旧41的精确ABI／路由证据仍见`ARMY_PLAN_CHAIN_ASSIGNMENT_EXP_V41.md`。
