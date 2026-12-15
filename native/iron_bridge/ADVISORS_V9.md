# 顾问正式9：任免、完整报价与独立效果

`native_advisors_v9`；DLL `runs/full_api_20261112/advisors/build_v9/iron_advisors_v9.dll`；构建 `build-advisors-v9.ps1`；CLI `tools/native_advisors.py --variant v9`。程序接线使用 `tools/native_advisor_actions.py`。

## 显式开启后，玩家只给任免目标

新场设置 `native_advisors: true`，默认 false，不要求开启 `enable_management_actions`。玩家提议需要 v6 brief 协议：

```json
{"type":"advisor.change","args":{"role":"army_chief","old":"CURRENT_RUNTIME_ID","new":"TARGET_RUNTIME_ID"}}
```

Add 的 old=`-`，Remove 的 new=`-`，Replace 给旧、新实例 ID。软件从当前国的原生 quote 取得日期、全 active set、PP/CP 余额、旧移除费+新聘任费、一次性 CP、signed 分配与完整 CP 余额预测；模型不能填费用或守卫。

冻结 `advisor_native` 块目前采集 `army_chief`，标记 `explicit_runtime_role_subset / exhaustive=false`；查询 `native_advisor_candidates` 和 `native_advisor_roles`。其他未采集 role 提议会说明未采集原因，不自动替换角色名。底层按 runtime role 查真实实例，没有国家、姓名或 ID 前缀白名单。

软件沿用 capture → 本国冻结 query → native quote → build-only → 修订观察 → 密封候选 → NativeTurn 正常 Post → 独立即时读回 → 时钟/保存链路。quote/build/post 使用不同唯一请求 ID；结果未知时停止，不重发或推进。clock resume 只花剩余时钟预算，不重放顾问命令。

## 完整资源含义

`total_pp_cost_raw = old_removal_pp_cost_raw + new_pp_cost_raw`，scale=100000。`command_power_cost_raw` 仅为一次性 CP 费用，不能视为整个任免后的余额减少量。

`country+0x1f8` / `advisor+0x2b0` 是 signed 分配。负数会扩大可用上限。Remove 可能先降低上限并正常截断余额；Replace 随后恢复上限也不会自动补回截断损失。报价分别保留正分配退款、正分配扣款、中间截断损失、最终 CP 余额及 signed 总分配；完整机制与原始取证见 [v5](ADVISORS_V5.md)。

9 保留 [v6](ADVISORS_V6.md) 的语义边界：实际应用的 on_add/on_remove 必须是空 CEffect；traits 仅普通固定值修饰，且不能改变当前报价或 CP 总上限。非空脚本、动态修饰、CP-cap/费用相关修饰明确拒绝。容器指针非空不等于 effect 非空，实际看 CEffect vector。

同一国家中，顾问动作占用完整 role、PP 与 CP 资源，不能与同批其他顾问、法律/决议/持续国策或普通国策收费副作用竞争同一冻结基线。旧批次没有顾问动作时，原有顺序和可用条件不变。

即时效果必须逐项核对完整 selected 集合、同日 PP 扣费、预期 CP 余额、signed 总分配及总/可用 CP 上限。队列接受单独记录；after-clock 只检查选择、分配和上限持续，不把时钟收益纳入即时费用。审计重新绑定原始 quote/build/post/list journals，而不只核对衍生 JSON。

## 正式9修复 GER 中文普通将领阻断

正式7 初次多国 capture 被 GER status 池一名中文生成普通将领阻断：旧实现先对所有 CCharacter token 做 ASCII 脚本 ID 检查，再查目标 role。独立只读 diag8 与 Root VM_READ 保留了该反证。

9 先核对本国 CCharacter 类型/所有权和完整 handle resolve，再用 `CCharacter::lookup(role)` 过滤；只有真实目标 advisor 才需要稳定 ASCII 脚本 ID。`non_role_status_handles` 只列已安全解析、但目标 role 原生 lookup 返回 null 的本国记录。若真实目标 advisor 无稳定脚本 ID，明确拒绝身份覆盖缺口，不伪造名字、不静默漏报。

Root 已在当前独立进程读取 GER：6 个 army_chief 候选、selected `GER_ludwig_beck`，108 个非目标 role 安全排除；本国池中的 `AUS_franz_bohme` 正常保留，不按 ID 前缀推国家归属。CP200、signed 总分配-120、修饰后总上限80 保持原生语义。

## 证据与实际覆盖

- v3 实际 Ugo→Emilio：selected 和 PP50 正确，CP152→142 不在旧报价内，故完整费用失败。该命令不重放，原回执保留。
- v6 真实 Restore/Remove/Add 三阶段全部通过 normal Can/build/Post 与独立 selected/PP/CP/signed 分配核对；日期60793804，PP依次减少50/0/50，CP均保持142。保存 `IRON_advisors_v6_cycle_verified`；历史截断损失不补资源。
- 正式7仅晋升 v6 元数据；9增加非目标 role 先过滤的身份读取修复。正式7的旧 DLL 不包含9的修复，不能继续用于该多国采集。
- 正式9 的真实 GER/ITA capture 与 ITA 玩家 Replace→Remove→Add 三阶段全部通过：原生 quote/build、修订观察、journal proposal audit、精确密封、NativeTurn、即时 selected/完整PP/CP/signed分配及cap读回，每阶段再推进1小时并保存。证据为 `runs/full_api_20261112/resume_20261112/advisor_player_chain/live_acceptance.json` 及 `1..3/live_acceptance.json`。最终Ugo selected，日期60793809（1939.12.7.10），CP142、signed总分配-80；保存 `IRON_advisor_player_3_387f675801ef43a6.hoi4`。选择来自明确离线fixture，付费模型调用0次。
- included-sidecar fakehost 包含正/负分配、cap 截断、两种开关、Add/Replace/Remove、空 effect 容器、资源/动态修饰拒绝、非样本名字、中文普通将领排除和目标 advisor 不稳定 ID 拒绝。
- 离线全链测试 `tools/test_advisor_player_execution.py` 覆盖 capture/query/quote/build/revision/seal/NativeTurn/proposal及execution audit、默认关闭、stale signed context、PP/CP冲突、未知 Post 停钟及 clock恢复不重放。其他 runtime role/多席位只有对应离线证据，不能当作全部角色已实机验收。

1.19.5.0（`6aec984b_35ea878`）沿用正式 v9 构建和开关，已在同一普通意大利局完成陆军顾问换人→免职→恢复原任，共扣 50、0、50 政治点。每步同小时分别核对选中集合、政治点、指挥点余额/分配/上限，推进一小时并正常保存。其他角色只读不算任免覆盖。

## 维护入口

`NativeGame.advisor_status / advisor_state / advisor_change` 使用正式操作；`advisor_change` 必须显式 `native_advisors=True`，先 `construct_only=True`。纯 adapter 的 `quote_payload / bind / payload / baseline_state / effect_details / collections` 由共享 pipeline 使用，不自行访问游戏。

离线工具 `tools/native_advisor_acceptance.py plan QUOTE.json TAG` 可生成精确 payload，`verify QUOTE.json POST.json AFTER.json` 可分别检查队列、selected、PP、CP和signed分配。完整 CP 上限检查以共享 adapter / NativeTurn / journal 审计结果为准。
