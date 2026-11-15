# 军职任命实验：army_chief

当前完整费用任免入口见 [ADVISORS_V3.md](ADVISORS_V3.md)。v1/v2 保留作为已冻结实验与 ABI 接续记录。

入口为 `tools/native_advisors.py`，当前待验操作名 `native_advisors_exp_v2`，DLL 为 `runs/full_api_20261112/advisors/build_v2/iron_advisors_exp_v2.dll`。wrapper 保留 v1 默认以保持已发布入口，实际调用 v2 必须加 `--variant v2`。当前只支持 GER / ITA 的陆军部长任命：空槽使用正常 `CAddAdvisorCommand`，已有部长使用正常 `CReplaceAdvisorCommand`。默认只构造并执行原生 Can 检查，显式 `--post` 才入正常队列。

`ready=false`、`live_validated=false`。Root 实机 v1 注册成功，但 `list ITA` 在字符串身份读取处失败，未 quote / build / post，没有角色变更。v2 按当前 PE 的正常角色 token getter 修复；离线编译和实际 included-sidecar fakehost 通过，Root 正在实机验收。实现者仅离线读取 PE / 源码 / own save，以及 Root 提供的 VM 证据文件。

## 对象来自本国 GUI 使用的角色池

本实现复用现有 `politics_sidecar.cpp` 的正常分配 / 构造 / Can / 队列模式，独立注册新操作，不改法律 v2 或 decisions v5。

| 证据 | 当前 Windows PE 的链路 / 布局 |
|---|---|
| 军官团 AppointAdvisors | RTTI `CCountryArmyOfficerCorpViewExtensions::AppointAdvisors` lambda；函数 `0x1793e50` 从当前国家取得 `0x716da0`，再经 `0x23a020` 将本国角色列表交给 selector `0x1ca7270` |
| 本国列表 | `country+0xff0` → manager；`manager+8` 为 country；`manager+0x10` 为 16-byte `CCharacterStatus` 数组，`0x23a020` 明确返回 `this+0x10` |
| GUI 角色可见性 | `0x1b2ff50` 要求 status.character 非空、`CCharacter::lookup(role)` 返回实例，且 `status+9 != 0` |
| 可任职 / 已选实例 | `0x1171ae0` 在 `manager+0x40` 的 CAdvisor 数组检查目标存在，并排除 `manager+0x58` 的 active 数组；本实现还要求该目标出现在本国 status 池 |
| 具体 role 实例 | `0x1023c90(character, CString role)`；CAdvisor vtable `0x2a231d0`、`advisor+0x10` = character、`advisor+0x80` = role CString；角色名固定 `army_chief` |
| 角色身份 | `0x1172f10` 在本国 status 池调用 `0xd73190` 返回 character+0x48 token；`0xabc290` 返回 character+0x68 国家；character+8 的完整 64-bit handle 必须由 `0x2284870` 解析回同一实例 |
| selected slot | 只从本国 active CAdvisor 数组找 army_chief，要求精确匹配本国 status 池中的角色，最多一位；不存在时 OLD 为 `-` |

它不扫描全球角色目录，不把 static 角色、ideas、存档 ordinal 或 saved handle 作为任命目标。`list` 返回的是本国 runtime role 实例；`available_in_own_pool` 还不是 native Can 结果，必须接着 `quote`。

## v1 的实机反证与 v2 修复

`live_v1/manager_vm_read.json` 记录当前 ITA 的 manager 114 条 status、65 条 available / 9 条 active，首条 CCharacter vtable 为 `0x29fb0d0`。v1 将 CAdvisor 排序 getter `0x707c40(this+0x30)` 错套给 CCharacter。CCharacter ctor `0x10231e0` 明确在 +0x28 初始化展示名 stdString32，在 +0x48 用传入 token 构造 CString；本国查找 `0x1172f10` 在同一 manager+0x10 status 池上调用 `0xd73190(this+0x48)` 比较 token。

v2 使用该正常 getter，校验返回地址和 CCharacter vtable，坏 ID 仍使整个读取失败。fakehost 的 CCharacter 同时包含 +0x28 的长展示名和 +0x48 的独立长 heap token；此样本能揭示原先的类型混淆。v1 DLL / op 已冻结保留，不覆盖已加载模块。

## 正常 command 与真实费用

