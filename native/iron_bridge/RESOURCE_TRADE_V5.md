# 常规资源贸易 v5：新建与取消

2026-11-13。v4 的既有正数量调整及旧开关保持原合同；v5 增加两个独立玩家意图。

## 使用

加载 `runs/full_api_20261112/continuous_20261113/trade_lifecycle/build_v5/iron_resource_trade_v5.dll`，操作名 `native_resource_trade_v5`。共享采集仍需 v4 提供已有贸易观察。

场次配置同时启用 `native_resource_trade=true`、`native_resource_trade_lifecycle=true`。只开旧开关不会查询 v5、展示新菜单或允许新动作。

```json
{"type":"trade.import.create","args":{"resource_native_index":7,"exporter_native_index":1,"quantity":16}}
{"type":"trade.import.cancel","args":{"resource_native_index":7,"exporter_native_index":1}}
```

软件绑定本国 native index、暂停日期、精确合同 e0；创建要求合同不存在，取消要求合同存在。创建的 wire 使用 `expected_contract_e0_raw=-1`；原生回执的 `previous_contract_e0_raw=null` 表示同一“缺失”状态，审计不把 null 与普通数值混用。取消使用 quantity=0，取消后的独立完整目录必须确证目标缺失，跨时钟以显式 `{"absent":true}` 验证没有重新出现。

正常 wire 沿用 v3 的 `trade_build/trade_post OWN DATE RESOURCE EXPORTER QUANTITY EXPECTED_E0`。Python SDK 显式选 `OPERATION_V5`；旧默认和 v4 的新建／归零拒绝行为不变。

## 已验证的效果

- 独立游戏 42580，ITA 从 GER 进口 coal：16→取消→新建16，同日完整 native 目录只有目标合同变化，其他合同的三个 raw 经济字段保持。
- 两份匹配文本存档：取消后 ITA 不再进口 coal，GER 无该出口；新建后 imported/delivered=16、required/lended CIC=2。正常重建的对象 ID、重算日期可以变化。
- 正式 v5 玩家两阶段：真实 capture→人工提议 fixture→原生 build→新 observation→精确密封→NativeTurn→独立完整目录与报价效果→各推进1小时→验证保存→提议及执行审计通过。未调用付费模型。

证据：`runs/full_api_20261112/continuous_20261113/trade_lifecycle/{live_acceptance,save_acceptance}.json`、`trade_player_v5/live_acceptance.json`。最终日期 raw60793820 / save1939.12.7.21，准确保存路径在第二阶段 `native_result.json` 的 `save.path`（文件名含 run ID）。

在 1.19.5.0 上，用 `build-resource-trade-exp.ps1 -InterfaceVersion 5 -OutputDirectory <新目录>` 构建，仍配合 v4。独立意大利对局以既有德国煤炭进口合同跑通 16→8→取消→新建 16，每步重新冻结、一次正常提交、独立合同读回并保存。全资源 v7 尚未迁入本版本。

## 仍有条件

仅支持当前选中资源、正常已初始化的出口方候选行。每次 build/post 都重新走 normal view refresh→fresh gate→原生 max/quote/CIC预算→正常构造→Can→队列；缓存 gate 不作为资格证明。**取消目前也要求出口方的当前正常门禁可用**，不能宣称可取消所有失效／封锁合同。跨资源主动选择及完整取消入口仍待扩展。运输船费用 unknown。

队列接受、即时合同效果、时钟后保留、存档资源记账分别记录；不将合同新建称为资源最终抵达。未知 Post 结果停止，不自动重发。

## 检查

v5 actual-sidecar fakehost 通过；`test_native_trade_actions.py`、`test_trade_player_execution.py` 覆盖新建／取消全链及审计、缺失 sentinel、独立 opt-in 和未知结果不重发。已有 v4 调整链保留。构建入口：`build-resource-trade-exp.ps1 -InterfaceVersion 5 -OutputDirectory <新目录>`，不覆盖已加载产物。
