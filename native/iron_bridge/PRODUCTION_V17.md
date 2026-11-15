# Production v17 正式接线合同

## 当前交付

- 操作：`native_production_v17`。
- DLL：`runs/full_api_20261112/continuous_20261113/production_v17_formal/build3/iron_production_v17.dll`。
- build：`native/iron_bridge/build-production-v17.ps1 -OutputDirectory <fresh-directory>`，拒绝覆盖已有DLL。固定Windows PE `6ae9f874_35ea878`，现有全文件identity与47个literal pins（生命周期37、独立读10）均已核对。
- SDK：`tools/native_production_v17.py` 的 `NativeProductionV17`；调用既有game.call耐久journal，不读进程、不驱动clock、不隐式Post。
- 纯adapter：`tools/native_production_actions_v17.py`，导出MODULE/OPERATION/PROPOSALS/FIELDS/FEATURES与snapshot/bind/payload/baseline/created_line/effect/model_labels；共享玩家接线及正式17舰线三phase实机验收已完成，见[玩家入口](PRODUCTION17_PLAYER.md)。

v8–v15的既有入口与加载产物保留。未验收的v16 refit写实验已从共用源码移除，其构建脚本明确withdrawn；正式v17不解析任何refit写verb。

## 正式能力只覆盖已验范围

| 能力 | 状态与条件 |
|---|---|
| 军工Add/Set/Remove | 正常ctor→Can→queue；Add明确none，Set/Remove源line+90必须明确none；含已实测active军工换型效率损失 |
| 舰艇Add/Set/Remove | no-MIO；Set与Remove限定未分配实际船坞（active=0）的舰艇线；保留真实请求量并精确绑定requested；不承诺active naval投入/进度回滚 |
| 正常own型号基础池 | 独立models读取，不要求生产队列全部行种类已解释，nullable key不作身份门槛 |
| own runtime MIO池及line assignment | 只读；ITA/GER/ENG现有样本为空池，空池不解释为DLC权限；非空MIO选择/生命周期pending |
| 军工current/cap | 独立efficiency读，分别保留32768/100000单位与原生cap转换；naval不挂军工getter来源 |
| refit | 完整type71只读，含严格type51源ship身份；refit创建/换型/取消写pending |

status的`live_validation_basis=component_ops_12_13_14_15`指下述既有真实样本；`operation_live_smoke_required=true`是发布合同要求合并op另做smoke，Root已用build3完成status/list/models/mios/efficiency读取，证据`production_v17_formal/live_smoke/acceptance.json`。`effect_verified=false`表示每次动作仍须独立回读。任何新请求都用fresh date和完整source guard；历史证据中的日期不能复制为当前guard。

## Wire与ABI

```text
status
list TAG
models TAG
mios TAG TYPE70_VARIANT
efficiency TAG

line_add_build TAG DATE QUEUE_COUNT TYPE70_VARIANT none
line_add_post  TAG DATE QUEUE_COUNT TYPE70_VARIANT none
line_model_build TAG DATE TYPE56_OR57_LINE PRIORITY REQUESTED OLD_TYPE70 TARGET_TYPE70
line_model_post  TAG DATE TYPE56_OR57_LINE PRIORITY REQUESTED OLD_TYPE70 TARGET_TYPE70
line_remove_build TAG DATE TYPE56_OR57_LINE PRIORITY REQUESTED OLD_TYPE70
line_remove_post  TAG DATE TYPE56_OR57_LINE PRIORITY REQUESTED OLD_TYPE70
```

所有写入：当前played country、paused、fresh date；Add完整队列count；Set/Remove精确line owner/resolver/vtable/model/priority/request身份，构造前再次检查。军工target保留军工，舰艇target保留舰艇；source非none MIO与type71写入在分配前拒绝。

| 命令 | size | vtable | ctor | Can | destructor |
|---|---:|---:|---:|---:|---:|
| Add | 0x40 | 0x2a0fbc8 | 0x11cd270 | 0x11edb10 | 0xe22190 |
| Set | 0x38 | 0x2a0ff88 | 0x11d1550 | 0x11f2c30 | 0xe220f0 |
| Remove | 0x30 | 0x2a10048 | 0x11d0210 | 0x11f18b0 | 0x244930 |

MSVC x64原生allocator25a01dc、resolver2284870、normal queue getterb8e400、Post22c4250。Add独立optional manufacturer=null，不将variant+1ec当manufacturer。Set/Remove只支持56/57，71必须专用refit路径而v17没有开放该路径。

## 读取的精确定义

`list`沿v15完整队列：type56/57及type71；71的vtable29f8c60、base+88 target variant、+118 source CShip(type51/vtable29d4888)全部验证；未知kind整list明确失败，不漏行。

`models`沿v12独立own manager+a0/ac正常GUI基础池，并给native军事/舰艇类别。它没有应用用户UI分类显示筛选，也不等于全局装备库。

