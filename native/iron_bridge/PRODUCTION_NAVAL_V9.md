# Naval production v9

## 可交付部分

新操作 `native_production_lifecycle_exp_v9`，旧 v4–v8 wire、默认入口和军工范围保留。

- `list ITA` 独立核 type57 / vtable `0x29f86a0` / owner / resolver，读共享基类的 variant `+0x88`。nullable type key 不影响身份。
- `models ITA` 保留完整 normal GUI own-country base pool 与原生类别。
- `line_add_build/post ITA <date> <queue_count> <type70 variant> none`：原正常 Add ctor → Can → normal command queue；军工、舰艇允许，unknown 类别拒绝。
- `line_remove_build/post ITA <date> <type57 line> <priority> <requested> <type70 variant>`：正常 Remove ctor → Can → queue；完整独立 list 回读。
- naval Set 在构造前拒绝。`CSetProductionLineCommand::CanExecute` 只确认所有权，不能替代普通菜单资格。

DLL：`runs/full_api_20261112/continuous_20261113/production_v9_offline/build2/iron_production_lifecycle_v9.dll`。不得覆盖已加载文件。所有 31 literal PE pins 已匹配固定 Windows PE `6ae9f874_35ea878`。新增 pin `0x19be48d = 49899e88000000` 证明共享基类存放 variant。

独立 wrapper `tools/native_production_naval_v9.py`，adapter `tools/native_production_naval_actions_v9.py`。它们未接入共享 player pipeline，build 是默认阶段，Post 需显式指定。

## 证据与状态

离线：`production_v9_offline/test_v9_host.py` + `host_results.json`，13 例实际 sidecar fake-memory host，通过 read/build/noPost、Add/Remove 独立 inventory、stale date/queue/resolver、unpause、坏 vtable、unknown 类别、naval Set 拒绝、Can false、Post 拒绝及 nullable key。`tools/test_native_production_naval_v9.py` 验绑定/回读和 wrapper；旧生产 Python 26 例回归通过。

Root 实机证据：`continuous_20261113/production_v9/live_acceptance.json`。冻结 ITA `60793823`，baseline8条（6军工、2舰艇）。normal no-MIO naval Add build 无变化，Post 新增 `0x3b000000039`；其余8行逐字段不变，PP不变。新舰艇线 normal Remove build 无变化、Post 后完整 native list 与 baseline 精确相等。保存级生产/XP 核对已由 Root 完成：`production_v9/save_acceptance.json`。Add仅增加正确type57/id944、variant type70/id1712；原军工全部eff数组、两旧naval、general lines、stock、XP细目、politics、CP不变；Remove后原naval数组精确恢复。

军工效率 getter 不用于舰艇，舰艇 `current_known=false`；v9 的 inherited `current_source_rva` 仍显示 getter 的名字，这只标识可用军工来源，不表示对舰艇调用，后续版本会将舰艇 source 输出为 null。

未完成：naval Set 正常菜单资格、MIO 候选/选择/生命周期、active-line 效率和成本影响、合法 refit。v9 不宣称这些能力。实时验收和共享 pipeline 整合由 Root 执行。
