# 原生陆军改令与海运

当前入口：`tools/native_game.py`；扩展模块：`native/iron_bridge/army_sidecar.cpp`。
构建：`native/iron_bridge/build-army.ps1`。同一进程不能替换已加载 DLL；新进程注入最新构建。

## 调用契约

`native_army_v1 status` 返回实际加载能力：`ready`、`division_stop`、`division_replace`、`division_transport`、`batch_stop_limit=64`、`normal_command_queue=true`。
新场设置 `native_army_orders: true` 才采集该能力并发布新候选；旧场默认不调用此扩展。

三种原生指令均要求当前 played 国家确实拥有该师、暂停、日期一致、源省与完整 expected_path 一致：

- `build_stop|post_stop DATE TAG ID SOURCE PATH [ID SOURCE PATH]...`：1–64 师由一个正常 `CCancelMovementCommand` 停令。
- `build_replace|post_replace DATE TAG ID SOURCE PATH TARGET`：正常 `CMoveCommand` 改令，不删除原有 path 门槛后冒充支持。旧 `native_move` 接口及其空路径要求不变。
- `build_transport|post_transport DATE TAG ID SOURCE - TARGET`：正常 `CTransportUnitCommand` 港到港海运。现有移动须先停止；游戏负责海路、运输与通行合法性。

PATH 使用完整逗号分隔省 ID；空路径用 `-`。日期来自当前 control API 的 `date_raw`。
`build_*` 构造、检查字段并销毁；新版海运还单独执行原版 CanExecute，保证探测不改该师状态。 `post_*` 通过正常 `CCommandQueue`。
回执的 `queue_accepted` 不是已停止、已抵达或战斗胜利；必须继续观察。
运输启动后可能先只有港外海域的一段路径，之后引擎才展开完整海路。运输启动与目标抵达分别验收。

Python 对应入口：`army_stop`、`army_replace`、`army_transport`。CLI 同名使用连字符。
`army_redeploy` / `army-redeploy` 对显式 1–64 师名单先全部构造检查，再逐师发普通改令，每师独立请求与回执。这不是原子操作；遇拒绝或未知回执即停，按 journal 核对已发部分，禁止盲目整批重发。

`NativeTurn` 的新类型是 `division.stop`、`division.replace`、`division.transport`；后两者属于 `MOVEMENT_KINDS`，全部属于 `ARMY_KINDS`。所有新类型包含 `unit_id/source/expected_path/expected_date`，移动另有 `target`。同一师一回合只能选择一种命令。中断恢复只续剩余时钟，不重发军令。

## 单师原版战略调动（1.19.5.0）

启用 native_army_orders 后，玩家提议 division.strategic_redeploy {unit_id,target}。后端必须报告 strategic_full_route_guard。它使用原版 CStrategicRedeploymentCommand 和战略寻路，不改普通 army.redeploy 的批量移动语义。有关联单位或原版首跳限制的师在构造前拒绝；进入正常队列后，仍须独立读回同一师的战略模式及路径末端。步进后以实际省份确认是否抵达。

