# 本国顾问角色：完整 PP 报价任免 v3（历史实验）

**真实反证后停用新任免。** Root 实际 Replace 的 PP50 和 selected 成立，但 CP 同日152→142；v3 没有报价 signed allocation 的中间上限截断。原生模块、操作与原始回执保留，不能将其视为完整资源效果验收。当前接续使用 [正式9](ADVISORS_V9.md)。

操作 `native_advisors_exp_v3`；DLL `runs/full_api_20261112/advisors/build_v3/iron_advisors_exp_v3.dll`；wrapper `tools/native_advisors.py --variant v3`。默认 build-only，显式 `--post` 才入正常 command 队列。`ready=false`，等待 Root 的实机任免 / 扣费读回。

v3 接受任意三字母国家 TAG 与明确 role，但只操作当前扮演国的真实角色实例。role 不通过静态名单推定资格：必须在本国 manager 的 status 池经原生 `CCharacter::lookup(role)` 找到 CAdvisor，验证角色名、所属角色实例、国家、handle 解析，并通过正常 command Can。多席位 `political_advisor` 保留多个 selected 实例，不强塞单一槽模型。

v1 / v2 DLL、操作和 Python `appoint` 契约保持不变。v2 实机读取 / quote 已通过，但因为尚未把旧角色 removal 费纳入总报价，Root 暂未 Post。后续实机使用 v3。

## 调用：先 quote，再绑定完整 active set

```powershell
& D:/DS_workspace/IRON/native/iron_bridge/build-advisors-exp-v3.ps1
& D:/DS_workspace/IRON/runs/full_api_20261112/advisors/build_v3/advisors_v3_fakehost.exe

# 只运行在 Root 已核对并隔离的当前进程，先按项目正常入口加载 v3 DLL。
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v3 --pid $pid --journal $journal --request-id advisor3-list inspect ITA --role army_chief
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v3 --pid $pid --journal $journal --request-id advisor3-quote quote ITA ITA_ugo_cavallero ITA_emilio_de_bono --role army_chief

# 参数全部取自最新 quote，不能沿用文中的示例数值。
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v3 --pid $pid --journal $journal --request-id advisor3-build change ITA army_chief DATE ACTIVE_SET OLD NEW PP_RAW CP_RAW TOTAL_PP_COST_RAW CP_COST_RAW
# 对同一仍有效状态另用唯一 request-id，加 --post 才提交。
```

原始 payload：

```text
list TAG ROLE
quote TAG ROLE OLD NEW
change_build TAG ROLE DATE ACTIVE_SET OLD NEW PP_RAW CP_RAW TOTAL_PP_COST_RAW CP_COST_RAW
change_post TAG ROLE DATE ACTIVE_SET OLD NEW PP_RAW CP_RAW TOTAL_PP_COST_RAW CP_COST_RAW
```

- OLD=`-`、NEW=角色 ID：正常 Add；已有其他同 role 顾问也可以 Add，余量由 native Can 检查。
- OLD=selected 角色 ID、NEW=另一角色 ID：正常 Replace。
- OLD=selected 角色 ID、NEW=`-`：正常 Remove。
- `ACTIVE_SET` 是 `quote.before.active_set`：当前该 role 所有 selected 角色 ID 排序后逗号连接，空集为 `-`。多席位任一 selected 改变，整个 build/post 都拒绝；不可自己挑选一个 ID 代替完整集合。
- PP / CP 余额来自 `quote.before`，总政治点费用来自 `quote.total_pp_cost_raw`，指挥点费用来自 `quote.command_power_cost_raw`。固定点 scale=100000。

Python：

```python
api = NativeAdvisors(game, operation=OPERATION_V3)
q = api.quote("ITA", "ITA_ugo_cavallero", "ITA_emilio_de_bono",
              role="army_chief", request_id="advisor3-quote")
# 从 NativeGame 的实际返回 envelope 取得 operation result 后使用。
api.change(country, role, date_raw, active_set, old_id, new_id,
           pp_raw, cp_raw, total_pp_cost_raw, cp_cost_raw,
           request_id="advisor3-build")
```

## 总报价是旧移除费加新聘任费

同一 CAdvisor 的两个 PP 字段不可混用：

