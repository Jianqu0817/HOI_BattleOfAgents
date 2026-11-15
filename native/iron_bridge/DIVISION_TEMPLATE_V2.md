# 师模板：正常 Duplicate → 删除新 unused 模板

## 当前可交给 Root 的接口

- 独立 DLL：`runs/full_api_20261112/continuous_20261113/division_template_v2_offline/build1/iron_division_template_v2.dll`。
- 注册操作：`native_division_template_v2`。仍是实验接口，未接入玩家提案、冻结 capture 或 NativeTurn。
- Root 是唯一 live owner；本线只做离线 PE 分析、编译和纯测试。不要覆盖、卸载已加载 E1/E2 DLL。
- 构建入口：`native/iron_bridge/build-division-template-v2.ps1 -OutputDirectory <fresh-directory>`，拒绝覆盖现有 DLL。
- 纯 SDK：`tools/native_division_template.py`。不导入 RPC，不打开进程，不切国、推进或保存。

E1 已被 Root 实际读取；发现 XP 读到了日增后冻结。E2 仅把本国 XP 对象读取偏移从 `+0x18` 改为 `+0x10`。E1 不能用于 build/Post 或 XP 验收。其余已读到的模板身份、资格和引用数据有效。

### Root 下一步的最短闭环

以 Root 当前 clone 的 fresh date/list 为准。下列 `60793850` 是交接时已有日期，不是允许跳过重新核对的常量。

```text
status
list ITA 60793850
build_duplicate ITA 60793850 15 0x3c00000034
post_duplicate ITA 60793850 15 0x3c00000034 <build实际army_xp_cost_raw>
list ITA 60793850
build_delete ITA 60793850 16 <独立list实际新增template_handle>
post_delete ITA 60793850 16 <同一新增template_handle>
list ITA 60793850
```

1. 先核对 E2 `army_xp_raw` 与同日期保存的 `experience_status.army_experience`；`fixed_point_scale=100000`。交接基线实际保存为 `47.27331`，不是 E1 的 `2307`。
2. build 只构造并销毁正常命令；要求 `normal_constructor_verified`、`probe_snapshot_unchanged`、`can_execute` 均为 true。记录真实报价与正常中文默认名称；报价即使是 0，也必须来自这次 build。
3. Post 重算报价并与输入精确匹配。请求 ID 由 Root 既有调用端保留；超时先对账，不用新 ID 重发。
4. `posted=true` 只代表正常队列接受，输出始终保留 `effect_verified=false`。Root 用独立 list 的集合差定位实际新增 handle，不预测 ID，不按名称猜身份。
5. 在推进前取得同日期保存，核原 15 个模板、73 个单位所有模板链接、库存、单位人力、保存的人力状态、征募和真实 XP 费用。只删除新增且正常资格为 true 的模板，不能删除原来已有的 unused 模板。
6. 删除后再次独立 list/save，原模板与所有原链接不变；删除不退还正常 Duplicate 已扣的 XP。跨日期效果另验，不能把日更变化误判成模板操作。

SDK 示例（Root 已有的 live 调用端负责真正 `call`）：

```python
from native_division_template import payload, new_template, saved_effect

operation, build_text = payload(before_list, 'ITA', date_raw,
                                'duplicate', source_handle)
# quote = game.call(operation, build_text, request_id=...)
operation, post_text = payload(before_list, 'ITA', date_raw,
                               'duplicate', source_handle, post=True, quote=quote)
# Root 在 Post 后独立取得 after_list 和 after_save
created = new_template(before_list, after_list, 'ITA', date_raw, date_raw)
operation, delete_build = payload(after_list, 'ITA', date_raw,
                                  'delete', created['template_handle'])
proof = saved_effect(before_parsed, after_parsed, 'ITA', 'duplicate',
                     (60, 52), xp_cost_raw=quote['army_xp_cost_raw'])
```

`saved_effect` 接受 parsed 或既有 `{source_path, parsed}` wrapper，自动从保存的集合差找唯一新增 `(id,type)`。native handle 和 save ID 是两种身份；SDK 不把通用 handle 的位域当永久 save-ID 协议。

## 正常引擎模型与 ABI 证据

