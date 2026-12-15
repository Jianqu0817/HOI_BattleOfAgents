# 新建独立保障

显式启用 `native_diplomatic_guarantee_create`，查询同名集合，再提议 `diplomacy.guarantee.create {"recipient":"HUN"}`。候选来自本国当小时可用的原版菜单和命令 `Can`；已由本国保障的接收国不会重复出现。现有保障影响原版报价，`own_outgoing_count` 和 `cost_raw` 分别显示取价时的本国保障份数和实际政治点价格（100,000 raw = 1 PP）。

`world_tension_quote_raw` 是这项新保障的原版有符号贡献，不是原生世界紧张度总量的直接增减值。原版可能不记贡献；创建保障也不发出援战、参战或撤销指令。

加载 `iron_diplomatic_guarantee_create_v1.dll`。`read_guarantee DATE ACTOR RECIPIENT` 读本国原版双边关系和全部已作保障；`probe_create` 只建命令。普通 Post 使用 `CGuaranteeAction` 的原版创建模式，独立于已有撤销操作。以同小时的普通前后档核对新实例、旧保障和双方政治点，再用推进后普通档核对此实例仍存在。

[正式验收](../../runs/api_completion_20261126/diplomatic_guarantee_create/formal_create_evidence.json)：ITA 对 HUN 新建保障，扣 30 PP，既有 ALB 保持，新记录在 +1 小时仍有效。此次原版报价为 0，普通档的 23 条紧张度记录和原生总量均未变化。
