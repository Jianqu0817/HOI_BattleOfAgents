# 基本征募 experimental v2

## 当前交付

`native_recruitment_v2` 提供当前暂停、实际操作国的完整本国模板／征募 conveyor／line 身份、训练值和正常 Create／SetLocation／Remove／Deploy。默认实验状态；没有接入 campaign，不改变旧场依赖。纯 SDK 也接受已加载旧 v1 的 schema/op，并按所消费记录返回原 op；旧 v1 没有新增单位→模板读数，不可用它独自证明 Deploy 的模板对应。

- Native：`native/iron_bridge/recruitment_v2_sidecar.cpp`。
- 纯 SDK：`tools/native_recruitment.py`。只消费字典并返回 `(operation, payload)`，不读进程、不读存档文件、不发 RPC、不推进时钟。
- 构建：`native/iron_bridge/recruitment_build_v2.ps1 -OutputDirectory <全新目录>`；已存在 DLL 不覆盖。
- 当前可用产物：`runs/full_api_20261112/priority5_20261113/recruitment_build_v2_1/iron_recruitment_v2.dll`。
- `status` 明示 `experimental:true, live_validated:false, ready:false, abi_ready:true`。本文件不会把离线构建提升为实机完成。

## 最短实机 owner 验收

仅实际游戏 owner 操作当前私有进程；每次用实际返回日期，不沿用旧场、旧 PID 或旧 saved ID。

1. 加载上列 fresh DLL，调用 `status`，随后 `list ITA DATE_RAW`。先确认本国、暂停、完整 handles 和对象布局；任何失败停止受影响步骤。
2. 保留原生列表 `before` 和同暂停日期的完整正常保存。选 `before.templates` 的既有本国模板 handle。调用 SDK `payload(before, 'ITA', date_raw, 'create', template_handle)` 得到正常 build 请求。build 返回 `normal_constructor_verified/probe_snapshot_unchanged/can_execute` 均真，再用 `post=True, quote=build_result` 得到同目标 Post。
3. 独立重新 `list`。`effect(before, after, 'ITA', date_raw, 'create', template_handle)` 必须定位唯一新增 conveyor 和唯一新 line，旧征募与既有师不变。Post 回执本身不证明生效。
4. 为新 conveyor 选本国陆地省份 ID，先 `build_location`，再同目标 `post_location`。合法性由正常 SetConveyorLocation Can 判断；正整数省 ID 不等于合法位置。独立列表确认同 conveyor 的 location。无需 GUI，也不改训练。
5. 正常完整保存，再用 `with_saved_logistics(native_list, 'ITA', date_raw, parsed_save, saved_date)` 补训练、人力、装备真实原始字段。要求完整本国 conveyor/line 集合、两分量身份、location 和 training 对得上。缺字段保留 `None`；不补零、不称装备齐备。保存日期的小时是 1..24，原生日历 epoch 比年0 helper 多 5000 年；1939.12.13.20 对应 60793963。
6. 新样本用正常 `build_remove` / `post_remove` 清理，再次列表和完整保存。`effect` 必须只有该 conveyor 消失，不能有既有师消失或其他征募改变。
7. 如 `list` 中某个既有 conveyor 的**每条** line `normal_deploy_gate:true`，可以单独记录基线并正常 build/post Deploy，然后读回生成师的完整 handle 与 `unit_templates`。纯 SDK `effect` 检查每条被选 line 对应一名新师、同模板、既有师保留和未选征募不变；再以完整正常保存核对同 conveyor/line 的实际数量消耗和生成师。没有合格现有样本就记录门拒绝，不为验收强改 training。既有队列 Deploy 会消耗训练样本并产生师，owner 应在该动作前确认授权覆盖，不能当作新建样本的清理方式。

### Wire

