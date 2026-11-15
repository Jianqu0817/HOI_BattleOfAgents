# 常规资源贸易：读模型与正常命令路线取证

**当前结果：v3 的既有手动coal合同16→8→16已由Root实机验收；formal4将“既有合同正数量调整”独立开放，见[正式接口与共享接线规格](RESOURCE_TRADE_V4.md)。** v1保留inspect/quote/build-only；v2加正常候选定位；v3继续保持实验身份，包含尚未实机验收的新建／归零。formal4沿用已验的fresh正常gate→native max/quote/budget→正常命令路径，不限制样本国家／卖方／资源，其他资源覆盖明确未验。恢复只指经济量及受检native字段，正常重建的合同ID与recalc元数据会变化。下文保留v1–v3取证与历史验收接续记录。

## 可用产物

- 纯函数读模型：`tools/resource_trade_read_model.py`。
- 回归测试：`tools/test_resource_trade_read_model.py`。
- 精简本国样本：`tools/fixtures/resource_trade_19391206_own.json`，取自 `runs/full_api_20261112/sandbox/userdata/save games/IRON_access_v3_accepted_rejected.hoi4`，只保留 GER、ITA 自身贸易字段和用于对照的两笔合同。
- 当前输出：`runs/full_api_20261112/resource_trade/read_model.json`。

模型只返回请求国家自己的出口合同、已提供卖方记录中 `receiver` 指向请求国家的进口合同，以及请求国家 `resources.imported` 等原始总量。传入数据缺少其他出口国时，`incoming_contracts` 明确标为部分覆盖；不会把未匹配总量编成来源，也不会返回与请求国家无关的第三国合同。输出中的 `request`、`delivered`、`required_cic`、`lended_cic` 与 convoy 结构保留原值，不把未经确认的字段解释成工厂数或日产量。

## 本国存档里实际能读到什么

样本日期是 `1939.12.6.21`。解析器仅取 `GER`、`ITA` 两个国家块；下表是这两个国家自身的 `resources` 字段，不是全世界经济快照。

| 合同方向（由记录所属国家与 `receiver` 观察） | `resource` | `request` | `delivered` | `required_cic` / `lended_cic` | Convoy 字段 | 本国导入总量对照 |
|---|---|---:|---:|---:|---|---|
| GER → ITA | `coal` | 0 | 16 | 2 / 2 | 无该字段 | ITA `imported.coal` = 16 |
| ITA → D01 | `aluminium` | 2 | 8 | 1 / 1 | `{convoys: 2, total: 2}` | D01 不在本次本国观察范围 |

`receiver` 是样本中最直接的对端字段；同两条记录的 `country` 也分别是 ITA、D01，但读模型同时保留两个原始字段，不让 `country` 覆盖与它冲突的 `receiver`。合同放在卖方的 `countries.<卖方>.resources.export` 下，因此 GER 的样本出口行可以与 ITA 本国 `resources.imported` 的煤炭总数对上。GER 本国 `imported.oil = 10`，但本次没有读取向 GER 出口的第三国记录，无法还原油的出口国和单笔合同；ITA 的 tungsten 与 chromium 总进口也未由两国样本中的合同完整解释。

## 字段语义与可报告程度

