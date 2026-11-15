# 实验 Edit4：独立 draft 移除支援连 → 正常 Update 同一模板

## Root 可直接消费的窄闭环

- DLL：`runs/full_api_20261112/resume_20261113_night/template_edit4_offline/build3/iron_division_template_edit_v4.dll`。
- operation：`native_division_template_edit_v4`，schema：`iron.native-template-edit.v4`。
- build：`native/iron_bridge/build-division-template-edit-v4.ps1 -OutputDirectory <全新目录>`；已加载的 E2/E3 DLL 与源码未改。本 DLL 只注册 Edit4，不另注册旧 operation。
- 纯 SDK / 文件 consumer：`tools/native_division_template_edit.py`；不访问进程、RPC、切国、保存或时钟。
- 第一片仅支持**移除一个现有支援连并正常重排**。暂限本模块声明的 `normally_deletable_unused_templates_first_slice`：正常可删且没有原单位引用的模板；这是为了先用独立复制品验证的局部覆盖范围，不是引擎 Save 的额外资格。`normal_editable`、slot state、GUI Save、Update Can 仍各走正常引擎门。

不要修改原步兵 `0x3c00000034`。Root 可先用已实证 E3 正常 Duplicate 得到本次新的 unused 模板；在新进程 fresh inventory 中选择该实际新ID，再使用 Edit4。原已有未使用模板也不拿作有损样本。

### 请求格式

```text
status
list TAG FRESH_DATE_RAW
build_remove_support TAG DATE TEMPLATE_COUNT HANDLE EXACT_CURRENT_XP_RAW X Y EXPECTED_DEFINITION_KEY
post_remove_support TAG DATE TEMPLATE_COUNT HANDLE EXACT_CURRENT_XP_RAW X Y EXPECTED_DEFINITION_KEY EXACT_NATIVE_XP_QUOTE
```

`list` 返回每个本国模板的真实 `regiments`、`support` active slots `{x,y,definition_id,key}`，并分开返回正常可编辑门、正常可删除门、两条单位引用计数和局部 scope。空 cell 是已知空；未能确认的定义/marker 不按空处理。模板中文名称不是参数限制对象，保留引擎现有姓名，不执行 Rename。

SDK 的 wire consumer 会从已确认 native 槽位提取 key，不能自行填一个相近单位名：

```powershell
python tools/native_division_template_edit.py payload --native <fresh_edit4_list.json> `
  --country ITA --date <fresh_raw> --template <本次新复制品handle> --x 0 --y 1

python tools/native_division_template_edit.py payload --native <同一冻结list.json> `
  --country ITA --date <fresh_raw> --template <本次新复制品handle> --x 0 --y 1 `
  --post --quote <实际build回执.json>
```

两条命令只打印 `{operation,payload,sent:false}`。Root 使用已有 NativeGame 和持久 request ID 发送；未知结果先按原 request ID 对账，不重新 Post。

### 实际验收顺序

1. Root 核新 clone 身份、暂停/日期，E3 正常复制一份普通步兵模板。只使用这次新ID，不使用历史1104/1105。
2. 正常保存这份复制后的状态并生成完整 `country_systems+logistics` matching parsed cache，作为 Edit 的 before。旧15模板同日期 cache 缺少新复制品，不能复用为 Edit baseline。
3. `list` 取得新模板的真实支援槽位；常规步兵若仍有 engineer / artillery，则选择实际 artillery 槽（通常 `x=0,y=1`，以实际 list 为准）。
4. `build_remove_support` 必须返回 `normal_constructor_verified=true`、`normal_save_gate=true`、`normal_slot_state=0`、`probe_snapshot_unchanged=true`、`can_execute=true`。保存真实 `army_xp_cost_raw`，即使不是10XP或不是正数也不替它改值。
5. Root 只 Post 一次，携带同一源/槽/当前XP和真实 quote；已发请求不因 effect=false 重发。命令始终返回 `effect_verified=false`，不能把队列接受当独立结果。
6. 独立 Edit4 list 必须仍是**同一目标 handle**、同样模板数、同样姓名/owner/所有原单位引用，只有目标支援槽位变为回执的实际 `draft_support`；XP 以 Q15 精确核费用。
7. 推进前正常保存并完整解析 after。运行：

```powershell
python tools/native_division_template_edit.py verify `
  --before-cache <Edit前完整wrapper.json> --after-cache <Edit后完整wrapper.json> `
  --quote <Edit实际build回执.json> --country ITA --saved-id <本次目标保存id>
