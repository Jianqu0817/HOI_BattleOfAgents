# Formal10：本国正常模板编辑玩家链（含在用）

## Root使用入口

- DLL：`runs/full_api_20261112/priority5_20261113/template_selector_fix/build10a/iron_division_template_edit_v10.dll`
- op：`native_division_template_edit_v10`；schema：`iron.native-template-edit.v10`
- 玩家域：`tools/native_division_template_in_use_actions.py`
- 验收入口：`tools/native_division_template_in_use_acceptance.py`（复用既有模板/E-F runner，非新平台）
- 独立默认关闭：`native_division_template_in_use=true`
- snapshot block：`division_template_in_use_native`

正常primitive复用9已实机在用Remove→Add与8支援Add，补回正常pane/group gate；新10保留完整三grid、全部单位primary/secondary链接、精确snapshot guard、正常source/slot/Save/UpdateCan/真实XP费用。未覆盖或重编已加载9、8或旧5。旧 `division_template.support.remove` / `native_division_template_edit` 仍是原unused5合同，新域不借旧flag授权。

新动作最小参数：

| type | 玩家args |
|---|---|
| `division_template.in_use.regiment.remove` | `template_handle,x,y` |
| `division_template.in_use.regiment.add` | `template_handle,x,y,definition_id,key` |
| `division_template.in_use.support.add` | 同Add |
| `division_template.in_use.support.replace` | 同Add |
| `division_template.in_use.support.remove` | 同Remove |

营Add仍仅已有列同group；不扩整列、新列、第三grid直接编辑、招募或Rename。source normal_editable决定编辑资格，不用delete资格替代。底层完整native/save/日期/XP/槽位/guard、实际catalog与quote由软件填，玩家不填。

## 冻结查询与按需正常catalog

- `native_division_template_in_use`：完整本国模板、三grid、正常editable/delete、单位引用数；费用未知留null，按选定槽位正常quote。
- `native_division_template_in_use_units`：完整本国unit handle/primary/secondary链接，可分页。
- `native_division_template_in_use_candidates`：只返回实际请求槽位的normal catalog offered ID/key/group，带template/kind/x/y/source_key。

沿既有information query输入选择最多16个明确槽位，不批量扫描，不用静态兵种名单：

```json
{"native_division_template_in_use":true,
 "native_information_queries":{"GER":{"division_template_slots":[
   {"template_handle":"ACTUAL_HANDLE","kind":0,"x":0,"y":2}
 ]}}}
```

捕获时只在该flag启用后读取这些槽位，并把实际catalog冻结到新block；模型仍走原分页query。提交Add/Replace提案时，软件再按同snapshot guard执行一次正常catalog读取，核玩家ID/key确实offered，保存 `.catalog` 原始回执，再normal quote/build。原proposal audit重新使用该catalog journal，丢失或篡改不能通过。Remove不额外读取catalog。

## GER两phase最短实机验收

只有Root可加载、RPC、保存和clock。Root已安排GER及真实预算/未在queue的样本；当前示例不替Root选择runtime。不要改XP，不用Duplicate假装在用，不Delete该在用模板。

1. Root先正常新GER save，按同一source完整解析country_systems与logistics。输入cache必须包含GER和所有participants完整模板/单位/装备/MP/deployment，不可把仅logistics cache冒充全量。capture会自动要求country_systems；现有matching parse路径直接复用。
2. 加载上述10 DLL一次，核status为正式10、normal scope与ready。新提案文件只写实际目标，例如：

```json
{"country":"GER","type":"division_template.in_use.regiment.remove",
 "args":{"template_handle":"ACTUAL_USED_HANDLE","x":0,"y":2}}
```

3. 复用既有E/F原生玩家fixture：

```powershell
D:/conda/python.exe tools/native_division_template_in_use_acceptance.py --proposal-file REMOVE_JSON --output NEW_REMOVE_DIR --matching-save NEW_GER_SAVE --parsed-cache MATCHING_COMPLETE_CACHE --save-dir PRIVATE_SAVE_DIR --participants GER,ITA --pid CURRENT_PRIVATE_PID --step-hours 1 --execute
```

