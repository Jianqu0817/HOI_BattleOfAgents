# 本国港口与既有铁路边的正常建设实验

固定 EXE：`F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe`，build `6ae9f874_35ea878`。本包复用现有正常建设/完整混合队列，不另建平台；只在显式加载独立 DLL 后注册新 operation，旧 formal construction-add v5 与 queue v2 均不修改。

## 可消费包

- 港口：`runs/full_api_20261112/priority5_20261113/logistics_construction_build_v1/iron_logistics_construction_exp_v1.dll`，operation `native_logistics_construction_exp_v1`。已加载版本不得覆盖或重注册。
- 铁路当前：`runs/full_api_20261112/priority5_20261113/logistics_construction_railway_build_v2/iron_logistics_railway_exp_v2.dll`，operation `native_logistics_railway_exp_v2`，含正常升级与单级正常取消。v1b为已加载历史build实验；早期 `railway_build_v1` host失败，不使用。
- Pure SDK：`tools/native_logistics_construction.py`。`ProvinceQuote` / `RailwayQuote` 产生 payload；transport wrapper 的所有调用均要求显式 durable `request_id`，直接复用 `NativeGame.call`。
- 港口正常取消：已有 formal queue v2 的 remove，使用真实完整building行handle。铁路正常取消：下文exp2的 `CChangeRailwayConstructionLeveLCommand(line,-1)`。不假造铁路amount，不改存档、不操作费用字段。

实验 operation 的 frozen status 保留 `ready=false` / `live_validated=false`。实际验收证据见下文，status 不是后验覆盖报告。

## 港口：正常 province reference → CAdd → normal queue

`construction_add_sidecar.cpp` / `command_construction_add.cpp` 的逻辑局部改编至独立 `logistics_construction_sidecar.cpp` / `logistics_construction.cpp` / `logistics_construction.hpp`；旧源文件与 caller 不变。

GUI `157f8df` 选 province+190 context，`157f8f6` 调正常 `1201580(context,template,country,true)`；`157f938` 调正常 reference helper `1204e40`，province 分支 `1204e64` 调 `145b650(out,template,CProvince*)`。本包直接用同一 factory，验证 vtable `29ee730` 与完整 `(province_id,building_type_id,slot0)`。正常 `CAddConstructionCommand` ctor `11cc8c0`，Can `11ecdb0`，normal Post `22c4250`。Can 内仍走正常 eligibility，无静态规则替代。

省份从 game_state+2b0 的表解析，验证 CProvince vtable `29ee358`、ID+a4；CProvince+c0 指向真实 CState，验证 vtable `29b4d58`；state owner+c8、controller+cc 和 province controller+188 都必须是 played country。province reference template 必须 native enabled 且 template+2bc>0；模板目录类型兼容不等于可执行。此 wire 可表达 province 类型；本轮产品候选限定真实本国已有港口，不把铁路模板当普通建筑升级。

```text
line_targets GER
construction_enqueue_province_build GER DATE QUEUE_COUNT EXPECTED_TARGET_AMOUNT PROVINCE_ID BUILDING_ID 1
construction_enqueue_province_post  GER DATE QUEUE_COUNT EXPECTED_TARGET_AMOUNT PROVINCE_ID BUILDING_ID 1
```

`EXPECTED_TARGET_AMOUNT` 是完整 building targets 中，`location_kind=province`、指定 province/building、slot0 的全部 amount_raw 总和。正常 getter `11632b0` 独立解码每个 building target，混合 queue 中 ship refit 和 railway 行保留真实 kind/handle。build 只构造/Can/销毁；post 前重读 date、pause、played、完整 queue identities、每个 building amount 和 target aggregate，并复核 ownership/control。

### Root 已接受的港口 primitive

Root 在 private PID14076 / creation134390352826466189、GER、raw60793971、暂停下：

1. province374 / template12790（`naval_base`，已有港口1级）正常 build 无变化。
2. 正常 Post 一次；独立完整 targets 观察新行 `0x10780000003b`，province374/template12790/amount1，原所有行不变。
3. 正常完整 save 独立解析：新增 `production.general_lines.building` 的 id4216/type59，building `{template:'naval_base',location:374}`、amount1。
4. 已有正式 queue2 normal Remove 一次，完整 native queue 与完整 saved general_lines 恢复，province buildings 未变化；clock0。

最终证据：`runs/full_api_20261112/priority5_20261113/logistics_construction_live/port_native_acceptance.json`，`accepted=true`、`pending_cleanup=null`。排队与可正常取消/独立保存已验；没有宣称港口已建成，费用和完成时间未读取。

## 铁路：独立 CBuildRailwayCommand，而非 province 建筑

