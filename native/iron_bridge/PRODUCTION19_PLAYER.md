# 活跃舰线19：冻结读数到完整玩家执行

独立 `native_production_active_naval: true`（默认false），同时开启`enable_management_actions`。旧8和17的flag/后端/active0范围不变。复用management extra_modules，不改变其他领域默认flag。

需要已加载ready的19 build2及原有`research_focus_v2`、`production_v1`、`politics_v2`三管理模块，另沿现有capture/turn要求使用核心模块。缺模块保留失败，不跳过或降级。

## 玩家只提目标，冻结读数补全部guard

```json
{"type":"production.naval.active.model","args":{"line_handle":"0x3b500000039","target_variant_handle":"0x6b200000046"}}
{"type":"production.naval.active.remove","args":{"line_handle":"0x3b500000039"}}
```

每国一批最多一个production动作。query `native_active_naval_work`返回完整本国type57行/真实work/cost/speed/crew/assignment，`native_active_naval_models`返回本国完整naval型号，可分页并附matching-save型号名称。短摘要预览3行。未知字段不伪装none。

bind只接受active>0/no-MIO/非负work，精确绑定date、priority、真实requested（含1）、actual active、旧型号、produced/cost/reserved。零work可Set/Remove。跨definition资格由正常native build裁决，不把两种同definition型号说成必定清零。非空MIO、same-definition retention、refit写仍未开放。

提议→normal build→revision/seal→NativeTurn再次baseline→Post→完整即时queue/work/PP比较→同实例clock→save/capture→proposal及native两份journal重建审计。即时facts记录真实`active_naval_impact`，未知退款/actual free-MP保持unknown。matching-save逐条精确核完整naval inventory与raw produced/cost/requested/active/reserved；cached speed差异单列保留，仅作信息，不作资格门。clock后的work可正常增长，不再要求仍为0。

## Root专用两phase，无模型费

入口`tools/native_production_active_naval_acceptance.py`，不带`--execute`只预览。调用`run_active_naval_lifecycle(game, output, tags, line_handle, target_variant, matching_save, save_dir, matching_parsed_save=wrapper, player='ITA', step_hours=1)`。它只消费已准备的独立line：Set→Remove同实例，各1h/save/两审计；不Add、不改donor、不强迫等日更。每phase fresh capture冻结guard，沿前phase输出save/cache继续，不二次解析旧save。

本批3b5样本已经完成并正常删除，不能再执行旧setup。以下是参数形状示例；新验收先准备新的可用line与匹配保存，再从`continuous_20261113/active19_player_setup/setup_acceptance.json`的`matching_save`、`parsed_cache`字段读取，不硬编码日期guard：

```powershell
$setup = Get-Content runs/full_api_20261112/continuous_20261113/active19_player_setup/setup_acceptance.json -Raw | ConvertFrom-Json
python tools/native_production_active_naval_acceptance.py --pid <fresh-verified-pid> --output <new-output> --matching-save $setup.matching_save --parsed-cache $setup.parsed_cache --save-dir (Split-Path $setup.matching_save) --line-handle $setup.line_handle --target-variant $setup.target_variant_handle --participants GER,ITA --player ITA --step-hours 1 --execute
```

输出`1/`、`2/`及总`live_acceptance.json`。失败不重发，不开下一phase；已有输出不可重用。执行已完成而capture/projection/audit失败时，可用`native_production_acceptance.finish_fixture_postprocessing`只恢复后处理，读取原plan自动选19，绝不重放Post/clock。Root最后正常恢复原convoy0x82请求6→7并独立核active7。

实际玩家全链已完成：`continuous_20261113/active19_player_after_cache_classification/live_acceptance.json`，同一3b5 active1/work0→正常跨definition Set→Remove0，两phase各fresh query/build/revision/seal、完整效果、1h/save和两审计通过，provider_calls=0。`cleanup/live_acceptance.json`确认最后通过原v1恢复旧convoy requested/active均为7，新增line已消失，原两条活跃舰线没有被换型或删除。正work损失另由同候选`production_active19/{live_acceptance,same_date_save_checks}.json`证明323007/100000真实被清零；正常推进与已投入损失不回滚，actual free-MP pool变化仍unknown。

## 离线验收

`test_production_active_naval_execution.py`覆盖两动作完整提议/revision/seal/clock/save/双审计、手工入口、精确active/request/work/crew stale无Post、unknown Post不重试/不clock、非本行与PP变化/partial效果拒绝、同实例after-clock与默认off隔离、两phase cache链接。原8/17 execution和acceptance回归同时保留。CI已登记；没有新native ABI或DLL重建。


### matching-save与速度缓存

Root首轮玩家capture在无Post/clock的同日正常GER→ITA切国后，GER六行全字段相等，ITA三行只有+30 cached speed改变：82为1938045→1938030、83为3230075→3230050、3b5为323007→323005。完整inventory和produced/cost/crew/requested/active逐字段完全相等。19正常命令guard不含speed；save检查保留该缓存精确save/native/delta及matches，作为informational而非资格门。真实已投入produced、cost、crew、request、active和inventory仍严格相等，1raw进度差也拒绝，不设容差。不将缓存刷新说成实际工业消耗或进度丢失。
