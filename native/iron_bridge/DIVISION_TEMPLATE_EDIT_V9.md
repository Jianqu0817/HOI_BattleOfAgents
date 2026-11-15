# Edit9：正常在用模板编辑实验

## Root 当前入口

- DLL：`runs/full_api_20261112/priority5_20261113/template_selector_fix/build9d/iron_division_template_edit_v9.dll`
- op：`native_division_template_edit_v9`；schema：`iron.native-template-edit.v9`
- 纯SDK：`tools/native_division_template_edit9.py`
- build：`native/iron_bridge/build-division-template-edit-v9.ps1`

9复用8正常候选pane/group修正及独立draft→Save→diff→同ID Update→Can→正常队列。只去掉实验unused/delete附加门；本国注册池、正常source editable、slot、Save、Can与真实XP门全部保留。`normal_delete_eligible`仍独立如实列出，但不再决定编辑资格。kind0营限已有列同group；kind1支援Add/Replace/Remove；不增加新列、整列group切换、第三grid直接编辑、Rename、征募操作或在用模板Delete。

原8、7及其已加载DLL/SDK均未改变。9保留原实验metadata；实机结果见末节，正式玩家链另用10。

## 正常引擎支持在用编辑及其影响

固定PE build `6ae9f874_35ea878`。

正常Update Can `1c2dd90`核目标、国家、合法grid、正常diff费用/XP、模板资格和可能的国家资源条件，没有unused/delete门。GUI Save gate与source editable仍照常调用，9没有绕过权限。

Execute `1c2d040`：

- `1c2d0b5..0bd`把command data正常赋给同一个target data。
- `1c2d203..211`正常刷新国家模板/单位相关缓存。
- `1c2d262..268`调用`74c330(country,target)`；其`74c3b0..3cb`筛primary-template等于target的单位，正常刷新并调用其虚函数。没有切换这些单位的template链接。
- `1c2d286..294`调用`1082a50`，其遍历deployment并调用正常line刷新。因此有征募line引用同模板时，也可能出现需求/训练等正常刷新。

“同ID模板更新”“关联单位需求重算”“实有装备/人力分配”是三件事。Post成功不等于已经补齐装备/人力；暂停同小时快照只证明该时点实际状态，不推断后续tick。

## 新的完整读取与精确guard

`list TAG DATE`返回全部本国模板、三grid、normal editable/delete资格、各primary/secondary引用数，以及**全部本国单位**的 `unit_handle/primary_template_handle/secondary_template_handle`（空为`0x0`）。引用目标另验正常类型/对象池身份。

新增`snapshot_guard`是可读序列化内容，不是hash：全部本国模板ID/owner/name bytes/三grid shape与definition ID，以及全部单位ID与primary/secondary链接。`catalog/build/post`末尾都必须追加这份原样token，原生重新读取并精确比较；同单位数量但链接改变、任一三grid改变均拒绝。旧COUNT/handle/日期/暂停/精确XP与slot/source-key guard仍保留。

SDK9校验完整单位数组、去重、引用计数与正常editable；6/7/8数据不满足9身份。Post quote必须绑定相同snapshot_guard。不可把8 payload直接发给9，也不可复用编辑前的guard做反向操作。

## 最短实机验收与正常回滚

只有Root可加载/RPC/保存/读进程。不要再Duplicate来验“在用”；直接选已有normal_editable=true且有单位关联的本国模板。**先保存可恢复before，再付费。**

当前Root提供的最新完整clean cache中，0x3c关联52师且有4条征募line，0x3f也有3条line。建议首验 `0x3d00000034`（saved61，5师）或`0x3e00000034`（saved62，5师），这两者当时没有deployment line。这些是该cache事实；以fresh list9和新保存为准，不把无queue当新编辑权限。

1. 加载build9d；核status9。fresh `list ITA CURRENT_DATE`保存`before9.json`，正常全保存、完整解析before，确认目标三grid和全部关联。
2. 选普通营中**删后该列仍有其他营**的最后一个营，避免为首验额外引入删除整列/第三grid影响。按真实kind0/x/y生成非副作用build：

```powershell
D:/conda/python.exe tools/native_division_template_edit9.py payload --native before9.json --country ITA --date CURRENT_DATE --template USED_HANDLE --kind 0 --x X --y Y --action remove
```

执行生成请求，存`remove_quote9.json`。核正常constructor/Save/Can/probe守恒全true。

3. quote额外返回 `army_xp_reverse_cost_raw`，由同一个正常diff函数计算**实际新draft→原composition**的价格；`reverse_quote_is_price_only=true`，不承诺未来Can或解锁不变。预留双向费用：

```python
import native_division_template_edit9 as e
budget = e.rollback_budget(before9, 'ITA', date_raw, remove_quote9)
assert budget['sufficient'], budget
```

当前19.53271XP不能作弊补充；不假定删/加各5XP或对称。预算不够就不Post这项测试。即使预算足够，真正恢复前仍须重新normal catalog/quote/Can。

