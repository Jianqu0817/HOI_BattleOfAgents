# Edit6：正常候选选择、Add/Replace 与营移除

## 当前可供 Root 实机消费

新 op `native_division_template_edit_v6`，schema `iron.native-template-edit.v6`。
独立 DLL：
`runs/full_api_20261112/resume_20261113_night/template_edit6_offline/build3/iron_division_template_edit_v6.dll`。

这是待实局验证的实验 slice（status `experimental=true, live_validated=false`），不是正式5的替换。E2/E3/Edit4/Edit5 的源码、DLL、入口和默认调用约定未改变。
不依赖任何新 shared flag，不改 shared 链。只需既有 bridge 与本 DLL；构建或生成 payload 不会加载它。

覆盖：
- 支援连 Add、Replace、Remove。
- 营 Remove；营 Add/Replace 限现有列的同一 group。
- 普通现有模板 Update、实际 XP quote、GUI Save gate、Update Can、正常队列。
- 与前一片相同，仅允许正常可删、无主/次单位引用的本国模板。这是模块局部覆盖，**不是引擎编辑资格**。
- 不支持新营列、切换整列 group、第三 grid 的直接编辑、Rename、Recruit 或已引用模板修改。

Root 应先 E3 正常 Duplicate 生成全新专用 unused 样本，正常保存并完整解析；不要重用已删1107/1108，也不要在原3c或已有旧 unused 原件上做测试。费用按每次实际 quote，不假定10、0、可退款或足够预算。

## Root 的调用次序

所有真实 RPC、加载、Post、读取、保存仅由 Root 执行；以下 SDK 自身只读文件、打印 payload。

1. 新 DLL 只加载一次；请求 `status` 与 `list ITA CURRENT_DATE`，留原始结果为 `before.json`。
2. 正常 E3 新 Duplicate 的 full matching before save/cache 必须包含新 handle；再次 fresh list 并绑定新 handle 和确切槽位。
3. 读取选定槽位的 normal catalog。例如 support kind1 的第一个已知空位（x/y 要从实际行确定）：

```powershell
python tools/native_division_template_edit6.py catalog --native before.json --country ITA --date CURRENT_DATE --template NEW_HANDLE --kind 1 --x 0 --y NEXT_Y
```

把生成的 `operation,payload` 交既有 RPC，保存原始返回为 `catalog.json`。此 probe 不创建 command，不 Post，不花 XP。`offered=[]` 是已知空候选；`ok=false` 是 selector 未能取得或资格拒绝，不能混成空。

4. 从该 catalog 的实际 offered 行选 **完整 definition_id/key/group_id**，不是查静态数据库得到的 key：

```powershell
python tools/native_division_template_edit6.py payload --native before.json --country ITA --date CURRENT_DATE --template NEW_HANDLE --kind 1 --x 0 --y NEXT_Y --action add --catalog catalog.json --definition-id OFFERED_ID --key OFFERED_KEY
```

RPC 执行该 `build`，保存 `quote.json`。核 `normal_constructor_verified`、`normal_save_gate`、`probe_snapshot_unchanged`、`can_execute` 均 true；报价允许正常非零，`can_execute=false` 时停止该副作用，换便宜合法候选或交 Root 决定。

5. 同一文件与参数追加 `--post --quote quote.json` 生成带精确费用 guard 的 Post。**只发一次**，副作用超时先独立 fresh list/readback，不重发。
6. 即时同小时 fresh list 保存 `after.json`，并正常新保存、完整解析 after cache。纯 SDK：

```python
import native_division_template_edit6 as e
assert e.native_effect(before, after, 'ITA', date_raw, new_handle, quote, offered=catalog)
result = e.saved_effect(before_cache, after_cache, 'ITA', (new_saved_id,52), quote)
assert result['accepted'], result['checks']
```

文件验证：
```powershell
python tools/native_division_template_edit6.py verify --before-cache before_private.json --after-cache after_private.json --quote quote.json --country ITA --saved-id NEW_SAVED_ID
```

Replace 同样使用实际 occupied source 的 catalog，`--action replace`；不能把 Add 的空槽 catalog 用到 Replace。
营 Remove 使用 kind0、实际 active x/y，`--action remove`，不需要 catalog/definition；正常 setter 有机会 compact，quote 返回三份完整真实 draft cells，不复用旧坐标猜结果。每个后续动作都重新 list/catalog/quote 和前后保存；历史同日期 cache 不能代表新对象 epoch。

结束后 Root 仅用 E3 正常 Delete **这个新 ID**；正常编辑已扣 XP 不会随删除退款。

## wire 格式与强绑定

```text
status
list TAG DATE
catalog TAG DATE COUNT HANDLE XP KIND X Y SOURCE_KEY
build TAG DATE COUNT HANDLE XP KIND X Y SOURCE_KEY ACTION DEF_ID DEF_KEY
post  TAG DATE COUNT HANDLE XP KIND X Y SOURCE_KEY ACTION DEF_ID DEF_KEY EXACT_QUOTE
```

