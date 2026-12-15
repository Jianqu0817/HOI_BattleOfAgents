# 科研与国策普通原生命令 v2

## 已交付的正常选择接口

- 正式 DLL：`runs/native-research-focus-v1-release-v2/iron_research_focus_v2.dll`。
- 注册操作：`native_research_focus_v2`。仅主桥主线程调度；与已加载的实验 v1 共存，不覆盖同名注册。
- `status` 顶层字段：`ready:true, abi_ready:true, live_validated:true, normal_command_queue:true, research_select:true, focus_select:true`。
- Windows 固定版本：`6ae9f874_35ea878`（1.19.4.2）和 `6aec984b_35ea878`（1.19.5.0）。新版运行普通写动作时，用 `build-research-focus.ps1 -InterfaceVersion 2 -FocusLiveValidated -Enable1195Writes` 构建；不加新版开关时只读。新版写入还检查两类命令的析构、CanExecute 与 Execute 虚表入口和代码签名。
- 独立测试进程 PID 7232 在 `date_raw=60793429` 已验收普通科研选择、引擎拒绝非法前置、正常国策替换和独立读回。具体实机操作由父代理执行；本开发线只离线逆向、实现、编译和运行自有 synthetic host。

### 已核对的实机效果

1.19.5.0 从既有意大利存档接续，按正常玩家回合将 `construction2` 加入空槽 2，再从空的普通国策位启动 `ITA_expand_foggia_farm_fields`。两次由原版执行，分别读回、推进 1 小时并正常保存；未改变占用槽位的科研。占用槽替换和持续国策仍是其他后端。

| 动作 | 实机结果 | 证据 |
|---|---|---|
| 空科研槽2选择 `construction2` | build/CanExecute/Post通过；独立inspect仅槽2由空改为该项目，其他槽和日期不变 | `runs/country_management_live_20261112/research_live.json` |
| 未满足前置时选择 `construction3` | 引擎CanExecute拒绝，未提交 | 同一科研验收记录和父代理测试记录 |
| 正常替换国策 | `ITA_strengthen_northern_industry` → `ITA_expand_foggia_farm_fields`；CanExecute/Post通过；独立inspect当前ID更新，科研槽和日期不变 | `runs/country_management_live_20261112/focus_live.json` |

这些是选择/替换效果，不是科研或国策完成。实际下令时仍检查本国、暂停、日期、原状态、对象归属与引擎条件。正式 v2 的动作核心与已实机测试的实验 `build2` 相同，v2新增发布能力合同和独立注册名；旧 `native_research_focus_v1` 保持实验状态，不能挂玩家菜单。

## Payload 契约

空白分词；DATE 是游戏 `date_raw` 十进制，不是显示日期。

```text
status
inspect TAG
build_research DATE TAG SLOT_ID - TECH_ID
post_research DATE TAG SLOT_ID - TECH_ID
build_focus DATE TAG EXPECTED_CURRENT_FOCUS_OR_DASH TARGET_FOCUS_ID
post_focus DATE TAG EXPECTED_CURRENT_FOCUS_OR_DASH TARGET_FOCUS_ID
```

示例（仅说明格式，100 不是当前实机日期）：

```text
inspect GER
build_research 100 GER 0 - basic_machine_tools
build_focus 100 GER GER_combined_arms GER_example
```

`inspect` 也要求当前本国且暂停，返回 `date_raw`、`paused`、`current_focus`、`slots[{slot_id,technology}]`；空项目用 `-`。不用存档 JSON 遍历顺序下令，`slot_id` 来自原生槽对象 `+0x40`，且必须与引擎使用的槽数组下标一致。

科研 v2 只选择空闲槽；EXPECTED_OLD 固定 `-`，既有研究不被替换。目标必须按原生数据库解析为科技模板，再与本国 `CTechnologyStatus` 中同 ID 的 `CTechnology` 对象核对模板指针。国策必须按原生库解析、核对真实 ID 及本国树；当前国策 ID 必须完全匹配调用者期望。共享树为空的国策交由引擎检查归属与合法性。

两类写请求在分配前核对：本国标签/当前游玩国、国家表和国家对象一致、暂停、日期、旧状态、对象 RTTI、对象归属。随后调用真实构造器、核对产物字段、调用真实 `CanExecute`。不通过就释放且不提交。

- `build_*` 成功：`constructed_verified:true, can_execute:true, posted:false`，构造对象已释放，没有写游戏状态。
- `post_*`：`posted:true` 表示调用了正常 `CCommandQueue::Post`；`queue_accepted` 单独表示回执，`effect_verified:false` 固定。Post 接管命令所有权，不再读取或二次释放。
- 独立 `inspect TAG` 与前快照比较，才可认定项目实际选择成功；科研开始不等于完成，国策选择不等于完成。父级保持请求 ID 与未知回执核对流程，不重放未知提交。
- 构造/守卫/CanExecute 失败返回 `ok:false, posted:false, error`；队列拒绝则为 `ok:false, posted:true, queue_accepted:false`。

## 本 build 已恢复的 Win64 ABI 与布局

所有地址都是当前 Windows exe 的 RVA，不是 Linux ELF 地址。

