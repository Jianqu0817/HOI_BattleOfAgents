# ArmyGroup 12/13：完整登记树上的正常命令

## 创建：exp12

`native_army_tree_exp_v12`，`runs/full_api_20261112/army_organization/build_tree_exp_v12/iron_army_tree_exp_v12.dll`。

Windows正常GUI handler `fcf480` 从选择列表筛普通army（kind0、+1b0空），分配0x80、调用 `18c6840(this,PdxArray<COrdersGroup*>*,CTheatre*)`，走正常queue22c4250 flag0。ctor经18c5440/18c5241读取输入对象+8句柄，不能传handle值。Can18ddfe0，Execute18d2640→18d2a89→f70110创建ArmyGroup，正常析构18cc5a0。24实际PEpins匹配，included-sidecar host验证准确指针ABI、guard、Canfalse、不变build、accepted无效果、完整树新增效果。

Root已经真实验收：`continuous_20261113/army_tree_v12/live_acceptance.json`。raw60793818，新增0x68600000035，唯一child0x67e00000035，source parent backlink正确；其余组、全部73师parent/theatre、战区保留。build-only完整list不变；保存IRON_army_group_v12_before/after。此DLL保持experimental metadata，不将正常队列ack当effect。Root只Post一次tree12-post。

```text
build_create_army_group DATE TAG UNIT_COUNT REGISTERED_GROUP_COUNT THEATRE_HANDLE SELECTED_ARMY_COUNT (ARMY_HANDLE MEMBER_COUNT MEMBER_HANDLE...)
post_create_army_group 同上
```

专用wrapper `native_army_tree.create_army_group(...)` 默认build-only，fresh list绑定完整source。新能力不改create4/reassign7/lifecycle11。

## 已有ArmyGroup添加/撤出child：exp13

`native_army_tree_members_exp_v13`，`.../build_tree_members_exp_v13/iron_army_tree_members_exp_v13.dll`。

- Assign ctor真正入口18c6ae0（18c6b00是函数中间，不能调用），Can18de2c0，正常GUI1eeb304显式r9d=-1，queue flag0。输入COrdersGroup*数组，命令+28完整handles，+40target，+48=-1；析构13e06d0。
- Remove ctor18cb590/Can18e0380/Execute18db230，正常GUI174d7d7；输入同样COrdersGroup*，size0x40、析构13e0570。Execute→c4b310清parent；最后child移除时c4b339→f7f360自动注销空ArmyGroup。不会保留幽灵parent ID。
- 当前Assign只允许同战区普通top-level army；Remove只允许当前target的普通child；target须top-level ArmyGroup、无直接师成员。跨parent改编待独立证据，不借此猜测。

```text
build_assign_armies DATE TAG UNIT_COUNT REGISTERED_GROUP_COUNT TARGET_GROUP CHILD_COUNT CHILD_HANDLES... SELECTED_COUNT (ARMY_HANDLE EXPECTED_OLD_PARENT MEMBER_COUNT MEMBER_HANDLES...)
post_assign_armies 同上
build_remove_armies 同形
post_remove_armies 同形
```

Assign EXPECTED_OLD_PARENT=0x0；Remove为target完整handle。两条路径均核date/pause/current country、全库存计数、target全children、选中组旧parent/全members；Post前完整目录重读精确相等。效果仅是选中army的parent改变、target children改变；全体师parent/theatre不变、所有其他组/成员/战区不变；末child移除时只注销空parent并移出登记数组。完整目录一直是country-registered范围，不宣称全局heap扫描。

`change_army_group_members(game,country,target,armies,request_id=...,remove=False,construct_only=True)` 默认build；remove=True撤出。wrapper在 `tools/native_army_tree.py`。28实际PEpins+includedhost通过，日志build_tree_members_v13.log；host覆盖Assign、subsetRemove、last-child注销、Canfalse、不变build及accepted无效果。Root实机三阶段已通过：`continuous_20261113/army_tree_v13/live_acceptance.json`，添加0x67f→0x686、子集撤出0x67f、最后撤出0x67e并正常注销0x686；最终完整目录与12创建前相等，原请求未重发。同日60793818，保存IRON_army_tree13_completed。正式14只合并已验行为并晋升metadata，见[ARMY_TREE_V14.md](ARMY_TREE_V14.md)。

## 持续推进范围

本轮只交付前两个可排队片，不等于E/F完成。后续仍包括ArmyGroup正常Delete、跨parent／跨战区、战区创建／删除、将领任免／费用与能力，以及F前线／进攻线／执行／停止／删除。当前静态证据分别保存在EF_routes_20261113.txt、EF_group_detail_20261113.txt、tree_assign_gui_20261113.txt、tree_remove_delete_20261113.txt、EF_theatre_20261113.txt。HLT仅作为对象命名/正常机制参考，未复制第三方实现；WindowsABI来自本机固定PE，不能把mac字段直接移植。

Leaf不访问实际进程/VM/RPC，Root唯一实机owner。新动作均新op/basename，已加载产物冻结，shared pipeline/CI/public README/API由Root串行集成。