| 字段／来源 | 目前结论 | 单位或限制 |
|---|---|---|
| 外层国家 + `receiver` | 出口记录所属国家到接收国；样本里的 GER→ITA 合同与 ITA 本国煤炭进口总量吻合 | 合同清单完整度受已解析国家范围限制 |
| `resource` | 存档中的资源键，如 `coal`、`aluminium` | 当前投影不做本地化或资源 enum 映射 |
| `delivered` | GUI 字符串把对应值作为“运抵”数量；进口提示区分“要求得到”和“目前收到”，因此此字段可作为存档报告的已运抵原值 | 资源单位由 GUI 明确；存档字段的周期／日产量基准尚未由构造器或运行时读回确认，不换算 |
| `required_cic`、`lended_cic` | 与 GUI 的民用工厂成本字段相吻合；样本 16 单位煤对应 2/2，8 单位铝对应 1/1 | 样本关系不能证明字段相等于买方请求工厂数，也不能替代实际报价；资源交易成本有“每厂资源额外修正”，不要把 8 单位硬编码为所有场景的公式 |
| `request` | 存档字段保留为原始值 | GER→ITA 记录为 0 而 `delivered` 为 16；不能把它当请求工厂数，也尚未确证它等于哪个 GUI 量 |
| `convoys_subscriber` | 存档给出原结构，例如 `{convoys:2,total:2}` | GUI 分别展示可用／需求运输船，海运不足会降低运抵；还未证明结构中的两个字段与 GUI 计数一一对应 |
| `efficiency`、`efficiency_due_to_lost_convoys` | 保留合同效率和因损失运输船而变更的原始字段 | 不从字段名单独推导线路效率或交付公式 |
| 本国 `resources.imported` | 可读到本国按资源汇总的原值，如 ITA coal 16、GER oil 10 | 不含逐合同出口国身份；没有字段时记未知而不是 0 |

**界面层已确证的正常贸易条件。** 本机简体中文本地化 `localisation/simp_chinese/trade_l_simp_chinese.yml` 中，`TRADEOFFER_FACTORIES_DESC_LABEL` 区分购买资源数量与投入民用工厂；`TRADE_RESET` 说明滑块到 0 取消合同；`TRADE_MAX_EXPORT_DETAILS_CIC_LIMIT` 说明可进口量受可提供民用工厂限制。`TRADE_IS_ENEMY`、`TRADE_IS_LOW_INFLUANCE`、`TRADE_NO_RESOURCE`、`TRADE_CANT_REACH` 分别描述交战、贸易影响力、对方未出口、无可用路线的拒绝原因；`TRADEOFFER_FREE_CONVOY_DESC_LABEL` 和 convoy penalty 文案说明海上运输船余量及挪用其他路线造成的效率损失。`IMPORTING_REQUEST_NO_INFLUENCE`、`IMPORTING_REQUEST_NO_CONVOYS`、`IMPORTING_REQUEST_NO_RESOURCES` 表示报价数量与实际运抵数量可以不同。`localisation/simp_chinese/modifiers_l_simp_chinese.yml` 另有 `MODIFIER_RESOURCE_TRADE_COST_BONUS_PER_FACTORY`（每座工厂交易额外资源）修正名；样本里的 8 单位／厂不能当成所有当前报价的固定公式。

GUI 定义 `interface/countrytradeview.gui` 有 `countrytradeview`、`tradeoffer_window` 和 `buy_slider`（最小值 0）；这些资源可以确认正常界面路径和交互形状，**不是**可执行命令回调证据。

## Windows PE 线索与具体卡点

离线检查目标是用户指定的 `F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe`，build `6ae9f874_35ea878`（SHA 由任务基线提供）。`tools/native_pe_inspect.py` 没有连接游戏进程。

| 线索 | RVA | 已确认到哪一步 |
|---|---:|---|
| RTTI `CCreateTradeCommand` | 名称 `0x3327ea0`；vtable `0x2a5f388` | 命令类身份存在 |
| RTTI `CCountryTradeView` | 名称 `0x33266f8` | 本国贸易视图类型存在 |
| RTTI `CTradeOfferWindow` | 名称 `0x337c5f0` | 正常报价窗口类型存在 |
| 命令类构造器状代码 | `0x16d9eb4` | 真实入口是 `0x16d9eb0`，前四字节初始化 +8。字段方向由下文正常 GUI 回调恢复 |
| 命令类复制／初始化代码 | `0x16da0d0`、`0x16da5a0` | 分配 `0x40` 字节并复制／初始化同一命令对象；没有给出报价参数语义 |

