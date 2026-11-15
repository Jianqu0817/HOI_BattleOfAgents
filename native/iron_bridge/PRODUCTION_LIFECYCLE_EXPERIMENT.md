> 正式合并scope、SDK与接线合同见 `PRODUCTION_V17.md`；v17未开放refit写或非空MIO选择。

> 当前军工正式入口见 `NEWPRODUCTION_LIFECYCLE_V8.md`；舰艇no-MIO Add/Remove见 `PRODUCTION_NAVAL_V9.md`；独立MIO/型号只读池见 `PRODUCTION_DISCOVERY_V12.md`。下文保留v7修复时的历史口径。

# Native production-line lifecycle experiment — v7

当前候选目录修复入口为 `native_production_lifecycle_exp_v7`，DLL：`runs/full_api_20261112/production_lifecycle/exp_v7_delivery/out/iron_production_lifecycle_exp_v7.dll`。Python 显式选 `OPERATION_V7` / CLI `--variant v7`，旧默认 v1 不变。已加载 v1–v6 模块不覆盖。

## v7 修复真实 models 失败，不重做已通过的写操作

Root 的 v6 实局 `models ITA` 报完整候选不可用，但 own manager+0xa0 的55项全部是合法type70、正确variant/type vtable，无空指针或重复。`live_v6/candidate_pool_vm_read.json` 的14/15/37–40项 +0x1ec 原始qword为 `100000<<32` / `900000<<32`（lowtype0）。v6 在正常GUI筛选前，将该未证字段强行当manufacturer实体handle解析，一项失败即使完整目录不可用。

**variant+0x1ec 是 manufacturer/MIO handle 的旧结论撤回。** 该字段语义仍unknown；v7不解析它，不把它填成已恢复的0 MIO。catalog 与 line metadata 均返回 `manufacturer_handle:null`、`manufacturer_known:false`、`manufacturer_semantics:"unknown"`。

离线检查限制在三条正常路线：

1. GUI builder `0x1d2e610` → helper `0x11ad0b0`，从 selected country+0xf68 manager 的+0xa0/+0xac读取候选。正常顺序为 `0xc33e20` 排除、variant+0x20>0排除、type(variant+0x3f0)+0x446==0排除；它不读+0x1ec。v7先完成真实身份与这些正常筛选，再取可选metadata。
2. 正常GUI选择入口 `0x17d73f0` 的 `0x17d7608` 明确将rdx置null，再调 `0x17d1ec0`；选中的MIO来自独立选项，不是variant字段。
3. `0x17d1ec0` 在 `0x17d211b` 调Add ctor `0x11cd270` 时，将该独立选项传r9。Set ctor `0x11d1550` 只接line和model，没有MIO参数。

因此 v7 Add 要求调用者明确选择 **none**，正常构造器接收null optional manufacturer；这是正常命令参数，不是对未知variant metadata的补零。其他MIO选择尚未实现，不静默忽略。真实 `CanExecute` 仍决定操作能否进行。

## 读取、身份与候选范围

```text
status
list TAG
models TAG
```

只允许当前受控国家。`list` 保留完整queue：line/variant full typed handles、priority、requested/active factories、auxiliary raw、queue count、可读的own PP raw。军工line type56、variant type70，variant身份必须resolver(0x2284870)严格返回同一pointer；unknown key不削弱身份检查。

`models` 是normal GUI equipment-grid基础候选池，不是全局equipment数据库，也没有应用当前UI display-category过滤。包含尚未被生产线使用的候选，返回 `used_by_line_handles`。Add/Set在构造前重查own catalog membership，再过正常command Can。重复handle、stale resolver、错误typed identity仍明确拒绝，不因为metadata未知而吞掉真实身份错误。

## 正常命令与 wire

