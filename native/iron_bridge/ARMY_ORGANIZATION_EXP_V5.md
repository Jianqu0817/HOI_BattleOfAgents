# v5 实际反证与撤回

v5 的“第四参数是直接重编排target army”解释已被撤回。Root在 `live_v5/reassign.json` / `native_requests/org5.outbound.post.json` 的正常Post返回accepted，但即时/settled完整成员读回均未改变；该请求不可重发。

真实PE显示 `COrderGroupCommand` 的Execute始终经 `0xc417a0→0xf702d0` 创建新group，第四参数只在随后挂接parent/group语义中使用，不是直接向已有army加入师。v4第四参null的已实机验收创建保持有效。正确existing-target命令为 `COrderAssignCommand`，见 [v6修复](ARMY_ORGANIZATION_EXP_V6.md)。

v5 DLL已加载冻结，仅供历史回执；下面保留原实验假设记录，不作为当前能力声明。

# 军队组织 v5 实验：重编排与删除候选

`native_army_organization_exp_v5` 是 v4 之外的新实验操作；不会改变 v4 的已验收创建行为。它复用同一份完整本国成员读取器，并提供两个新动作：把当前本国师加入已有军队或从其他军队改编过去；以及对一个现有非空军队尝试正常 `CDeleteOrderGroupCommand` 生命周期。

## 状态与当前可用范围

v5 当前保持 `ready=false`、`abi_ready=true`、`abi_confirmed=false`、`live_validated=false`、`experimental=true`。构造器布局、CanExecute、normal Post 和关键 Windows 执行路径均有 PE pin；目标已有军队的 CanExecute/Post 效果尚未由 Root 实机验收。v5 的 `status` 因此继续报告 `reassign_existing_army_members=false`、`delete_army=false`。

可用于 build-only 或由 Root 单独决定 Post 的动作：

- `build_reassign_members` / `post_reassign_members`：一个或多个本国师加入一个当前可见的非空本国军队。成员可以是未编组师，也可以从一个或多个其他军队改编；师与目标军队必须属于同一战区。每个成员都携带其 fresh snapshot 中的 `expected_current_parent`。
- `build_delete_army` / `post_delete_army`：通过正常删除命令提交一个当前可见的非空军队，目标成员列表必须与 fresh snapshot 完全一致。

军队列表从本国师的 `CArmy+0xc0` parent 反查，仍不枚举空军队。集团军成员关系、集团军层级、指挥官操作和空军队发现都不在 v5 范围内。删除非空军队的真实效果未确认；Post 后只有在完整读回显示目标组已消失、其原成员变为未编组、其他师及所有其余军队成员列表完全不变时，才返回 `effect_verified=true`。CanExecute 接受本身不等于删除结果正确。

## Windows ABI 结论

Division→已有 army 使用 `COrderGroupCommand`，不使用 `CAssignToArmyGroupCommand`：

- `0x18c8f70(this, PdxArray<CArmy*>, CTheatre*, COrdersGroup*)` 接受当前师基址数组、战区对象及可选目标现有军队对象。构造器把 `CTheatre+8` 写入 command `+0x48`，把 `COrdersGroup+8` 写入 `+0x50`；普通字段 `+0x58` 保持空。这里没有未证实的 `r9d` mode。
- `CanExecute 0x18df050` 检查战区、目标 typed handle 及选中师；`Execute 0x18d6560` 将 `+0x50`、`+0x48` 和成员向量交给 `0xc417a0`。Windows helper 对每个选中师读取当前 parent `CArmy+0xc0`，调用已确认写入 `COrdersGroup` 的成员添加函数 `0xc45630`，再处理旧 parent 组。v5 在 Post 前对每个旧 parent 做日期、own-unit、typed-handle 和完整成员清单守卫。
- `CAssignToArmyGroupCommand 0x18c6b00` 是另一条集团军层级命令；其 `r9d` 被保存到 `+0x48`，normal GUI 调用者及 mode 尚未确认。因此 v5 不把它冒充师→军队接口。

删除操作调用 `CDeleteOrderGroupCommand`：构造器 `0x18c6f30(this, COrdersGroup*)` 写目标 typed handle 到 `+0x28`；`CanExecute 0x18de370` 检查目标对象状态字段；`Execute 0x18d3370` 通过目标 `+0x40` parent、`+0x39` 分支和父列表移除路径删除组。现有 PE 路径未显示非空组成员的 `CArmy+0xc0` 必然被清空，故该 action 仍是实验态并由完整成员读回决定效果。对这两个动作的 GUI handler 直接调用点尚未完整恢复；v5 仅复用已走通的正常 ctor→CanExecute→Post 入口，并保持 `ready=false` 等 Root 做目标现有组实测。

## 调用与守卫

Python 工具保留 v1 为默认操作。v5 必须显式指定/调用；`reassign_army_members()` 与 `delete_army()` 默认只做 build-only，只有 `construct_only=False` 才走正常 Post。

线格式由 helper 从一份 fresh `list` 生成：

```text
build_reassign_members DATE TAG EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT TARGET_ARMY_HANDLE TARGET_MEMBER_COUNT TARGET_MEMBER_HANDLE... SELECTED_COUNT UNIT_ID UNIT_HANDLE EXPECTED_CURRENT_PARENT...
post_reassign_members  同上
build_delete_army DATE TAG EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT TARGET_ARMY_HANDLE MEMBER_COUNT MEMBER_HANDLE...
post_delete_army  同上
```

`expected current parent` 为 `0x0` 表示当前未编组；其他值均为本次列表读取到的 COrdersGroup typed handle。操作同时核对 paused/date、当前 played country、own-unit/army 数量、target 全部现有成员、每个师的 unit ID 与 native handle、成员旧 parent 及共同战区。不接受保存序号或裸指针。

## 构建与证据

构建入口为 `native/iron_bridge/build-army-organization-exp-v5.ps1`；产物为 `runs/full_api_20261112/army_organization/build_exp_v5_final/iron_army_organization_exp_v5.dll`。合成宿主执行实际 sidecar 与 wire/readback 逻辑，但 native constructor、CanExecute、Post 和它们的状态变更都是确定性 stub，不执行游戏原生机器码。它覆盖旧→新组成员全列表读回、未编组成员、动态 handle low type 4713、旧 parent mismatch/no-op 拒绝，以及 delete 预期 detach 结果检查。

目标 PE 上 23 条 literal pin 均匹配，`native_pe_inspect.py pins` exit code 0；9 条 `tools/test_native_army_organization.py` Python wire 测试通过。v5 尚无 Root 的实机 build/Can/Post/读回结果；v4 DLL 和正式能力保持原样。详细检查记录见 `runs/full_api_20261112/army_organization/army_organization_exp_v5_acceptance.txt` 与 `army_organization_exp_v5_windows_trace.md`。
