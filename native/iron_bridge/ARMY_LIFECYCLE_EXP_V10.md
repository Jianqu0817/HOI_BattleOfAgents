# exp10：真实 CArmy* 输入修复与实机验收

新入口 `native_army_lifecycle_exp_v10`，DLL：
`runs/full_api_20261112/army_organization/build_lifecycle_exp_v10/iron_army_lifecycle_exp_v10.dll`。
旧 exp9 已撤回，不修改其文件、不重新加载或重发未决请求。

## 崩溃与修复依据

Root 私有恢复 PID43692 的 `build_detach_members`（无 Post）在 RVA18cb260 读无效地址导致 C0000005。请求：`resume_20261112/build_requests/resume-army-detach-build-01.build.json`；游戏异常：`sandbox/userdata/crashes/hoi4_20261112_231921/exception.txt`。

实际 PE ctor18cb040 的循环：18cb1d0 取 input.data；18cb1d4 取元素到 rbx；18cb260 从 `[rbx+18]` 提取完整句柄。因此输入是 **CArmy* 指针数组**，不是句柄数组。exp9 错把句柄放入数组，旧 fake host 同样错误，无法发现这个 ABI 缺陷。exp10 从本国完整 native reader 的已验证 `NativeArmyUnit.pointer` 组成输入；命令构造完成后仍检查生成的 typed-handle 数组、source、flags，并经正常 Can／Post。

新 host 按真实 ctor 的 +18 规则读取：在修复前版本重现 `EXIT=-1073741819`；修复后 subset detach、非空 Delete、最后成员自动注销、stale guard、Can false、accepted-but-no-effect 全部通过。实际 PE29 literal pins 匹配，含崩溃点与指针循环新 pins。日志 `army_organization/build_lifecycle_v10.log`；该 host 仍不执行游戏机器码。

## Root 接手顺序

1. 使用当前私有 save 和新进程身份；不复用旧9请求ID。加载新10，先 `status` / `list ITA`。
2. `detach_army_members(game,'ITA','0x68000000035',[3943],request_id=<new>,construct_only=True)` 默认使用新10。检查 constructed／Can，确认完整目录不变。只有新 build 通过后才考虑明确 `construct_only=False`。
3. subset detach 应只让3943变未编组，source1664保留1093；完整 registered 目录和其他师／战区须不变。用正式7恢复3943→1664后核对完整目录。
4. 删除/最后成员撤出另选私有新建组。正常Delete应把全体成员撤出并注销source；最后成员detach也注销source。新建会有新ID，不能承诺原ID还原。
5. 每个动作独立比较 native 结果和保存的结构；队列接受不等于效果。新 build 出错则停止受影响动作，保留请求，不推进时钟来“等它好”。

wire、正常flags1/0、source完整成员守卫沿用历史9合同。`delete_army()` 原exp5入口不参与新10。Root 已完成subset/非空Delete/最后成员注销实机验收，见 `resume_20261112/army_v10_live/{subset_acceptance,delete_acceptance,empty_acceptance}.json`。最后重新创建为1668/0x68400000035，不是1664原ID恢复。正式metadata-only11保持相同命令实现，见 [ARMY_LIFECYCLE_V11.md](ARMY_LIFECYCLE_V11.md)。exp10仍冻结为实验产物。

## 离线构建

```powershell
./native/iron_bridge/build-army-lifecycle-exp-v10.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest discover -s tools -p test_native_army_organization.py -v
D:/conda/python.exe -m unittest discover -s tools -p test_registered_army_execution.py -v
```

构建不可覆盖已存在DLL/host。CI显式 `-OfflineBuild` 仅略过构建前游戏PE检查；运行DLL的PE身份和pins守卫不变。
