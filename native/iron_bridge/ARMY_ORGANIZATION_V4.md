# 军队组织 v4：正式发布已实机验收的新军队创建

v4 是 v3 已验收创建路径的 metadata-only 正式版：原生构造器、参数、CanExecute、Post、完整成员读回和字段守卫均不变，只把已确认能力如实标为可用。v4 新注册 `native_army_organization_v4`，不改动已加载的 v1/v2/v3 DLL。

## 已确认能力与明确范围

Root 在私有进程中用 v3 做过一次独立创建：ITA 的 1092（普通 handle 类型 51）和 3939（动态 handle 类型 4713）从未编组状态建成新军队，日期 `60793796`。build-only 与 `CanExecute` 通过，Post 被接受后读回新军队 `0x67f00000035`（ID 1663）及全部两名成员；73 个本国师、1→2 个非空军队的清单完整对账，原军队 1662 的成员 1090/1091 原样保留。回执见 `runs/full_api_20261112/army_organization/live_v3/live_acceptance.json`。

因此 v4 状态报告：

- `ready=true`、`abi_ready=true`、`abi_confirmed=true`、`live_validated=true`、`normal_command_queue=true`。
- `create_army_from_unassigned_divisions=true`：只支持在同一战区内将未编组师编入新建的顶层军队。
- `army_inventory_scope=nonempty_own_armies_with_divisions`，`empty_army_discovery=false`：列表由本国师的当前军队指针反查，不枚举空军队。
- 现有军队成员重编排/撤出、集团军成员调整、军队删除、指挥官任免均为 `false`，尚未完成。

v4 延续正常 `COrderGroupCommand` 构造器、`CanExecute` 与命令队列 Post。Post 接受和成员读回仍分开报告；只有 fresh `list` 完整确认新军队、选中成员以及未选成员状态时，才返回 `effect_verified=true`。

## DLL 和调用方式

正式 DLL：`runs/full_api_20261112/army_organization/build_v4/iron_army_organization_v4.dll`。操作为：

```text
native_army_organization_v4: status
native_army_organization_v4: list ITA
native_army_organization_v4: build_create_army DATE ITA THEATRE_HANDLE EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT MEMBER_COUNT UNIT_ID UNIT_HANDLE ...
native_army_organization_v4: post_create_army  DATE ITA THEATRE_HANDLE EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT MEMBER_COUNT UNIT_ID UNIT_HANDLE ...
```

`tools/native_army_organization.py` 保留 v1 为默认操作；可在 `list_armies` 与 `create_army` 显式传入 `operation="native_army_organization_exp_v3"` 或 `operation="native_army_organization_v4"`。v2 只接受列表查询，wrapper 不允许用它创建军队。所有请求仍从 fresh native list 构造，不接受保存序号或裸指针作为 handle。

构建入口为 `native/iron_bridge/build-army-organization-v4.ps1`。它拒绝覆盖同名已有 DLL/测试宿主；C++ 合成宿主验证正式 metadata、普通队列调用和读回，Python wire 测试验证 v1 默认、v3/v4 显式选择及动态 handle 类型 4713。

v4 的 18 条 literal PE pin 均已针对目标 exe 重新匹配；Root 随后加载 v4 并完成了玩家链路实机验收：ITA 师 1093 与 3943 正常建成军队 1664（`0x68000000035`），日期从 `60793796` 前进到 `60793797` 后，73 师清单、1664 的两名成员及旧军队 1662/1663 的成员均完整对账。原生保存 `IRON_organization_player_1_af0d53b03a0d413e.hoi4` 已验证。回执见 `runs/full_api_20261112/army_organization/player_chain/live_acceptance.json`；18 条 PE pin 的匹配记录仍见 `runs/full_api_20261112/army_organization/army_organization_v4_acceptance.txt`。