本轮升级消费上述证据后，只深入正常报价窗口提交、正常本国贸易列表、现有本国进口合同三个入口。以下离线反汇编保存在 `runs/full_api_20261112/resource_trade/`；没有访问游戏进程。

### 正常提交与归零的 ABI 已恢复

- `CTradeOfferWindow` 主 vtable `0x2ad8cd8`，构造器 `0x1d441e0`，报价窗口指针保存在 `CCountryTradeView+0x22e0`。`0x1d45ed0` 把 `send_button` 绑定到窗口 `+0xba0` 事件对象；构造器为其绑定 `0x1d453b0` 回调。
- `0x1d454f1..0x1d4551c` 从窗口 `+0x1178` 取滑块整数，从本国选中资源 getter `0x1695c00` 取 `Resource*`，从窗口 `+0x1170` 出口国对象的 `+8` 取 Tag，从当前本国 GameState `+0x520`（否则 `+0x524`）取买方 Tag，调用真正构造器 `0x16d9eb0`。
- Win64 签名：`Ctor(void* cmd, const int* buyer, const int* exporter, Resource* resource, int requested_resource_quantity)`；`cmd` 大小 `0x40`；字段 `+0x28=buyer`、`+0x2c=exporter`、`+0x30=resource`、`+0x38=quantity`。不可把 quantity 当 CIC。
- 正常 Execute `0x16da8a0` 传 `exporter,buyer,resource,quantity` 给 `0xd15640`。该函数按资源和买方查出口国现有合同；quantity `<=0` 时 `0xd15825..0xd1582b` 调删除 `0xd1b3c0`；正值时删除旧合同后以 quantity×100000 新建。取消不是另一个 effect。
- `CanExecute 0x16dabf0` 仅校验两国有效及 `resource+0x10` 开启，不包含完整正常 UI 资格。实验结果称其 `engine_structural_can_execute`，不称 eligible。

### 本国合同发现与报价

本国 `Country+0x11f8` 是资源管理器。本国进口向量为 manager `+0x740`、数量 `+0x74c`。`0xd10330` 正常查找函数按 `contract+0x80 → route+0x20` 的出口国与 `contract+0x90` 的 Resource 指针匹配，实验逐行用此函数核对返回的同一个合同。对象内 `+0x98/+0xe0/+0xe4` 只分别返回 `contract_98_raw/contract_e0_raw/contract_e4_raw`，没有冒充存档字段的已证明映射。

GUI `factories_description` 的 `0x1d46b52..0x1d46bae` 使用：

```text
Quote(out_fixed, Resource*, buyer_TagWithResolvedIndex*, exporter_TagWithResolvedIndex*, quantity * 100000)
RVA 0xd07480; TagWithResolvedIndex = { native_tag_value:int, resolved_index:int }
resolved_index = 0xc08790(&native_tag_value)
GUI factory cost = fixed / 100000 + (fixed % 100000 > 0)
```

此函数调用 `0xd06ff0` 处理资源基本比率、外交关系和修正，不能替换为 quantity / 8。实验返回原生报价原值、固定点刻度及 GUI 同款向上取整 CIC；运输船费用仍为 null。quantity 上限 922337203，避免原生报价两次乘 100000 的有符号 64 位溢出。quote 不表示资源会全量运抵。

### 新建候选与资格还缺哪一步

正常列表 `0x1697d20` 遍历 `CCountryTradeView+0x22a8` 的行对象（count `+0x22b4`），每行 `+0x5b0` 是出口国。选中资源在 view `+0x22d8`。它先调用正常行刷新 `0x1d4c970`，再用 `0x1d4c720` 判定可操作，后者核对路线、已有合同、战争 `0x748400`、贸易影响力 `0x734340` 以及外交管理器中的限制。自动进口开关另外在 `0x16965df` 拦截。