固定 Windows build `6ae9f874_35ea878`。沿用既定完整 EXE identity gate 和 26 个 literal PE pins；未使用 Linux/macOS ABI。完整离线反汇编：`runs/full_api_20261112/continuous_20261113/division_template_v2_offline/windows_abi_evidence.txt`。

复用的是本仓库 `bridge_api.h`、`sidecar_pins.hpp` 和已有 country/handle/queue 调用契约。本地 HLT 的 `docs/PLAYBOOK_TOOL_GAPS.md` 第 10 节提供“工作副本→报价→正常保存、删除资格涵盖征募引用”的概念对照；没有移植其 macOS 地址、GUI 输入、费用常量或代码。

| 对象/动作 | 固定 Windows 路径与语义 |
|---|---|
| 本国身份 | tag parser `0x1168ae0` → country resolver `0xc07690`；必须同时匹配 game-state country table、played index、CCountry vtable、owner index、暂停与日期 |
| 模板池 | country `+0x1b8` 原生指针数组；`+0x1c4` count。每行必须是 CReferencedDivisionTemplate `0x29cc350`；模板 `+8` 是 generation-bearing handle，通过 `0x2284870` 独立解析回同一对象 |
| 模板数据 | referenced template `+0x18` 是 CDivisionTemplateData `0x29cc300`；数据 `+0x1d4` 为 owner；姓名为数据 `+8` 正常 string。组成 grid 为数据 `+0x48/+0x68/+0x88` |
| 原单位链接 | 本国 `+0x290` 全部 CArmy；解析其 `+0x18` handle 回 `army+0x10`，owner getter 匹配本国；保存和比较 `+0x3b8/+0x3c0` 两条模板链接 |
| 独立 designer model | `0x172ac10(model, tag_ref, 0)` 正常 ctor，分配其工作副本与统计；`0x1730320(model, source_data, source_ref)` 正常选择源；`0x172ae00` 正常 dtor。没有访问或修改实际 GUI view |
| Duplicate | GUI 使用的 model 方法 `0x172d120`；先按 `0xbf57f0(source_data)` 核正常资格。方法置 mode=1，以 `DESIGNER_DUPLICATE_OF_NAME` 经引擎本地化生成默认名，并在 draft 上运行正常 owner/flag 更新；不另写名字、不加 ASCII 资格门 |
| 正常差价 | `0x172cb90(out, old_data, draft_data, tag_ref)` 汇总营、支援与第三组成项的差价，含国家条件。不是“每营固定5XP”本地公式 |
| Create ctor | `0x1c2b7d0(object, draft_data, quoted_i64, tag_ref, source_ref)`，分配大小 `0x290`；vtable `0x2a26ef8`；data `+0x28`，tag `+0x270`，source handle `+0x274`，quoted parameter `+0x280` |
| Create 资格/价格/执行 | Can `0x1c2dbf0`；独立重报价 `0x1c2bd70(command,out)`；Exec `0x1c2c000` 重新计算真实价格，正常注册新模板和扣 XP。SDK 不直接调用 Exec，只正常 Post |
| Remove ctor | `0x1c2b8f0(object, referenced_template)`；大小 `0x30`、vtable `0x2a26fb8`、目标 handle `+0x28` |
| Remove 资格 | GUI 同源 `0x726e60(country, template, nullptr)` 与命令 Can `0x1c2dce0`。完整门覆盖锁定/本国模板组、军队、征募、特殊链接和最后合法模板等条件。零当前单位引用不等于可删；不绕过任何一项 |
| Remove 执行 | `0x1c2c8d0` 解析原 handle，再调用正常国家删除 `0x7568f0` 和对象注销。仍只正常 Post，不手调 Exec、数据池或链接 |
| 正常队列 | idler `0x33ddb10` → `0xb8e400` → Post `0x22c4250(queue,command,0)`；Post 后所有权转交原队列，不重复释放或复用。非 Post 由原虚析构 `0x138c640` / `0x244930` 释放 |

### XP 的正确字段、单位和 E1 缺陷

`0x7171e0(country)` 返回 country `+0x1588` 的经验系统。Create Can 在 `0x1c2dc63..0x1c2dc87` 明确：

