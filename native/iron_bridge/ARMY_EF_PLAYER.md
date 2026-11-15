# 军队21／24／33软件玩家接线

独立flags：native_army_commanders、native_army_tree_extension、native_army_plan_execution，默认false；模块7/8是完整身份和登记树读源。旧create4/reassign7/lifecycle11/tree14合同不变。正式backend21/24/33分别独立，32加载产物冻结，不再作为玩家backend。没有发布未实测29/31。

## 输入与效果

- commander21：`army.commander.set {group_handle,leader_handle}`，null解除。冻结全部own角色、group双向绑定、完整7/8与CPquote；正常GUI行gate、Ctor/Can/queue，立即验证精确费用和全绑定，clock后CP可正常收入。正费用实际样本未验，不能宣称已验证非零收费；status_visible不作为资格。
- tree24：`army_group.delete {group_handle}` / `army_group.reparent {target_group_handle,army_handles}`。冻结全7/8、完整siblings/children；同战略CTheatre、父无将领/计划、所选child无计划。Delete只注销父并保留普通children；末child跨parent转出正常注销空旧父，句柄消失是预期效果。
- plans33：`army.plan.execution.set {group_handle,enabled}`。冻结全own计划图、完整7/8、native_move全units/path。仅普通顶层army直接leaf；正常构造order_id=0/include_children=0整体执行/停止。立即只flags变化，编制与单位path不变；clock后只验证相同对象/完整编制和flags，允许正常路径演进，不代表到达或作战胜利。

## 可执行实机入口（仅Root）

`D:/conda/python.exe tools/native_army_ef_acceptance.py --proposal-file TARGET.json --output NEW_PHASE_DIR --matching-save LATEST_VERIFIED_SAVE --parsed-cache EXACT_MATCHING_PARSED_JSON --save-dir PRIVATE_SAVE_DIRECTORY --participants GER,ITA --pid CURRENT_PID --step-hours 1 --execute`

TARGET.json必须只有country/type/args。例如：

```json
{"country":"ITA","type":"army.commander.set","args":{"group_handle":"从fresh query选择","leader_handle":null}}
```

入口复用已验海空fixture合同，只开启该动作flag；fresh capture→人工提议/build→冻结revision→exact seal→NativeTurn→独立effects→clock/verified save→after capture→原journal提议重构审计和执行审计。产物live_acceptance.json，provider_calls=0。正常成功回执后不重发；若后处理单独失败，调用finish_fixture_postprocessing续完，原native_result与journals保留。

Root建议样本：ITA普通army空将领→任命→解除；tree14正常创建A/B后24重编最后child注销A→24删除B，不能把新建ID叫原ID恢复；GER从fresh33 list及8选真正普通leaf计划（此前25为5f3/order225），执行→停止。每phase最新date/save，不能复用60793823或60793833。

## 离线证据与待实机项

- 21沿19任免实机、24沿20/22实机，33沿25 flags实机；只晋升metadata，不替代最终软件玩家链实测。
- 三个domain纯adapter，以及共享fake链6种方向（将领任/免、删除/跨parent、执行/停止）、四种target原journal重构及payload篡改拒绝通过。
- 全suite首次838项仅2项旧politics host版本错误；同7个politics测试改指向现有fresh host全部通过。日志见army_organization/ef_shared_all_tests_20261113.txt、ef_politics_host_corrected.txt。新增受影响测试单独通过。
- Root已完成21/24/33正式软件玩家链：`continuous_20261113/army_ef_player/commander_plan_acceptance.json`的任免／执行停止四phase，加`continuous_20261113/army_tree24_player/live_acceptance.json`的跨父重编／删除两phase；各自完整效果、一小时推进、保存和两审计通过。末态raw60793839、暂停ITA，原3army层级与全部师归属恢复。第一次GER fixture在build前因未切目标国被拒、没有Post／clock；入口已补正常切换与finally恢复，3项测试过，成功phase不重放。完整E/F仍缺可见战区、特殊将领/能力、F绘线/编辑/删除等。
