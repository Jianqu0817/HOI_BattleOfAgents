# 正式普通进攻计划38

## 交付与实机依据

- DLL：`runs/full_api_20261112/army_organization/build_offensive_v38/iron_army_offensive_v38.dll`
- op：`native_army_offensive_v38`；builder：`native/iron_bridge/build-army-offensive-v38.ps1`
- 纯adapter：`tools/native_offensive_actions.py`
- 正式38实证：Root `runs/full_api_20261112/resume_20261113_night/offensive38_player/live_acceptance.json`，两phase均accepted=true。ITA source57新建实际aux61/endpoint62/arrow63，正常同aux Delete；每phase完整玩家链、独立全图/编制/即时全部units/path、clock同三实例、verified save与两审计均通过。ID按实际双向关系定位，不能假定连续。
- 历史37依据：`runs/full_api_20261112/resume_20261113_night/offensive37_native/live_acceptance.json`为无clock native闭环，旧aux58/endpoint59/arrow60仅属于该历史样本，不是正式38的实际实例。

1.19.5.0 已用原版正常存档走通 [创建 → 启动 → 停止 → 删除](../../runs/army_offensive1195_KXcpfq/completed.json)，启停沿用 v40，仍使用同一个三节点子图并保留原前线。

38与已验37的构造/资格/执行/删除实现一致，只晋升新op与正式status/receipt metadata。36/37源码、DLL、纯SDK及consumer保持冻结；38已完成独立加载smoke及正式玩家Create/Delete两phase。

## 范围与完整效果

普通unparented army、已有唯一停止的普通type2 source front、全部members精确绑定、无旧child/secondary图；选一个正常合格相邻land/controller省，正常10b8620必须返回完全一致单段。正常front分支按country connectivity，不能添加fallback的own-theatre area资格。source/front必须仍为本国正常注册对象；几何读取不授予敌军单位情报。

Create通过正常ctor18c9840/Can18df550/queue22c4250产生三个实例：auxiliary type2、endpoint type2、arrow type1。old.child→arrow→endpoint；old.secondary→aux；aux.target→endpoint；endpoint.sourceAux→aux；old/arrow/endpoint各绑定全members，aux不绑定单位。Delete正常ctor18c89d0接同aux ID，精确删除三节点恢复原source图。from/to始终是source guard，不增加Delete fullrange资格。排除两栖、空降、spearhead及多点/多段编辑。

## 正式纯adapter合同

- `ready(status)`：要求op38、ready/abi_ready/live_validated及限定scope capability，experimental=false。
- `state(block,tag,date=None)`：block含`capabilities`、`state`完整38图、`army_state:{membership:7,hierarchy:8}`及完整`units`。不冻结派生显示cache。
- `qualify_targets(block,tag,call)`：`call(payload)`仅调用op38，给每个符合结构的source leaf查询正常资格，返回新增`targets:[raw_reply,...]`的block。native资格失败明确报错，不合成候选。已有child图不请求新目标。
- `collect(game,tag,request_prefix=...)`：上述完整读取及目标查询的NativeGame便利入口，无写操作。
- `collections(block,tag,date)`：`native_army_offensive`全group rows；`native_army_offensive_targets`按`GROUP:PARENT_ID`唯一id的fresh正常目标集合。校验目标来源/date、source leaf和单点格式。
- Create proposal：`army.plan.offensive.create`，target `{group_handle,parent_order_id,province_ids:[ID]}`。
- Delete proposal：`army.plan.offensive.delete`，target `{group_handle,parent_order_id,auxiliary_order_id}`。
- `bind(kind,target,block,tag,date,targets=None)`：默认使用block中对应fresh资格回复，也允许显式传同date/source回复。冻结`expected_date`和完整`before:{orders,army,units}`。
- `payload(tag,kind,args,build=False)`：完整source geometry、成员、库存、逻辑ID等guard生成准确native wire；返回`(OPERATION,payload)`。Delete解析完整三节点关系，不接受任意单一type1删除。
- `baseline(kind,args,current)`：build/Post前完整source/army/units必须精确相等。
- `created_graph(args,current)`：Create后按实际图返回`{auxiliary_order_id,arrow_order_id,endpoint_order_id}`或None；三者均须全旧图未出现且关系/geometry/assigned完整。
- `effect(kind,args,current,before=None,after_clock=False,created_order_ids=None)`：即时精确全量比较，仅允许对应新图/删除差分。Create推进clock后必须传即时已核验的同三个ID；缺失或任一替换均拒。afterclock只更新date及允许正常unit/path演进，完整组织、source/新图身份/geometry/assigned及其他计划仍须相等。不声称进攻推进或部队到达。
- `resources(kind,args)`：全局`army.organization`与`army.plan`资源，与成员/树/其他计划操作互斥。
- `build_ready`/`receipt_ready`：验证正常构造、Can、queue acknowledgment。Post中的`effect_verified=false`是异步协议，不触发重发；实际效果只认下一次独立全图读回。费用/CP不是本adapter新建的账本，不宣称所有动作免费。

native payload布局沿用37，见 `ARMY_OFFENSIVE_EXP_V37.md`。所有请求使用fresh日期/对象，不复用本文样本ID。本次两phase完成后，Root已用35正常删除source57并独立核对完整其他计划/编制/全部unit paths不变；未删除GER原250/252/253造样本。

## 验证与共享接线

