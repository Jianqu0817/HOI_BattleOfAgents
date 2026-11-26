# 普通舰线：更换指定部署港

查询 `native_naval_deployment_lines` 和 `native_naval_deployment_ports`，选择已有合法本国港的舰线及另一个港，提交 `production.naval_deployment.port`：

    {"line_handle":"0x39f00000039","province_id":6389}

操作改的是产线完工时的**计划目的港**，不会更改现役舰队，也不会让船提前完工。只开放已分配船坞、有预留船员及指定港、无军工组织绑定的自有普通舰线。自动选择、特遣舰队、战区和舰艇改装不在此接口内。本构建未找到通过原版港口菜单恢复 Auto 的操作；不能用省份 0 解除指定。

启用 `native_production_naval_deployment` 前加载与当前游戏构建匹配的 **iron_production_naval_deployment_v1.dll**。端点重新核对本国拥有并控制的真实海军基地以及原版港口资格，构造 `CSetNavalDeploymentTargetCommand` 并通过原版 Can 后走普通队列。同小时另存验证 `production.naval_lines[].deployment.base`，同时核对所选产线工厂、在制工作、船员、资源需求及实际舰队成员均未改变。

私有开发验收：`runs/api_completion_20261126/production_naval_deployment/formal_player/live_acceptance.json`。GER 927 从威廉港（241）改为基尔（6389）再恢复威廉港，两步各通过 75 项审核；各推进一小时后，工厂 7、预留人员 300、在制工作 1012 均不变。开发种子启用指定港前另存了 Auto 的正常存档，以便重载原状；正式接口不提供 Auto 切换。