真实 RTTI `CBuildRailwayCommand` vtable `2a138d8`；GUI `1992a7a..1992aae` 分配0x50，`1992a9f` 调 ctor `11cd870(self,countryref,CPdxArray<int>,target_level,mode)`，随后 normal Post `22c4250`。本切片 mode0，不复制鼠标/keyboard UI 状态。

ctor 正常复制完整 ordered province ID vector 至 command+30（count+3c），country+28、target level+48、mode+4c；ctor 本身会调用正常资格 `157bd10`，非法路径会清空 vector。本包核对完整 copy 后调用正常 Can `11ee2e0`（同样尾调用 `157bd10`），不调用 Execute、不直接调用生产 manager enqueue。

正常 Execute `11dc890` 从真实 railway manager 查最低既有级别，满足升级条件才经 `ed1780` 创建 `CRailwayProductionLine`；这解释为何 queue acceptance 还需要独立 readback。本包只支持**单条已存在、双向同级的本国 railway edge 升一级**，不做造网、路线搜索、供给算法或容量推断。

### 实时 quote 与完整 railway targets

`CRailwayManager`（vtable `29ef450`）来自 game_state+3e0，+8 为 province-indexed `CProvinceRailwayInfo*` 表；info vtable `29ef400`，+38/+40/+44 为按邻省 ID 排序的 `(neighbor_id,level)` map。实际 GUI helper `157b2d7..157b33c` 与 Execute `11dcaf3..11dcb59` 都读取此结构。本包校验两端真实 own province、map 排序/边界与正级别，要求 a→b 与 b→a 相同，不把 normal geometry neighbors 当已有铁路或容量。

```text
railway_quote GER PROVINCE_A PROVINCE_B
railway_targets GER
railway_build GER DATE QUEUE_COUNT EXPECTED_TARGET_AGGREGATE A B EXPECTED_LEVEL TARGET_LEVEL
railway_post  GER DATE QUEUE_COUNT EXPECTED_TARGET_AGGREGATE A B EXPECTED_LEVEL TARGET_LEVEL
```

quote 返回当前真实双向 level、target_level=level+1、date/fullqueuecount/target_aggregate。`target_aggregate` 是全部 exact two-node path（正反方向同义）的 railway 行 `to_level` 之和；它是陈旧报价 guard，**不是费用、已建级别、容量或 flow**。

`railway_targets` 遍历完整 mixed queue，所有 railway 行读取真实 fullhandle、from_level+78、to_level+7c、完整 path array+88/count+94。字段由 normal line setter `1a960e0..1a96149` 和 serializer `1a96040` 交叉见证。Post 前再次读取完整 queue 及 building targets 和所有 railway path/levels，比较完整 snapshot seal，并重新验证两端 owner/control 和原级别。

Root 接续：可先对已有证据的375↔6521做 quote/build；build成功且快照不变后才用独立 request_id Post一次。然后完整 railway_targets 必须新增匹配 path、from原级别/to目标级别的一行；mode0正常行为是新铁路行插在完整mixed queue首位priority0，所有旧行priority精确+1，其他字段和相对顺序不变；再正常 fullsave 独立确认该 railway queue 目标，最后使用exp2 `railway_cancel_build` 验证真实新增行，再 `railway_cancel_post` 正常取消（`CChangeRailwayConstructionLeveLCommand(line,-1)`）；完整native queue及独立保存恢复。queue2 building Remove不适用于铁路。正常 Can 可以拒绝具体边，拒绝须保留为真实结果，不能绕过。

## 离线证据与继续边界

- `logistics_construction_build.ps1`：MSVC /W4 /WX；真实 included-sidecar host 执行从固定PE复制的正常 province factory、完整target getter、CAdd leaf ctor；模拟世界解析/Can/Post。通过 build无Post、新行、同count merge、独立targets、stale aggregate、foreigncontroller、Can拒绝。
- `logistics_construction_railway_build.ps1`：MSVC /W4 /WX；真实 included-sidecar host 执行固定PE的 railway ctor 与 Can leaf，模拟数组allocator、真实资格函数 endpoint、Post。通过真实typed既有边、build无Post、新铁路行、独立完整path readback、stale aggregate、foreignendpoint、正常Can拒绝。真实 ctor 正常资格拒绝会清空vector，因此拒绝既可发生于ctor identity gate，也可发生于Can。
- 所有 literal PE pins 分别见 `logistics_construction_v1_pins.json`、`logistics_construction_railway_pins.json`，均 matched。
- `python -m unittest discover -s tools -p test_native_logistics_construction.py -v`：5项通过，涵盖纯quote、完整匹配readback、mode0精确prepend（拒绝其他重排/字段变化）、正常取消quote、重复请求拒绝、显式request_id与错误输入。
- 铁路独立 normalqueue live / matching save / normal取消由 Root 执行，尚未在本交接时宣称通过。玩家选择/审计/shared 接线由 Root 唯一拥有。

