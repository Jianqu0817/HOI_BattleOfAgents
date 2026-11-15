# 补给节点机动化：本国活动 hub 的正常设置实验

状态：实验 DLL/op 仍返回 `experimental=true`、`ready=false`；Root 已完成本国 hub 的实际设置与完整恢复验证，供给效果、费用和车辆占用尚未验证。本次文档接续不修改 DLL、SDK 或 shared。

## 实际操作对象与参数

目标是补给节点 GUI 的 `set_hub_motorization_priority`，不是军队/集团军的 `CSetOrderGroupMotorizationCommand`，也不是全国默认值。

正常点击修改的是 **一个节点、一个国家** 的 motorization override。节点以完整二元 key 标识；不得把第一项单独当通用节点身份，也不得把该 key 宣称为带 generation 的对象 fullhandle。当前读模型中的 `[province_like_id, kind_raw]` 仍应保留二元原值；kind 到 hub/port 等中文类型的映射尚未核定。

点击从本国 override 取当前值，缺项时以 0 作为本按钮的读取默认，下一值为 `(current + 1) % 3`。已证明枚举仅为 `0/1/2`；引擎日志的 0/2 对应 none/full，1 的中文名称不作为协议。getter 回退 0 不等于证明全国默认值是 0。节点 settings 的 byte 0 含义未核定，不应命名为“默认机动化”。

## 固定 EXE 上的真实路线

版本：`6ae9f874_35ea878`，EXE：`F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe`。

| 阶段 | 已定位证据 |
|---|---|
| GUI 对象 | `0x199bde2` 引用按钮名称；对象成员 `+0x16a8`，控件指针 `+0x1ca8` |
| 绑定点击 | 构造函数 `0x1997b20`，`0x1998139` 绑定 callback `0x1999930` |
| 节点选择 | callback 从节点 topology `+0xb8`、count `+0xc4`，按 `0xe8` 步长读取完整 key `node+4/+8` |
| 设置读取 | `0x12b6b70(context, &key)`；返回设置对象。`0x1134e80(settings+8, &country_ref, &fallback_zero)` 只查 per-country 数组并返回值地址，未命中返回调用方 fallback；没有使用会插入项的 setter 替代读 |
| 构造 | `CUpdateSupplyNodeCountrySettingsCommand`，vtable `0x2a13a58`；RTTI type descriptor `0x32fc8b8`；ctor `0x11d24d0`，大小 `0x38` |
| ctor 实参 | `(command, &played_country_ref, &node_key, optional_first_absent=0, optional_motorization=0x100\|target)`；第 5 项为 uint16，Windows x64 stack 参数。第一个 optional 的领域含义尚未核定，必须保持 absent |
| ctor 字段 | country ref `+0x28`；第一个 optional `+0x2c/+0x2d`；motorization value/present `+0x2e/+0x2f`；完整 key `+0x30/+0x34` |
| 正常 Can | vtable `+0x48` → `0x11f4920`，尾部 `0x11f4a21`；仅证明 key 第一项能解析到省份且 country ref > 0，不校验 level、不验证完整 GUI eligibility |
| 正常入队 | GUI manager virtual `+0x88` 取得命令队列，`0x22c4250(queue, command, 0)`；不能以 execute `0x11e9240` 直接替代 queue |
| 引擎执行 | `0x11e94b2` 后按 motorization optional 更新 per-country map；`0x11e969a` 后同步 topology 节点 `+0x60` 的 country-index/level 记录，最后走正常引擎通知 |

`0x19d9540/0x19d96b0` 对 0/1/2 分支分别使用 0、50000、100000 再乘引擎系数。这只能证明计算分档，不能据此填固定卡车费用或供给改善百分比。

## 本次限定子集已闭合的权限门

仅支持 **当前 played 本国 context、本国控制、topology 正式登记且活动的 hub**。不支持港口 mode、盟友或任意 viewer，也不支持对某省的 nearest-hub 映射冒充该省自身 hub。

- GUI `0x199a716..0x199a72c` 在 `this+0x1c38==0` 时以 mode=2 调用正常 lookup `0x157d530`；其 `0x157d780` 分支读取 topology `+0x2c0` 的 province→node-index 表。实验版只消费这个 hub 表，排除 `+0x2d8` 分支。还要求映射 id 等于 node 完整 key 的第一项、node+0xc==1，排除 nearest-hub 和临时无活动节点。
- `0x157d68d` 的正常资格分支要求 topology `+0xd0` 对 controller supply-index 的 byte 非零。本子集严格要求该 byte==1，按已验证 context_count 限制 supply-index；不进入其他国家关系分支。
- 每行校验 province vtable/ID、controller 的正常 country-index getter等于 played supply-index；context 的 owner 回指等于正常解析出的 played country，且 played、date、pause 前后不变。这里的 played ref 是正常 CCountrTag ref 原值，不是节点 fullhandle。
- GUI `0x199a641..0x199a666` 的 own 比较在本子集恒成立。`0x199a6a4..0x199a6c6` 只有 viewer 与 controller 不同时才可能切换关系上下文、设置 `this+0x1c39=1`；本操作显式使用 played 自身为查询和设置国家，不请求该跨国/viewer 路径，因此不复制当前鼠标或观战控件状态。
- `r12b` 来源 `0x199a8d5..0x199a905` 是 GUI 选中省份与 overlay mode、special selection 标志；它决定当前那个控件是否展示。API 显式给出完整节点 key，节点登记、活动和本国权限仍检查，GUI 选中省份本身不是额外游戏资格。

