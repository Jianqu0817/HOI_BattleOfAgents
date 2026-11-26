# 实际铺设的本国铁路

为本国查询启用 `railway_network: true`，再对冻结集合 `logistics_railway_network` 分页（每页最多 50 条）。每条边的两端都由查询国在该时点控制；边 ID 为升序省份 ID 组成的字符串，例如 `"375:6521"`。同一条双向铁路只出现一次；用 `province_id` 可查任一端点。该集合不包含跨境或敌方控制省份。

`built_level` 是已铺铁路等级，不是建设队列、当前通量或运输能力，也不说明该边正在供给哪个中心。需要真实中心至首都连接容量或瓶颈时，另查 `logistics_native_supply_hubs`。

加载与当前游戏构建匹配的 **iron_own_railway_topology_v1.dll**。正式采集需打开 `native_country_systems` 并绑定同小时普通文本存档。只读端点 `graph TAG DATE_RAW` 读取原版铁路管理器、几何槽位及当前控制国；投影逐省和正常存档对照已铺等级，双方不一致则停止。玩家未选择该查询，默认不采集整张铁路网。

[实机全量对账](../../runs/api_completion_20261126/own_railway_topology/direct_live_acceptance.json)：ITA 158 个控制省、88 条边；GER 371 个控制省、284 条边。各边及两端均经同小时存档独立核对。[正式冻结查询](../../runs/api_completion_20261126/own_railway_topology/formal_read_acceptance.json) 对 GER 分页查全 284 条，同时验证同次采集中未启用此查询的 ITA 不获得集合。
