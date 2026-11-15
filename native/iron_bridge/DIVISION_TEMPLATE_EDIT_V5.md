# 正式5：unused 模板正常移除支援连、同ID Update

## 已验证的正常路径

- Root Edit4 新复制品 `0x45300000034` / 保存 `(1107,52)`，实际移除 `artillery(0,1)`，普通 GUI Save、slot、Update Can 均通过。真实 quote `1000000`（本次10XP）；native XP `4735068→3735068`，保存 `47.35067→37.35067`，精确 Q15 `1551587→1223907`，费用 `327680`。
- 目标同一身份和姓名保留；正常 draft 的新支援槽为 `engineer(0,0)`。全部其他模板、所有原单位模板链接/装备/单位MP、库存、保存MP、征募及其他XP状态独立同日保存核对均通过。
- 证据：`runs/full_api_20261112/resume_20261113_night/edit4_native/{quote,post,after,native_effect,saved_effect,live_acceptance}.json`。前置正常复制见 `edit4_duplicate/live_acceptance.json`。Root已用E3正常 Delete 同1107清理，见 `edit4_cleanup/live_acceptance.json`；恢复原15模板，XP保留3735068，不退费、不改XP。
- 正式5仅晋升上述已证 ABI / metadata：`native_division_template_edit_v5`，schema `iron.native-template-edit.v5`。DLL：`resume_20261113_night/template_edit5_offline/build1/iron_division_template_edit_v5.dll`；44实际PE pins、included-sidecar host21检查通过。Root已只load一次并status/list通过，见 `next_batch_reads/edit5_{status,list}.json`。该DLL冻结，未覆盖已载Edit4/E2/E3。
- `positive_cost_quote_live_validated=true` **只表示这个Edit路径已有自然正费用样本**。费用仍逐次正常报价，不硬编码10XP；E3 Duplicate的正费用验证标记仍false，未借本次Edit改写。

## 覆盖范围明确分开

第一正式片仍是 `normally_deletable_unused_templates_first_slice`：正常可删除、无单位引用的本国 unused 模板，移除一个实际现有支援连并由引擎 compact。这个局部覆盖不是“完整编辑资格”；正常来源可编辑门、slot state、GUI Save与Update Can各自执行。原来有单位引用的3c不作测试目标。

尚未包含营编辑、Add/Replace、Rename、在用模板重组、征募或部署。底层ABI与证据详见 `DIVISION_TEMPLATE_EDIT_V4.md`，不以新模板创建或直接写持久对象代替Update。

## 独立默认关闭的玩家接口

```python
# tools/native_division_template_edit_actions.py
FLAG = 'native_division_template_edit'
BLOCK = 'division_template_edit_native'
REMOVE = 'division_template.support.remove'
# 玩家只给本次冻结实际目标及槽，不给费用或自造编制。
proposal = {'type': REMOVE, 'args': {'template_handle': actual_unused_handle, 'x': 0, 'y': 1}}
```

- frozen collection：`native_division_template_edit`，提供所有 own active slots、正常资格与独立local scope。未知费用为 `None`，按选择槽位实际quote，不当成0。
- quote → bind → build：按选中模板/实际槽位正常构造一次取得真实报价，冻结源姓名、XP、removed slot与真实draft支持列表；正式build必须再次匹配。revision/seal记录原quote和build journals。
- NativeTurn：复用E3的 `observe_templates(...,adapter=...)`、正常before/Post后同日保存、mutating epoch与private ledger。没有中间玩法变化且完整native相同时才复用preflight baseline；Post必新save/parse。每必要保存只解析一次。
- 即时effect核同一保存/原生模板身份、只发生指定support变化、所有其他目标字段与原模板、所有单位/库存/人力/征募及精确Q15扣费；不是看“支援数减少”就通过。
- clock之后追踪同一目标的姓名、owner、regiments/support与其他原模板配置，不用clock前库存/日增XP守恒伪拒正常世界变化。
- 支援编辑与E3 lifecycle共享模板/armyXP资源互斥，但flag、capability、schema和后端独立；旧E3 flag不授予Edit权限，也不要求加载Edit5。旧Edit4 SDK默认op/schema不变。

## Root 完整玩家验收入口

复用既有template acceptance runner，包括已修好的原quote+build journal收集与resume-only恢复，不另建执行器。

1. Root先E3正常新 Duplicate 一份专用unused样本，**不要复用1107**；正常新保存完整 matching cache。
2. 根据fresh Edit5 list写实际提案文件：`{country:'ITA',type:'division_template.support.remove',args:{template_handle:<本次实际新handle>,x:0,y:1}}`。坐标以实际artillery槽位为准。
3. 运行：

```powershell
python tools/native_division_template_edit_acceptance.py --pid <已核实的当前clonePID> --execute `
  --proposal-file <实际unused样本及槽位.json> --output <全新目录> `
  --participants GER,ITA --step-hours 1 `
  --matching-save <复制后新保存路径> --parsed-cache <该文件完整matching wrapper> `
  --save-dir "runs/full_api_20261112/sandbox/userdata/save games"
```

依赖：现有base bridge/control/clock/move、air/navy2、diplomacy2与Edit5。为了**正常创建/清理测试样本**才使用已有E3；Edit5 capture/执行本身不增加E3、army1或management模块前提。

4. `live_acceptance.json` 应包含完整即时effect、actual updated handle、clock留存和两审计。测试复制品之后由Root E3正常删除，已花XP不退回。
5. 已完成 `native_result.json` 但后处理失败，仅运行：

```powershell
python tools/native_division_template_edit_acceptance.py --pid <同一已核process-lifetime> --execute `
  --resume-postprocessing --output <原目录> --after-directory after_recovered `
  --parsed-cache <既有最终save对应完整wrapper>
```

此路径只补capture/双审计，不重放Post或clock；未知副作用保留原request/journals，按现有执行恢复处理。

## 本地验证

- 原生44 pins与21 host检查通过；这是ABI/参数/资格/内存宿主证据，不冒充正式5实局玩家链。
- `test_native*.py`：501项，499通过／2既有环境条件skip，6.144秒（显式使用现有CI politics-v2 host）。日志 `resume_20261113_night/edit5_native_suite.txt`。
- 新旧template玩家链：8项全部通过，4.412秒；其中Edit5专项3项覆盖独立capture免E3/management依赖、实际10XP fixture、quote/build/revision/seal/Post、复用两份正常同日save、完整效果、clock与一次Post，以及原quote/build审计重建和篡改拒绝。日志 `edit5_template_player_suites.txt`。
- actual fixture `tools/fixtures/native_division_template_edit_v5.json` 来自Root真实Edit4 before/after native与独立保存，仅metadata投影到正式5；其中保存了真实10XP与全部单位/库存/MP ledger。远端CI未运行。
- Root 正式5完整实局玩家链已通过：`resume_20261113_night/edit5_player/live_acceptance.json` 为 `accepted=true`，76项审计全部通过。实际新样本1108 / `0x45400000034`，正常同ID移支援、真实正10XP、全同日保存/Q15守恒、1小时clock和两审计均已完成；不复用已删1107。后续E3正常删除清理不退已花XP。
