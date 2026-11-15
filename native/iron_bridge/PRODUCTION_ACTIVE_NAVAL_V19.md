# Active naval production19：真实进度、正常换型与取消

## 交付与当前证据

单一新操作`native_production_active_naval_v19`，DLL：`runs/full_api_20261112/continuous_20261113/production_active19_offline/build2/iron_production_active_naval_v19.dll`。`build-production-active-naval-v19.ps1`在fresh输出目录构建，拒绝覆盖加载产物。旧8、17合同和已加载18保留；共享pipeline及F/I未修改。

19是正式接口合同，正常constructor/Can/queue沿14/17已验路径，work读取沿Root已验18；status的`active_naval_write_live_validated_at_build:false`只记录编译时证据，`same_candidate_active_write_record_required:true`要求Root对同候选补实际写入验收。SDK不把编译时false当运行资格门。实际active写结果以Root验收记录为准，不以status冒充已经发生。

## active0与positive work都不是正常Remove资格门

17的active0是前期安全切片，不是游戏限制。普通装备菜单1d2e610→17d73f0→17d1ec0调用同Set ctor11d1550；正常Remove GUI callback1fdc520→11d0210没有active0门。Set的normal Can11f2c30确认引用/所有权，Remove Can11f18b0→11ec7a0也不读取进度。Remove Exec11e3260→ee0170只正常移除/解绑MIO/析构，不以produced正值为条件。

18实验为展示损失而要求正progress；19移除此人为门，精确绑定produced>=0。active1的Set清0后可立即同实例Remove0，不多等日更。scope仍为ordinary native57、当前own、active>0、line+90明确none；refit71、非空MIO和军工写不开放。Add继续复用17，不在19另造一路。

## 单位与损失语义

共有base serializer1550290将+38写produced、+28写cost、+30写speed；2545f90→25473c0→25503f0按100000格式化。19 `naval_work`输出：

- produced_raw：当前这艘船/运输船线的已投入工业work，除100000对应save.produced；不是已完成舰船数量，也不是现金余额。
- unit_cost_raw：当前单位的工业总cost，除100000对应save.cost；不是提交命令的一次性费用。
- cached_speed_raw：原生缓存speed，除100000对应save.speed；不据此承诺线性每小时增加量，日更应读真实produced。
- reserved_manpower：naval+118的整数预留人力。naval serializerff3c00在非0时写reserved_manpower，0在save可省略。

Set Exec11e6c5a先比较old/new CEquipmentType身份；不同definition跳11e6cb7将line+38清0。之后manager ee1810调naval虚函数ff3b70→19c4750更新型号/成本，尾ff3ac0按目标crew需求正常预留或释放人力。相同definition还受variant旗标/国家身份比较影响，不能写成“所有换型清0”。19仅开放不同equipment definition Set，原生pointer身份在构造前重查，不依赖nullable key猜类别。

正常Remove ee0170销毁line，ff33d0将已预留人力经d5f970返还国家pool后正常释放对象；工业work不会因为line消失就变成现金退款。receipt和SDK保留industrial_refund_status=not_inferred、command_fee_raw=null；人力pool实际变化需独立同日save核，不把预期返还量冒充观察值。

## Wire与精确guards

```text
status
list TAG
models TAG
naval_model_build TAG DATE LINE PRIORITY REQUESTED ACTIVE OLD_VARIANT TARGET_VARIANT PRODUCED_RAW UNIT_COST_RAW RESERVED_MANPOWER
naval_model_post  TAG DATE LINE PRIORITY REQUESTED ACTIVE OLD_VARIANT TARGET_VARIANT PRODUCED_RAW UNIT_COST_RAW RESERVED_MANPOWER
naval_remove_build TAG DATE LINE PRIORITY REQUESTED ACTIVE OLD_VARIANT PRODUCED_RAW UNIT_COST_RAW RESERVED_MANPOWER
naval_remove_post  TAG DATE LINE PRIORITY REQUESTED ACTIVE OLD_VARIANT PRODUCED_RAW UNIT_COST_RAW RESERVED_MANPOWER
```

LINE为完整type57，variant为完整type70。fresh date/paused/own owner/resolver/vtable、priority/requested/model、实际active、真实produced/cost/预留人力在分配前再次检查。produced可0，cost须正，reserved可0。所有built必须constructed_verified+Can true+postedfalse；Post queue accepted还须独立readback，不重发unknown请求。