`KIND=0` 营，`1` 支援；ACTION=`add|replace|remove`。
`SOURCE_KEY=-` 只表示已经独立列出、正常 slot gate 接受的空位；不是任意 missing 数据。
Remove 的目标固定 `0 -`；Add/Replace 必须目标实际 definition ID/key 双匹配。
list 保留中文模板原名，定义 key 的 wire token 检查不施加到模板名称。

quote 中 `edit` 精确绑定 kind/x/y/source_key/action/definition_id/key，`draft_regiments/support/regimental_support` 返回实际三 grid。每次 Post 重建独立 draft、重新 normal selector 与 quote，再验源 count/handle/XP、同 ID ctor、normal Save/Can 和 probe 守恒。

## 正常 GUI ABI 证据

固定 Windows EXE build label `6ae9f874_35ea878`；使用现有 v3 的自身 identity gate 与26个 literal PE witnesses，新 slice 再加32个 literal witnesses（共58）。不把文件名 checksum 标签当 OptionalHeader checksum。

- 普通选择窗 `1cbe4e0`：`1cbe72e` 取 played country 的 technology-status（country+f70），其 `+20` pointer、`+2c` count 为真实候选数组。不是所有静态定义数据库。
- `1cbe7bc` 对每个候选调用 `bf5340(draft,definition,&tag,kind,&packed_pos,old_definition)`；此函数先验 definition+5bf 与 country-specific unlock `10a28c0`，support 模式再验5c1、不可同定义替换、模板类型5c3/5c4和整份 draft 的 support 互斥（`bf5840`）。本 slice直接调用该正常 predicate，不仿造解锁规则。
- 同窗 `1cbe7c9..7f9` 再验 normal/alternate 模板5c4/5c3 与5a4 group。
- 营 group chooser `1cbe990` 在 `1cbebf0..1cbec63` 使用同一 country 数组、模板类型 flags、5bf、10a28c0、5a4 group 与5a8 category mask `0x408000003c`，排除正常特殊group2f9c。本 slice只选择已有列同组，未声称恢复整列 group 切换语义。
- 空定义使用普通 `bf1d50()` sentinel；不造 CSubUnitDefinition。
- GUI click dispatcher `1804720`：support active→`172fb70`，regiment active→`172fa00(...,1)`，inactive→`172f680`/`172f640`。仅配置独立 model 的 workcopy，不直接写持久 grid。
- 营 normal remove `172f640`→`bf7cd0`→normal CGrid remove；最后一个营时会删除对应 regimental-support 列。以源 multiset 单点变化和实际三 grid 序列验证，不猜新坐标。
- 第三 grid getter `6664a0` 返回 data+88；serializer `226498..2264d4` 使用该 getter并写 `regimental_support` 字段。完整保存比较保留该字段与其余所有源 fields。
- Model ctor/select `172ac10/1730320`、Save `172dd50`、总 diff price `172cb90`、Update ctor/Can/normal队列与上一片一致；Create、effects、raw persistent writes 均未调用。

## 效果与精确 XP

同日保存要求同一个 saved `(id,type52)` 保留，仅三 grid 的实际报价 draft 改变；其它所有源字段、其它模板、所有单位模板链接/装备/MP、库存、保存 MP、征募、其它 XP 字段完整不变。

Native UI raw 与 save 字面原值都保留。分别 `round(Decimal(raw)*32768/100000)` 与 `round(Decimal(savedXP)*32768)` 恢复同一 Q15；扣费按正常 quote 的 toward-zero 转换 `quote_raw*32768//100000`，不接受1 Q15漂移、不使用±4 raw容差。未在本片运行 clock 或 shared 审计；已有 Edit5 正式76审计的实证不转移成 Edit6 的 live claim。

## 离线验证

- `build3.log`：新 DLL `/W4 /WX` 编译、58 literal pins与 included-sidecar host35场景通过。
- Host 正例含普通 Support Add/Replace/Remove 的独立 draft、真实 Update ctor、报价、Post、独立 list 与费用；营同组 setter与营remove build也覆盖。
- Host 负例含正常 selector unlock=false、静态存在但不 offered、互斥重复 support、group不匹配、模板类型flag、country selector unknown、非法slot、GUI Save=false、Can=false/XP不足、费用变化、源模板/单位引用、对象池/日期/暂停与PE错误。
- `sdk_tests.txt`：44个模板纯测试全过；新9个覆盖 catalog身份、普通资格、引用模板拒绝、source/target/quote、实际旧10XP保存数据投影、Add/Replace、营compact、1Q15漂移及库存/MP守恒。旧实际证据的metadata投影是纯测试fixture，**不是 Edit6 实局证据**。

构建：`native/iron_bridge/build-division-template-edit-v6.ps1`，默认拒绝覆盖已有 DLL。
新纯SDK：`tools/native_division_template_edit6.py`。本片未改 shared flag、pipeline、CI、主状态或旧入口。
