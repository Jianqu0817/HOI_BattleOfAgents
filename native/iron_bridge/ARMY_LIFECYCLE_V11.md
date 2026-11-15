# 正式军队生命周期 v11

入口 `native_army_lifecycle_v11`；DLL `runs/full_api_20261112/army_organization/build_lifecycle_v11/iron_army_lifecycle_v11.dll`。此版本仅将已经真实验证的exp10正常命令实现晋升metadata；exp10已加载产物不改。旧exp9因错误handle数组ABI导致build崩溃，撤回；修复细节见[exp10](ARMY_LIFECYCLE_EXP_V10.md)。

## 已有实机证据

Root独立私有进程42580/raw60793800：

- `resume_20261112/army_v10_live/subset_acceptance.json`：3943从1664撤出，source保留1093；完整registered目录和其他师不变；正式7恢复后完整v7/v8读回精确等于before。
- `delete_acceptance.json`：非空1664正常Delete，source注销、原两师未编组、其他71师与两组/战区不变。
- `empty_acceptance.json`：新建sample1667/0x68300000035，依次撤出两师；最后一师撤出后source精确从registered目录注销。
- 最后正常重建为1668/0x68400000035；不是原1664或1667 ID回滚。最终3组1662/1663/1668。Root已保存 `IRON_army_lifecycle_v10_verified`。

11的 `ready/abi_ready/abi_confirmed/live_validated/normal_command_queue` 为true、experimental为false；每一条请求仍必须核对真实效果，metadata不替代readback。

## 玩家入口

配置 `native_army_lifecycle=true`，加载正式7（师列表）、只读8（完整登记目录）、正式11（正常撤出/Delete）。旧 `native_army_organization=true` 仍只依赖create4，无新增前提。另可只用 `native_army_reassignment=true`，或 `native_army_hierarchy=true` 读取目录。

模型只提目标：

```json
{"type":"army.detach","args":{"source_army_handle":"0x68400000035","unit_ids":[3943]}}
{"type":"army.delete","args":{"source_army_handle":"0x68400000035"}}
```

由冻结观察 `registered_army_native` 绑定完整membership/hierarchy、日期、source全成员，再build；不能自行改guards。支持的source仅为普通顶层军队（非ArmyGroup/child）。最后成员撤出或Delete注销source；指挥官和battleplan副作用遵循引擎，不承诺冻结。Root已在私有副本完成四阶段真实玩家链：reassign→detach→reassign恢复→delete；每阶段capture→proposal→audit→seal→NativeTurn→1h→save及独立效果通过，见`runs/full_api_20261112/resume_20261112/army_player_chain/live_acceptance.json`，最终date_raw60793804。最后另用create4重建两师新组并保存`IRON_registered_army_player_final`。

`native_army_actions.py`、NativeTurn及提议重构共同使用同一合同。一个国家每轮只能修改一个编制动作；所选师与移动/停止冲突。即时效果比较全体本国师、完整登记groups/theatres；推进后比较相同师身份、parent/theatre及完整登记结构。queueaccepted无效果会在时钟前停止。撤出、删除和改编不等于部队移动、抵达或battleplan完成。

Python直接wrapper默认build-only，`detach_army_members(...)` / `delete_registered_army(...)` 默认正式11。旧exp5 `delete_army()` 不改，不能代替正式11。正式7重编仍独立保留source至少一员限制，未从detach证据推断last-member reassign。

## 离线验证

```powershell
./native/iron_bridge/build-army-lifecycle-v11.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest discover -s tools -p test_registered_army_execution.py -v
```

实际PE29pins匹配；included-sidecar host覆盖准确CArmy*→+18 ABI、构造/Can无Post、错误guard、Can拒绝、accepted无效果、subset/非空Delete/最后成员注销。Python覆盖冻结查询、提议build/revision/seal、全目录效果、完整合成turn/clock及旧create4不引入新模块。CI新增7/8/11编译和included-host；远端CI未执行。
