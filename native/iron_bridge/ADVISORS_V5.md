# 顾问 v5：区分一次性 CP 费用、带符号分配和上限截断

当前状态：v5 实机 inspect 通过，quote 因误把非空 definition 指针当成实际脚本而拒绝。当前接续见 [v6](ADVISORS_V6.md)：按真实空 CEffect 与资源中性 modifier 内容判断，不再使用角色名字白名单。v5 已加载版本保留。

`native_advisors_exp_v5`；DLL `runs/full_api_20261112/advisors/build_v5/iron_advisors_exp_v5.dll`；wrapper `tools/native_advisors.py --variant v5`。仅当前扮演国、暂停时提交正常 command；默认 build-only。`ready=false`，等待本版实机效果。

## v3 的真实反证

Root 的 `resume_20261112/advisors_live/replace_*` 记录：ITA 同日 Ugo→Emilio 成功，PP 按完整报价减少 50，CP 从 152 减少到 142，而一次性 CP 报价为 0。v3 selected/PP 有效，完整费用验收失败；原 Post 不重发。

原生 CP 有另一条独立生命周期，不能把差额改名为一次性费用：

- Add：`0x11da7f0` 先收一次性 CP，再经 `0x71d810 → 0x1171880 → 0x1171600 → 0x1333770 → 0x75c9b0` 分配。
- Replace：`0x11e36d0` 先正常移除旧顾问，再正常 Add，最后收新顾问一次性 CP。
- Remove：`0x1172b90 → 0x13338d0 → 0x732a10`，解绑原 allocation，按规则更新总分配、退还正 allocation，并截断余额至当时上限。
- `country+0x1f8` 总分配和 `advisor+0x2b0` 单项分配都是 signed。负分配表示增加可用 CP 上限，不是非法余额。
- 当前未分配前总上限为 `(base + modifier[0x14b]) * (100000 + modifier[0x14d]) / 100000`；可用上限再减 signed 总分配。
- `state+0xa35` 控制新分配是否从余额扣除，`state+0xa3a` 控制移除是否退回分配。使用真实原生状态，不假定开关为 0。

Root VM_READ 已确认当前总分配 **-8000000**、余额 **14200000**、基础上限 **8000000**、上述两开关均 0。v4 错误地把负分配当非法输入而安全拒绝 inspect；v4 已加载冻结，不改写。v5 保留 signed 数据。

一个与真实差额一致、fakehost 已覆盖的机制：修饰后总上限 72、总分配 -80，则可用上限 152；移除旧 -10 分配时可用上限临时降至 142，余额被正常截断；再加回 -10 后上限恢复 152，已损失的 10 不自动恢复。此例的具体旧角色绑定与修饰后上限仍须 v5 当前实读确认。

## 当前写入范围

inspect 使用实际 runtime role 池，可返回诊断。quote/build/post 暂只支持 ITA 的 `army_chief` Ugo / Emilio 及空槽，对应运行时 traits 必须精确为 `army_chief_organizational_1` / `army_chief_defensive_1`，且无脚本 effect 容器。这两份当前游戏定义没有 max_command_power 修饰或任免脚本，因此可用正常链路准确推演中间上限。

其他角色、动态 traits、带脚本任免、会改变 CP 上限修饰器的角色尚未完整建模，quote 明确拒绝。不将此实验发布为通用顾问能力。v1/v2/v3 原契约及历史回执不变。

## 先读再报价，显式提交

```powershell
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v5 --pid PID --journal JOURNAL --request-id UNIQUE inspect ITA --role army_chief
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v5 --pid PID --journal JOURNAL --request-id UNIQUE quote ITA ITA_emilio_de_bono ITA_ugo_cavallero --role army_chief
```

inspect 增加：

- `command_power_allocated_raw`：signed 总分配；
- `command_power_cap_raw`：修饰后、尚未扣总分配的上限；
- `command_power_available_cap_raw`：实际可用上限；
- `allocation_no_pay` / `allocation_no_refund`：规则开关；
- 每行 `allocation_raw`、`allocation_bound`、`scripted_effect_container`、`traits`。

quote 保留 v3 的完整 PP 总费用和一次性 `command_power_cost_raw`，另增加：

- `old_allocation_refund_raw`：实际退回余额的正分配量，不将负分配当作负退款；
- `new_allocation_debit_raw`：实际新分配扣除余额；
- `command_power_cap_clamp_loss_raw`：中间正常上限截断造成的余额损失；
- `expected_command_power_after_raw`、`expected_command_power_allocated_after_raw`：完整生命周期预期；
- `cp_context`：9 个原生报价守卫，以逗号连接，顺序为总上限、signed 总分配、no_pay、no_refund、signed 旧分配、旧绑定标记、signed 新分配、预期最终余额、signed 预期最终总分配。

build/post payload 在 v3 的末尾增加原样 `CP_CONTEXT`：

```text
change_build TAG ROLE DATE ACTIVE_SET OLD NEW PP CP TOTAL_PP_COST ONE_OFF_CP_COST CP_CONTEXT
change_post TAG ROLE DATE ACTIVE_SET OLD NEW PP CP TOTAL_PP_COST ONE_OFF_CP_COST CP_CONTEXT
```

Python `change(..., cp_context=q['cp_context'])`；CLI `change ... --cp-context CONTEXT`；显式 `--post` 才提交。每次重新读所有 guard 并重新推演，任一 context 变化拒绝提交。

离线 `tools/native_advisor_acceptance.py plan QUOTE.json ITA` 生成本版精确 payload（从 quote.operation 选择 v5）；`verify QUOTE.json POST.json AFTER.json` 分开验收 selected、PP、CP 预期余额和 signed 总分配。同日期且这些项全部吻合才形成效果证据，不把零一次性 CP 误当作余额不变。

## 离线证据与待实机项

- 原始正常链路取证：`runs/full_api_20261112/advisors/resume_offline/cp_*.txt`。
- v5 included-sidecar fakehost：正 allocation 扣款/退回、两个规则开关、负 allocation、中间上限截断、Add/Replace/Remove 顺序、独立一次性 CP、context/scope 拒绝、正常队列均通过。
- `literal_v5_pins.json`：43 个 literal pins 与当前给定 PE 匹配。
- `python_v5_tests.txt`：15 项通过，包括旧 wrapper 契约、signed context 和不能把截断当一次性费用的新反例。

待 Root 完成 v5 inspect/quote → build → 单次 post → 当前 selected/PP/CP/总分配读回；再决定 Restore/Remove/Add 的下一步。真实 v3 任命保留，不回放、不补资源。
