# 海空正常操作

固定 Windows 游戏版本 `6ae9f874_35ea878`，沿用现有游戏文件完整性校验。新 DLL/注册 op 均独立，不替换已加载 v2 海空基础模块或本轮早期 DLL。源代码复用本仓库 `command_air_navy.cpp` 的对象解析与正常队列基础；未引入上游新源码。

## 已实机验证与当前入口

本国母港现用独立 `native_navy_home=true` / `native_navy_home_v1`：`navy.home.set {fleet_handle,target_province_id}`，查询已知本国控制港口，再由正常GUI gate/Can判定。两个真实玩家phase各70审计已过并正常回原母港；同小时完整舰队/船只/路径保存核验，跨clock仅保留同实例母港设置，不宣称物理移泊。见 [母港设置](NAVY_HOME_V1.md)。

当前玩家新增：`native_air_transfer=true`使用独立空军6，将联队调往冻结查询里的本国地面机场。只需提交`{wing_handle,target_state_id}`，不填基地handle或日期守卫；查`native_air_transfer`与`native_air_transfer_bases`。调动设置与抵达分别报告，两个真实玩家phase各97项审计通过，已正常返回原机场，见[换机场6](AIR_TRANSFER_V6.md)。旧空军5的时段、旧海军6b的补充／维修入口不变。下表v4／v1／v2为对应早期证据，不代表只有这些模块可用。

| 能力 | 原生 op | 证据与含义 |
|---|---|---|
| 本国联队完整句柄、当前/目标基地、时段、强度 | `native_air_operations_v4` | Root 在独立 PID42580 副本读取 14 个 ITA 联队；完整目录核对通过 |
| 地面基地登记目录 | 同上，`bases ITA` | manager+90 为 CState 索引；不是战略地区。返回 `state_id`，不是容量、访问或航程承诺 |
| 时段改变 | 同上 | Root 正常 ctor/Can/Post，2→0→2；独立 list 证明仅目标改变，恢复后全 14 个联队与原目录一致，同日不推进 clock |
| 海军母舰队、特遣队、自动补充 | `native_navy_operations_v1` | Root 正常 ctor/Can/Post，0→1→0，独立 list 精确恢复 |
| 母港候选／设置 | 独立 `native_navy_home_v1` | 本国控制结构候选与正常GUI gate/Can分开；新母港设置两phase已过，详见NAVY_HOME_V1.md；下文旧v1/v2是历史入口 |
| 海军当前位置、任务、path、母舰队海区与正常 move | `native_navy_operations_v2` | MSVC `/W4 /WX` 与包含实际 sidecar 的 synthetic engine host 通过；真实读回/Can/Post 等 Root 核对 |
| 地面基地调动 | 空军 v6 | 复用已实现正常命令，设置／实际抵达／正常返回及正式玩家两phase已过；仅开放已知本国地面机场 |
| 出动强度 | 空军 v5（1.19.5.0） | 已正式实机验证同一联队 0→1，正常存档记录 aggressiveness=1；旧版发布设置不变 |

Root 实机原件：`runs/full_api_20261112/continuous_20261113/air_daynight_v4/live_acceptance.json`、`navy_reinforce_v1/live_acceptance.json`、`native_reads/air_bases_v4_diag.json`、`air_bases_v4.json`、`navy_v1.json`、`navy_ports_v1.json`。不要将这些进程/PID用于新执行，实机 owner 先重新核对身份。

构建：`native/iron_bridge/build-air-operations-v4.ps1`、`build-navy-operations-v2.ps1`。默认输出 `runs/native-air-operations-v4/iron_air_operations_v4.dll` 与 `runs/native-navy-operations-v2/iron_navy_operations_v2.dll`。脚本拒绝覆盖已有 DLL；重建使用全新 `-OutputDirectory`。

Python：`tools/native_air_operations.py`、`tools/native_navy_operations.py`。`prepare()` 是纯意图生成，`adapt_result()` 保留原回执、全部影响范围与 unknown 费用/效果；wrapper 调用 `NativeGame.call`，由已有 journal 在发送前持久化完整 wire 与进程身份，保留原请求回执。共享 pipeline 仍须持久化高层 `intent` 和 `affected`，不得仅截取 queue_accepted。