- Selector 回调 `0x179aa20`：空槽走 `0x14dd080`；非空且不同角色走 `0x14dd3a0` → `0x14dd400`。
- Add：GUI 分配 `0x50` 字节，经 ctor `0x11cc6d0(character, role)`，vtable `0x2a11a88`，Can `0x11ecc20`，deleting destructor `0x11d2f00`。
- Replace：GUI 分配 `0x58` 字节，经 ctor `0x11d03f0(old character, new character, role)`，vtable `0x2a11e48`，Can `0x11f1910`，deleting destructor `0x11d3880`。
- 构造后核对 old / new 64-bit handle 与复制后的 role CString。没有通过字段核对或未提交的 command 均由对应原生析构器释放。
- 政治点报价：`0x1332160(CAdvisor, out fixedpoint)`；指挥点报价：`0x1330770(CAdvisor, out fixedpoint)`。Can `0x1171ae0` 分别核对政治 manager+0xe0 与 country+0x1f0。固定点 scale = 100000。
- 第二项是 **指挥点，不是陆军经验**。同一报价 tooltip `0x1332970` 中，`0x1332eb9` 使用 `POLITICS_ADVISOR_PP_COST_SHORT`，`0x13331ac` 使用 `POLITICS_ADVISOR_CP_COST_SHORT`。可核对 `resource_strings.txt`。
- Replace effect `0x11e36d0` 对新 CAdvisor 调用以上两个报价并扣除正费用；后续取证确认，它还通过正常 remove helper 扣旧 CAdvisor 的 `0x1332260` removal PP。v1/v2 未纳入旧费，因此不用于正式 Post；v3 将两项相加并守卫总额。
- 入队复用正常 `idler -> 0xb8e400 -> 0x22c4250(queue, command, 0)`，不调用 command Execute、script effect 或直接写游戏对象。

每次 build / post 均重读本国状态，并核对日期、当前扮演国、暂停、旧槽、目标 own candidate、政治点、指挥点、两项报价、构造字段、原生 Can。负原生报价目前显式拒绝。队列接受不算效果成立：返回始终为 `effect_verified=false`，交由读回确认。

## Root 实机接续

仅针对已隔离并暂停的 sandbox，本场重新核对当前进程、存档、日期与当前扮演国后，按既有原生 sidecar 加载入口加载该 DLL，不使用本文件推断旧 PID。

```powershell
# 离线编译；不启动游戏、不注入。
& D:/DS_workspace/IRON/native/iron_bridge/build-advisors-exp-v2.ps1
& D:/DS_workspace/IRON/runs/full_api_20261112/advisors/build_v2/advisors_v2_fakehost.exe

# Root 填入已核对的 PID / journal / 本次唯一 request ID。
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v2 --pid $pid --journal $journal --request-id advisor-status status
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v2 --pid $pid --journal $journal --request-id advisor-list inspect ITA
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v2 --pid $pid --journal $journal --request-id advisor-quote quote ITA OLD_ID NEW_ID

# 使用 quote 中的 before.date_raw、两个余额和 target 中两个 cost_raw。
# OLD_ID 必须与该 quote 的 old 一致；空槽传 '-'。
D:/conda/python.exe D:/DS_workspace/IRON/tools/native_advisors.py --variant v2 --pid $pid --journal $journal --request-id advisor-build appoint ITA DATE OLD_ID NEW_ID PP_RAW CP_RAW PP_COST_RAW CP_COST_RAW
# build 通过后、仍为同一状态，另一个 request ID 加 --post。
```

实机验收顺序：

1. `inspect` 产生本国候选与 active slot；用 own save 的 `characters.character_status` 和正常本国角色身份核对。缺失 / 错国 / 非唯一时保留失败回执，返回此域修复。
2. 对一个真实可任职目标 `quote`：验证 PP / CP 原生报价、native Can 和当前 selected slot，再 build；它们都不得入队或改变角色 / 余额。
3. 一次显式 post。先记录 `posted` / `queue_accepted`，再由 Root 按现有 sandbox 推进入口使队列执行，随后 inspect、存档读回同一 army_chief、实际 PP / CP 差额及日期。读回显示新角色 selected / 旧角色退出才算任命成立。
4. 在自己的隔离存档中验证正常替换或恢复后，再决定是否扩大槽位 / 国家 / removal。当前不更改注册操作的 readiness。

## 可复查产物

目录 `runs/full_api_20261112/advisors/`：

- `command_routes.txt` / `selected_pool.txt`：Add / Replace Can 与 effect、GUI 构造链；
- `officercorp_selector.txt` / `selector_pool.txt` / `own_pool.txt` / `manager_fields.txt`：本国 selector 输入、筛选和 instance 数组；
- `role_identity.txt` / `character_country.txt` / `resource_strings.txt`：身份字段与费用币种；
- `character_ctors.txt` / `character_token_getter.txt`：v2 的正常 token ABI 与反证修复；
- `rtti.txt` / `object_vt.txt`：当前 PE 的具体类型；
- `literal_v2_pins.json`：29 条 v2 源码 literal RVA / bytes 均与给定 PE 匹配，非 fakehost 插桩字节；v1 的 25 条保留在 `literal_pins.json`；
- `build_v2_log.txt` / `python_tests.txt` / `fakehost_v2_result.txt`：编译与离线检查；
- `GER.saved_roles.json` / `ITA.saved_roles.json`：通过既有 country_systems 投影的 own save 角色记录，独立于 runtime candidates。

目标 EXE：`F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe`，既定 build `6ae9f874_35ea878`；DLL 加载时沿用已有 build hash gate。

