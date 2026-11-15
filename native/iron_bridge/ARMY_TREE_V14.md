# 正式ArmyGroup树14与玩家接线

## 已验证的底层与独立新开关

`native_army_tree_v14` / `runs/full_api_20261112/army_organization/build_tree_v14/iron_army_tree_v14.dll` 合并已实机验收12创建、13添加/撤出child的命令实现与守卫，metadata ready/abi/live=true；原12/13加载产物冻结。固定PE合并pins和创建/成员两个included host均通过，日志build_tree_v14.log。正常GUI调用点与真实效果证据见[12/13](ARMY_TREE_12_13.md)。本切片不含显式Delete、跨parent改编、战区创建/跨战区和指挥官操作。

场次配置独立开启 `native_army_tree=true`；加载7（全师身份）、8（完整登记目录）、14（正常树命令）。旧create4、reassign7、lifecycle11的原flags不增加14依赖；经济、贸易、外交、logistics开关条件不改。

```json
{"type":"army_group.create","args":{"army_handles":["0x67e00000035"]}}
{"type":"army_group.assign","args":{"target_group_handle":"由新冻结观察给出的parent句柄","army_handles":["0x67f00000035"]}}
{"type":"army_group.remove","args":{"target_group_handle":"同一parent句柄","army_handles":["0x67e00000035","0x67f00000035"]}}
```

Assign仅接收同战区、当前parent=null的普通army；Remove只接收target的当前普通children。撤出最后child会注销父ArmyGroup原ID；重建不是ID回滚。创建／添加／撤出只改变army→ArmyGroup关系，不把师转进父组，不代表移动或作战计划。

## 冻结、提交与审计

`army_tree_native={capabilities,state:{membership,hierarchy}}` 为本国同暂停日期的冻结输入，membership来自7、hierarchy来自8。只开树flag也可查询 `native_registered_army_groups/theatres/units`；原三个编制flags不因此打开。

`native_army_tree_actions.py` 统一目标绑定、wire、全目录baseline/effect；模型只给目标，不填写before/数量守卫。build经过正常native ctor/Can，不Post；接受后产生修订观察，密封必须精确选该候选。一个国家每轮仅一个编制修改（与旧army.create/reassign/detach/delete共用resource）。NativeTurn要求显式plan native_army_tree，完整即时报表记录registered_army_before/after；创建保留created_group_handle，clock后验证同一实例与完整成员关系。通用军队创建、生产、trade和外交的既有审计合同保持。

`native_proposal_audit` 通过正常binder和准确原始journal重建；`verify_native_campaign`核冻结block、完整前后事实和创建实例。错误payload或无journal不能伪造候选；queueaccepted无效果保持false，不靠推进时钟解决未知Post。

## Root的真实玩家验收入口

1. 当前私有末档新身份下，`capture(...,native_army_tree=True)`；通过完整fresh list选普通top-level army，保留当前date/handle，不能照抄历史样本的date。
2. 人工fixture（provider0）提create，正常proposal handler完成build→修订观察→journal重构audit→exact seal→NativeTurn→1h/验证save。
3. 新capture取得确切新parent ID，提assign另一top-level army，再同一全链。
4. 新capture后提remove全部children，正常注销父组。完整目录核对师仍在各原army中、其余登记对象保持。每阶段1h会使日期递进，不把整个world声称回滚。

离线测试 `test_army_tree_execution.py` 覆盖三动作的冻结查询→build→revision→seal→NativeTurn→clock，以及tree-only capture/旧flags隔离、原journal重构及payload反例；`test_native_army_tree_actions.py`验证全目录差分和创建实例。269相关共享测试（含Root刚增trade5、I、外交原链）通过13.097秒，日志tree_shared_tests_20261113.txt；新增树journal正/负重构单测另通过。CI增加14编译/双host，远端未跑。Root真实完整三阶段已通过：`continuous_20261113/army_tree_player_v14/live_acceptance.json`，每阶段fresh capture、人工fixture、native build/revision、原journal审计、exact seal、NativeTurn、独立整树效果、1h/verified save和执行审计。最终raw60793823/save1939.12.7.24，准确末档路径在第三阶段`3/native_result.json`。