4. 同remove参数加 `--post --quote remove_quote9.json`；仅Post一次。独立fresh list与正常新全保存、完整解析after。核native_effect；独立saved_effect分别检查模板/链接/XP与资源账本。
5. **不推进clock**，用此after fresh list重读新guard，在实际删后的空位做kind0 catalog。只从该normal catalog选回原definition ID/key；新build的Add quote/Save/Can均true且有真实足够XP，才Post一次恢复。
6. 再fresh list、正常全保存和完整解析，核目标composition恢复、全单位primary/secondary链接保留、两次XP各按正常quote精确扣除；XP不会退款。在用模板不得用Delete清理。

若恢复候选不再offered、Can=false或价格变得不可承受，停在该步骤并交Root当前状态和已扣费用；不绕正常门、不raw写、不加XP，也不重发超时Post。是否从before恢复由Root决定。

## SDK9的两个验收结果

`native_effect`：同ID/实际三grid draft、全部单位链接、模板inventory和精确Q15费用。

`saved_effect`：

- `accepted`：同日期、同ID模板、精确三grid、其余模板字段/其他模板、所有单位template链接、无关单位装备/人力、无关deployment、精确quote/Q15扣费。
- `equipment_ledger`：全部本国已部署师+库存，按model ID/type精确求和，逐model `exact_delta`/checks，无容差。征募属于另一个inventory，变化另列，不能悄悄并入这个scope。
- `manpower_ledger`：全部师实有人力与need按tag汇总、5个关联单位原值逐项保留；free manpower pool在当前保存证据不可得，`full_manpower_balance=unknown`、`full_manpower_balance_verified=false`。country manpower.ratio不是freepool。
- `actual_allocation_changed`与需求变化分开：实有装备/人力/库存改变才算实分配改变，只有need变化不冒充补员或返还。
- `resource_effects_verified=false`明确保留。核心accepted不变；资源数量差异不改写成全部preserved，也不阻塞正常模板命令已生效的结论。

Root交付时分别报告核心编辑、装备精确计数结果和MP未知。旧8严格守恒合同不变。

```python
assert e.native_effect(before9, after9, 'ITA', date_raw, used_handle, quote9, offered=catalog9_or_none)
result = e.saved_effect(before_cache, after_cache, 'ITA', (saved_id,52), quote9)
assert result['accepted'], result['checks']
# 资源效果单独报告；false时完整resource_changes交回owner，不能报全效果通过。
```

CLI `verify`与8同形，改用SDK9。SDK只读文件、生成payload与核验，不自行RPC/读进程/clock/保存。

## 离线证据与实际缺口

`template_selector_fix/build9d.log`：26个冻结v3 pins + 47个9 literal pins匹配固定PE；`/W4 /WX`编译；included-source host42项通过。新增pins记录Update正常同ID赋值、国家刷新、primary关联单位刷新、deployment刷新；host含normal editable但delete=false、primary与secondary均有引用时正常build/Post、完整关联保留、同count改secondary链接使guard失效。8真实100行selector回放与Add/Replace/Remove/费用/Can回归保留。

`template_selector_fix/sdk9_tests.txt`：15个纯测试通过，含完整单位/计数绑定、正常在用source允许、旧身份拒绝、quote guard、防1Q15漂移、双向预算不足、目标资源变化如实单列与无关单位变化拒绝。

## Root实机9与严格资源结果

raw60793963，0x3d00000034普通Remove mountaineers→normal Add恢复，原三grid、全部unit links与need恢复；正常各5XP，总10XP，19.54797→9.54797。before/removed/restored完整来源见 `template_selector_fix/roundtrip9_resource_ledger.json` 的生成输入，Root留在 `supply_flow_live` 与 `template9_live`。

Remove全71师+库存逐model精确总量反证：1678/70 79056→79058(+2)，1679/70 6240→6241(+1)，1682/70 1840→1841(+1)。这些checks为false，不能豁免。Add单步总量不再变化，但往返总量仍保留这些差异。

5个关联师need均6600→5600→6600；实际全军人力446043→444031→444031。1091/1095实际6600保留，1097实际6600→5600，1102实际5738→5600，1113实际6474→5600；正常Add恢复需求但不自动补回已退的装备/人力。country manpower.ratio与deployment未变，不由此推断返入freepool。

只做了一项量化来源判别：`check_raw_quantities.py`逐条核两份原HOI4txt的71师、196条单位装备amount与11条库存amount；全部整数字面量与cache精确相同，parse_save.conv直接int无scale。证据 `raw_quantity_check.json`。读取scale或丢失小数字面量不能解释+2/+1/+1；引擎内部返还/序列化解释仍未知，不扩引擎资源平台。

新 `verify-roundtrip` 独立区分 composition/links/need恢复 与 实际装备/人力未恢复，见 `roundtrip9_resource_ledger.json`；单步见 `remove9_resource_ledger.json` / `restore9_resource_ledger.json`。资源版纯测试17项通过（`sdk9_resource_tests.txt`）。9已加载DLL未改变；正常命令结果的正式玩家贯通另用10。
