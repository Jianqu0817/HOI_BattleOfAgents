# 基本征募正式3玩家域

当前独立产物：`recruitment_v3_sidecar.cpp`、`recruitment_build_v3.ps1`、`tools/native_recruitment_actions.py` 和 `tools/native_recruitment_acceptance.py`。正式后端身份为 `native_recruitment_v3`，不覆盖进程已加载的 v1/v2。正式3复用已实测 v2 的全部正常命令原语，仅变更身份及明确的 primitive 验证状态。

## 玩家操作

独立开关 `native_recruitment=true`，默认关闭。玩家只填写：

| 动作 | 玩家参数 |
|---|---|
| `recruitment.create` | `{template_handle}` |
| `recruitment.location.set` | `{conveyor_handle, province_id}` |
| `recruitment.remove` | `{conveyor_handle}` |
| `recruitment.deploy` | `{conveyor_handle}` |

Create 是**创建一条训练线**，正常 ctor 第三参保持 GUI 的 0。`amount` 仅保留原生／存档 raw，不解释成师数、循环次数或一次性任务。正常 Remove 可停止该 conveyor。

查询 `native_recruitment_templates` 获取本国模板，`native_recruitment` 先返回队列摘要、位置、正常部署门和 line_count。按该行的 lines_offset、line_count 到 `native_recruitment_lines` 分页查询所需训练线，才读取 matching-save 训练、装备和人力原始结构；不把整条长队列塞进概览。`training_raw` 可以高于 `max_training_raw`，不钳制、不混成百分比。实测GER四队列概览从29448字符降到1415字符，装备和人力详情按line读取，不重复 saved_progress 的同份数据。

软件绑定本国、暂停日期、完整 native handles、原 conveyor count、matching-save 原始 ledger 和 quote。玩家不能填软件绑定字段，不能把 saved ID 当成 native handle。

受控师可以使用本国模板池之外的模板。原生 `unit_templates:null` 仅在 matching-save 的该师实际 primary 指向池外模板时接受，记录只读 saved identity 与 `native_primary_template_witness=unknown_outside_own_template_pool`；不根据存档补造原生模板 handle。若存档 primary 属于本国池而原生见证为 null，仍拒绝。Create 候选仅本国模板，新部署师必须有已知原生模板见证且等于所选本国模板。

## 验证含义

- 正常 command queue、constructor、Can 及部署每条 line 的真实训练／装备／位置门，沿用[原语证据](recruitment_v2.md)。
- 同小时独立 native list 与正常完整保存，验证实际新增／删除队列或新师 ID；生成师须与所选队列同模板、同部署位置，既有师整个原始对象保留。
- 装备按每个 saved equipment ID，合并本国库存、全部训练线和本国师实际装备核账。Create 可以立即从库存分配装备，不能以库存减少判为损失；Remove 可以正常返还。未知容器保留 unknown，`equipment_conservation_verified=false`，不伪造零库存或通过的装备守恒检查。
- 正常 Create／Remove／Deploy 的 refresh 可以重新分配其他既有训练线的装备型号。只允许其 `military_deployment.equipment` 改变；原 conveyor／line 身份、顺序及全部非装备字段（位置、训练、人力等）仍逐字段相同。发生这种变化时，库存＋全部训练线＋全部师的每个型号总账必须完整、已知且精确相等；unknown 不能豁免变化。`training_equipment_reallocation` 输出每条受影响训练线的原始前后装备及每型号数量差额。既有师原对象仍完整保持，Location 合同未放宽。
- 保存的 `manpower` 状态、人力分配原始结构及 XP 分别展示；未取得 freepool 总数，`free_manpower_total=null`。不把编制最大人力当作已验证人口余额。
- clock 后只验证同一新训练线／同一批生成师及选定位置保持，不冻结正常训练进度、每日生产、XP 或资源。
- Post 超时／结果未知保留原 request ID，复用 NativeTurn journal recovery，不重发新 Post。