## 空军 wire

```text
list ITA
bases ITA
bases_diag ITA
build_daynight ITA DATE WING_HANDLE EXPECTED_BASE_HANDLE EXPECTED_VALUE TARGET_VALUE
post_daynight ITA DATE WING_HANDLE EXPECTED_BASE_HANDLE EXPECTED_VALUE TARGET_VALUE
build_intensity ITA DATE WING_HANDLE EXPECTED_BASE_HANDLE EXPECTED_VALUE TARGET_VALUE
post_intensity ITA DATE WING_HANDLE EXPECTED_BASE_HANDLE EXPECTED_VALUE TARGET_VALUE
build_transfer ITA DATE WING_HANDLE EXPECTED_BASE_HANDLE EXPECTED_DESTINATION_HANDLE TARGET_BASE_HANDLE normal
post_transfer ITA DATE WING_HANDLE EXPECTED_BASE_HANDLE EXPECTED_DESTINATION_HANDLE TARGET_BASE_HANDLE normal
```

所有写/构造操作要求当前扮演国、暂停、原始日期、完整联队句柄与原基地匹配。转场还冻结原目的地；原生 native Can 负责目标访问、实际调动条件。地面基地目录保留全体登记地理身份；不能把它当成玩家可访问基地菜单。

原生时段值：0 白天、1 夜间、2 昼夜。证据：正式 UI 文案 switch `2047BF6`→`2047C81`/`2047C75`/`2047C69` 分别引用 `AIRWING_MISSION_DAY_SINGLE`/`NIGHT_SINGLE`/`DAY_NIGHT_SINGLE`。强度 0 不撤退、1 正常作战、2 低强度，UI switch `2047C8D`→`2047D23`/`2047D1A`/`2047D11` 引用 `AGGRESSIVE_HIGH`/`MED`/`LOW`。本地 `localisation/english/air_l_english.yml` 给出文案。调动后目的地写入与真实到达分开；不声称任务支援已生效。

类型和路径：`CAirWing` RTTI `29F7748`，完整 ref `+18`，pool `+38`，pool 基地 ref `+18`；目的地 ref `wing+48`，时段 `+A8`，强度 `+AC`。ref resolver 返回 `wing+10`，因此 execute 看到 `+98/+9C` 不能直接当 wing 偏移。基地 `CAirBase` RTTI `29D50A0`，handle `+8`、CState `+68`、kind `+7C=0`；manager+90 按 state+58 索引。

正常路径：转场 GUI `164F2B0`→ctor `19CCCF0(this,wing,base,false,null,0)`，大小48，vtable `2A96CA8`，Can `19D4CC0`，deleting dtor `E220C0`。时段 GUI `1655200`→ctor `19CC880`；强度 GUI `1655070`→ctor `19CC7A0`，大小38，vtable `2A97128/2A971E8`，Can `19D46D0`，dtor `E220F0`。所有大小/偏移均十六进制。

## 海军 wire

```text
list ITA
ports ITA FLEET_HANDLE
build_home ITA DATE FLEET_HANDLE EXPECTED_ALL_TASK_HANDLES_CSV EXPECTED_HOME TARGET_PORT
post_home ITA DATE FLEET_HANDLE EXPECTED_ALL_TASK_HANDLES_CSV EXPECTED_HOME TARGET_PORT
build_reinforce ITA DATE FLEET_HANDLE EXPECTED_ALL_TASK_HANDLES_CSV TASK_HANDLE EXPECTED_BOOL TARGET_BOOL
post_reinforce ITA DATE FLEET_HANDLE EXPECTED_ALL_TASK_HANDLES_CSV TASK_HANDLE EXPECTED_BOOL TARGET_BOOL
build_move ITA DATE FLEET_HANDLE TASK_HANDLE EXPECTED_LOCATION EXPECTED_MISSION EXPECTED_PATH_CSV TARGET_PROVINCE 0
post_move ITA DATE FLEET_HANDLE TASK_HANDLE EXPECTED_LOCATION EXPECTED_MISSION EXPECTED_PATH_CSV TARGET_PROVINCE 0
```

