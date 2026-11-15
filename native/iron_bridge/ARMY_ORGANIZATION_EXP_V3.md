# 军队组织 v3：合入已验读回的新军队创建

v3 保留正常的新建军队构造和队列提交，改用 v2 已通过只读验收的成员读取器。v2、v3 源码和构建脚本共用 `army_organization_native_reader.cpp`，自有师、父军队、战区身份及成员数组只有一套校验实现。已加载的 v2 DLL 没有重建或覆盖。

v1 请求 `armyorg.create.post` 已被游戏接受一次。v1 随后的列表读取失败，是因为它把 `COrdersGroup+0x50` 里的 `CArmy+0xb8` 成员子对象误当成 CArmy 基址。Root 已用 v2 确认该请求创建了军队 handle `0x67e00000035`，成员为 1090 和 1091，实机验收记录在 `runs/full_api_20261112/army_organization/live/create_acceptance.json`。v3 不会重发该请求；它把已修复的成员读回接回创建入口，供下一次独立创建使用。

## v3 是独立的实验接口

v3 使用新的 DLL basename 和操作名 `native_army_organization_exp_v3`；v1/v2 DLL 保持原样。构建脚本会编译并运行附带的合成内存宿主：

```powershell
.
ative\iron_bridgeuild-army-organization-exp-v3.ps1 -OutputDirectory runs/full_api_20261112/army_organization/build_exp_v3_pinned
```

已编译 DLL 位于 `runs/full_api_20261112/army_organization/build_exp_v3_pinned/iron_army_organization_exp_v3.dll`。v3 支持 `status`、`list TAG`、`build_create_army` 和 `post_create_army`，wire 格式与 v1 相同；整体状态仍为 `ready:false`，待 Root 的下一次私有副本实机验收。

本切片仅从同一战区的未编组师创建顶层军队。它继续使用正常 `COrderGroupCommand` 构造器 `0x18c8f70`、`CanExecute` `0x18df050`、类删除析构 `0x18cc730` 和正常命令队列 Post `0x22c4250`。构造器接收当前 CArmy 指针数组、原生 CTheatre 指针及空的父集团军参数。Post 后，v3 通过共享读取器核对新军队和全部成员。

## 读回验证游戏实际保存的成员子对象

`army_organization_native_reader.cpp` 同时用于 v2 与 v3。对每条 `COrdersGroup+0x50` 成员记录，读取器要求：

1. 成员指针恰好为当前本国 CArmy 基址加 `0xb8`，且该基址出现在本国师数组中。
2. 子对象 vtable 为 RVA `0x29d6fe8`。
3. `member+0x8` 与 `CArmy基址+0xc0` 都指向同一父 COrdersGroup。
4. 成员在该军队数组里恰好出现一次；当前父指针属于该军队的所有本国师都必须在数组中。

Windows PE 已证实游戏正常写入路径：`COrderGroupCommand::Execute`（`0x18d6560`）调用 `0xc417a0`；后者对选中师调用正常成员添加函数 `0xc45630`。该函数用 `lea rsi,[rdi+0xb8]` 取得成员子对象，将它放入军队成员数组，并把父 COrdersGroup 写入 CArmy `+0xc0`。这是 v1 读回出错的字段。

v3 合成内存宿主按同一 `CArmy+0xb8` 布局测试，并用动态 low-handle-type `4713` 的师覆盖注册类型以外的句柄。它验证列表、build-only、`CanExecute` 拒绝、一次模拟 Post 和完整成员读回，同时拒绝损坏的子对象 vtable、外国成员、错误父回链和用 CArmy 基址代替成员子对象等输入。宿主中的引擎入口是确定性桩，不是游戏原始机器码。

v3 sidecar 中 18 条 PE literal pin 均已由 `native_pe_inspect.py` 对指定 exe 实测匹配；完整 RVA/字节记录见 `runs/full_api_20261112/army_organization/army_organization_v3_windows_pe.txt`。v2 的共享读取器源码也用独立目录 `build_exp_v2_shared2` 编译并通过合成宿主；Root 已加载的 v2 DLL 未覆盖。

## Root 的下一步实机验收

Root 在当前私有副本加载 v3 后，先查 `status` 和 `list ITA`，再从这份新列表选择另一组未编组师。先 build；仅当 `constructed_verified` 与 `can_execute` 都为 true 时，用新 request ID Post 一次。Post 后再次 `list ITA`，核对新军队 handle 与全部成员，并确认既有1662号军队及其两名成员不变。不得重发 v1 请求。

本轮只完成“从未编组师新建军队”。现有军队成员重编排/撤出、删除军队、集团军成员调整和指挥官操作仍未实现。
