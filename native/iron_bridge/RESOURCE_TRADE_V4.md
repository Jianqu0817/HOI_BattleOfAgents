# 常规资源贸易 formal4：既有手动进口合同正数量调整

## 当前入口与已验范围

- 冻结DLL：`D:/DS_workspace/IRON/runs/full_api_20261112/resource_trade/build_formal4_final/iron_resource_trade_v4.dll`。
- op：`native_resource_trade_v4`；wrapper显式 `NativeResourceTrade(game, operation=OPERATION_V4)`。
- 通用动作：当前暂停本国、当前选中资源、正常已初始化候选行里的**既有手动进口合同**，把总资源整数数量改为正值。新建（旧e0=-1）及归零（quantity=0）在分配命令前拒绝。
- 实机证据来自相同v3命令路径：独立进程42580，date_raw60793800，ITA16从GER1进口coal7，16→8→16；CIC2→1→2，其他两笔本国native合同原字段不变；超max build拒绝；无时钟推进。`resume_20261112/trade_live/acceptance.json` 与 `save_acceptance.json` 同存档读回一致。
- `validated_scope` 记录上述样本；不是国家／卖方／资源白名单。其他资源沿用相同 Resource* 参数、选中资源绑定与原生 gate/max/quote，尚无本轮实机覆盖。formal4已在42580注册，status/inspect通过，证据`resume_20261112/trade_live/formal4_status.json`和`formal4_inspect.json`；共享玩家链的实机调用由Root接续。

旧v1/v2/v3冻结产物、operation与默认wrapper行为不变。`build_formal4` 是已废弃中间产物，含后已撤销的样本资源限制，不可加载；只消费 `build_formal4_final`。

### 1.19.5.0

用 `build-resource-trade-exp.ps1 -InterfaceVersion 4 -OutputDirectory <新目录>` 构建，使用 `native_resource_trade=true`。普通 ITA→GER 煤炭采购在原版队列实际由 16 调到 8，走玩家提案、独立读回和推进后存档。完整的取消与重建见[正式 v5](RESOURCE_TRADE_V5.md)。

## 协议与恢复含义

```text
status
inspect <own_native_index>
candidates <own_native_index>
trade_build <own> <expected_date_raw> <resource_native_index> <exporter_native_index> <positive_total_quantity> <observed_existing_e0_raw>
trade_post  <own> <expected_date_raw> <resource_native_index> <exporter_native_index> <positive_total_quantity> <observed_existing_e0_raw>
```

每次build/post均重验当前本国、暂停、日期、选中Resource、existing合同e0、自动进口关闭、正常UI行刷新／freshgate、原生max、原生费用及CIC增量预算，随后正常构造／字段核对／CanExecute／队列。quantity不是CIC、增量或存档request。候选缓存gate只供发现，不能代替freshgate。

费用响应沿用 `factory_cost_fixed_raw / 100000`、GUI同款上取整 `gui_factory_cost_rounded`。`queue_accepted`不代表效果；后续完整本国inspect和匹配存档分别验证合同、资源与费用。运输船费用未单独恢复，不填0。

正常调整会删除／重建目标合同。本轮合同ID7450→16927→16928、last_recalc_date更新；恢复是**资源数量、持续占用CIC及受检native合同原字段恢复**，不是原对象／全部元数据回滚。

## 共享接线接口（已接入，默认不启用）

`tools/native_trade_actions.py`：

| 对象 | 合同 |
|---|---|
| `MODULE` / `OPERATION` | `resource_trade` / `native_resource_trade_v4` |
| kind | `trade.import.quantity` |
| 玩家proposal字段 | `resource_native_index`, `exporter_native_index`, `quantity` |
| 冻结执行字段 | proposal + `own_native_index`, `expected_date`, `expected_contract_e0_raw` |
| `snapshot(raw)` | raw含decoded `snapshot`(inspect)、`candidates`，以及调用者核对的`country/paused/played`；合并完整合同和selected-resource正常行 |
| `bind(kind,target,state)` | 绑定当前已有合同e0和日期；不限制国家／卖方／资源样本，不用缓存gate判资格 |
| `payload(country,kind,args,build=False)` | 返回`(op,payload)`；wire使用native index，兼容D01等动态国家；country标签与index对应由上游快照核对 |
| `baseline(kind,args,state)` | 重建绑定，拒绝本轮已变的日期／selected资源／existing e0等前置条件 |
| `resources(kind,args)` | 本国`trade.manual`及`civilian_factories`锁；一个冻结批次不要叠加其他会消费同一CIC预算的动作 |
| `effect(kind,args,before,after,receipt)` | 比较完整本国合同集合、仅目标变化、所有其他合同原字段保留；要求正式op、已Post入队、同冻结字段及原生费用与target e4一致 |

模块已接入NativeGame读取、capture/campaign显式`native_resource_trade`、提案绑定、build preview、NativeTurn、audit、冻结查询、能力发现及CI。完整proposal envelope为`{type:"trade.import.quantity",args:{resource_native_index,exporter_native_index,quantity}}`。snapshot的paused/played来自当前进程的时钟／本国状态核对，不能常量填true。status的`ready/abi_ready/live_validated/normal_command_queue/existing_manual_positive_adjust`共同控制此新动作，不改变旧模块前提。

`effect`只验证受检native合同／费用效果；resource quantity的匹配存档证据独立保留。对象ID/recalc日期不是恢复不变量。新建／归零不在formal4公开动作中，不能因为v3 fakehost有生命周期模拟便升级为已验能力。

## 离线证据

formal4实际sidecar callback+同command的C++ fakehost通过；wrapper5项、专用adapter4项通过；读模型4项先前通过且未修改。adapter测试特意使用D01/native42、seller51、resource99，核对没有样本白名单；缓存gate=false仍允许进入原生freshgate路径。fakehost为模拟引擎，不代替Root本轮实机证据。

```powershell
& D:/conda/python.exe -m unittest discover -s tools -p test_native_resource_trade.py -v
& D:/conda/python.exe -m unittest discover -s tools -p test_native_trade_actions.py -v
```

完整节目玩家routing仍沿用原TAG控制合同，不因贸易后端接受nativeindex而放宽。动态出口国可以nativeindex作为目标；D01作为完整节目玩家未验。合同ordinal会因正常推进重排，绑定及审计只使用(resource_native_index,exporter_native_index)。

共享离线全链检查：`python -m unittest discover -s tools -p test_trade_player_execution.py -v`，覆盖默认无贸易RPC、完整capture→proposal→revision→exact seal→NativeTurn→完整合同与费用效果→clock/save→journal审计；另测stale/未optin/未知Post结果停止及中断clock恢复不重发贸易。远端CI未执行。