研究材料在 `logistics_construction_railway_disassembly.txt`、`logistics_construction_railway_route.txt`、`logistics_construction_railway_objects.txt`。本工作只离线读 EXE、编译、host/纯SDK测试；未访问live进程、RPC、clock或存档写入。

## Railway exp v2：正常取消与重复请求

Root已消费 railway exp v1b 的真实 quote/build：375↔6521 的既有双向level2、target3、aggregate0；正常 ctor/Can 与probe unchanged均true，完整 railway_targets 仍空、mixed queue2（证据 `logistics_construction_live/rail_{before,quote,build,after_build}.json`）。该证据只到build，无Post。

Root发现现有 formal queue2 remove 的契约只接受 building amount，不能用假expected_amount删除铁路。对应取消通过新的独立 `iron_logistics_railway_exp_v2.dll` / `native_logistics_railway_exp_v2` 提供；exp1已加载不覆盖，exp2本身再次加载后同样不得覆盖。可消费路径：`runs/full_api_20261112/priority5_20261113/logistics_construction_railway_build_v2/iron_logistics_railway_exp_v2.dll`。

铁路GUI `1de7ff0..1de806b` 从完整行handle正常resolve，`1de8040` 明确设置 delta=-1，`1de804c` 调 `CChangeRailwayConstructionLeveLCommand` ctor `11cdba0(line,-1)`，`1de805b` normalPost。vtable `2a13998`，command+28完整fullhandle，+30=-1。Can `11ee6e0` 尾调用正常 `11ecb00`。Execute `11df7d0` 在 `11df818` 调 `1a93ce0(line,-1)`：to_level+7c减1，clamp至少from_level+78，再重新计算；若line+48<=0，通过 `ee03b0` 正常移除。

```text
railway_cancel_build GER DATE FULL_QUEUE_COUNT FULL_HANDLE_HEX FROM_LEVEL TO_LEVEL A B
railway_cancel_post  GER DATE FULL_QUEUE_COUNT FULL_HANDLE_HEX FROM_LEVEL TO_LEVEL A B
```

取消仅接受当前完整queue中真实fullhandle、exact ordered两省path，且TO=FROM+1的单级升级行；build只构造/Can/销毁，post前复核完整mixedqueue、全部building targets、全部railway levels/path、date/paused/played及两端owner/control。不要调用通用building remove，不编造铁路amount。

exp2也在正常升级ctor之前检查所有已排railway path的每条相邻边；出现同边即拒绝。正常CBuild对已排相同目标可能接受而不新增行，这种no-op不再被包装为再次升级。原quote返回aggregate仍用于陈旧guard，新的pure RailwayQuote拒绝非零aggregate；native guard还覆盖更长path中重叠边。

Pure SDK默认railway op已切exp2，新增 `RailwayCancelQuote` / `quote_railway_cancel`，可直接用同一wrapper build/post（quote自身payload决定动作）。`logistics_construction_railway_v2_engine_test.cpp` 实际执行固定PE railway ctor/Can leaf与取消ctor/Can leaf；模拟normal endpoints；覆盖正常取消build无Post、stale等级拒绝、正常cancelPost/独立targets恢复、duplicate边拒绝。MSVC /W4 /WX 与host通过；literal pins见 `logistics_construction_railway_v2_pins.json`。

后续铁路验收使用exp2的正常cancel路径。Root拥有唯一live、保存与shared窗口；此修正只增加独立模块，不改变任何已加载模块。



### Root真实mode0队列行为已纳入验收

Root使用exp2正常Post一次后，新铁路行 `0x445100001269`（id17489/type4713）为from2/to3/path[375,6521]。实际 normal mode0 **prepend** 到mixed queue首位priority0；原两building行priority0/1→1/2，所有其他字段及相对顺序不变。证据：`logistics_construction_live/rail2_{post,after_post,mixed_before,mixed_after,created}.json`。不能要求旧priority不变，也不能宽泛允许任意重排；不raw改priority，不替玩家改UI mode。

对应offline host的Post模拟已改为精确prepend，host新增断言首位新行与旧priority+1；原PE调用源码和已加载DLL保持不变。纯SDK新增 `railway_mixed_readback(quote,before_complete_targets,after_complete_targets,railway_targets)`，要求精确prepend、old字段除priority外相等、old相对顺序相等，以及真实铁路target/path/aggregate变化。此处Root仍负责继续正常取消build、完整保存和取消；未据Post推断最终建成。