正常持有者已从构造链恢复：`image+0x33ddb10 → CInGameIdler → +0x6b8 holder → +0x140 CCountryTradeView`。证据 `0xe3113b/0xe31141` 与 `0xbb6151/0xbb615b` 分别构造并写这两个字段；base ctor `0x12c4d4f` 把 idler 写入 view `+0x5f0`。实验还核对 view/window 的 vtable、window `+0x1158= idler`、`+0x1160=view`。

Root 的当前实机只读证据为 `runs/full_api_20261112/resource_trade/live_v2/read_result.json`：ITA native index 16，date_raw 60793797；三笔本国进口分别是 exporter/resource native index `1/7`、`48/4`、`48/6`，原生 e0/e4 为 `2/2`、`1/1`、`3/3`，98 raw 分别为 1600000、730424、2191272。正常候选 locator 成功，但未刷新行的缓存全零，cached gate 全 false。这证明正常持有者和本国合同读取可达，不证明候选真实不合格。98 raw 继续保留原值，不从数值除法猜它的业务含义。

v3 在候选定位后，先按正常列表更新顺序调用 `0x1d4c970(row,buyer_Tag*,selected_Resource*)`，仅当正常行可见且 `0x1d4c720(row)` 接受时继续。刷新只更新既有原生 UI 行缓存与标签，不构造／打开窗口；行 `+0x10` 未初始化、没有选中资源、自动进口开启或绑定失效时明确拒绝。

正常最大量：`0xd0c900(exporter_resource_manager,buyer_Tag8*,Resource*,out_max_fixed,out_existing_fixed,nullptr)`，方向／参数由报价窗口 `0x1d46e59..0x1d46e78` 确认；`0x2572ef0` 将 max 固定点按 GUI 同款四舍五入为滑块最大整数，超过最大值拒绝。原生费用沿用 `0xd07480`，成本增量扣除同资源旧合同 `+0xe4`（正常窗口 `0x1d45619` 同样扣此字段），再与本国经济管理器 `0xed9640` 的可用预算比较。运输船费用尚未单独恢复，不猜值。

目标只从正常行对象 `+0x5b0` 发现；当前本国 table 只用于验证 own index，不用来枚举卖方。v3 另外核对暂停、当前本国、date_raw、当前选中 resource index、旧合同原生 e0（-1 表示 absent）。native index 支持 D01 等动态实体；旧 `[A-Z]{3}` 调用合同未修改。

### 可构建交接

源码：`native/iron_bridge/resource_trade_command.cpp`、`resource_trade_sidecar.cpp`、`resource_trade_test_host.cpp`；构建脚本 `build-resource-trade-exp.ps1`；Python `tools/native_resource_trade.py`。冻结产物：

| 版本 | DLL 路径（相对项目） | op | 开放动作 |
|---|---|---|---|
| v1 | `runs/full_api_20261112/resource_trade/build_v1_final/iron_resource_trade_exp_v1.dll` | `native_resource_trade_exp_v1` | inspect、quote、build-only |
| v2 | `runs/full_api_20261112/resource_trade/build_v2/iron_resource_trade_exp_v2.dll` | `native_resource_trade_exp_v2` | v1 + candidates cached snapshot |
| v3 | `runs/full_api_20261112/resource_trade/build_v3_final/iron_resource_trade_exp_v3.dll` | `native_resource_trade_exp_v3` | v2 + trade_build / trade_post（fresh gate） |

启动时冻结本次 EXE hash；v3 使用 23 个字节 pin，`pins_v3.json` 全部匹配。v1/v2 DLL 不覆盖；Root 已注册 v2。不要使用中间目录 `build_v3` 的 DLL，最终目录是 `build_v3_final`。

```powershell
# 如需重建，给新的输出目录；不覆盖已有 DLL。
& ./native/iron_bridge/build-resource-trade-exp.ps1 -InterfaceVersion 3 -OutputDirectory 'D:/DS_workspace/IRON/runs/full_api_20261112/resource_trade/build_next'
& 'D:/conda/python.exe' -m unittest discover -s tools -p test_native_resource_trade.py -v
```

