# 正式本国港口与铁路建设域 v3

默认关闭；场次显式设置 `native_logistics_construction=true`。不改变旧 state enqueue v5 / queue v2、征募v3、模板v10或机动化v2的使用契约。

## 玩家只选目标

| 玩家提议 | 目标字段 | 行为 |
|---|---|---|
| `logistics.port.upgrade` | `province_id, building_type_id` | 已有本国受控港口正常排队一级 |
| `logistics.port.cancel` | `line_handle` | 正常取消真实单级港口队列 |
| `logistics.railway.upgrade` | `province_a, province_b` | 两端本国owner/controller、真实已存在双向同级铁路边+1 |
| `logistics.railway.cancel` | `line_handle` | 正常取消真实两省单级铁路升级队列 |

可查询 `native_logistics_ports`（matching save中已有港口+冻结world本国controller）、`native_logistics_queue`（完整mixed queue及对应saved原始行）、`native_logistics_railways`（完整已排铁路path/from/to）。铁路升级也接受明确端点，经真实normaledgequote发现当前level；不会把静态邻接当已有铁路，不做全图edge matrix或造网。

玩家不填写日期、queuecount、aggregate、level、expectedamount或完整queueguards。软件通过正常quote/build记录、冻结观察revision、seal绑定。每国每batch只允许一个本域/旧construction动作，防止前一个动作使后一个完整queueguard陈旧。

当前港口building type `12790` 来自Root当前runtime catalog与独立`naval_base`存档联合见证，固定EXE build `6ae9f874_35ea878`。本域不是按模板目录开放其他province building。已有该港口待建target时拒绝再次升级；铁路任何已排path包含同边时也拒绝，避免正常CBuild接受但no-op。

## 当前模块、保存与时钟

- Native：`native_logistics_construction_v3`，fresh DLL：`runs/full_api_20261112/priority5_20261113/logistics_construction_v3_bound/iron_logistics_construction_v3.dll`。
- 源码：`logistics_construction_v3_sidecar.cpp`；复用已验province factory/CAdd和railway exp2 normal routes，旧loaded模块不覆盖。
- 域：`tools/native_logistics_construction_actions.py`；默认off capture、只读分页、target-only proposal、revision/seal、NativeTurn、兼容回玩家与两类audit均接既有入口。
- 每个动作在暂停同hour做独立normal fullsave，完整native mixed/railway targets与完整own saved general_lines互证；每个既有行的身份、目标、数量及累计work等固有字段逐值核对；普通CIC重分配按下节独立核账。mutable gameplay发生后强制新save，不按日期盲复用cache。
- 铁路mode0真实**prepend**：新铁路行priority0，旧行priority精确+1，其他字段与相对顺序不变。禁止任意重排，也不raw改priority或暗换UI mode。
- 港口fresh行正常append；本域拒绝已有港口待建target，故不将merge/no-op解释成新样本。
- 正常取消只删除所选完整handle；剩余行按原相对顺序priority归位。港口用正常`CRemoveConstructionCommand(line,1)`；铁路用正常`CChangeRailwayConstructionLeveLCommand(line,-1)`，**不使用queue2 building remove伪造铁路amount**。
- clock后按下节区分仍在施工、正常保存见证的建成、取消及未知；不冻结hourly生产进度或资源。排队不等于建成。

`logistics_impact.removed_saved_line` 保留取消前完整saved原始行，包括实际存在的produced、cost、remaining_hours、active_factories等。`cost/work/refund`无已证净效应则为null；已生产work不会被说成“全退”。saved行的raw cost是引擎原值，不等于玩家本次实际支出。当前作用是正常排队与取消，不做补给capacity/flow/改善效果推断。

保存中的 `production` 必须存在且为对象。引擎可能省略空的 `general_lines`：只有同国同日期的完整原生 mixed 清单明确 `queue_count=0, lines=[]`、铁路队列亦为空时，才归一为空账本；原生非空、未知或清单不完整均拒绝。此规则不补全其他生产领域，不重新解析已有匹配缓存。

## 正常队列调整造成的CIC重分配

铁路置首和正常取消可能立即重新分配已有施工行的民用工厂。即时效果只允许旧行 `priority`、`active_factories`、`speed` 因正常队列调整而改变；身份、目标、数量、`produced`、`cost`、创建日期及其他原字段均须保持原值，同小时两份完整general queue相互核账。