它走capture→query→minimal proposal→normal quote/build→revision→sealed request→plan→preflight→Post一次→独立同小时全保存核心effects/资源ledger→1h→同实例配置保留→最终保存/capture→原audit。费用取真实quote；返回budget不足或Can=false时不补XP。

4. 第1phase成功后，从**新的**list10和实际删后slot取得恢复catalog，不复用旧guard/quote。可用纯SDK生成只读catalog wire：

```python
import native_division_template_in_use_actions as d
_, wire = d.sdk.catalog_payload(d._legacy(fresh_list10), 'GER', current_date_raw,
                               actual_handle, 0, x, y)
# Root用d.OPERATION发送wire；SDK本身不发送。
```

从实际offered选原definition ID/key，第二份proposal用 `division_template.in_use.regiment.add`。再次同入口，独立新output，matching-save/cache绑定phase1最后保存（或Root另外正常新保存）。按新实际quote恢复，再走1h与全audit。

5. 两phase核心验收通过后，另比较原composition/links/need与恢复结果；不声称实际装备或人力自动恢复。两次XP各为正常实际扣费，不退款。某一步已Post但后处理失败，使用同入口 `--resume-postprocessing --output ORIGINAL_DIR --after-directory NEW_RECOVERY_DIR --pid CURRENT --parsed-cache ... --execute`，只补capture/audit，不重Post或重跑clock。

## 核心生效与真实资源结果必须分开

NativeTurn/兼容回执/玩家execution_summary均保留：

- 核心 `effect_verified`：同ID、实际三grid、全部unit links、其余模板/无关单位、精确Q15费用与独立全保存。
- `resource_effects_verified=false`：当前free manpower pool证据缺失，不把country manpower.ratio当freepool。
- `equipment_ledger`：全部已部署师+库存，逐model ID/type精确before/after/差值与check；不设容差，不把总量失败改叫preserved。
- `manpower_ledger`：全部师actual与need按tag，以及关联单位明细；`full_manpower_balance=unknown`。
- `actual_allocation_changed`：实有装备/人力/库存变化，不把只更新need称为实分配变化。

玩家摘要只显示最小公开args、装备非零总量差异、MP actual/need汇总和unknown，软件guard留内部。audit重新计算相同ledger并要求这些独立字段如实一致；**不以equipment checksfalse或MPunknown否定正常模板命令已经精确生效，也不豁免这些资源check**。旧5/8的严格unused守恒合同保持。

9实机已见：Remove正常5XP、Add正常5XP；composition/links/need恢复，但全71师+库存model1678/70总量+2、1679/70+1、1682/70+1；实际全军MP446043→444031，Add未补回；两份原save整数字面量逐条匹配cache，读取scale解释不成立，内部返还/序列化机制未决。详见9文档及严格ledger，不把它推广成GER必有同样差值。

## 离线交付证据

根目录 `runs/full_api_20261112/priority5_20261113/template_selector_fix/`：

- `build10a.log`：73 literal PE pins匹配固定build6ae9f874_35ea878；`/W4 /WX`；included-source host42项通过。
- `formal10_tests.txt`：4个相干整链测试，真实9fixture投影到10，含两phase normal Post各一次、两次全保存、1h配置保留、查询、默认off、按需catalog/审计复放和tamper拒绝、capture完整cache与玩家真实资源摘要。
- `scoped_shared_tests.txt`：33个scoped tests通过，覆盖新链、旧5完整链/合同、information targets、现有supply及target0相关测试、capabilities。未重写supply域或抢Root实机。
- `sdk9_resource_tests.txt`：17个纯测试，含真实Remove/Add严格ledger、非容差逐model检查、need/actual分离。

Root已在独立副本完成GER骑兵模板1c4的两个正式phase，各77项审计与1h通过；正常删营与实际catalog加回，原三grid/全部own链接恢复，实际两次各5XP。两次同小时装备逐model总量均精确守恒；Remove实际部队人力减少2000，Add只恢复需求，未即时补回实际人力，freepool仍unknown。完整证据 `runs/full_api_20261112/priority5_20261113/template10_player/live_acceptance.json`。原生Post、同小时保存与clock后配置分别核验；节目原局未改。