```text
country XP getter (0xc07da0 → 0x7171e0)
lea rdx, [rax + 0x10]      ; 当前陆军XP，不是日增
call 0x2572db0             ; Q15 → 100000尺度
compare converted XP with native quote
```

`0x2572db0` 的实际反汇编含 `sar 0xf`、`imul 0x186a0` 和小数舍入，证明尺度来自引擎，不是宿主自定义。Root E2 实读 `4727332`，与保存 `47.27331` 都精确恢复到 Q15 整数 `1549052`；保留两个原表示，不互相改写。SDK 分别用 `round(Decimal(native_raw)*32768/100000)` 与 `round(Decimal(saved)*32768)` 恢复精确整数，再检查真实扣费，不使用 ±4 raw 容差。`+0x18` 是 daily，E1 实读的 `2307` 与保存 daily `0.02307` 正好一致，不能作为现有 XP。

`0x2574ba0` 先将 quote 取负；Create Exec `0x1c2c23b..0x1c2c2bc` 将该负1e5价格向零转换到 Q15，再传 `0x13362b0`；负值分支直接更新当前 XP `+0x10`，下界为0。对非负 quote，精确扣费量为 `quote_raw*32768//100000`，0费用和Delete必须保持Q15完全相同；少1个Q15也拒绝。

后续编辑继续用同一独立 model 的 old/draft、正常营/支援操作和正常 unlock/slot/Can 门，再由上述真实差价与 Create/Update 命令报价。不能用“复制应免费”或 macOS 参考的固定单价代替。当前未新增 Edit/Rename ABI；槽操作、解锁门、在用模板重编效果仍需后续单独完成。

## 当前证据与具体边界

- E1 实读：`continuous_20261113/division_template_v1_live/{status,ITA}.json`，Root 完成，尚未 build/Post。15 个 native 模板与同日期保存的 15 个 ITA 模板逐行对应；73 单位的每模板主引用计数全部相等。`0x3c00000034` 对应保存 `(60,52)`，53 个主引用；原 `0x4100000034` 对应 `(65,52)`、0 主引用且正常可删除，但不选它作删除目标。
- E2 离线编译：`division_template_v2_offline_build1_log.txt`；26/26 installed-PE literal pins 匹配；included-sidecar host 22 检查通过。宿主测试正常 ABI 的参数、对象/队列所有权、非零报价及模拟扣费、中文默认名、unused 删除、referenced 拒删、Can/身份/PE/日期/状态漂移负例。宿主不执行游戏 PE，不能替代 Root 的实局验收。
- SDK：9 项测试通过，含精确 quote Post、集合差找 ID、中文名称、原模板/所有单位链接/库存/人力/征募守恒、错误 XP 扣费与 unknown/empty 区分。
- Root E2 实读 `division_template_v2_live/before.json` 已核 current XP `4727332`、15模板/73单位；没有把raw值改写成保存表示。
- Root 已正常 Duplicate 一次，实际 quote=0；生成默认“步兵师复制”，历史 native handle `0x45000000034`、保存身份 `(1104,52)`。保存 `IRON_division2_duplicate_20261113.hoi4`，完整解析 `division_template_v2_live/parsed_duplicate_private.json`。不得重发这次 Duplicate，也不能把旧进程 handle 当作新进程授权。
- 恢复后离线完整比较已通过，证据 `division_template_v2_live/duplicate_saved_effect.json`：同日期、原15模板完整记录、全部73单位模板链接/装备/单位人力、库存、保存MP状态、征募、复制组成/装备政策和其他XP状态均不变；saved XP前后47.27331，精确Q15前后1549052，真实费用0。
- 实局未完成项：新进程 fresh inventory 找回该新增模板 → 正常 Delete → 独立读回/同日保存守恒 → 完整玩家链。原42580进程已结束，Root 独占重启与 live 调用。本线只消费后续实际回执，不调用进程或游戏。
- 保存中的 `manpower` 是原样保存的人力状态；SDK 同时检查每个原单位的人力。它不把该字段当作 live UI 的可用人力总量。Root 若已有 live 总量 getter，可一并核对。不存在的库存/人力/模板集合明确 unknown，不按空集合通过。