原 `saved_other_lines_exact_except_priority` 继续报告字面真假：发生工厂重分配时为false，不能说旧行完全未变。新 `saved_other_lines_intrinsic_fields_preserved` 核对剔除allocation字段后的其余字段；`normal_cic_reallocation_verified` 仅在确有旧行工厂数改变、所有分配可解析为非负整数／有限非负速度、全队列总分配数守恒时为true。旧行两侧均有工厂时每工厂速度须一致；工厂数不变不能单独改变speed，归零时省略allocation字段按存档的零值编码读取。缺失speed却有正工厂数等未知情况拒绝重分配证明。速度总和随建筑类型可变，不冒充速度守恒。

`allocation_ledger` 保存所有新增／保留／删除行的allocation原始字段、逐行delta、总工厂数和总速度。此例外同时适用于排队与反向取消；没有重分配的旧用法仍按原严格字段合同通过，不新增allocation前置。独立验证器从前后完整保存账本重算该ledger，字段或总数篡改拒绝。

2026-11-14真实入队失败证据已提取为离线fixture `tools/fixtures/logistics_rail_allocation_19390901.json`：375↔6521铁路2→3置首，旧行分配15→14及14→0、新行15，总CIC29→29；本修复不改写原失败证据，不重发其Post。

## 港口／铁路自然建成的末态

有本域动作的回合先在最终暂停日期生成原有 `result.save`，再判末态；无本域动作保持原保存顺序。最终保存日期、原生读回日期与本回合实际推进的最终 `date_raw` 必须一致。保存只解析一次供本回合本域动作使用。

`native.effects[].logistics_terminal` 返回：

- `in_progress`：即时执行已验证的新完整句柄仍在原生队列，且仍指向所选港口／铁路目标。
- `completed`：该句柄已消失，且最终正常保存中的目标实际等级达到所选等级。港口用 `naval_base.level`，目标为冻结已有等级+1；铁路用正常quote的 `target_level`，按同日期两端 `native_information_read_v2 neighbors` 顺序解码保存中的铁路邻接向量，两端对应边都达到目标才通过。省铁路建筑最高等级不能替代目标边等级。
- `cancelled`：仅取消动作使用，所选原完整句柄仍不存在；不会将它改称建成。
- `unknown`：句柄消失但实际等级不足、保存字段缺失、铁路向量与邻居次序不匹配或身份无法确认。`verified=false`、`completed=false`，不凭队列消失猜建成。

正常保存可能省略省 `controller`。铁路解码的 `native_world` 为可选参数，旧调用继续只接受显式 saved controller；提供时必须同日期、来自原生省控制观察，且以省 `controller` 判定本国。来源分别标为 `explicit_own_saved_controller`／`explicit_own_native_controller`，不从州owner、部队或缺省值推断。capture仅在显式铁路查询链传已有world，不附送整份world给玩家。

消失铁路的末态验证额外用已有 `read_world` 读取最终暂停日期的控制归属，只将所选两端省和来源身份写入 `logistics_terminal_private/`。`logistics_terminal_evidence.world` 是私有文件引用和日期／PID／进程创建时间；独立审计将该文件与journal内对应观察、session身份核对后重算。玩家结果不携带原始控制归属证据。

`logistics_terminal_evidence` 保留最终保存、暂停控制读回、铁路两端几何回执。独立审计重新解析该正常保存，核对其日期、对应原生队列／几何请求回执，再重算末态。仍在排队和旧取消合同不依赖新几何接口；只有消失的铁路升级行需要该接口来证明建成，接口拒绝则停在读取步骤。旧场次没有末态字段时仍按原同句柄留存规则审计，不强制补新证据。

即时 `logistics_impact.completed=false` 继续表示已验证的是入队／取消，不覆盖最终建成结果；费用、退款、容量及补给改善仍无推断。

离线新增用例覆盖港口／铁路建成、队列消失但等级不足、邻居向量错位、日期错误、末态与几何篡改，以及旧末态格式审计。自然建成的实机验收仍由Root在开发线完成：各选一条真实升级，等正常施工结束后，用末态保存和两端边等级审计，不改录制线。

## 最短人工fixture