| 项目 | RVA / 布局 | 直接依据 |
|---|---|---|
| 科研构造器 | `0x11d1980`，分配 `0x40` | `more.txt` 完整叶函数；`refs.txt` 克隆/默认构造；`ui_details.txt` UI 调用 |
| 科研 ABI | `this, tag*, template*, int slot, u8 flag0, u8 flag1, u8 flag2` | 构造器读 `RDX` 标签、`R8` 模板、`R9D` 槽和三个栈字节 |
| 科研字段 | `+0x28 tag, +0x30 template, +0x38 slot, +0x3c/3d/3e flags` | 构造器、克隆、序列化、执行器互证 |
| 科研 flags | 固定 `0,1,0` | 默认构造 `0x11da140` 写 `word +0x3c=0x100`、`+0x3e=0`；不开放 unlock/instant 等参数 |
| 科研 CanExecute | `0x11f3360`，vtable `+0x48` | 检查槽范围、本国标签、模板完整条件 `0xf55920`；flag0 非零分支额外解锁逻辑不使用 |
| 科研执行器 | `0x11e71f0` | `details.txt` 在 `0x11e721e` 取 slot、`0x11e7225` 取 `status+0xa0`，然后取数组项 |
| 国策构造器 | `0x11d0dc0`，分配 `0x38` | `more.txt` 完整叶函数；`ui_details.txt` 在 `0x1c5ccb0` 分配、构造、提交 |
| 国策 ABI/字段 | `this, tag*, focus*`；`+0x28 tag, +0x30 focus` | 构造器与 serializer `0x11fbd40` |
| 国策 CanExecute | `0x11f2940`，vtable `+0x48` | 调用 focus 虚表 `+0x48`；基础 `CNationalFocus::IsAllowed` 为 `0x2e8880` |
| 国策执行器 | `0x11e63e0` | 调用 country `0x7597e0`，其调用 progress `0x2f37d0` |
| 国家科技状态 | `country+0xf60` | getter `0x717800`，本 build 独立反汇编 |
| 科研槽数组 | `status+0xa0 ptr,+0xa8 capacity,+0xac count` | 执行器与 load `0xf5e650`；槽 owner `+0x10`、当前科技 `+0x18`、原生槽号 `+0x40` |
| 本国科技数组 | `status+0x88 ptr,+0x94 count`；索引 `template.id-1` | `0xf51a30` |
| 科技模板身份 | `template+0x10 CString,+0x38 id`；`CTechnology+0x160 template*` | serializer `0x11fd820`、查本国科技 `0xf51a30`、UI ctor 参数 `0x1477135` |
| 科技查名 | DB getter `0x33b3e0`，lookup `0xb1e990(DB,CString*)` | 科研命令 load `0x11f9db0`，读取 token `0x285f` 的真实调用 |
| 国策查名/身份 | DB getter `0x247240`，lookup `0x2eaaf0(DB,char*)`；`focus+0x18 CString` | 国策命令 load `0x11f6620` 和 serializer `0x11fbd40` |
| 国策归属 | `focus+0x160 tree*` 对 `country+0x1370` | `CNationalFocus::IsAllowed` `0x2e88b0..c3` |
| 当前国策 | `country+0x1380 progress*`；`progress+8 country*`、`+0x10 current_focus*` | getter `0x717010`，执行器 `0x759868` 与 setter `0x2f37d0` |
| 普通队列 | getter `0xb8e400`，Post `0x22c4250(queue,cmd,0)` | 已有项目 queue 链路，国策 UI 调用独立互证 |

RTTI/虚表由当前 PE 的 MSVC TypeDescriptor → CompleteObjectLocator → vtable 关联恢复，表在 `runs/research_focus_development_20261112/rtti.json`。关键虚表：

```text
CTechnologyTemplate 0x29b9f10
CTechnology         0x29f17a0
CTechnologyStatus   0x29f1860
CResearchSlot       0x29f1810
CNationalFocus     0x27b7990
CJointNationalFocus 0x27b7b28
CNationalFocusProgress 0x27b7ad8
CSetResearchCommand 0x2a11548
CSetNationalFocusCommand 0x2a128c8
```

## 验证与实机接续

构建（MSVC x64）：

```powershell
native/iron_bridge/build-research-focus.ps1 -InterfaceVersion 2 -FocusLiveValidated -OutputDirectory runs/native-research-focus-v1-release-v2
D:/conda/python.exe -m unittest discover -s tools -p test_native_research_focus.py -v
```

测试脚本默认使用正式目录 `runs/native-research-focus-v1-release-v2/research_focus_test_host.exe`，可用环境变量 `IRON_RESEARCH_FOCUS_TEST_HOST` 显式指定新候选。合成宿主自己分配映射和 fake 国家、槽与科技；不枚举/打开/注入任何游戏进程，也不会加载 sidecar 到假宿主。其真实构造器机器码保留 RIP 相对位置，验证 Win64 ABI 与生成字段；其余函数明确 fake，用于验证拒绝时不分配/不提交、build 释放、Post 所有权、拒绝回执、读回分离。

正式DLL编译日志、精确编译状态响应与5组合成测试结果见 `runs/research_focus_development_20261112/v2-release-build.txt`、`v2-release-status.json`、`v2-release-tests.txt`。合成测试包含10种过时/归属/身份拒绝子例，以及真实Win64构造器字段、引擎拒绝清理、Post所有权和独立读回。

父代理接入 Python/NativeTurn 后，以顶层状态字段严格启用两个动作。每次选择前可以 `build_*` 预检，再使用原请求ID提交一次；按返回的 `before` 和单独 `inspect` 核对对应项目，不能把 `queue_accepted` 当作最终效果。新的进程重新加载已钉扎主桥/本模块后查询能力；已加载 DLL 不覆写、不卸载。

## 来源与边界

普通命令语义与候选类名参考本地 HLT `f644f9a`（根 Apache-2.0，内含 clausewitz_mcp MIT）。本模块没有复制其 Linux 地址、BASE_INIT 或源码；全部 Windows ABI、布局、机器码 witness 从当前本地 exe 独立恢复。CAPIE 未复制。没有 UI/控制台/script effect/存档编辑路径，也不开放瞬间完成或数值注入。

