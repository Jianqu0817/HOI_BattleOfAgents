# 已有军队成员重编排：v6 正常命令修复

当前入口 `native_army_organization_exp_v6`；DLL：`runs/full_api_20261112/army_organization/build_exp_v6/iron_army_organization_exp_v6.dll`。只修复existing-army成员分配，不更改v4已验收的创建合同、shared reader或其他owner的共享接线。新DLL/op独立；已加载v5冻结。

## v5 发错了命令，不是缺一个 mode

Root对3943从1664→1663的v5正常Post已accepted，但即时和settled两次完整成员读回均原样不变（`live_v5/reassign.json`）。该旧军令不能重发，也不能据此假设v4创建失效。

最多三条正常路线的离线核对结果：

1. **COrderGroupCommand创建路线**：ctor18c8f70第四参→command+50；Execute18d65d4→c417a0，c417ff0→f702d0始终分配新0x230 COrdersGroup/type53，再在c41aa4通过f6ba90处理旧group参数的parent挂接。第四参不是直接成员目的地。v4用null第四参新建army的实机结果保持有效。
2. **CAssignToArmyGroupCommand层级路线**：真正ctor入口为18c6ae0，不是旧记录中间地址18c6b00。它从输入对象+8取handle，是group层级操作，不把CArmy核心+18的师handle直接加入目标army。未采用。
3. **COrderAssignCommand成员路线**：RTTI/vtable2a84ce0，vector ctor18c7860(size0x50)，Can18de970，Execute18d4220。普通army marker+39=0在18d4ad8以目标本身建立唯一destination，经18d4f61直接c45630(target,division,1,1)，不调用新建group工厂。正常GUI单成员overload18c75f0在1ae02f9/1ae03e9传order_id0且内部flagfalse；vector overload保留同target/order/flag布局并正常筛选各CArmy。

v6选固定正常参数 **order_id=0、flag=false**，不是换值试碰。成员的native order/plan处理遵循该正常命令默认语义；本接口不承诺冻结battleplan状态。

## 构造、权限与读回合同

构造参数为 `this, PdxArray<CArmy*>, COrdersGroup*, order_id:int, flag:u8`。输入CArmy核心pointer来自完整own snapshot；ctor取unit+18 typed handle。核对：

- vtable2a84ce0；+28成员handle数组、+30capacity、+34count、+38allocator；
- +40精确target handle；+48order0；+4cflag0；
- vector内每个handle与所选own division完全一致。正常ctor筛掉任一成员会使构造验证失败，不Post。

暂停date、played/own country、unit/army总数、完整target成员、每个unit ID/fullhandle/expected current parent、旧parent成员、同theatre guards沿用；target必须是普通army(+39=0)。Can false或build-only正常销毁COrderAssign（13e06d0），不Post。正常Post仍22c4250 flag0，不直调成员写函数或effect。

Post后完整读回精确检查：所选成员出现在target且不再在旧parent；其他师/其他军队成员/theatre完全不变；没有新增未知group。仅queue accepted或Cantrue不代表effect verified。宿主有Postaccepted但故意不改成员的负例，必须报告effect_verified=false。

## Python 与 wire

`reassign_army_members(...)` 现默认corrected `REASSIGN_OPERATION`（exp6），仍默认construct_only=True；明确False才Post。显式旧exp5重编排在RPC前拒绝，避免再次误投；原记录与其他旧入口保留。v1/v4 create不变。wire保持：

```text
build_reassign_members DATE TAG EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT TARGET_ARMY_HANDLE TARGET_MEMBER_COUNT TARGET_MEMBER_HANDLE... SELECTED_COUNT UNIT_ID UNIT_HANDLE EXPECTED_CURRENT_PARENT...
post_reassign_members  同上
```

exp6不开放未验证delete生命周期；收到delete wire会在native构造前明确拒绝。旧exp5 delete尚无实机效力证明，不因本次成员修复而晋升。

## 验证与 root 接续

```powershell
./native/iron_bridge/build-army-organization-exp-v6.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest discover -s tools -p test_native_army_organization.py -v
```

实际固定PE15条literal pins均匹配，build_v6.log记录exit0；actual included-sidecar host验证新的字段布局/Can/normalPost/完整读回、stale parent、Canfalse、Posttrue无effect、未编组动态type4713加入、不新增group、delete明确拒绝。Python10tests通过。`-OfflineBuild`只跳构建前PE文件校验，运行时hash/pins不跳；已有DLL/host不可覆盖。

Root唯一实机owner：先新op读取list，再对原3943→1663以fresh snapshot build；正常Can通过后，root决定用新durable ID正常Post正确新command，并读全体成员作前后差分。旧org5.outbound.post是另一条已接受但语义错误命令，不重发/猜mode。v6仍readyfalse/experimental，实际新命令完成由root回执证明。


## 实机验收与正式入口

Root已完成3943→1663和正常恢复3943→1664，73unit/3army完整snapshot精确还原，证据live_v6/reassign.json。metadata-only正式入口见 [ARMY_REASSIGNMENT_V7.md](ARMY_REASSIGNMENT_V7.md)，不改变v4创建或Delete范围。