```text
list TAG DATE
build_create TAG DATE CONVEYOR_COUNT TEMPLATE_FULLHANDLE
post_create TAG DATE CONVEYOR_COUNT TEMPLATE_FULLHANDLE
build_location TAG DATE CONVEYOR_COUNT CONVEYOR_FULLHANDLE PROVINCE_ID
post_location TAG DATE CONVEYOR_COUNT CONVEYOR_FULLHANDLE PROVINCE_ID
build_remove TAG DATE CONVEYOR_COUNT CONVEYOR_FULLHANDLE
post_remove TAG DATE CONVEYOR_COUNT CONVEYOR_FULLHANDLE
build_deploy TAG DATE CONVEYOR_COUNT CONVEYOR_FULLHANDLE
post_deploy TAG DATE CONVEYOR_COUNT CONVEYOR_FULLHANDLE
```

SDK Post 强制匹配 build 的 action、country、date、原 conveyor count、target、location 及正常构造／gate／无副作用见证。命令只走正常 queue；Post 后命令归队列所有，不重复释放，不直接调用 Exec。

## 正常部署门与离线依据

安装 PE：`F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe`，build `6ae9f874_35ea878`。字面函数 pins 在编译前对实际 PE 校验，运行注册及每次请求也核对。

- DeploymentStatus：本国 `+0xf70` 指针，conveyors 为 `+0x48` 指针数组（`count +0x54`）。conveyor vtable `0x29daa08`，`+8` 完整注册身份，`+0x20` 本国模板，`+0x4c` 位置，`+0x78` line 指针数组。
- line vtable `0x29da9b0`，`+8` 完整身份，`+0x38` 回指 conveyor，`+0x30` 指向实际 training deployment。deployment vtable `0x29da928`，`+0x60/+0x68` 是序列化训练／训练上限固定点。装备／多来源人力没有强行投影未经验证的容器；由 matching-save 独立读回。
- Create ctor `0x1c2ebd0`（size 0x38，模板指针，第三参 0，与 GUI 一致）；正常 Can `0x1c2dd80`，Exec `0x1c309f0 → 0xd70c90`。
- SetLocation ctor `0x1c2f1f0`，正常 Can `0x1c31950(command, nullptr)`，Exec `0x1c30ea0 → 0xd4b400`。第二参数是可选错误文本，不可用未初始化寄存器。
- Remove ctor `0x1c2ef50`，Can `0x1c316e0`，Exec `0x1c30cb0 → 0xd74700`。
- Deploy ctor `0x1c2edb0`，命令 Can `0x1c316e0` 只验证正常对象类型，**不能独自当作训练合格门**。实际 Exec `0x1c30b90 → 0xd71a10 → 0xd489f0` 遍历 line，再走 `0xd48ad0`；后者入口先正常 `0xd47cb0(line,nullptr)`，该门正常调用 `0xd477b0(deployment,nullptr)`（训练／装备条件）及 `0xd4a190(conveyor)`（部署位置条件）。本切片每条 line 都过这个真实门后才允许构建 Deploy，不存在 training 写入。

准确反汇编证据在 `runs/full_api_20261112/priority5_20261113/recruitment_route/recruitment_{deep,objects,gates,fields,gate2,deploy_gate}.txt`。saved `{id,type}` 仅用于与已观察 native fullhandle 的两个分量匹配，不从 saved 记录生成可写 handles。

## 验证与剩余条件

- 实际 PE 27 字面 pins 通过（含四命令 constructor、normal gates、正常 queue、Exec 路径和 deleting destructor）。
- MSVC `/W4 /WX` DLL 与包含真实 sidecar 的 fake engine host 构建成功；17 项 host 检查覆盖正常 build/Post、拒绝、完整身份、日期／操作国、非法位置、未训练 Deploy 拒绝及样本删除回读。
- `D:/conda/python.exe -m unittest discover -s tools -p test_native_recruitment.py -v`：12 项纯 SDK 测试通过。
- 本 leaf 无实机请求、保存、时钟、注入或付费模型调用。Root 已在私有进程加载旧 op1/build2，并用实际列表确认 15 模板、2 conveyor、7 line、71 既有师；原生训练 raw 97680 可以大于 max_training raw 97530，不钳制。v2 是未覆盖已加载模块的新身份，仅新增单位→模板映射；实际创建／选点／清理、保存物流及正常 Deploy 由 Root 接续验收。若真实布局与已还原字段不符，保留错误及列表；不以 saved ID 代替 native handle，不换控制通道。

