# 原版民工／军工转换 v1

场次显式启用 `native_factory_conversion=true`，默认关闭。只把本国所有并控制州中一座已有工厂排入原版转换队列，不创建新工厂，不直接修改已建等级。

| 玩家动作 | 目标 |
|---|---|
| `construction.factory.convert` | `state_id` 和 `direction`（`civ_to_mil` 民转军，`mil_to_civ` 军转民） |
| `construction.factory.convert.cancel` | `line_handle`，实际排队的单座转换行 |

先查 `native_factory_conversion_choices`，可见原版菜单允许的本国州、两类已有厂数和当前报价。选定后仍由原版 Can 判断。取消句柄从 `native_factory_conversion_queue` 取；普通新建行不能通过此入口取消。同州已有任一方向转换时，须明确取消，不会把反向转换解释为一个新订单。同一国同一冻结批次不能同时提交此动作与另一个改写通用建设队列的动作。

正常入队在队尾新增一条 `conversion=yes`、数量为 1 的建筑施工行；正常取消只删除所选完整句柄。即时读回和独立同小时正常存档核对目标、转换标志、造价、队列顺序及已有工厂等级。报价是施工行的原版工作成本，不等于立即支付；入队也不表示转换已完成。

## 原生入口

- 构建：`pwsh.exe -NoProfile -File native/iron_bridge/build-factory-conversion-v1.ps1 -OutputDirectory ABSOLUTE_FRESH_DIRECTORY`。
- 核实开发用 PID、创建时间及私有目录后，显式加载 `iron_factory_conversion_v1.dll`。注册 `native_factory_conversion_v1`。
- `status` 读能力，`list TAG DATE_RAW` 读完整建设队列、真实转换行和自有州原版菜单报价。构造和 Post 载荷由 `tools/native_factory_conversion.py` 的 `payload` 产生；未知 Post 不重发。
- 原版 GUI 调用方向菜单门 `0xa20470`／`0xa20570`，普通无修饰键模式为 2；随后走 `CConvertFactoryCommand`（ctor `0x11cdcb0`、Can `0x11ee790`、Post `0x22c4250`）。取消走同一施工行的原版 `CRemoveConstructionCommand`，不是发反向单。
- `CBuildingProductionLine` 的 `+0x94` 是正常保存的 `conversion` 标志；正常库存 `+0x28` 存成本固定点，当前报价按原版目标模板费用及本国方向修正计算，再与真实保存的 `cost` 核对。当前版本与验证范围见下。

## 实机证据

- 同小时原生双向核验：ITA 州 2 民转军，造价 2800；州 159 军转民，造价 8100。各新增原版转换行一级，并按同句柄正常取消；完整原生和保存队列均恢复，已建工厂不变。当前安装的原版菜单和 Can 对两项均通过。
- 缺少来源既有工厂、外州、陈旧报价、重复转换及普通新建行的假取消均拒绝，未 Post。
- 正式玩家链：ITA 州 117 民转军及取消、州 160 军转民及取消，四步各通过 75 项审计。每步先同小时正常保存，再推进一小时核对保留或取消。最终 ITA 暂停在 `1939.12.13.8`，无测试转换行。
- 原生记录：`runs/api_completion_20261126/factory_conversion/native_acceptance.json`；正式验收：`runs/api_completion_20261126/factory_conversion/formal_player/live_acceptance.json`。菜单／命令／序列化反汇编及 PE 绑定与记录一同保存。
