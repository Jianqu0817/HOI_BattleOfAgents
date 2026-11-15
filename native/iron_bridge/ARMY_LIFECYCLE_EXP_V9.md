# exp9 已撤回：构造器输入 ABI 导致实机崩溃

2026-11-12 恢复验收中，`build_detach_members` 在 ctor RVA18cb260 发生 C0000005，未有 Post。旧请求保持 pending，不重发；不再加载 exp9。根因与新 exp10 见 [ARMY_LIFECYCLE_EXP_V10.md](ARMY_LIFECYCLE_EXP_V10.md)。以下保留历史设计，不能作为当前可用性证据。

## 历史设计：师撤出编组与普通军队删除

入口 `native_army_lifecycle_exp_v9`；DLL `runs/full_api_20261112/army_organization/build_lifecycle_exp_v9/iron_army_lifecycle_exp_v9.dll`。独立于正式create4/reassignment7与旧delete5，不修改其合同。仍readyfalse/experimental，Root接手实机build/Can/Post/完整读回。

## 正常路径已证，不是直接修改成员字段

**撤出**：COrderUnassignCommand vtable2a84da0；vector typed-handle ctor18cb040(size0x50)，Can18e0240，Execute18db0c0。正常GUI 1d976b4..c6对单成员overload18cb2a0明确传 remove_from_group=true、parent=false。exp9的vector构造使用同一组正常参数；核对+28数组/+30cap/+34count/+38allocator、+40source handle、+48=1/+49=0。Execute→18e7880→c4cc70移除当前成员并清CArmy+c0。末尾f70840会清理并删除撤空的source；**撤出最后成员不会保留空army ID**。

**删除普通army**：CDeleteOrderGroupCommand ctor18c6f30(size0x30)/vtable2a84620/Can18de370/Execute18d3370。普通marker0走f7f930从theatre登记移除，然后虚析构c40210→c3f800→c4c9e0。c4ca50..c4ca84逐member_subobject写+8=0，等价CArmy+c0=0，因此非空删除的成员detach已有因果证据，不再只假设。正常command自身析构为244930，不使用COrderGroup创建命令的析构器。

两个动作都只调用正常ctor→Can→Post(22c4250 flag0)；不直调上述mutator/Execute。禁止ArmyGroup和child army：source必须是完整登记目录中kind=army、parent=null、child_handles=[]的top-level普通组。指挥官、订单和其他原生生命周期副作用遵循引擎，不承诺冻结battleplan。

## 完整目录与状态守卫

`list TAG`复用exp8完整registered hierarchy reader，非division-derived计数：包含empty theatre/普通组/ArmyGroup/child并核对三登记数组并集、owner、typedhandle、parent/child/backlink及全部own divisions。旧division-derived reader未改。

wire：

```text
build_detach_members DATE TAG EXPECTED_UNIT_COUNT EXPECTED_REGISTERED_GROUP_COUNT SOURCE_HANDLE EXPECTED_MEMBER_COUNT EXPECTED_MEMBER_HANDLE... SELECTED_COUNT SELECTED_HANDLE...
post_detach_members  同上
build_delete_army DATE TAG EXPECTED_UNIT_COUNT EXPECTED_REGISTERED_GROUP_COUNT SOURCE_HANDLE EXPECTED_MEMBER_COUNT EXPECTED_MEMBER_HANDLE...
post_delete_army  同上
```

source fullmember列表必须与fresh目录精确相等；所选detach handles互不重复且是source当前成员。date、pause、own/current country、unitcount、registeredgroupcount均核对；正常构造后所有command字段精确验证。Post前重读完整目录并验证与before相等。

效果对账要求：所选师仍存在且army=null、theatre不变；source成员减少，若变空则source精确从registered目录消失；Delete则source消失、原成员全部army=null；所有其他师、theatre、group、parent/child和登记列表不变。不新增组，不把accepted/Cantrue当effect。自动清空source的结构移除已纳入合同。

## Python / 实机接续

- `detach_army_members(game, country, source, division_ids, request_id=..., construct_only=True)`。
- `delete_registered_army(game, country, source, request_id=..., construct_only=True)`。

两者先用exp9的list获取完整目录，再构造guarded wire。默认仅build；明确construct_only=False才Post。旧delete_army()仍是原exp5入口，不能以它代替exp9。

Root先在保留一个成员的source上build/Can，决定是否对该正常命令Post并核对完整目录；恢复成员可用已验收正式reassignment7。Delete同样先build/Can，Root自行选择私有样本、保留save并验收；不要为测试先删原3组。若撤最后成员或Delete造成source ID消失，正常重建会是新ID，不能宣称整份原结构恢复。

## 构建与离线证据

```powershell
./native/iron_bridge/build-army-lifecycle-exp-v9.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest discover -s tools -p test_native_army_organization.py -v
```

真实PE27literalpins全匹配；actual included-sidecar host通过：构造/Can无Post、stale fullsource拒绝、Canfalse不Post、Postaccepted无效果保持effectfalse、正常子集撤出、非空Delete的detach+精确注销、最后成员自动清空source、child删除拒绝。Python13tests通过。host只模拟正常函数效果，不执行游戏机器码。

构建可显式OfflineBuild用于CI，只跳构建前游戏文件核验；DLL运行时hash/pins始终强制。已有DLL/host不可覆盖；加载后冻结，新行为使用新op/basename。Root唯一实机owner，leaf未接actual process/VM/RPC。