在这些前提成立之后，仍调用正常命令 Can，再走正常 queue。不会仅因 Can 过于宽松而开放外国、无节点或任意数值。所有该子集之外对象均拒绝或不列出。

## 可用实验入口

- DLL：`runs/full_api_20261112/priority5_20261113/supply_motorization/build_v1_delivery/iron_supply_motorization_exp_v1.dll`
- op：`native_supply_motorization_exp_v1`
- 源码：`supply_motorization_exp_v1_sidecar.cpp`
- build：`supply_motorization_build_exp_v1.ps1`（拒绝覆盖已有 DLL）
- SDK：`tools/native_supply_motorization.py`

payload：

```text
status
list ITA <fresh_date_raw>
build ITA <date> <key0> <key1> <override_present> <motorization> <settings_field0_raw> <effective_present> <effective_motorization> <target_0_1_2>
normalPost ITA <date> <key0> <key1> <override_present> <motorization> <settings_field0_raw> <effective_present> <effective_motorization> <target_0_1_2>
```

`list` 只列本子集的节点，包含完整 current own override 的存在状态和值、设置对象不明 byte0 原值、引擎 topology 中 own effective level 的存在状态和值。byte0 只作冻结保护，不修改或解释。无 own override 时 motorization 为正常 GUI 的零回退，不混作全局默认。没有 generation 句柄的节点不编造 fullhandle。

build 用游戏 allocator 和正常 ctor 构造 `0x38` 字节命令，核对 country、两个 optional、完整 key，调用正常 Can 后销毁；不会入队。normalPost 只有同样验证成功才入队，返回 posted 与 queue_accepted 原值；费用、车辆占用和实际效果保持 null。

SDK 用 `prepare(snapshot,node,target,post=False/True)` 构造纯意图，再由 `NativeSupplyMotorization(game).execute(intent,request_id=...)` 复用现有 NativeGame journal。每次读取/build/post/readback使用不同 request_id；超时沿原 journal 查回执，不能换 id 重发。调用者应根据 list 的真实字段选择一行，不手工编造 current 值。

## 已完成的实际设置验证

Root 在 private PID14076、ITA、date_raw60793961，对唯一可列 hub `[9904,2]` 完成：

- build 后独立 list 完整 snapshot 不变；
- normalPost 到 1 后，独立 list 的 own override 为 present=1/value=1，own effective 为 present=1/value=1；
- normalPost 到 0 后，独立 list 完整恢复原 snapshot，尤其 own override 恢复缺项，而不是只恢复 effective=0。

`runs/full_api_20261112/priority5_20261113/supply_motorization_live/setting_acceptance.json`：accepted=true、clock_steps=0、posts=2、pending_cleanup=null。`before.json`、`after_post1.json`、`restored.json` 提供独立读回。实际设置改变和还原已验证；actual_supply_effect、cost、vehicles_in_use 均为 null。

## 后续供给效果的最短比较

1. 复用 `native_supply_flow_v1`，先读 `province ITA <fresh_date_raw> 9904` 作节点所在省的 sanity check；再选 1–2 个既有本国控制、靠近该节点且有部队补给用途的省份作主要比较。9904 自身未必能显示机动化扩散范围的收益。候选来自现有本国观察，不按节点二元 key 猜邻省；按完整 `saved_node_key=[9904,2]` 匹配来源，不按可变 node_index 匹配。
2. 在同一暂停日期，对固定省份集合读 baseline，正常设置 0→1、独立 list 确认，再读同省份 flow；这一步不推进时钟。getter `0x19d8eb0` 是普通补给 tooltip 的本国节点来源贡献，单位 `engine_fixed_point_raw`；记录目标节点贡献及所有 own 来源合计。`own_native_logistics.native_logistics_collections` 按每份读取的真实 country/date 单独校验并投影，再比较；跨日结果不能硬塞同日冻结集合。新增/消失的 source 单独记存在变化，不用捏造缺失值。
3. 同刻没有变化只能结论为“暂停时该指标未变”；既有 getter 不说明缓存更新时间，不能据此判定机动化无效。若 Root 已获推进授权，再跨一次正常游戏更新取得 fresh date/readback/同省 flow，记录实际时钟差；当前材料不能保证一小时足以刷新。需要区分时间本身的变化时，沿既有独立沙盒 baseline 比较同等时钟步数，不扩大样本或修改其他设置。
4. `normal_tooltip_contribution_raw` 的增量证明该省的该节点来源贡献改变；own 来源合计不含盟国，也不是路线容量、完整省份供给总量或师实际获得/需求满足率。若只有设置变化、没有贡献增加，应如实保留这两个结果。恢复设置后同样读回，时钟已推进时不能声称恢复整局历史。