CSV 按目录顺序使用完整句柄，空列表 `-`。move 的 path 是完整省份 ID 序列，空 `-`。最后0对应普通 GUI非追加模式；Python只提供此模式。

母港是 **舰队级**：GUI `18A433D`→ctor `13DF410(fleet,CNavalBase*,false)`，大小38，vtable `2A2B108`，Can `13EF810`，dtor `E220F0`。除 command Can 外，使用 GUI 同一 `DBA6E0(fleet,navalBase)` 门禁；港口 getter `EEDAE0(province)`。`CNavalBase` RTTI `29EF8B0`，省份 ID `+10`，真实省份对象 `CProvince` RTTI `29EE358`。舰队 `+D8` 是母港 CProvince*，不是 CNavalBase*。

**改变母港可能给旗下特遣队追加正常调动。** Execute `13EA7E2` 调用 `DC01E0(fleet,province,true)`，不是只改8字节。冻结全部成员、保留所有 task 的任务/位置/path 和匹配 save 的完整 task 原对象后才能 Post。恢复母港不自动等于恢复原 movement。正常 move 恢复须按原任务/目标重建并独立读回，不能写 raw state 或沿用旧 UI executor。

自动补充是 **单特遣队级**：ctor `13DFA50(this,CTaskForce*,bool)`，大小48，vtable `2A2B1C8`，Can `11EFFE0`，dtor `F012E0`；真实字段 `task+4F7`。队列接受不等于船只已补齐。

正常 move：GUI `189BEBA`→ctor `13DBD60(this,CTaskForce* const*,count,targetProvince,flag0)`，大小48，vtable `2A2AB08`，Can `13EE1F0`，dtor `F012E0`。冻结本国完整 task/fleet 句柄、日期、当前省份、任务类型及完整 path。原生 Can 验证当前可执行性；queue不等于抵达。v2任务位置 `+1F0`→province+`A4`；path int-array `+200`；任务对象 `+360`，type `+374`；舰队海区 pointer-array `+48`。

save 补充：已有 `naval_air_actions.fleets(parsed,'ITA')`→`task_forces(fleet)` 只用于读取解析对象。保留完整 fleet/task，包括 `location`、`path`、`move_priority`、`movement_progress`、`mission`；不要调用历史 UI 执行器。native类型/日期/句柄与匹配save互证。

## 接线 spec（Root 唯一共享文件 owner）

- 候选新动作 `air.period.set` / `air.intensity.set` / `air.base.transfer`；`navy.home.set` / `navy.reinforcement.set` / `navy.move`。开启应按单项实机证据，不能给整个G一个万能ready。
- baseline 保留原始日期、进程身份、完整对象句柄、原回执及相应原字段；舰队级home保留全部task membership，资源范围包含整个fleet及全部task movement。
- 所有 Post 仅返回 submitted/unknown effect。独立观察对时段/规则可证明已应用；对移动还分别记录目的地入队、路径、真实抵达，绝不提升为海空支援结果。
- 请求 outcome unknown 后停住原 intent；凭同request ID查询回执，不新 ID盲目重发。费用保持 unknown，直到有真实正常费用证据。

## 尚未完成的 G 清单

联队创建/库存选择、拆并/规模、航母航空兵、陆军附属、轰炸目标；舰队/特遣队/船只组织、海军将领、维修/交战规则；完整任务支持与地区/射程/容量/库存可用性菜单。现有 v2 基础任务/regions 后端可复用，但其有限公开菜单不能冒称完整任务。当前工作没有关闭这些缺口。