固定实际PE pins、38 DLL和included native host通过，日志`runs/full_api_20261112/army_organization/build_offensive38.log`。host覆盖正常构造/全子图/同aux Delete、foreign connected非own-theatre接受、不连通/sea/异常splitter分配前拒、selection不是资格、显示cache排除。纯38 adapter7测及冻结36/37入口8测共15通过，日志`offensive38_adapter_tests.txt`同目录；覆盖非连续三ID、afterclock固定身份、完整source/other图、collections、资源、资格及未知Post不重发。

共享接线已完成，默认关闭，当前候选接线为：

1. E/F dispatcher增加独立default-off `native_army_offensive`，block `army_offensive_native`，接38模块；capture/query发布两个集合，仅该flag请求38与正常targets。
2. dispatcher collect补全units并用`qualify_targets`；bind直接消费冻结block。保持21/24/33/35和所有其他旧flag合同。
3. NativeTurn即时结果保存`created_order_ids`三字段映射；推进clock及原journal执行审计传回该映射，禁止仅保存一个猜测ID或用队列回执替代独立效果。
4. 加proposal/build/revision/seal/NativeTurn/两审计离线fake完整两phase及可执行真实fixture。Root已用fresh新save/cache完成Create→Delete每phase正常时钟/save审计，最后统一35删除source parent。旧36/37入口不变。


## Root正式玩家两phase入口

`tools/native_offensive_player_acceptance.py`复用`native_army_ef_acceptance.run_fixture`，不是原37无clock native cycle。Create和Delete各自fresh capture/query→提议正常build→revision/exact seal→NativeTurn独立效果→1h/verified save→recapture→原build journal重构/执行审计。第一次实际三ID从Create结果账本读取，Delete只用对应aux，下一phase只用上phase新save及其匹配cache。source parent保留，Root最后用35正常清理。bind消费capture中已冻结targets，不新增proposal builder资格RPC，原build journal由共用proposal_request_ids收齐。

```
D:/conda/python.exe tools/native_offensive_player_acceptance.py --pid CURRENT_PID --creation-time CURRENT_CREATION --participants GER,ITA --matching-save EXACT_NEW_SAVE --parsed-cache EXACT_MATCHING_CACHE --save-dir PRIVATE_SAVE_DIRECTORY --group-handle 0x67e00000035 --parent-order-id FRESH_PARENT --province-id FRESH_QUALIFIED_ID --output NEW_OUTPUT_DIRECTORY --execute
```

本次输入matching/save/cache指针为`runs/full_api_20261112/resume_20261113_night/H2_player_final/save.json`；这是历史输入，不是清理后的继续运行缓存。最终当前save/cache见下节清理记录，不以旧同日缓存替代。parent57样本已清理；新测试须先正常创建fresh parent并读取fresh合格目标，不复用本文样本ID。运行必须当前process lifetime匹配；输出已存在一律拒，任何phase失败不自动重发或盲删。若Post/clock已完成但后处理失败，沿共用`finish_fixture_postprocessing`只续capture/审计，不能重新运行已完成phase。

即时和afterclock账本均有`created_order_ids`三字段（Delete持久记录精确被删三实例，源自冻结before）；执行审计重建实际图/删除source关系核对映射，任一ID篡改或最终映射丢失失败。费用与实际推进仍不推断。

## 正式38两phase与最终清理实证

| phase | 实际实例 | 时钟 | 原journal提议重构＋执行审计 |
|---|---|---|---|
| Create | source57 → aux61／endpoint62／arrow63 | 60793853 → 60793854，1h | 80／80通过 |
| Delete | 正常删除同aux61及对应arrow63／endpoint62，保留source57 | 60793854 → 60793855，1h | 80／80通过 |

完整证据为`runs/full_api_20261112/resume_20261113_night/offensive38_player/1`、`2`及总`live_acceptance.json`，共160项审计通过、provider_calls=0。即时事件与clock结果均持久实际三ID映射；Delete phase冻结来源为Create独立核验后的新图和新save/cache。时钟验证同一停止计划子图与完整组织，不等于部队进攻推进。

随后Root在paused/raw60793855通过35正常build→独立无变化→单次Post删除source57，独立全量核对其他计划、编制及全部units/path保持。证据`runs/full_api_20261112/resume_20261113_night/offensive38_parent_cleanup/live_acceptance.json`：accepted=true、pending_cleanup=null。最终私有存档`runs/full_api_20261112/sandbox/userdata/save games/IRON_EFH_complete_cleanup_20261113.hoi4`，匹配cache为该cleanup目录`parsed_matching_private.json`，date1939.12.9.8/raw60793855。实例计数正常推进，不回滚。

F相关20项离线测试（原36/37入口8、正式adapter7、共享完整链/两审计3、两phase消费入口2）通过；海空fixture真实capture合同补manifest的6项focused回归通过，日志`runs/full_api_20261112/army_organization/offensive38_commonfixture_regression.txt`。首轮全套`offensive38_integrated_tests.txt`保留962测中的4错：海空fake缺manifest两case及默认旧politics-v1 host两case。指定匹配politics-v2的第二轮`offensive38_integrated_tests_currenthost.txt`保留962测中的2错：启动时加载的海空fake临时current属性版；其后已改为fake既有played属性并由上述6项回归核验。两份失败日志保留，最终统一集成检查由Root负责。
