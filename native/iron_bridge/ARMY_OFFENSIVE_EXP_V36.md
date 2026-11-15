# 普通进攻线子图36：独立新建／读回／删除

## 当前交付与范围

有效DLL是 `runs/full_api_20261112/army_organization/build_offensive_exp_v36_build2/iron_army_offensive_exp_v36.dll`，op `native_army_offensive_exp_v36`。最初build目录曾把UI选择位误作资格，撤回不用；36从未加载过，build2保留同op但不覆盖旧产物。build2固定PE pins和included host已通过，当前native实现未再变；恢复后复用了仍适用证据，没有重复编译不变候选。

仅普通unparented army，现有唯一停止的type2 source front、全成员精确绑定、无已有child/secondary计划；单个相邻land目标须在正常本国theatre并由正常分段器返回同一单段。明确排除spearhead、空降／两栖特殊路线。此模块是实验native/domain，不接共享player flags或正式CI，也不代表已实机通过。

## 正常GUI／ABI证据

- GUI fd5eed：alloc70→COrderNewFrontCommand ctor18c9840→queue22c4250。参数为owner group、**int32有序province数组**、parent order指针、**CArmy指针数组**、普通flags000、selected group=owner；Ctor将units+18转typed handles、写parent逻辑ID+68。Can18df550要求目标非空、合法group和parent。
- 省资格不能仅信Can：静态邻接沿用已有information2证据；验证真实CProvince表身份、land、已初始化controller、本国正常theatre映射eeed50；调用与Exec一致的10b8620分段，必须精确一段同目标。所有PdxArray局部结果按正常allocator virtual+10销毁。
- **CArmy+0xc是UI选择intent，不是玩法资格**：CSelectable ctor c16de0清零；析构c16e70在该位true时从玩家selector+538注销。API用显式全members数组表达选择，不读/写该位。保留IArmy→CArmy身份、c56f50正常可控资格、own池与parent assignment、Ctor owner过滤及Can。host中选择位全0仍正常构造，可控资格false则分配前拒。
- Exec18d9070正常产生三个新实例：auxiliary type2（c41bb0，+299=1）、endpoint type2、arrow type1。旧front.child→arrow→endpoint；旧front.secondary→aux，aux targetIDs→endpoint，endpoint.source_aux_id→aux。不是单一type1效果。
- 正常Delete使用新aux实例的COrderDeleteCommand ctor18c89d0/Can18def50/queue。18d14d0的+299分支展开新endpoint并正常清理arrow/aux，保留原source front。没有直接解绑或写玩法字段。

离线PE记录在army_organization/F_offensive_{route,gui,geometry,links,array_tail}_20261113.txt及F_selection_{semantics,setter}_20261113.txt。Windows静态路线为依据，未复制第三方实现。

## 读协议与完整source guards

```
status
list TAG
targets DATE TAG GROUP PARENT_ID
build_offensive DATE TAG UNITCOUNT GROUPCOUNT GROUP PARENT_ID FRONT SECTION FROM TO MEMBER_COUNT MEMBERS... 1 TARGET_PROVINCE
post_offensive 同上
build_delete_offensive DATE TAG UNITCOUNT GROUPCOUNT GROUP PARENT_ID FRONT SECTION FROM TO MEMBER_COUNT MEMBERS... 1 TARGET_PROVINCE AUX_ID ARROW_ID ENDPOINT_ID
post_delete_offensive 同上
```

members是typed handles，parent/aux/arrow/endpoint是逻辑order_id。不要推断三个ID连续，也不要把历史PID/date/order_id写进新请求。

36 list保留全own graph、front/section/range、完整assigned与正常／auxiliary双向关系，新增source_province_ids（order+70有序int32），不把+ec派生显示缓存纳入gameplay source snapshot。显示几何刷新不等于玩法source stale。Delete冻结source geometry与完整子图；from/to是source guard，不额外要求full-range。完整旧parent及所有其他own计划、7/8编制和native_move全unit/path必须独立保持。

`targets`仅发布本国source front边界的正常合法相邻land省ID，不读取敌军单位／情报。省几何可读不代表enemy force visibility。单点取最简单普通路径，未发布任意多段／多目标编辑。

## Root消费入口：一次完整子图cycle

纯SDK／effect：`tools/native_offensive_plans.py`。可执行fixture：

```
D:/conda/python.exe tools/native_offensive_acceptance.py --pid CURRENT_PID --creation-time CURRENT_CREATION_TIME --country ITA --group-handle 0x67e00000035 --parent-order-id FRESH_PARENT_ID --output NEW_OUTPUT_DIRECTORY --execute
```

可选`--province-id`从fresh targets返回中选；省略时选首个正常合格候选。fixture不注入、不切国、不控制UI、不推进时钟、不保存、不调用模型；必须当前正常控制该country并暂停，进程生命周期参数必须匹配。旧42580已失效，不沿用。

Root先用已验35正常创建parent样本（ITA67e/frontb3/sec2/3943曾合法，仍以fresh 35/26 state为准）。35 parent尚未创建时，36 list可读但targets正确拒无parent；不要删GER250/252/253造样本。

入口执行：fresh完整collect→targets→bind完整guards→正常build→独立全量无变化→**单次**Post Create→下一组RPC独立read定位aux/arrow/endpoint三ID并验全图／编制／unit/path→正常同aux Delete build→独立无变化→**单次**Post Delete→独立恢复原source graph。异步回执effect=false不会触发重复Post。

输出before.json、targets.json、create_args/build/post、after_create.json、created_ids.json、delete_args/build/post、restored.json和live_acceptance.json。完成后**parent front仍保留**；Root再按当前fresh 35 state正常Delete同parent，清理整个新样本，计数器不回滚。未知回执／效果失败只保留原journal与读回，不自动重试或盲删；既有输出目录拒再次运行。

## 验证与实际缺口

- build2 native host通过：准确pointer/int32 ABI、UI未选中但显式可控members、normal splitter与局部allocator销毁、海省／异常splitter拒、cache不作source guard、Create新三实例／正常同aux Delete恢复图。
- 4个SDK／consumer测试通过：完整source effects、限定资格／旧child拒、自动新ID消费与精确恢复、重复目录拒、原Post未知结果无重发/无自动Delete。箭头source路径由正常引擎产生并记录，不猜测其端点是否包含在该内部序列。
- 待Root新clone实际36 status/list/targets、正常Post／新三ID／Delete及35 parent cleanup；当前不将host或build晋升为实际行为验收。成功后再正式化及共享接线。
