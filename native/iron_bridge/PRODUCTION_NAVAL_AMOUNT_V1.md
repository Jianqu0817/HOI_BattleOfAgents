# 普通舰线：剩余生产数量

查询 `native_naval_production_amount_lines`，从产线的 `amount_choices` 选一个值并提交 `production.naval_amount.set`：

    {"line_handle":"0x8900000039","amount":1}

数量指这条产线**尚需生产的舰船数**，不是船坞数量。原版单击「+」可把无限量改为 1，或把正数加 1；单击「−」把正数减 1，减到 0 时恢复无限量（接口值 `-1`）。`0` 不用于取消产线。现有型号、船坞、在制进度和部署设置保持不变。

载入与当前游戏构建匹配的 **iron_production_naval_amount_v1.dll**，再打开 `native_production_naval_amount`。本接口只开放无军工组织绑定的自有普通舰线，使用原版 `CSetProductionLineAmountToProduceCommand` 及普通队列。同小时正常存档核对 `production.naval_lines[].amount`，并校验完整队列、剩余库存、在制工作和预留人员。普通军工线没有这个原版数量控件；铁路炮有独立控件，不沿用本接口。舰艇改装线、组合键批量调整和取消生产另属其他操作。

私有开发验收：`runs/api_completion_20261126/production_amount_limit/formal_player/live_acceptance.json`。ENG 运输船产线 137 完成无限 → 1 → 无限，两步各通过 75 项审核。同小时正常存档仅改变目标行的 `amount`；两步各推进一小时后，数量设置、在制工作 3.00786 和预留人员 0 均保持。
