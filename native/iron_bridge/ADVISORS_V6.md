# 顾问 v6：语义限定的完整资源生命周期

当前维护入口为 [正式9](ADVISORS_V9.md)，包含真实完整玩家链和非目标role中文token过滤修复。本页保留v6的费用、effect与modifier语义取证。

操作 `native_advisors_exp_v6`，DLL `runs/full_api_20261112/advisors/build_v6/iron_advisors_exp_v6.dll`，wrapper `tools/native_advisors.py --variant v6`。保留 v3 完整 PP 总费用、全 active-set 守卫和 v5 带符号 CP 生命周期。v6 当前为实验模块，`ready=false`。

## 任免按真实内容限定，不按角色名字限定

v6 不限制样本国家、角色 ID 或 traits 名字。必须仍满足本国 runtime role 资格与 native Can，并满足本版可建模范围：

- 实际会应用的 `on_add` / `on_remove` CEffect 必须为空。容器非空指针可以包含空 effect，不能把指针存在当作脚本存在。
- trait 的 CModifier 必须只有普通固定值修饰；非空附加 vector 或动态 map 暂不支持。
- trait 普通修饰不得改变 CP 总上限、当前角色 PP/CP 报价因子或军职分类费用因子。有这些资源相关修饰时明确拒绝，不假定费用不变。

普通战斗和经验修饰可以保留。例如真实 Emilio 的 `0x2e=20000, 0xae=5000`，Ugo 的 `0x2e=20000, 0x45=4000`；它们不改变报价或上限。其他国家或多席位角色是否可执行，由对应实例和内容决定；本次实机覆盖仍以 Root 的记录为准。

### 布局取证与空对象

Root 的 `effect_vm_read.json` 中，两名 advisor 的 definition 非空，但 definition+0x310 / +0x368 均是空 CEffect。其 vtable 为 `image+0x28526e0`；Execute 内层 `0x5854e0` 按 `+0x14` count 遍历 effect vector。v6 验证类型、vector 形状和 count，不调用 Execute。

trait+0x40 的 `image+0x27964c8` 是 **CAndTrigger**，不是战斗 modifier。真正 **CModifier** 位于 trait+0x98，vtable `image+0x27965d8`；普通 `{uint32 modifier_id, padding, int64 value}` 的 sorted vector 在 trait+0xa8，stride16。Root 的 `modifiers_vm_read.json` 与 PE getter `0x5a5210` 共同确认该含义。padding 不参与语义或守卫。

v4 因误拒绝 signed 负分配而 inspect 失败；v5 inspect 成功，但错误地按 definition 指针存在拒绝 quote。它们与 v3 真实扣费反证均保留，不重发旧请求。具体 CP 正常链路见 [v5 费用取证](ADVISORS_V5.md)。

## Root 当前调用与离线验收

```powershell
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v6 --pid PID --journal JOURNAL --request-id UNIQUE inspect ITA --role army_chief
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v6 --pid PID --journal JOURNAL --request-id UNIQUE quote ITA OLD NEW --role army_chief
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisor_acceptance.py plan QUOTE.json ITA
```

`plan` 从 quote.operation 选择本版操作，生成精确 build/post payload，不连接游戏。Python `change(..., cp_context=q['cp_context'])`；CLI `change ... --cp-context CONTEXT`。同一有效状态先 build，再以不同唯一 ID 显式 post。每个 phase 都用自己的新 quote。

```text
change_build TAG ROLE DATE ACTIVE_SET OLD NEW PP CP TOTAL_PP_COST ONE_OFF_CP_COST CP_CONTEXT
change_post TAG ROLE DATE ACTIVE_SET OLD NEW PP CP TOTAL_PP_COST ONE_OFF_CP_COST CP_CONTEXT
```

`cp_context` 保留 signed 总分配、旧/新分配；不能去负号或 clamp 到 0。`command_power_cost_raw` 始终表示一次性 CP 费用。完整余额预测读取 `expected_command_power_after_raw`，分配预测读取 `expected_command_power_allocated_after_raw`；单独记录正分配退款、正分配扣款和中间上限截断损失。

```powershell
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisor_acceptance.py verify QUOTE.json POST.json AFTER.json
```

验收分别输出 queue、selected、完整 PP、CP 余额和 signed 总分配。每次同日真实读回都吻合才将该 phase 标为 effect_verified；native command 回执自身保持 effect_verified=false。

## 证据和接线要求

- v6 DLL 与 included-sidecar fakehost 编译通过；正/负分配、退款、两个规则开关、截断顺序、Add/Replace/Remove、真实非空容器内空 effects、非样本 runtime 名称、资源/动态修饰拒绝、正常队列均有离线覆盖。
- `runs/full_api_20261112/advisors/resume_offline/literal_v6_pins.json`：47 个 literal pins 与当前 PE 匹配。
- 同目录 `python_v6_tests.txt`：15 项 wrapper/验收工具检查通过，旧版本契约保留。
- Root 已报告 v6 list/quote 成功，当前 Emilio→Ugo 报价为 PP50、一次性CP0，预期CP142、总分配-80；后续 Restore/Remove/Add 的真实效果由 Root 负责。

共享 pipeline owner 后续必须投影这组完整生命周期字段，不能仅使用 `command_power_cost_raw` 充当 CP 余额减少量；不得提升 v3 readiness，或把本版不支持的脚本/资源修饰角色标成可用。仅凭 quote/build、语法支持或 fakehost 不能扩大实机覆盖。
