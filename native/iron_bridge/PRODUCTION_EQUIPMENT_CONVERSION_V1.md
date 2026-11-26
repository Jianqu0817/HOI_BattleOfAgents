# 军工产线：从库存改装

查询 `native_production_equipment_conversion_lines`，选一条自有且无军工组织绑定的现有军工产线，提交 `production.equipment_conversion.set`：

    {"line_handle":"0x1b500000038","enabled":true}

原版 **Convert from Stockpile** 只提供开关。目标型号沿用该产线，原版从合格的过时或缴获库存自动按顺序选来源；查询中的 `sources` 是原版顺序和库存，不是可编辑参数。`stock_raw` 除以 100000 后为库存数量；已有模式可正常关闭，开启须有合格的库存。该功能不改变产线数量上限，也不改装现有舰船。

载入与当前游戏构建匹配的 **iron_production_equipment_conversion_v1.dll** 后，以 `native_production_equipment_conversion` 启用。原版 DLC 菜单和车型资格必须通过，命令重读原版来源，执行原版 Can，再走普通命令队列。独立同小时正常存档核对产线的 `is_converting`、原料与产速、库存和已有工作。状态生效不意味着已经产出改装设备。

私有开发验收：`runs/api_completion_20261126/production_equipment_conversion/formal_player/live_acceptance.json`。GER 军工线 7 以 111 架型号 1323 为原版首选源，开启后存档里的产速从 41.25369 变为 56.72383，资源需求随原版切换，关闭后两项恢复；ENG 军工线 484 亦通过正式关闭验收。三个正式回合各通过 75 项审核，同小时存档及各推进一小时后的读回均未见被选产线的库存或累计工作变化。