`tools/native_logistics_construction_acceptance.py` 只包装既有E/F `run_fixture` / `finish_fixture_postprocessing`，不建立新runner，不自动注入，也不调用付费模型。Root是唯一live owner。

```json
{"country":"GER","type":"logistics.port.upgrade","args":{"province_id":374,"building_type_id":12790}}
```

铁路升级样本改为：

```json
{"country":"GER","type":"logistics.railway.upgrade","args":{"province_a":375,"province_b":6521}}
```

取消必须从新一轮matching capture选**实际**新增完整line_handle。不可复用历史示例handle。

```powershell
D:/conda/python.exe tools/native_logistics_construction_acceptance.py `
  --proposal-file PROPOSAL_JSON --output FRESH_OUTPUT --matching-save MATCHING_SAVE `
  --parsed-cache MATCHING_COMPLETE_CACHE --save-dir PRIVATE_SAVE_DIR `
  --participants GER,ITA --pid VERIFIED_PRIVATE_PID --step-hours 1 --execute
```

未加`--execute`只显示目标。完整cache可复用同一source_path下的`{source_path,parsed}`，不重复解析。回执unknown不重Post；自然事件interrupted时E/F立即返回`accepted=false,status,reconcile_required,native_result`，不访问缺失save，不重Post/clock。后续沿既有`NativeTurn.resume_interrupted`和本wrapper的`finish_fixture_postprocessing`续接。

## 证据与交接时状态

Root的primitive证据均accepted：

- `logistics_construction_live/port_native_acceptance.json`：GER374港口正常排队一级、独立完整save、正常取消；完整native/saved queue恢复，built港口未变，clock0。
- `logistics_construction_live/railway_native_acceptance.json`：375↔6521 from2/to3真实railwayqueue，完整path/id17489/type4713及mode0 priority0保存互证；正常-1取消后完整native/saved queue恢复、builtlevel仍2、aggregate0，clock0，无pending样本。

正式v3离线：MSVC `/W4 /WX` 与真实included-sidecar host通过；host执行固定PE的province getter/factory/CAdd ctor、railway ctor/Can leaf/取消ctor，以及正常港口remove ctor；Can/world/Post endpoints模拟。完整literal pins见`logistics_construction_v3_pins.json`。

`tools/test_logistics_construction_execution.py` 5项覆盖四phase完整玩家链及NativeTurn/独立save/clock-retention/两类audit/兼容回玩家，proposal journal replay及tamper、capture单次matching parse与默认off、E/F interrupted fake结果，以及真实keyed-world controller范围和回执target/quote/probe逐项绑定。相关旧征募4、state enqueue3、supply player7、template-in-use4测试通过；未重跑无关全套。

正式v3四phase真实玩家链验收由Root随后执行；以上primitive已验不冒充完整玩家链。底层正常路线与早期实验的可追溯记录见[路线证据](logistics_construction_route.md)。

当前唯一待Root加载候选为`logistics_construction_v3_bound`；此前`v3_final`未加载且已由本候选替代。formal3补齐port country/date、完整build前后seal无副作用见证、各取消完整handle/target字段；receipt_ready核对日期、完整queuecount、目标province/template或edge/from/to/aggregate以及真实cancelhandle与delta=-1，拒绝缺失/变化的probe。

## Root四个正式玩家phase已通过

`runs/full_api_20261112/priority5_20261113/logistics3_player/live_acceptance.json`：港口排队、取消同新行、铁路升级排队、取消同新行，四phase各76项审计和1h全部通过。港口实际新handle1079/type59、铁路4452/type4713；取消后完整mixed queue回到原两行及相对顺序，港口仍1级、铁路仍2级，未把排队称为建成。

最终private暂停GER，raw60793975/save1939.12.14.8，无pending样本；最后save/cache由该汇总给出。取消前的完整saved raw行保留在normal_queue_impacts，未推断费用全退。相关最终shared回归217项通过：`priority5_20261113/final_shared_with_construction.txt`。新开关未自动启用到节目原场。

2026-11-14离线接续核对：`runs/native_resume_20261114/logistics_before/` 的正常保存1939.9.1.18/raw60791489省controller省略，原saved-only查询无行；复用同目录world和原两端neighbors后，375↔6521两向均解码为实际level2，信息查询链得到两行。本项只读取既有保存证据，不代表已观察自然建成。