进一步离线证据保留在 `runs/full_api_20261112/air_navy_complete/`：`constructors.txt`、`catalog.txt`、`enum_values.txt`、`enum_switch.txt`、`navy_paths.txt`、`home.txt`、`naval_move.txt`、`move_selected.txt`、`wing_lifecycle.txt`、`split_meaning.txt`。拆分正常GUI将 `wing+7C/2` 传ctor `19CCC90`，Can `19D4C40`→`FE12F0`；仅完成路径发现，尚未开放新的 split Post。

## 空军拆并补充（独立实验 slice）

构建 `build-air-lifecycle-v1.ps1`，本轮含 split/merge fakehost 的产物是 `runs/native-air-lifecycle-v1-checked/iron_air_lifecycle_v1.dll`，op `native_air_lifecycle_v1`。Python 为 `tools/native_air_lifecycle.py`。构造/Can/queue 实现完整，真实拆并效果尚未核对。先 list，将 `split_basis` 与匹配save的真实count/规模互证，才决定Post。早期 `runs/native-air-lifecycle-v1` 的host不含merge测试，不用于接线。

```text
list ITA
build_split ITA DATE ALL_OWNED_WING_HANDLES_CSV EXPECTED_BASE WING_HANDLE EXPECTED_SPLIT_BASIS half
post_split ITA DATE ALL_OWNED_WING_HANDLES_CSV EXPECTED_BASE WING_HANDLE EXPECTED_SPLIT_BASIS half
build_merge ITA DATE ALL_OWNED_WING_HANDLES_CSV EXPECTED_BASE SELECTED_WINGS_CSV normal
post_merge ITA DATE ALL_OWNED_WING_HANDLES_CSV EXPECTED_BASE SELECTED_WINGS_CSV normal
```

拆分取正式GUI相同的 `wing+7C / 2`，ctor `19CCC90(this,wing,half)`，size38，vtable `2A96E28`，Can `19D4C40`，dtor `E220F0`。全本国wing句柄顺序与source基地、split_basis冻结。Can `FE12F0` 检查该half值和原生可拆状态，不允许用raw count构造绕过。

合并至少两个同一 **native CAirWingPool** 的联队，不能以同基地或同标签替代相同pool验证。正常UI ctor `19CC800(this,CPdxArray<CAirWing*>*)`，size40，vtable `2A96EE8`，Can `19D46F0`，dtor `13E0570`。临时输入由正常array初始化 `11F6F0` 与append `1E25C0` 构造；ctor `19CA230`经 `102AF00` 将wing指针转换为完整native ref数组，随后按正常allocator释放临时输入。验核所有command ref与所选完整句柄一致，方可Can/Post。

验收保留整个equipment pool和selected wings的库存/装备/任务/基地。拆分新增句柄必须从fresh list发现，合并消失句柄必须有原生及匹配save证据；不能预先猜ID，也不能把总wing数恢复当装备和角色身份完全恢复。费用、真实新wing、装备分配均在独立观察前unknown。

## 海军维修规则补充（v3 独立实验 slice）

`build-navy-operations-v3.ps1` → `runs/native-navy-operations-v3/iron_navy_operations_v3.dll`，op `native_navy_operations_v3`。v3 list 在完整v2字段上加入 `repair_mode`（task+464）与 `split_repair`（task+4F4）。Python显式使用 `NativeNavyOperations(game, operation=OPERATION_V3)`；原v2默认不变。

```text
build_repair_mode ITA DATE FLEET TASK EXPECTED_MODE EXPECTED_SPLIT TARGET_MODE normal
post_repair_mode ITA DATE FLEET TASK EXPECTED_MODE EXPECTED_SPLIT TARGET_MODE normal
build_split_repair ITA DATE FLEET TASK EXPECTED_MODE EXPECTED_SPLIT TARGET_BOOL normal
post_split_repair ITA DATE FLEET TASK EXPECTED_MODE EXPECTED_SPLIT TARGET_BOOL normal
```

正常GUI `18A39E2`→ctor `13DE080(this,CPdxArray<CTaskForce*>*,mode)`；GUI `18A09D5`→ctor `13DE370(this,array,bool)`。两者size50，vtable `2A2A388`，Can `13EED70`，dtor `13E06D0`。`13D9420`将只读临时指针数组转为正常native ref数组，原输入不转移所有权。

