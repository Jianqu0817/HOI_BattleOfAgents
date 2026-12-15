# 正常舰队母港设置 v1

入口：`native_navy_home_v1`，独立 `iron_navy_home_v1.dll`。现有 v6b 不覆盖。
玩家功能只有 `navy.home.set {fleet_handle,target_province_id}`；`native_navy_home` 默认 false。

## 路线与候选

复用 `navy_operations_v6b_sidecar.cpp` 已在固定 EXE build `6ae9f874_35ea878` 实机验证的正常母港原语：GUI gate DBA6E0 → ctor 13DF410(fleet,navalBase,false) → Can 13EF810 → normal queue 22C4250。status 的 live_validated 依据是 `normal_home_primitive_previous_6b`，原证据 `runs/full_api_20261112/priority5_20261113/navy_home_probe/live_acceptance.json`。新 DLL 玩家链现已由 Root 实机验收通过，见下节两 phase 证据。

构建：`native/iron_bridge/build-navy-home-v1.ps1 -OutputDirectory <fresh-directory>`；拒绝覆盖已有 DLL。当前可消费候选：`runs/native-navy-home-v1-player-candidate/iron_navy_home_v1.dll`。编译 /W4 /WX；host 不访问游戏。

独立模块只收 status/list/ports/build_home/post_home；拒绝 move、reinforce 和 repair。list 仅当前 played 国家且暂停时发布。任务范围守卫包括 own-country、暂停、日期、完整选定 fleet TF handles 和 source home。SDK 在 Post 前另核冻结的完整 native inventory。无 UI 选中要求，无额外任务类型前提。

## 玩家读取和执行

1. 用当前进程实际保存的匹配暂停时点调 capture，`native_navy_home=True`。若刚载入旧文件，先在当前进程正常保存一次再冻结；原版载入可能刷新未选舰队的航程缓存、组织度和临时航点，仅日期相同不足以校验完整舰队。
2. query `native_navy_home` 获取本国 fleet handles；query `native_navy_home_ports` 获取已知本国控制的正常港口结构。
3. 玩家只给 fleet_handle 与 target_province_id；软件从冻结块绑定 country/date、完整成员、source home、target provenance、私有 save baseline。
4. 沿既有 sea_air dispatcher 的 query/propose → 正常 build/Can → revision/seal → NativeTurn → 独立 home read → 同小时 normal save → clock → 同实例 home read → 最终 save 和两个审计。

港口目录来自 matching save `provinces.*.buildings.naval_base.healthy_levels`，先按本次冻结 world province controller 过滤，**不是** fleet Can 结果。proposal 才运行真实 gate/Can。无 fleet×全省矩阵；ports 命令仅保留显式按 fleet 正常门禁读取。`ports=[]` 配 `port_discovery.availability=known` 是已知空；flag 关闭则没有该块；缺失完整省份证据拒绝捕获，不伪装空目录。该列表不是全部可能的盟国访问港口。

## 效果与范围

同小时 native effect 只允许选定 fleet home 改到目标，以及各 TF `accessible_regions_range_raw=-100000`（1e5 定点，即 save -1）。其他已暴露 native fields 全同。另在 clock 前保存并对比本国全部 fleets、task forces、ships、政策和路径：只允许选定 home 和正常 cache invalidation 差异。发现额外副作用则停止，不 raw 恢复。

跨 clock 只验同一个 fleet、原 TF 成员与目标 home 保持；cache 可以正常重算为非负，不要求一直 -1。-1 是失效标记，不能当实际航程、费用或移泊。正常 inverse 不保证把旧缓存 2000 恢复，不能声称完整 save 逐字回滚。资源只对实有字段记录变化；PP/fuel 未采到时 unknown，费用、arrival/support 维持 unknown。

资源冲突覆盖整个 fleet 的所有 TF navy.command 和 parent_fleet.regions，兼容旧 mission/regions 及 v6b policy 命令。NativeTurn 的同小时 save 是验收条件，拒绝无 save_dir 的 home 运行。未知 Post 保留原 request，不重试、不推进 clock。

## 新模块玩家链实机验收

**本国母港设置已接通。** Root 实际加载本候选 DLL，status/list 的新增 range 读取和无 Post 正常 build smoke 通过后，使用原 sea_air 玩家闭环完成两 phase：

- `runs/full_api_20261112/priority5_20261113/navy_home_player/1_outward/live_acceptance.json`：accepted=true，70/70 审计，正常推进 1h，ITA fleet `0x1b0000003d` 的 home 11833→6973。
- `runs/full_api_20261112/priority5_20261113/navy_home_player/2_return/live_acceptance.json`：accepted=true，70/70 审计，正常推进 1h，同一 fleet home 6973→11833。

两次各复验同一组 70 类检查，共执行 140 项，不能写成 140 种不同覆盖。汇总：`runs/full_api_20261112/priority5_20261113/navy_home_player/live_acceptance.json`。

每 phase 同小时完整保存比较通过：原 fleet/TF/ships、政策和路径保持，只放行目标 home 与正常 range cache 失效。native cache 当小时为 -100000，clock 后正常重算为 200000000。原 TF `0x4df00000033` 的物理位置始终为 11833，故验收结果是母港设置，不是移泊。资源记录中 production、XP、CP、manpower 未变，PP/fuel 仍为 unknown。

最近接续证据为第二 phase 的 `after/parsed_matching_save_private.json`；最终保存 `runs/full_api_20261112/sandbox/userdata/save games/iron_turn_7d349fed37d74bf0.hoi4`。该证据终点为 raw date 60793963、暂停 ITA；后续运行前仍按当前实例查询。盟友港口候选、移泊、任务地区不在本次完成范围内。

1.19.5.0 正式构建沿用 `build-navy-home-v1.ps1`。同一意大利舰队实际改设拉斯佩齐亚，再以当前进程保存作为基线正常恢复利沃诺。恢复回合通过即时原生、完整同小时存档及推进后核对；子舰队没有移泊。

## 后续验收调用方式

Root 独占真实进程与注入权限。注入上述 fresh DLL 后：status → list ITA（检查额外 range raw）→ 以 list 中完整 TF/sourcehome 做 build_home，确认 constructed_verified/Can 且未 Post。再用 `tools/native_air_navy_acceptance.py`，proposal JSON `{ "country":"ITA", "type":"navy.home.set", "args":{"fleet_handle":"0x1b0000003d","target_province_id":6973} }`，提供本小时 matching save、同一保存目录、当前 PID 和新 output。第二 phase 从第一 phase 新存档与新小时 capture 选择还原目标。两 phase 各自依赖完整 normal command/effect/save/clock/两个审计，不重放旧 6b probe。

离线验证：`tools/test_native_navy_home.py` 覆盖完整 fake 玩家链和人工 fixture、默认 off/capture 单次解析、查询过滤、冻结 revision、save ships 差异拒绝、whole-fleet 冲突、unknown Post 不重试、clock 后 range 重算，以及两个审计的正反例。
