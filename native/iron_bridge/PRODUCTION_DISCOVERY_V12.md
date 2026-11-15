# Production discovery v12：型号、MIO、生产线分别说明完整性

当前只读入口：`native_production_discovery_exp_v12`。
DLL：`runs/full_api_20261112/continuous_20261113/production_discovery_v12/build1/iron_production_discovery_exp_v12.dll`。
构建：`build-production-discovery-v12.ps1 -OutputDirectory <fresh-directory>`；wrapper `tools/native_production_discovery.py`。不接受任何写入verb。

## 独立读取

`models TAG` 只要求当前own country context、正常equipment-grid base pool。它不要求任何生产线能被解释，不以unknown refit/line为前提。返回type70身份、nullable key、native类别、date/pause与`complete_for_native_pool`。

`mios TAG <type70 variant>` 要求该variant属于上述own pool。它独立枚举manager+0x130的全部runtime组织（capacity+138/count+13c），严格验证COrganisation vtable `0x29e4568`、typed resolver type79、owner tag+120；返回template_id(+38)、name(+40)。`complete_for_own_runtime_inventory=true`仅表示此runtime池完整，不表示整个组织模板库，也不推断DLC是否适用。

每个组织分开报告：

- `normal_menu_eligibility_known=true` / `normal_menu_base_pool_eligible`：正常production MIO chooser基础池资格。Windows `ShowIndustrialManufacturerSelectionWindow 0x17da180` 存variant到view+29c0，chooser context=view+2980，故variant位于context+40。`0x1c6eb70` 遍历own池，先`0xe28b60(org)`，再`0xe24980(org,variant)`。后续UI用户分类/排序不作为权限过滤。
- `gui_selected_mio_validation_passed`：正常已选项回调`0xe23d30(org,variant,&country)`的再次校验。这与菜单基础池资格不是一回事。

line assignment是独立的逐槽读取：`line_inventory_known`说明所有槽位身份，`line_assignments_complete`说明所有槽位的MIO语义。每个槽都输出queue_slot、handle、native_type、identity_verified；仅已知type56/57且vtable匹配才读line+90，非零引用必须属于已验证own组织池。未知kind和坏引用保留原槽并给`manufacturer_known=false`及assignment_error，不伪装none，不丢掉未知行。

`list TAG`仍是原完整生产生命周期快照入口；其不支持行种类可使list失败，但不会阻塞v12独立models/MIO池。

## 验收与接续

v10实机ITA、GER的当前own runtime org池均为空，已知生产线assignment全部none。空池不等于没有潜在模板或不支持DLC。v10的ENG `models`失败源于错误耦合完整生产line读取；v12已移除此前置条件。

v12离线证据：`continuous_20261113/production_discovery_v12/test_host.py` / `host_results.json`，11个实际sidecar fake-memory host案例，包括visible/type兼容筛选、empty/owned/assigned、stale/foreign org、非法variant、拒绝写入、bad assignment局部明确不完整、unknown line仍独立models/MIO池成功并保留全部槽。7个自身literal PE pins匹配；继承的原生命周期代码保留固定全PE identity验证。DLL/host `/W4 /WX`编译通过。

Root独占加载与实机：ENG先v12 `models ENG`，再用返回的own type70 handle `mios ENG <handle>`。未知line可直接从line_assignments的native_type和assignment_error定位。MIO选择写入尚未开放；需真实runtime非空且正常basepool eligible的组织样本才能完成normal constructor→Can→queue→独立assignment的实机证据。不能制造组织来跳过此依赖。