验核command仅modeflag+40或splitflag+48之一开启，+4A即时维修flag必须false。Execute `13E85B0`分别写+464/+4F4；构造不请求立即返港维修。模式0 Never repair、1 Low、2 Medium、3 High，证据本地`core_l_english.yml`1522–1525。规则是允许之后仿真怎样自动选择，不等于已经修复；实际维修、分离、返航、重返的结果单列。

MSVC与synthetic host覆盖正常构造字段、Can、拒绝stale原mode/split及不发送即时维修flag。实机规则改变与恢复等Root核对，不能因代码中有post就标实局已验。

## 海军舰队组织补充（独立实验 v1）

`build-navy-organization-v1.ps1` → `runs/native-navy-organization-v1/iron_navy_organization_v1.dll`，op `native_navy_organization_v1`。专用Python：`tools/native_navy_organization.py`。

```text
build_reassign ITA DATE ALL_FLEET_HANDLES_CSV SOURCE_FLEET EXPECT_SOURCE_TASKS_CSV TARGET_FLEET EXPECT_TARGET_TASKS_CSV SELECTED_SOURCE_TASKS_CSV normal
post_reassign ITA DATE ALL_FLEET_HANDLES_CSV SOURCE_FLEET EXPECT_SOURCE_TASKS_CSV TARGET_FLEET EXPECT_TARGET_TASKS_CSV SELECTED_SOURCE_TASKS_CSV normal
```

正常GUI `189B73C/18A520D`→ctor `13DF190(this,destinationCFleet*,CPdxArray<CTaskForce*>*)`，size48，vtable `2A2B048`；目的舰队handle+28，所选task的ref数组+30/count+3C。Can `13EF720`，dtor `E52910`，正常queue。输入临时只读指针数组不转移所有权。

请求冻结所有本国舰队的完整句柄顺序、两个舰队各自完整task成员列表及选中task完整句柄。移动最后一个task可能使源舰队空化或触发删除，影响范围包含两个fleet及所有所选task，不能只看某个parent指针。尚未实机Post；先build和保存完整原舰队/任务/位置/path，再选源非末成员案例或先补正常create恢复路径。队列回执、成员迁移、源对象生命周期分别核对。


## 正式玩家接线（air5／airlife2／navy4）

正式共享 adapter 为 `tools/native_air_navy_actions.py`。三显式开关与六种提议见 `PLAYER_PROPOSALS.md`；现有实验 wrapper 默认 op 不变。时段、自动补充、repair mode 与 split-repair policy 只启用本轮已验 slice。拆并只支持同 native equipment pool、同经验；通用异经验整合仍在剩余 G 中。1.19.5.0 已迁入同一 `native_air_lifecycle_v2` 入口，意大利第 106 联队实机完成 [80 → 40+40 → 80](../../runs/airlifecycle1195_8P4inN/completed.json)，沿用原开关和同日库存核验。

capture 将已有 `native_air_navy_v2` 的完整任务／地区／capability 读回并入 lifecycle frozen state，核对同一完整wing句柄集合。Post 前冻结所有联队的 native inventory、count、基地、原任务配置；Post 后独立读回新句柄和完整任务 inventory。clock 后继续核同一创建实例及其实际已验证配置／任务，而不拿存在一个句柄充当任务保留。

私有 stock 基线复用 capture 对同一 matching-save 的一次解析。可以显式传 `matching_parsed_save={'source_path':原save完整路径,'parsed':已解析对象}` 复用已验证同档 cache；路径、当前日期、完整翼目录／count／基地／任务须匹配，旧调用不增加此参数。原 save 必须保留。模型只收到完整句柄和不含库存正文的 sealed ref。

`NativeTurn(...,save_dir=...)` 对拆并增加一次 **Post 后、clock 前** 的正常保存与单次解析。`air_inventory_private/` 记录源save路径、私有投影、seal和守恒检查。经验、所选型号数量与人力、非目标翼、整 `production.equipments` 库存须通过；失败在clock前停住原请求。之后正常生产／补充的 stock 变化不作拆并反证，独立 `stock_save_verified` 层保持同日证据意义。规则动作不新增此解析。

