# Production lifecycle v8：军工分类守卫

## 分类依据与范围

`native_production_lifecycle_v8` 保留正常 GUI 自有型号池的全部候选，新增每个型号的：

- `factory_category`: `military` / `naval` / `unknown`
- `factory_category_known`: 前两类为 `true`，`unknown` 为 `false`

`models` 同时返回当前快照的 `date_raw` 与 `paused`。`complete_for_native_pool=true` 仍表示完整的正常 GUI 基础池，不表示仅军工，不表示整个装备数据库。

分类来自固定版本游戏的正常 Add 执行分支，而不是装备名称或 CanExecute：

`CAddProductionLineCommand::Exec 0x11dc130` → `0xed0ff0` → `0xed1020`。

1. 从 variant `+0x3f0` 获取并验证 `CEquipmentType` 身份。
2. 原生 `0xcf4fe0` 或 `0xcf4e10` 为真，执行路径跳到 `0xed1329`，调用 `0xff2c60`；构造器写入已知军工线 vtable `0x29f8520`（type 56）。分类为 `military`。
3. 上述均为假，原生 `0xcf5570` 为真，则调用 `0xff32d0`；构造器写入已知舰艇线 vtable `0x29f86a0`（type 57）。分类为 `naval`。
4. 剩余特殊分支（包括 `0xcf55e0` / `0xff3cc0`）为 `unknown`。

三个原生 predicate 保留游戏自身的父类型继承与 mask 逻辑，不在 sidecar 重建字段推测。`equipment_type_key` 可空，分类与该字符串无关。v7 已证明 CanExecute 允许部分舰艇 Add，故 CanExecute 继续负责正常命令合法性，不承担 military slice 的类别边界。

## 命令边界

仅 v8 增加类别行为：Add/Set 在原生命令分配前，重新解析 typed variant、验证 equipment type 与当前自有池资格，并独立复查 `factory_category == military`。舰艇和未知类别返回 `target equipment factory category is not verified military`，不构造、不 Can、不 Post。

Set/Remove 源仍须为 type 56，并在 native_command 再核对军工 vtable、variant resolver 与 variant 身份。naval/refit 不开放。显式 `none` 仍是 Add 的正常独立可空 MIO 参数；不把 variant `+0x1ec` 当作 MIO handle。当前效率沿用 `0x19bef10`，上限未知。

v1–v7 的分类、输出与默认入口不变；新测试控制项及 predicate 调用均限制在 v8 编译分支。

## 1.19.5.0 常规军工流程

启用 enable_management_actions 与 native_production_lifecycle，不启用旧独立舰线扩展。实机按新增、换型、工厂请求增减、移除完成[同一条军工线](../../runs/production1195_live_Ix827q/completed.json)。v1 工厂操作改变请求数，不保证实际分配；新版舰线仅保留查询。

## 离线验收与实机接续

证据目录：`runs/full_api_20261112/production_lifecycle/category/`。

- `classification_evidence.json`：分支、ABI、验证范围。
- `add_manager.txt` / `0xcf*.txt` / `0xff*.txt`：PE 反汇编。
- `pins.json`：30 个 literal pin 全匹配。
- `test_category.py` 与 `fakehost_results.json`：实际 sidecar fake-memory host 的 9 案例。军工 land/air 可 build；舰艇与 unknown 的 Add/Set 均在分配前拒绝；可空 key 不影响分类；坏类型身份、stale resolver、重复候选与 naval 源拒绝。
- `v7_smoke.jsonl`：从当前源码另编 v7 host，旧 models 输出没有新增字段，旧 Add build/Can 仍成功。两个 host 均 `/W4 /WX` 编译通过，未覆盖历史 DLL。

Root 用新的输出目录构建 v8 DLL 后，先读 `models ITA`：检查当前冻结日期、暂停、完整 basepool 与军工/舰艇分类。针对已证 `ship_hull_light_1` handle `0x6b000000046` 只执行 `line_add_build ITA <date_raw> <queue_count> 0x6b000000046 none`，预期类别错误、`constructed_verified=false`、`can_execute=false`、`posted=false`。再以当前真实 type56 源线及完整冻结 guards 做同舰艇 target 的 `line_model_build`，同样拒绝。不要 Post 舰艇 negative。

随后沿用已定军工 no-MIO Add → Set → Delete 实机验收并核对回归原状。离线 host 不等同于这一步实机完成；加载、实机调用与正式接线由 Root 持有。