| 报价 | 原生函数 | 用途 |
|---|---|---|
| 新聘任 PP | `0x1332160(advisor, out)` | Add / Replace 的新角色费用 |
| 指挥点 CP | `0x1330770(advisor, out)` | Add / Replace 的新角色费用 |
| 旧移除 PP | `0x1332260(advisor, out)` | Remove / Replace 的旧角色费用 |

`total_pp_cost_raw = old_removal_pp_cost_raw + new_pp_cost_raw`。Remove 没有新聘任费用，Add 没有旧移除费用。负报价或加法溢出显式拒绝。

当前 PE 的正常链路：

1. GUI `0x14dccb0` 先验证 `CCharacterStatus` / role，然后进入 `0x14dcce0`，分配 `0x50` 并调用 `CRemoveAdvisorCommand` ctor `0x11cfc10(character, role)`。
2. Remove vtable `0x2a11c08`；Can `0x11f1440` 经 `0x1171f80` 要求 active 实例、足够 removal PP 与 `can_be_fired`。
3. Remove effect `0x11e2780` 经 `0x730f60` → `0x1172eb0` → `0x1172b90`；`0x1172d2a` 读取 removal 费，`payCost=true` 且费用正数时 `0x1172d5c` 正常扣政治点。
4. Replace effect `0x11e36d0` 在 `0x11e3753` 同样以 `payCost=true` 移除旧角色，然后对新角色扣 `0x1332160` / `0x1330770` 报价。因此 v3 在 native Can 之外也要求 PP 余额覆盖两项之和。
5. 正常 Remove deleting destructor 为 `0x11d3770`；Add / Replace 的 ctor、Can、析构器、队列入口沿用 [v2 ABI 记录](ADVISORS_EXPERIMENT.md)。没有直接 effect / Execute 或对象状态写入。

每次 build/post 均重新获取本国状态，并核对 played、暂停、日期、完整 active set、旧 / 新角色资格、两项余额与完整费用，再构造、核对 command 字段、调用 native Can。角色名较长时使用有长度的只读原生输入字符串，构造器创建 command 自己拥有的 CString；fakehost 覆盖 `political_advisor` 的 heap 字符串形态。

## 已完成的证据与 Root 验收

- 离线：`build_v3_log.txt` 编译通过；`fakehost_v3_result.txt` 包含真实 `advisors_v3_sidecar.cpp`，覆盖通用 TAG、长 role、多席位 active set、Add / Replace / Remove、旧费 + 新费总额、native Can、normal queue、拒绝路径和析构。
- `literal_v3_pins.json`：36 条源码 literal RVA / bytes 与给定实际 PE 匹配。
- `python_tests.txt`：6 个 wrapper 测试通过，包含 v1 / v2 原契约和 v3 总价 / active-set / Remove。
- Remove 原始取证：`remove_ctor_route.txt`、`remove_abi.txt`、`remove_effect.txt`、`remove_manager.txt`、`remove_fee.txt`。
- v2 已有实机读证：`live_v2/read_result.json`，ITA 五位 army_chief 角色实例，Ugo 为 selected；`live_v2/quote.json` 为 Root 的真实构造 / native Can 证据。v2 未 Post。

Root 的一期验收：v3 quote/build 核对 old / new / total PP、CP 与 active set；在独立 sandbox 副本完成一次任命并读取 selected 与实际扣费，再用正常 Replace 返回原军职；需单独验证 Remove 后空槽及正常 Add 恢复。均记录真实 PP 扣费，不直接补资源。队列接受和角色读回分开保存；操作回执始终 `effect_verified=false`，最终结果由 Root 的同场读回建立。

接续离线工具：`tools/native_advisor_acceptance.py plan QUOTE.json ITA` 从保存的 v3 quote 生成精确 build/post payload；`verify QUOTE.json POST.json AFTER.json` 分别核对队列、完整 selected 集合与 PP/CP 扣费。费用精确验收要求同日期；推进时钟后需独立收益证据。当前进程接续和共享 pipeline 接线要求见 `runs/full_api_20261112/advisors/resume_offline/HANDOFF.md`。本轮 fresh build 与 11 项 Python 检查、fakehost 已通过，未访问游戏；readiness 不变。