### Root 可执行的人工 fixture

`tools/native_air_navy_acceptance.py` 不注入、不调用模型、不自动重试；实际游戏 owner 显式 `--execute` 才执行。先准备一个 JSON，例如：

```json
{"country":"ITA","type":"air.period.set","args":{"wing_handle":"0x6900000045","period":0}}
```

```powershell
python tools/native_air_navy_acceptance.py --pid CURRENT_VERIFIED_PID --participants GER,ITA --proposal-file TARGET_JSON --matching-save EXACT_SAME_DATE_SAVE --parsed-cache EXISTING_SAME_SAVE_PRIVATE_JSON --save-dir PRIVATE_SAVE_DIRECTORY --output NEW_OUTPUT_DIRECTORY --step-hours 1 --execute
```

必须用 fresh native 目录，不复用本文示例句柄。`parsed_naval9_restored_private.json` 只对应当时 raw60793823 的已验状态。Root 后续同日生产换型会改变完整经济 context，因此实链起点用 Root 最新 normal-save 与对应解析 cache；日期相等本身不能证明 cache 仍新鲜。之后用各 phase 返回的真实 `save.path` 与 fresh after-capture，不能拿裸 basename 猜文件。合并目标中的新wing handle从拆分 after snapshot读取，不预先猜ID。

fixture 保留完整 capture、私有基线、人工提议来源、非Post build、revision、密封请求、plan、NativeTurn、同日库存保存、clock后观察、原回执、compatibility result、proposal重建与execution audit。`live_acceptance.json` 同时要求审计通过和clock后目标保持；`provider_calls=0`明确人工fixture。已有输出目录拒绝重跑，unknown outcome先对账原journal。

### I 类按需 collector 已接线

Root交付的 `native_information_requests.py` 已通过可选 `native_information_queries` 接入 capture/campaign；全目标在任何RPC前验证，必须配 `native_country_systems` 和显式matching-save。每集合至多16个目标，tactics在本次冻结日期跨国复用一次；默认无额外RPC。原生inputs私存snapshot，再交同一次parse的受控kwargs，不放全图查询。信息日期优先 `state_date_raw`，兼容旧 `date_raw`／control形状；冲突拒绝。离线 capture fixture验证真实shape投影、单parse、catalog复用与参数预检。


## GER未知维修原值与v6b reader

`native_navy_operations_v6b`（新产物`runs/native-navy-operations-v6b/iron_navy_operations_v6b.dll`）保留task+464完整DWORD原值。Root只读diag5实测GER task0x1700000003d为5，正常存档repair_mode亦为5；静态正常Execute13E8611直接写此字段。已证标签/开放写目标仍为0 Never、1 Low、2 Medium、3 High；5的UI语义未知，读值不转换、不夹紧。

Reader对未知值仍返回全部原对象、完整handle与成员/运动状态。Query额外给`repair_mode_known=false`和`repair_mode_label=null`。Expected source绑定完整u32并与当前值精确比较；target仍仅0..3，split target仅0/1。正常Can13EED70不检查旧source，只检查成员/设置flags/target；所以旧值标签未知不限制写入已证目标或独立split bool。原source5配expected3仍拒绝。其它owner/type/parent/path/布尔检查保持。该修复不把home/move提升ready。

`tools/native_navy_operations.py`增加显式OPERATION_V6B，默认保持原v2；原v3/v6b prepare都以u32绑定source，target仍用已证写枚举。先前v6 source<=3限制已撤回，未加载，勿用该候选。

定点诊断`native_navy_diag_v5`只接受status/list TAG，报first_field/field_address/raw_u64/完整fleet/task身份，不分配命令或进入queue。后续实际玩家链沿用原回执，不重发已有Post/clock。静态证据`runs/full_api_20261112/air_navy_complete/repair_can_fields.txt`与`repair_exec_fields.txt`。
