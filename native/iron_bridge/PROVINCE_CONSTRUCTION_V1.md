# 本国省建筑施工队列 v1

默认关闭。场次需显式启用 `native_province_construction=true`。州建筑 v5、既有港口／铁路 v3 和建设队列 v2 保持原入口。

| 玩家动作 | 参数 | 结果 |
|---|---|---|
| `construction.province.enqueue` | `province_id`, `building_type_id` | 排一级；已有同目标行时按原版规则可合并到原行 |
| `construction.province.reduce` | `line_handle`, `amount` | 减少指定数量，保留该行及剩余数量 |
| `construction.province.cancel` | `line_handle` | 取消所选整行 |

用 `native_province_construction_types` 查支持类型，`native_province_construction_queue` 查本国已有完整行句柄。当前写入开放陆上要塞 `22404`（`bunker`）和海岸要塞 `22405`（`coastal_bunker`）。省 ID 从可见地图选取；游戏原版 Can 在选定目标后判断实际合法性。海岸要塞不能建在内陆。航空基地及防空阵地是当前版本的州建筑，走州建筑入口；其他省建筑类型未开放。

同一国同一批次共享旧 construction queue／enqueue 冲突资源，不能从同一冻结队列派发两个改写。SDK 原生 `build` 只构造并调用 Can，`post` 要求完整队列仍与冻结基线相同，且未知结果不能自动重发。实际入队、合并、减量或取消，须分别核对完整 native mixed/railway 清单、同小时正常保存以及已建等级不变。新目标可能产生 `level=partial_health=healthy_levels=0` 的空建筑对象，这一级尚未建成。可报告施工队列仍保留、或取消行仍不存在；不从句柄消失推断竣工或退款。

## 新建普通补给中心

另启 `native_supply_node_construction=true`。`logistics.supply_node.enqueue {province_id}` 在原版准许的位置新排一座普通补给中心，`logistics.supply_node.cancel {line_handle}` 仅取消确切队列行。用 `native_supply_node_construction_queue` 读回行；既有中心、港口及重复目标不走此入口。构建 `build-supply-node-construction-v1.ps1`，独立 DLL 注册 `native_supply_node_construction_v1`。排入队列不意味着已经建成或产生补给。

ITA 省 773 的正常入队与取消当刻保存已核对；省 3604 的两个正式回合分别通过 75 项审核，同小时正常保存、推进一小时读回均一致。见 [正式回合验证](../../runs/api_completion_20261126/supply_node_construction/formal_player/live_acceptance.json)。

## 开发入口

- 编译：`pwsh.exe -NoProfile -File native/iron_bridge/build-province-construction-v1.ps1 -OutputDirectory ABSOLUTE_FRESH_DIRECTORY`。
- 在核实私有 PID 与创建时间后，显式加载该构建目录下 `iron_province_construction_v1.dll`。注册 operation `native_province_construction_v1`；`status` 返回当前准许类型，`list TAG DATE_RAW` 返回同日完整队列，`building_catalog` 只诊断原版模板引用类型，不代表可执行。
- `tools/native_province_construction.py` 提供 `NativeProvinceConstruction`、`quote_enqueue`、`quote_remove` 和 `verify_effect`；`tools/native_province_construction_actions.py` 是正式玩家链适配器。人工验收复用 `tools/native_air_navy_acceptance.py`，无需模型请求。
- 原版省引用 factory `145b650` → `CAddConstructionCommand` ctor `11cc8c0` / Can `11ecdb0`；减量与整行取消同用 `CRemoveConstructionCommand` ctor `11d00f0` / Can `11f17c0`，两者均走正常 Post `22c4250`。不直调 Execute，不改存档字段。

## 实机证据

开发线独立 PID39860、ENG、raw60794206、正常存档 1939.12.23.23：6103 陆上要塞首次排一级、同句柄 1→2、2→1、整行取消；9458 海岸要塞正常排一级及整行取消。六步均有独立原生完整列表与正常文本存档互证，最终完整队列恢复。6103 海岸要塞由原版 Can 拒绝；非本国省、州建筑类型、陈旧数量及已取消行句柄均无 Post。结果见 `runs/api_completion_20261126/province_construction_parallel/province_acceptance.json`。

正式玩家链五步各通过 75 项审计，分别是陆上要塞增量、减量、取消，以及海岸要塞入队、取消；每步在同小时独立保存核账，再推进 1 小时验证队列状态。最终 ENG 暂停于 raw60794211（正常存档 1939.12.24.4），剩余时钟 0，无两条测试施工行。正式汇总见 `runs/api_completion_20261126/province_construction_parallel/formal_player/live_acceptance.json`；首次陆上入队的正常 Post 与保存已单独核实，原回合在旧格式化分支出错且未走时钟，后续增量消费实际存档，没有重放首次入队。