Set size0x38/vt2a0ff88/ctor11d1550/Can11f2c30/dtore220f0；Remove size0x30/vt2a10048/ctor11d0210/Can11f18b0/dtor244930。allocator25a01dc，queueb8e400/Post22c4250沿原路径。

## Root当前造样本与恢复责任

Root已用正常17 Add新convoy `0x3b400000039`，原convoy `0x8200000039`请求7→6，经既有production_v1正常factories_delta释放1船坞，新line独立active1；正常4h跨日后raw60793848，新line produced323007/cost7000000/speed323007/reserved0。source为convoy_1，目标6b2属ship_hull_light_1，跨definition适合此样本；6b0与6b2同definition，不用于19清零断言。

Root已实际消费同build2候选：`continuous_20261113/production_active19/live_acceptance.json`及`same_date_save_checks.json`。新3b4 active1的正常跨definition Set将produced323007（3.23007 IC）清0、cost7000000→93150000、reserved0→250；立即同实例Remove0成功，其余8条完整native行与PP不变。同日保存三条舰线produced/cost/speed/reserved/requested/active与native完全匹配。随后原convoy6→7/active7恢复，新3b4消失，原两活跃舰线未换型或删除。实际国家free-manpower pool变化未知，expected release250不是已观察退款；工业退款未推断，真实3.23007已投入进度保留损失。

编译时metadata `active_naval_write_live_validated_at_build:false`只描述编译瞬间；不能作为运行拒绝门。同候选实际记录以上述两文件为准。
生产v1本就支持type56/57：`factories_build/post TAG DATE FULL_LINE_HANDLE EXPECTED_REQUESTED DELTA`，ctor11cd3e0→Can11edcc0→queue。请求增加不保证active增加，必须独立读实际分配；不写虚假active值。

## SDK、独立效果和存档核对

`tools/native_production_active_naval_v19.py`提供NativeProductionActiveNavalV19、snapshot/bind/payload/compare_effect/save_work_checks。

```python
state = snapshot(api.inspect("ITA", request_id="fresh.read"))
args = bind(MODEL, line_handle, state, target_variant)
api.action("ITA", MODEL, args, request_id="fresh.build")  # 默认build
# Root核build全list无变，再以同args显式post=True；不重发unknown。
```

compare_effect核完整未受影响line与已知PP，Set跟踪同实例/精确请求与active/目标/amount、produced0并报告实际cost/crew变化；Remove核line消失与正常priority重排，分别报告lost work和待核国家人力pool变化。它不替代XP/stock/国家manpower的同日保存验收。

`save_work_checks(parsed, state, control)`要求已解析的matching save数据（wrapper需取parsed）、同frozen raw/date/played的native_control state；用现有_save_date处理0..23 ISO到1..24存档小时，不改save_hour24规则。Decimal核produced/cost/speed的raw比例、实际active/requested/预留人力及完整naval inventory，无二次解析大save。

## 离线证据

production_active19_offline/test_host.py与host_results.json：11个真实included-sidecar fake-memory host案例，包括positive work Set→立即Remove0（无clock）、build无变、same-definition拒、MIO拒、每个工作/active/crew guard stale、Can拒与Post拒。46 literal真实PE pins匹配，DLL/host /W4 /WX构建通过。旧8/17另从当前共用源编译回归，未覆盖加载DLL。SDK测试同时覆盖Remove0、真实费用单位与save小时24。

18保持实验正work slice及其加载对象，不做覆盖；19是此后Root消费的唯一新候选。该候选已通过Root实际写入；正式玩家入口见[PRODUCTION19_PLAYER.md](PRODUCTION19_PLAYER.md)。


### matching-save与速度缓存

Root首轮玩家capture在无Post/clock的同日正常GER→ITA切国后，GER六行全字段相等，ITA三行只有+30 cached speed改变：82为1938045→1938030、83为3230075→3230050、3b5为323007→323005。完整inventory和produced/cost/crew/requested/active逐字段完全相等。19正常命令guard不含speed；save检查保留该缓存精确save/native/delta及matches，作为informational而非资格门。真实已投入produced、cost、crew、request、active和inventory仍严格相等，1raw进度差也拒绝，不设容差。不将缓存刷新说成实际工业消耗或进度丢失。
