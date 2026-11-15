# ArmyGroup删除与跨parent改编24

正式op `native_army_tree_extension_v24`，DLL `runs/full_api_20261112/army_organization/build_tree_extension_v24/iron_army_tree_extension_v24.dll`。24合并已实机20显式Delete及22跨parent重编；14原合同不变。

正常Delete18c6f30/Can18de370→Exec18d3370，移除父注册，保留普通child army并清parent。正常重编复用Assign18c6ae0/Can18de2c0，position=-1；末child转出会正常注销原父。两端必须同战区；父无commander/plans，所选child无plans。此切片不含跨战区、不声称带将领或计划的树删除已支持。

```
build_delete_army_group DATE TAG UNITCOUNT GROUPCOUNT SOURCE CHILDCOUNT (CHILD MEMBERCOUNT MEMBERS...)
build_reparent_armies DATE TAG UNITCOUNT GROUPCOUNT TARGET TARGET_CHILDCOUNT TARGET_CHILDS... SELECTCOUNT (ARMY OLD_PARENT MEMBERCOUNT MEMBERS... OLD_SIBLINGCOUNT OLD_SIBLINGS...)
```

Post将build_前缀换post_。完整target children及每个源parent完整siblings必须匹配；不以子集守卫掩盖源变化。

Root实机 `continuous_20261113/tree_reparent_delete/live_acceptance.json`：14创建A/B，22把67e A→B并注销空A，20删除B保留两个普通army；完整3army与所有师backlink恢复，raw60793823未进clock，save IRON_tree22_20_restored。

纯adapter `tools/native_army_tree_extension_actions.py`：`army_group.delete {group_handle}`、`army_group.reparent {target_group_handle,army_handles}`；block `{capabilities:24status,state:{membership:7raw,hierarchy:8raw}}`。全before与独立effect精确匹配，2个测试消费20/22真实记录。

独立默认关闭的`native_army_tree_extension=true`已贯通正式玩家链。`continuous_20261113/army_tree24_player/live_acceptance.json`记录正式14正常创建两父组作准备，24跨父重编最后child并注销源父，再24显式删除目标父保留两个普通army；两phase分别经过fresh capture/query、build、revision/seal、NativeTurn、独立效果、一小时推进／保存和两审计。最终原3army完整层级、全部师归属精确恢复（日期正常推进2h），provider_calls=0。新建父组ID不回滚。