```python
from native_resource_trade import NativeResourceTrade, OPERATION_V3
trade = NativeResourceTrade(game, operation=OPERATION_V3)  # 复用 NativeGame 的 journal
trade.inspect(16, request_id='trade.inspect.1')
trade.candidates(16, request_id='trade.candidates.1')
# 对当前实机快照：本国16，资源7，卖方1，旧合同原生e0=2。
trade.set_import_quantity(16, 60793797, 7, 1, 16, 2,
                          request_id='trade.build.1')  # 默认 build/校验/销毁
# Root 验收独立副本时，显式 post=True 才交正常命令队列。
```

原始协议：`trade_build <own> <expected_date> <resource_index> <exporter_index> <quantity> <expected_contract_e0_raw>`；`trade_post` 同参数；新建时 expected e0 是 -1。quantity 是想要的总资源整数，不是增量、CIC 或存档 request。取消用 quantity 0，必须已有合同。每次成功 post 后重新 inspect，以当前原生 e0 作为下一次前置条件。queue accepted 与实际合同变化分开返回，`effect_verified=false`。

actual-sidecar fakehost 编译同一个 callback 与 command 实现，验证正常 holder/资源绑定、本国范围、原生 lookup、非 8 比率费用、正值与归零构造、fresh gate/自动进口/日期/资源/合同变更/超额拒绝，以及正常队列模拟的增加、减少、取消、从 absent 新建、queue 拒绝与所有权。模拟后原生 e0/e4 采用模拟报价的工厂计数，不把其设成资源 quantity；这是 fake engine 行为而不是对实机字段单位的新增证明。证据 `build_v3_final_log.txt`；4 个 Python wrapper/fakehost 测试通过，旧存档读模型 4 项仍通过。

Root 的实机验收：

1. 暂停的独立副本上注册最终 v3 DLL，status 必须 ready false、experimental true；读取 inspect 与 candidates，确认日期和当前资源。
2. 对真实已有合同先 quote 与默认 trade_build，核对报价、最大量和 fresh gate；build 后合同不变。关闭／未初始化 UI 行时会拒绝，保留此条件，不用点击或全局枚举回退。
3. 通过后显式 trade_post，逐次记录同日期实际合同变化：增加、减少、归零后消失、-1 absent 新建。每步重新 inspect + 必要存档与正常 getter 对照；不要把 queue 接受当成效果完成。
4. 至少覆盖真实资格或超量拒绝，确认合同未变化。实机效果与拒绝读回通过前，v3 不升级 ready。


## 两条边界，避免混成一个“贸易”接口

1. **自动进口不是一笔手动贸易合同。** PE 中存在 `CSetAutoImportEnabledCommand`、预算／燃油／优先级／短缺配置命令及 `CRunAutoImportCommand`。本地化 `TRADE_AUTO_IMPORT_BLOCKS_PROPOSE`、`TRADE_AUTO_IMPORT_BLOCKS_CANCEL` 明确说自动进口开启时不能手动提议或取消；界面也单列预算和优先级。后续若补它，应作为自动进口设置／运行状态机处理，不伪装为手动合同报价。
2. **国际市场不是常规资源进口。** 同一贸易本地化单独命名 `TRADE_ROUTE_INTERNATIONAL_MARKET_IMPORT_*`、`...EXPORT_*`、`CONTRACT_COUNT`，对应的是市场买卖合同和市场运输；不从 `resources.export` 常规资源记录推断其对象、报价或交付。

## 最小验证

```powershell
& 'D:/conda/python.exe' -m unittest discover -s tools -p test_resource_trade_read_model.py -v
```

4 项测试通过：同存档 GER→ITA 合同与 ITA 进口汇总、单记录字典形状、convoy 原值、只返回涉及请求国家的入境合同、未知与显式空列表区分。测试使用冻结 fixture；不连接游戏、不发命令。完整输出见 `runs/full_api_20261112/resource_trade/read_model.json`。
