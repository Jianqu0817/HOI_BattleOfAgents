# 本国 hub 机动化：正式玩家域 v2

`native_supply_motorization=false` 默认关闭。玩家仅提议：

```json
{"type":"supply.motorization.set","args":{"node_key":[9904,2],"target":1}}
```

`node_key` 必须来自 fresh `native_supply_motorization` 查询；target 仅 0/1/2。软件绑定 played、暂停日期、完整当前 own override（含缺项）与 effective 值，不接收玩家自填守卫。这个旧 v2 入口保留本国、本国控制且真实登记的原验证范围。其 +0xC 守卫实际是首都节点标志（见原版首都节点面板 0x16d6283），因此只列旧已验的首都 hub，不能当作所有活动 hub。盟友供给是独立的 `-AlliedAccess` 构建，不改变此入口的范围。

## 新后端与实证范围

- DLL：`runs/full_api_20261112/priority5_20261113/supply_motorization/formal_v2/iron_supply_motorization_v2.dll`
- op：`native_supply_motorization_v2`，`status`、`list TAG`、正常 `build` / `normalPost`。
- 源码/build/host：`supply_motorization_v2_sidecar.cpp`、`supply_motorization_build_v2.ps1`、`supply_motorization_v2_test_host.cpp`。
- 正式 SDK/域合同：`tools/native_supply_motorization_actions.py`；原 exp v1 DLL、入口和 SDK 默认行为保持原样。

v2 status 为 ready/abi_ready/live_validated，scope 明确是前一 exp v1 的同一 normal primitive。依据 `supply_motorization_live/setting_acceptance.json`：ITA `[9904,2]` build 不变、正常设置 1、独立 list 确认 own/effective 均 1、正常设置 0 后完整恢复原缺项；clock=0、posts=2。该 readiness 不表示 v2 完整玩家链或任何供给普遍收益已获实机验收；完整玩家两 phase 留给 Root。

权限和正常 ABI 见 [route](supply_motorization_route.md)。v2 复用同一正常 ctor→Can→queue，新增的只是独立正式 operation/status 与无显式日期的 list（自身读取/前后核对真实日期）。不通过 manual ready 绕过正式入口检查。

## 玩家链与证据

复用现有 `native_air_navy_actions` 域 registry、query/propose/build、revision/seal、NativeTurn、原 journal 和两类审计；未另建执行框架。新域虽然通过既有 dispatcher 接线，作用域仍是补给节点而非海军/空军。

capture 启用域时要求 matching save。没有 cache 时对该 save 只 parse 一次，`logistics=True`；可直接复用 `logistics_requested=true`、包含本国 supply_system_2 的 matching cache。旧 cache 未请求物流会明确拒绝；不把未知 before inventory 变为空集。完整 `settings.node` 与原始 `motorization_level` 国家 map 独立密封为 private evidence，不进入查询行。

查询：

- `native_supply_motorization`：本国活动 hub 的完整 key、own override 存在状态/值、own effective 存在状态/值；费用和实际供给效果为 null。
- 既有 `logistics_supply_transport`：同日存档全国 assigned/wanted/unfilled 卡车数据，按需读取；全国数据不当作节点收费。

执行前 native 整个 hub snapshot 与密封 before 比较；同小时 Post 后独立 list 要求完整 snapshot 仅选中设置和 own effective 变成目标。再保存一次正常 matching save、单次 `logistics=True` 解析，独立检查完整其他节点/其他设置、选中节点其他字段和 countrymap；仅该国条目按目标增删，其他国家项保持原值。target=0 必须删掉 own country 条目，不能用显式 own:0 冒充原缺项恢复。允许引擎保留无额外设置的 disabled=false 空节点容器，不放宽其他字段。

clock 后只确认同一完整 key 的目标 override/effective 保留，不要求全国库存或动态其他节点保持静止。compatibility/audit 把 `actual_setting_verified` 与 `actual_supply_effect=null`、`cost=null` 分开；原 normalPost 回执不是设置效果证据。

## Root 的两 phase 消费

1. 用既有原生加载入口给当前核定 private PID 加载 **新 v2 DLL**，不覆盖已载 exp v1；确认 v2 status/list。先确认日期/paused 和原缺项已恢复。
2. 调用既有 `tools/native_air_navy_acceptance.py` 的 `run_fixture(...)`，或 CLI，提议文件包含 `{"country":"ITA","type":"supply.motorization.set","args":{"node_key":[9904,2],"target":1}}`。指定当前 PID、匹配 save、完整物流 cache（若已有）、save-dir、新 output，`--step-hours 1 --execute`。fixture 本身不调用付费模型。
3. 第一 phase 的 `live_acceptance.json` 必须 accepted=true。以其中最终 `save.path` 和 `parsed_cache` 作第二 phase matching 输入，fresh 提议 target=0，使用另一新目录。未知 Post 先查原 journal，不重发。
4. 第二 phase 应在独立 native 与 same-hour saved countrymap 中均证实 own override 缺项；clock 后仍保留目标。两 phase 有正常时钟推进，不把它称为整局历史恢复。

供给贡献比较继续由 Root 使用既有 `native_supply_flow_v1` 和 `own_native_logistics`，不塞入该设置动作的成功条件。已知省9904 的同小时来源贡献 670000→780000 是该省该节点 tooltip contribution 增加；不等于全国供给、铁路容量或师需求满足率提高。费用和全国车辆需求依照对应 fresh save 单独报告。

## 已有验证

v2 /W4 /WX DLL 与 included-source host 13 项通过；26 项固定 EXE literal pins 沿用并已核。新玩家测试 5 项覆盖完整 query→proposal→revision/seal→NativeTurn→独立 native/same-hour save→clock retention→两类审计、既有 fixture/dispatcher/adapt_result、默认 off、单次 matching parse、现有全国卡车查询、未知 Post 不重发、外国 countrymap 漂移拒绝、0 与缺项区分。真实 Root before/setting1 完整解析材料通过同一 saved_checks（`supply_motorization/formal_actual_countrymap_check.json`）。旧 navy-home 5 项、sea-air execution 6 项、policy contract 6 项、capture 17 项通过。

下一步验收 owner 为 Root：仅实机两 phase 和供给/全国卡车对比尚待消费，不需要重做 primitive 逆向。

## target0 密封修正与实际恢复（2026-11-13）

原通用target整数校验曾要求>=1，在正常build之后、Post之前拒绝target0。修正仅对`supply.motorization.set.target`接受0..2，其他target/unit_id约束保持原样。原build与capture经纯离线补封，再用原journal正常执行；没有重建提议或重发原Post。

两真实phase均已完成：`supply2_player/1_set`与`2_restore`各70项审计和1h通过。目标1在native及保存countrymap均观察到；目标0完整恢复原own override缺项，clock后仍保留。全国wanted trucks由0升30，assigned仍0、unfilled30；恢复后wanted/assigned/unfilled均0。节点收费未知，与同省normaltooltip贡献增加分开。

最终正常save/cache与证据见 `runs/full_api_20261112/priority5_20261113/supply2_player/live_acceptance.json`。原`seal_original_restore.py`只供复核历史补封方式，已有execution时拒绝，不再用于新运行。无pending清理。