[实机：意大利 #1096 到米兰](../../runs/army_economy1195_uVc5p4/strategic_completed.json)。

## 可选战略范围

同日存档保留完整 `public_factions`；路由补充只使用本国公开阵营成员，不推断未知军事通行权。
新场的非邻接陆路候选仅在己方与已知同阵营控制地的连通图中生成，优先向友方前线增援，或进入盟友领土。
海运候选仅使用同日存档真实存在且当前由本国控制的港口，并在不同友方陆地连通区之间生成。内陆师先到港。
这些是候选路线证据；实际游戏仍可因当前局势拒绝命令，不把构造成功写成战略完成。

## 本机版本 ABI 与证据

通过精确 executable pin 接入 1.19.4.2 与 1.19.5.0。新版 `transport_native_gate=true` 表示使用原版运输命令的 CanExecute，构造与提交回执还绑定目标港；旧版回执及行为不变。新版正常实机意大利第 1110 师由的黎波里 1149 驶往墨西拿 4159，114 小时后以同一个完整句柄入港、路径清空，正常回合预算在事件接续后共走 168 小时。见[海运实机](../../runs/army_sea_live1195_f8JpwL/transport_summary.json)。原队列接收与实际到港分别记录。旧版离线证据在 `runs/api_bridge/army_cancel_*.txt`、`army_transport_*.txt`。

- 停令：`CCancelMovementCommand` vtable `0x2a2d020`；数组构造器 `0x13f6030`，单师构造器 `0x13f62a0`；对象 0x48；析构 `0xf012e0`。
- 海运：vtable `0x2a2de60`；构造器 `0x13f8300(this, army, source, target, 0, 0)`，与原版调用点 `0x156c546` 一致；对象 0x58；嵌入 action token 0x3649、army handle、source、target均检查；析构 `0x13f8780`。
- 正常队列沿用 `GetQueue 0xb8e400`、`Post 0x22c4250`。

未调用可疑的 Move 虚函数“验证”入口，未直写部队/路径内存，未使用控制台或桌面操作。

2026-11-12 独立测试副本的实局记录：`runs/native_war_repair_20261112/`。

- `stop1098_effect.json`：1939.11.15.14 同日，ITA1098 在611的 path[778]→[]，并退出攻击 battle3436（138小时）。正常结算损失，未标胜负。
- `replace1098_effect.json`：同日从 path[6780] 改为[11570]。
- `batch_stop_effect.json`：同一正常停令命令清除1098、1099两师路径。
- `army_travel_effect.json`：逐6小时轨迹。ITA1110 从Tripoli1149，经海域5733/9013等，192小时后在Genova6788抵达且空路径；ITA1099 从611经本国陆路，528小时后抵达盟国GER688且空路径。
- 前后存档只用 `IRON_native_army_*_20261112.hoi4` 专属名称。测试进程与最终录制起点的恢复由主Agent接续。

验证：`python -m unittest tools/test_native_army.py`；独立宿主：`python tools/test_native_army.py --owned-host`。后者使用 `runs/native-army-v1-final2/iron_army_v1.dll` 验证注册、主线程回调与非游戏宿主拒绝，不代替上述实局效果。

新增师的 handle 低32位可能为4713，而非固定51。扩展命令通过原版 `ResolveHandle 0x2284870` 校验完整64位句柄必须解析回当前 owned 师的 army+0x10；原生RTTI、归属、source/path/date和构造后完整句柄校验保留。旧native_move入口不变，已启用新能力的候选将这些师路由到带空expected_path的division.replace。

## 玩家菜单批量动作

新场显式设置 `native_army_groups: true`，并保持 `native_army_orders: true`。capture 在实际 `native_army_v1 status` 就绪后，发布 `army_redeploy={ready:true,kind:"army.redeploy",maximum_units:12,backend:"journaled_native_army_v1",atomic:false}` 软件聚合能力。无需另一份 DLL。

`army.redeploy` 的字段为 `units:[{unit_id,source,expected_path}], target, expected_date`。每组2–12师，名单一经选择即冻结；六个高层动作的上限不变，单组只占一个槽位。菜单使用同省、相同现有路径的部队，列出每一名成员；目标仅继承已排序的合法单师候选，不补随机友方邻省。每组 move_context 保留源/目标州名、控制权、purpose 与 explicit_unit_ids。成员按已知组织度从高到低、未知后置，4–12师小栈分为两组（如11→6+5）供玩家独立选择出动或休整；不设组织度阈值。不追加任何未选部队，不生成自动前线跟随。

所有成员均在回合 preflight 完成普通构造检查，之后逐师重新核对原状态并发普通 `post_replace`。每师有独立持久化 intent/receipt；新增 `group_member_effect` 记录部队、序号、命令效果。拒绝、未知回执或效果未观察到时发 `group_partial`，记录 `posted_unit_ids`、`failed_unit_id`、失败位置与 outcome，并停止剩余成员和时钟。未知成员不计入“确认已发”名单，但其原 request ID 保留在 journal，必须先核对；禁止把整个组重新发送。

正常组只有一条 `action_effect`，但预期原生 posts 数量为成员数 `len(action_commands(tag, action))`。`arrival_status` 保留每师抵达/未抵达/未知名单，`action_arrival` 仅在全部选定成员真实位于 target 时为 true；`first_arrival` 对组记录首次全部抵达的时间。暂停/事件中断后只续时钟，不重发组内指令。旧单师结果语义不变。

回归：`tools/test_native_groups.py`，包括完整组回合、分批抵达、拒绝/未知中止、preflight 失败零 posts、恢复不重发、名单交叉冲突、旧组开关、原生只读逐师轨迹。两师实局验收计划模板：`runs/native_war_repair_20261112/group_live_plan.json`；执行前由当前进程查询日期、1099与1101的位置和路径。模板预期2次build、2次post、2条成员效果及1条组效果；1小时后未抵达应如实保留 pending。

两师 group 实局已由主Agent验收：ITA1099/1101同日611 path[]→[6780]；2条成员effect及1条整组effect，未抵达正确为false；随后一次batch stop恢复空路径。证据：`runs/native_war_repair_20261112/group_live_effect.json`、`group_live_dispatch/`、`group_live_rpc/`。日期raw60793285未推进，暂停、playedITA。
