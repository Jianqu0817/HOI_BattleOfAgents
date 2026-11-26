# 区域防御：同一计划添加第二个州

先用原有 `army.plan.area_defense.create {group_handle,state_id}` 为闲置独立普通军创建单州计划。在下一次冻结观察中查询 `native_army_area_defense_two_targets`：

- `army.plan.area_defense.extend {group_handle,order_id,state_id}`：给现有计划添加另一个自有且控制的州。必须选尚未覆盖的州；重复点击在原版会删除该州，因此接口拒绝重复。
- `army.plan.area_defense.cancel_two {group_handle,order_id,state_ids}`：按唯一计划 ID 和升序的两个州整张撤销。不会取消另一个计划。

两步使用同一个原版计划 ID。增补保留完整指派；撤销删除计划，但不改变各师编入的军。仅限计划未执行、成员没有行军或运输的普通独立军。创建、增补、撤销是三个独立动作，各有原版回执和读回；没有自动连发或遇到不明回执重试。此操作编辑计划，不下达进军命令。

启用 `native_army_area_defense_two` 前加载 **iron_army_area_defense_two_v1.dll**。原版第二次点击携带既有 ID 调用 `CEditAreaDefenseStateCommand`，删除仍走 `COrderDeleteCommand`。同小时普通存档核对唯一 type-5 计划、完整指派、两个州及每名选中师的位置和路径。

[私有正式验收](../../runs/api_completion_20261126/army_area_defense_multi/formal_player/live_acceptance.json)：SOV 320 创建计划 #455（州 584），在同一 ID 上添加州 742，再精确撤销 #455。三个回合各通过 75 项审核，各推进一小时。师 460、473 仍在省 12218、5003，没有新路径或执行命令。