车辆与需求：现有 `own_logistics.logistics_from_parsed` 可从 fresh、同日期、启用 logistics 的本国存档投影 `logistics_supply_transport`：逐型号 truck count、合计 assigned_trucks、wanted_supply_trucks、unfilled_truck_assignment。Root 如已有获授权 capture/save 入口，可在 before/after 对应日期各取一次并复用现有解析；没有 fresh 存档或未刷新运输分配时继续为 null。它是全国保存的运输分配/需求，不是节点专属卡车费用或已证实消耗；不能用静态 FULL_MOTORIZATION_TRUCK_COST define 或全国产量需求 getter顶替。不同日期的全国差值也可能混入战损和其他调配，需保留该统计范围。无需新逆向或通用解析器。

## 验收合同与效果层级

已完成限定门禁、独立 fresh DLL/op，以及上述单 hub 的设置/还原实机验证；DLL 的 ready 标记本次保持原样。先读取一个现有本国节点的完整 key、本国归属、完整当前设置（含 own override 是否存在及 0 回退含义），绑定日期、暂停、played country ref。不存在 generation fullhandle 的节点不得编造 fullhandle；若节点引用另有实际句柄，必须按 resolver 校验完整值。普通 supply-flow 列表中的 node_index 不能用作跨日稳定身份。

build 必须无入队；normalPost 仅可使用上述构造器和正常队列，并核对构造产物全部参数。用原始记录恢复设置；若原 override 缺项、设置 0 正常执行会删除该项，应核对其确实恢复“缺项”，不只读到 effective=0。日期或暂停状态改变、played/owner/key/current 不匹配时拒绝。

验收分三层：

1. `queue_accepted`：只说明正常队列收到了命令。
2. `actual_setting_changed`：同一身份节点自己的设置读回发生目标变化；normalPost 回执不直接标记该层通过。
3. `actual_supply_effect`：对受影响的本国省份取得 fresh 普通 supply tooltip contribution 或其他已证实的实际供给指标，按允许的游戏更新时间再对比。设定改变不等于立刻改善；恢复后同样读回。

费用、卡车占用与需求必须来自同刻本国真实后勤数据，未知分别为 null。现有 supply-flow getter可复用，但不把来源贡献说成路线容量，也不保证机动化能解决铁路、车辆短缺或其他瓶颈。暂停恢复实测由 Root 唯一 live owner 执行，本切片未授权推进游戏。

## 证据位置与离线复核

`runs/full_api_20261112/priority5_20261113/supply_motorization/`：`refs.txt`、`gui_binding.txt`、`callbacks.txt`、`normal_abi.txt`、`command_vtable.txt`、`command_tail.txt`、`execute_can.txt`、`gates.txt`、`node_lookup.txt`。反汇编按 RVA 固定；长函数存在拆分 unwind，取精确 span 的段落比仅按第一个 unwind 记录更完整。

`pe_witnesses.json` 保留最初的 14 项路径证据；`supply_motorization_pe_witnesses.hpp` 现含实验后端依赖的 26 项 literal pins。复核：

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
D:/conda/python.exe tools/native_pe_inspect.py --exe 'F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe' pins native/iron_bridge/supply_motorization_pe_witnesses.hpp
```

当前 `pe_pin_check_final.json` 的 26 项全部 matched。最终 DLL 和直接 include 该源码的 host 均以 /W4 /WX 编译；host 13 项覆盖 build 无入队、完整 key、陈旧 override、外国 controller、pause、context owner、date、Can 拒绝、queue 拒绝、absent override 和枚举边界。Python 4 项覆盖完整 payload、回执 country/date/当前值绑定、queue 与效果分离、0 还原的 absent 状态、SDK request_id 及防手改 payload。

设置与恢复已按上述真实读回验收。下一步仅由 Root 在现有授权内决定是否执行固定省份的 flow 比较及正常游戏更新；费用/车辆占用和供给效果仍未验收。没有可用本国省份或 fresh 后勤数据时保持相应 unknown，不扩展到港口/盟友。

