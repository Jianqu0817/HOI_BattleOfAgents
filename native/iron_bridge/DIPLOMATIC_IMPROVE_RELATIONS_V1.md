# 改善关系：启动与停止

给本场显式启用 `native_diplomatic_improve_relations`，再查询同名冻结集合。只有已实取原版按钮资格和命令 `Can` 的同桌国家才会出现。选择 `diplomacy.improve_relations.start` 或 `diplomacy.improve_relations.stop`，参数仅 `{"recipient":"HUN"}`。开始和停止都只操作当前国家发起的方向；对方向我方发起的改善关系不授予停止权限。

`immediate_cost_raw` 是提交当小时的本国政治点数扣款，`daily_cost_if_active_raw` 是该关系继续活动时的原版每日费率；二者皆用 100,000 原始单位表示 1 PP。停止没有即时扣款，也不退还已付启动费。启动和停止的回读核对正在运行的双边实例，不把已存在的意见修正、短期分数或一日维护费视为同小时结果。

按当前游戏构建加载 `iron_diplomatic_improve_relations_v1.dll`。`read_relations DATE ACTOR RECIPIENT` 绑定当前暂停玩家，读取真实原版方向并报价；`probe_start`/`probe_stop` 构造普通命令并读 `Can`，不发送。正式命令发送至原版队列，使用同小时普通存档验证双方方向和政治点数，再在回合推进后复核活动状态。

[ITA 对 HUN 启动](../../runs/api_completion_20261126/diplomatic_improve_relations/formal_start_evidence.json)扣 10 PP，日费报价 0.15 PP；同一关系实例在两个原生目录登记，普通档只记一条有向实例。[停止](../../runs/api_completion_20261126/diplomatic_improve_relations/formal_stop_evidence.json)只删除该实例，没有扣费或返还，两步均经同小时及 +1h 存档核对。作为对照，[交战中的 FRA](../../runs/api_completion_20261126/diplomatic_improve_relations/candidate_readback.json)未获原版菜单与 `Can` 双闸允许。
