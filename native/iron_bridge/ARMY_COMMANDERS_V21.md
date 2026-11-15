# 普通army将领任免21

正式op `native_army_commanders_v21`，DLL `runs/full_api_20261112/army_organization/build_commanders_v21/iron_army_commanders_v21.dll`。21仅晋升已实机19的行为与metadata，不覆盖19加载产物。

## 正常资格与费用

本国own status池为CCountryCharacters+10，ArmyLeader+a8角色与manager+70全体leader身份集合精确相等。status_visible不代表可分配；手动GUI行资格1b5edc0调用c677b0，再用c6ad70正常quote与country+1f0的CP比较。19实机46/46行enabled。

普通army、候选当前未分配、普通分配路线、原绑定与CP及quote精确冻结。正常Ctor18cb980/Can18e0540/queue22c4250；Exec18db330正常绑定，再由2574ba0取负、7179b0扣CP。删除任命使用null候选。没有直接写绑定或CP。

```
build_set_commander DATE TAG GROUP OLD_LEADER NEW_LEADER EXPECTED_CP EXPECTED_COST
post_set_commander DATE TAG GROUP OLD_LEADER NEW_LEADER EXPECTED_CP EXPECTED_COST
```

## 实局证据及adapter

`continuous_20261113/commander_v19/live_acceptance.json`：ITA将leader1bb任命到army67e，再正常移除；每次build全list不变，Post后全部46leader/group双向绑定、完整hierarchy和所有师backlink精确核对，移除后完全恢复。quote0，CP14200000保持，raw60793823无clock；save IRON_commander19_restored。非零收费样本尚未实测，metadata保留positive_fee_live_validated=false；特殊fieldmarshal/晋升/能力路线尚未闭合。

纯adapter `tools/native_commander_actions.py`，kind `army.commander.set`，target `{group_handle,leader_handle}`（null移除）。输入block `{capabilities:21status,state:21list,army_state:{membership:7raw,hierarchy:8raw}}`。bind冻结全leader/树/CP，立即effect精确验证扣费，after_clock允许CP正常收入但保留身份及双绑约束。独立默认关闭的`native_army_commanders=true`现已贯通capture、冻结查询、提议/build、revision/seal、NativeTurn和两审计。

正式21实际玩家链：`continuous_20261113/army_ef_player/1/live_acceptance.json`与`2/live_acceptance.json`，任命／解除各推进一小时、核保存和clock后绑定，provider_calls=0。quote仍为0，不能用合成正费用测试替代非零收费实局证据。
