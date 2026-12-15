# 施工：维修类型优先顺序

原版施工界面的 **Repair Order Priority** 是全国自动维修的建筑类型顺序。加项时选一个正在维修的自有建筑，命令把它的类型加到顺序末尾；移除时选顺序中的类型，其他项顺序不变。选中某个州的基础设施，改变的是全国基础设施的维修优先设置。

- `construction.repair_priority.add`：查询 `native_building_repairs`，提交 `{"line_handle":"<当前维修行完整标识>"}`。仅接收 `amount=0` 且确有受损已建等级的自有维修行；该类型不得已在顺序内。
- `construction.repair_priority.remove`：查询 `native_repair_priority_order`，提交 `{"building_type_id":12203}`，其中 ID 必须来自当前顺序。
- `construction.priority` 仍用于调整单条通用队列的顺位。按类型移除优先设置不会取消或完成维修。原版维修会自动进行，即使给维修分配的民用工厂上限为零。

启用 `native_repair_priority` 前加载与当前游戏构建匹配的 **iron_repair_priority_v1.dll**。正式链冻结完整队列和维修顺序，调用原版 `CSetRepairOrderCommand` 的 Can 后才正常 Post；同小时另存并核对 `production.repair_order_priority`、真实损坏和完整施工队列，再验证设置推进后保留。该接口不包含铁路炮的特殊维修优先项或清除手工维修置顶。

私有开发验收：`runs/api_completion_20261126/construction_repair/formal_player/live_acceptance.json`。ITA 以州 158 真实受损的基础设施为目标，原版顺序 `rail_way` → `rail_way, infrastructure` → `rail_way`。两步各通过 75 项审核；同小时正常存档里两处实际损伤和完整施工队列不变，两次设置各推进一小时后仍在。