```text
# v7 only: 必须显式尾参 none
line_add_build TAG DATE_RAW EXPECTED_QUEUE_COUNT TARGET_VARIANT_HANDLE none
line_add_post  TAG DATE_RAW EXPECTED_QUEUE_COUNT TARGET_VARIANT_HANDLE none

# Set/Delete保留原合同
line_model_build TAG DATE_RAW LINE_HANDLE EXPECTED_PRIORITY EXPECTED_REQUESTED EXPECTED_VARIANT_HANDLE TARGET_VARIANT_HANDLE
line_model_post  TAG DATE_RAW LINE_HANDLE EXPECTED_PRIORITY EXPECTED_REQUESTED EXPECTED_VARIANT_HANDLE TARGET_VARIANT_HANDLE
line_remove_build TAG DATE_RAW LINE_HANDLE EXPECTED_PRIORITY EXPECTED_REQUESTED EXPECTED_VARIANT_HANDLE
line_remove_post  TAG DATE_RAW LINE_HANDLE EXPECTED_PRIORITY EXPECTED_REQUESTED EXPECTED_VARIANT_HANDLE
```

Python：`api.add_line(..., manufacturer_selection="none", request_id="...", post=False)`；CLI：`--variant v7 ... add ... --manufacturer-selection none`。v1–v6既有Add不引入这个新参数；新合同只作用于v7。build-only不Post，post必须显式选择；日期、暂停、当前country、queue count、owner、line/model身份、priority/request guards均保留。

| Action | Vtable | Ctor | CanExecute | Normal execute |
|---|---:|---:|---:|---:|
| Add | 0x2a0fbc8 | 0x11cd270 | 0x11edb10 | 0x11dc130 |
| Set | 0x2a0ff88 | 0x11d1550 | 0x11f2c30 | 0x11e6be0 |
| Remove | 0x2a10048 | 0x11d0210 | 0x11f18b0 | 0x11e3260 |

Add front flag=false，不利用Add隐式重排已有priority。receipt明确 `manufacturer_selection:"none"`，variant manufacturer仍unknown。queue accepted不是effect verified，所有操作保留 `ready:false` / `live_validated:false` / `effect_verified:false`。

## 已有实机证据与效率合同

V2 Add/Set的正常Post与状态变化已通过，见 `live_v2`；V3 Delete在 `live_v3/remove_live.json` 中9→8 lines并恢复原queue inventory。v7不要求重跑这些相同副作用；root只需验收修复的models和必要的new-target build-only。对照save给已有typed entities贴equipment key，不用save位置制造native pointer。

效率继续沿用V5修正：`0x19bef10(line,&current)` 是 active-factory平均current，raw/32768为百分点、raw/3276800为normalized fraction。V4的“19bf350=current/19bef10=cap”已被 `live_v4/semantic_counterevidence.json` 反驳，不再消费。cap=null/knownfalse，v7不赋予19bf350意义。费用、XP、factory supply、ship refit及其他MIO选择仍未实现/unknown。

## 构建与验收

```powershell
./native/iron_bridge/build-production-lifecycle-exp-v7.ps1 -OutputDirectory <fresh-directory>
D:/conda/python.exe -m unittest tools.test_native_production_lifecycle -v
```

默认对真实固定PE所有24条literal pins验证后编译，拒绝覆盖已有DLL/host。`-OfflineBuild`只跳构建前游戏文件校验，运行时hash/pins仍强制。已交付产物的 `pins_v7.json` / `build_v7.log` 记录真实PE校验exit0；`tests_v7.log` 记录21tests passed，其中actual included-sidecar v7 host复现非ref metadata、筛选对象坏key、unknown manufacturer、明确none参数，且 duplicate/stale/Canfalse仍失败、build不Post、Set/Delete原参数可用。

Root独占实机验收：加载新DLL后先 `models ITA` / `list ITA`；若需要新候选构造检查，以当前date/count/fullhandle调用 `line_add_build ... none`。不重发已完成操作，也不把新的build-only或入队当实机effect。Root已消费并冻结v7：`live_v7/before.json` 中models ITA成功返回45个正常GUI基础候选（原始pool55），含unused variants；list仍为8条，current效率可读。新候选写操作的独立实机闭环由root接续，不以此只读成功代替。