```

固定 build 的引用 `(high32=id,low32=type)` 与保存身份精确绑定，type52；这里绑定已实际存在的目标，不预测新ID。SDK 核同一保存身份、真实 draft support 坐标、其他所有目标字段、全部原模板、全部单位模板链接/装备/单位人力、库存、保存MP状态、征募、其他XP和精确实际扣费。

8. 对这个 unused 测试复制品，Root 可沿 E3 正常 Delete 清理。**已花 XP 不退还**，不改回XP，也不把原template重置冒充正常恢复。后续 Add/Replace 尚未就绪，不能靠本工具逆写原对象。

## 正常 GUI → model → command 的固定 Windows 证据

离线证据：`runs/full_api_20261112/resume_20261113_night/template_edit4_offline/windows_abi_evidence.txt`。复用本仓库冻结 v3 的 own pool / country / handle / XP reader 与正常独立 designer model；本地 HLT 的 template-edit 只用于机制对照，不使用其 macOS offsets 或 GUI 输入。

| 环节 | 实际 Windows 路径 |
|---|---|
| 工作副本 | 已证 `0x172ac10` model ctor → `0x1730320` 正常选择 own source；核 mode=2 / owner / target 和独立 data pointer。完成后 `0x172ae00` 原 dtor |
| 支援 slot 门 | `0x172c5f0(model,pos,kind=1)`；本次必须是正常 active slot state0，不自行构造空槽 |
| GUI 移除回调 | `0x1804720` 收到空 definition 且 kind1时调用 `0x172f680(model,pos)`；后者调用引擎 `0x1043fd0` 正常移除并 compact，再 `0xbf7580` 重算模板、`0x172d4f0` 重算 model stats |
| 定义身份 | CSubUnitDefinition vtable `0x2807710`；copy ctor `0x3e75bf..0x3e75e8` 证明 marker `+0x10`、key string `+0x18`、definition ID `+8`。未按 macOS 字段猜写 |
| GUI Save 总门 | `0x172aed0` 先调用 `0x172dd50(model,nullptr)`，通过才进 `0x172eff0`。该门涵盖真实变化、合法名称、模板重名、组成非空与形状等正常条件 |
| 同既有模板 Save | `0x172eff0` mode2 明确选 **CUpdateDivisionTemplateCommand**，不是 Duplicate 的 Create。正常 Update ctor `0x1c2bc60`，size `0x288`、vtable `0x2a26e38`、data `+0x28`、原目标引用 `+0x270`、own tag `+0x278`、quoted param `+0x280` |
| 真实报价 | `0x172cb90(out,old_data,new_data,own_tag)`；命令副本构造后再次针对 command data 独立核报价；不使用“每支援固定10XP”的本地常数 |
| 正常 Can | Update Can `0x1c2dd90` 再算同一真实差价，并从 XP 对象 `+0x10` 经 `0x2572db0` 核可负担性，另核正式单位类型/门 |
| Update Exec | `0x1c2d040` 自行重算差价，`0xbf18e0(target+0x18,command+0x28)` 正常更新原模板；按 E3 相同负价格→Q15→`0x13362b0` 扣实际XP。还会正常刷新相关军队/征募系统，不由桥手写持久对象 |
| 分派与释放 | 构造只在临时 model / 新命令对象上运行；build 由 Update原析构 `0x138c690` 释放。Post 使用既有正常 queue `0xb8e400→0x22c4250`，不直接调用 Exec |

运行时沿既定完整 EXE identity gate，26个复用 pin +18个新增 literal witnesses 共44个匹配。新DLL只改实验 edit4覆盖，不改已载 E2/E3，也没有 console/effect、持久数据池写入或 live UI 操作。

## 已验证与下一决定点

- 离线实际 PE44 pins通过；included-sidecar host21项通过。host 经真实函数签名测试正常独立draft、实际10XP的模拟扣费、同ID Update、非变更build、错误槽/key/XP/费用/Can/GUI Save/锁/身份/PE与known-empty/unknown负例；不把它当自然实局证据。
- 纯 SDK8项通过：真实正报价参数、同ID/中文名保持、实际 draft compact坐标、全部单位/库存/MP/征募/其他模板守恒、1Q15损失和0费用伪解释拒绝。
- Root 已实际完成正常新复制品1107→本Edit4同ID移artillery→独立全部同日守恒→正常E3 Delete清理，真实支出10XP且不退款。证据与正式5接线见 `DIVISION_TEMPLATE_EDIT_V5.md`。Edit4已载冻结，旧SDK入口/record条件不变。
- 后续在这一正常 model 路线上扩营的 remove 与定义选择器的 Add/Replace；normal Add/Replace 方法已在本地 PE 有候选，但实际 offered/unlock/组/slot 资格尚未完整还原，暂不发布为可用。不止于 Rename，也不在第一条闭环消费前再开一套未消费 ABI。