`mios`沿v12：own manager+130/138/13c完整runtime池；typed79/vtable29e4568/owner+120，template_id+38、name+40。normal_menu_base_pool_eligible复现普通chooser1c6eb70中的e28b60与e24980；gui_selected_mio_validation_passed另由e23d30给出。line_inventory_known和line_assignments_complete分别表示槽身份与MIO语义，未知行保留槽及handle/type，不写成none。当前MIO assignment reader对type71仍明确unsupported，这不妨碍list的完整refit读取。

`efficiency`沿v13独立逐槽：current19bef10，raw/32768为百分点；cap19c0bf0，raw/100000为百分点；cap_converted_raw由2572c20转成32768。cap getter的基础全局由9cc420绑定BASE_FACTORY_MAX_EFFICIENCY_FACTOR，且正常增长clamp消费此值。naval数值/source均null。完整性只指军事效率，未知kind仍保留并标不完整。

`list`内旧factory_efficiency.cap仍为unknown/null；完整current/cap使用独立`efficiency`读并经SDK纯投影合并，不偷偷重定义旧嵌套单位。

## 纯adapter输入与接受条件

```python
state = snapshot({
    "snapshot": lifecycle_reply["snapshot"],
    "catalog": models_reply,
    "mios": mios_reply,
    "efficiency": efficiency_reply,
})
args = bind(kind, proposal_target, state)
operation, wire = payload("ITA", kind, args, build=True)
```

catalog/MIO/efficiency的country/date/pause必须与snapshot冻结一致。除Add外，bind要求指定line独立MIO assignment为known+none；naval Set/Remove另要求active=0；requested保留真实值并精确绑定（v14真实新线requested=1）。proposal字段仍为：Add{target_variant_handle,manufacturer_selection}，Model{line_handle,target_variant_handle}，Remove{line_handle}。args补expected_date/expected_queue_count以及source priority/request/model。不新增游戏停表、切国或MIO生成前提。

Add effect要求只有一个正确type56/57、正确variant的新line，其余完整inventory不变；Set只允许指定line variant与正常军工效率变化；Remove要求其余优先级按正常删除重排，其他inventory一致，并核已知PP。请求posted/queue_accepted与这些独立effects分开。after_clock复查使用created_handle/真实目标，允许正常生产进展，不重发请求。

## 可重用证据与fixture规范

- `production_v14/live_acceptance.json` + `save_acceptance.json`：new zero-active naval（真实requested=1） Add→Set→Remove，所有build无变，完整native/PP恢复；同日save原军工/海军、stock、全部XP、politics不变。
- `native_reads/production13_efficiency_ITA.json`：6军工cap85pp，2naval无getter；active军工a1换型85pp→约16.99844pp，真实损失保留，未反向恢复。见active_production_model/{native_acceptance,save_acceptance}.json。
- `native_reads/production12_models_ENG.json`与production12_mios_ENG.json：76完整模型，MIO已知空池，30槽不漏但71 assignment明确unsupported。
- `native_reads/production15_refit_ENG.json`：30行含4个type71及4个type51 CShip，完整读成功，未refit写入。
- 正式47 pins和/W4 /WX build在production_v17_formal/build3.log；11实际included-sidecar host例在test_host.py/host_results.json，覆盖正式metadata、正常naval生命周期、冻结guard、sourceMIO/active naval/refit写拒绝、Can false、Post拒绝、独立池与refit读。

便携fixtures：`tools/fixtures/production_v17/*.json`，每文件为{evidence,data}；真实native/保存验收保持原值，不把日期换成当前。naval_inventory.json含before/added/changed/restored/models完整回执；用于纯effect而非发起游戏请求。`tools/test_native_production_v17_fixtures.py`直接核这些真实样本的单位、refit身份、empty MIO和生命周期effects。

Root已完成build3 status/list/models/mios/efficiency正式smoke。独立开关`native_production_extended`的正式17舰线Add→Set→Remove实际三phase也已通过，证据`continuous_20261113/production17_player_after_management_load/live_acceptance.json`：同一新增line `0x3b300000039`被正常换型后删除；每phase完整capture/query/build/revision/seal、独立effects、1h/save及两审计通过，provider_calls=0。正常生产累计推进3h，不把它称为全局进度或库存回滚。入口与接续见PRODUCTION17_PLAYER.md。

## requested契约修正

真实v14新线requested_factories=1、active_factories=0；v17 build3移除了没有正常GUI依据的requested==0前置。允许未分配实际船坞（active=0）的已验no-MIO路线，并精确绑定当前requested，不把它归零。fakehost的新naval Add也默认requested=1；真实fixture现经bind→payload→effect验证Add/Set/Remove全链，并确认expected_requested=0的旧guard被拒绝。没有改写真实fixture的请求量或active值。

玩家capture入口保留enabled-management旧前提：除17外需已加载并ready的native_research_focus_v2、native_production_v1、native_politics_v2；缺少时明确unsupported，不以fallback绕过。详见PRODUCTION17_PLAYER.md。