## 已有证据

Root 在 `runs/full_api_20261112/priority5_20261113/recruitment_live/native_acceptance.json` 完成 v2 原语实机验收：60793965 暂停 ITA，正常 Create→11598 选点→完整保存→正常 Remove 恢复；既有 conveyor 0x7500000040 正常 Deploy 产生 3 个实际新师，native/saved 身份、模板、位置一致，旧 71 师原对象不变。新师留在私有副本。

正式域对同组实际原生列表及完整 parsed 保存离线重放 Create／Remove／Deploy 的 `impact` 均通过，装备跨库存／训练／师容器逐 ID 守恒。正式3 DLL 的 27 PE pins、17 项 native host 和 9 项纯域测试通过。

## 当前接续

fresh DLL：`runs/full_api_20261112/priority5_20261113/recruitment_formal3_build1/iron_recruitment_v3.dll`。

完整玩家接线已完成：capture 单次 matching 完整 parse、冻结分页查询、proposal／真实 quote／build、revision／exact seal、NativeTurn 同小时正常保存与新实例核对、clock 同实例保留、两类离线审计、compatibility 结果及玩家简报。`test_recruitment_execution.py` 的四动作整链、完整 native execution audit、proposal journal replay、matching parse 一次消费及 unknown Post 停止测试通过。受影响的正式10、旧unused5／template3及supply2玩家链23项测试通过。Root已完成正式3四个真实玩家phase：创建、合法选点、删除同一新训练线、正常部署现有合格单line，每phase76项审计与1h均通过。临时conv0xf200000040已删除；GER正常Deploy生成新师0x444e00001269（saved17486/type4713），保留在独立副本。各步装备按全库存/训练线/师逐model核账；5条既有训练线可能发生精确守恒的型号重分配，其他字段严格不变。最终证据 `runs/full_api_20261112/priority5_20261113/recruitment3_player/live_acceptance.json`。

验收入口复用成熟 E/F runner：

```powershell
D:/conda/python.exe tools/native_recruitment_acceptance.py --proposal-file <proposal.json> --output <新目录> --matching-save <最新完整保存> --parsed-cache <对应完整解析wrapper> --save-dir <私有save目录> --participants GER,ITA --pid <当前PID> --execute
```

不带 `--execute` 仅预览；postprocessing 已有 completed `native_result.json` 后失败时，可用同入口 `--resume-postprocessing`，不重发动作或 clock。运行权限仅由 Root 持有。

1.19.5.0 已用正式 v3 复用这条玩家链：[普通模板创建训练线、选点、取消](../../runs/recruitment1195_live_wTs5ZB/full_ledger/completed.json)。随后同一普通局用真实可部署的意大利现有征募队列，在省份 3657 生成三支陆师。原生与同小时正常存档都核实身份、模板和位置，逐型号装备总账守恒，推进保存后保留同三支师。见[部署结果](../../runs/deploy1195_WFc9NL/completed.json)。


2026-11-13 域合同修正：GER 实际受控师 `0xbda00000033`／`0xbd800000033` 的 saved primary 均为 `822:52`，本国模板池之外；保留原生 null，不增加第4模块。真实两师回归已加入四动作完整玩家测试；10 项纯域与4项整链测试通过。原失败capture没有build/Post/clock，Root以fresh phase目录继续。


正式 Create 首次实机触发5条既有训练线、10个型号amount标量的正常重分配。原失败 action_effect 保留；修正合同的离线重读输出为 `runs/full_api_20261112/priority5_20261113/recruitment3_player/1_create_fixed/execution/saved_equipment_reallocation_recheck.json`（verified=true，全型号总量精确守恒）。Root 已普通Remove该已知样本，不重发原Create。真实重分配及Create／Remove／Deploy同合同、未知／不守恒／训练／人力／位置变更拒绝回归已加入；12项纯域和4项四动作整链测试通过。
