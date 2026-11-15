# 完整本国登记战区/军队目录：只读 exp8

入口 `native_army_hierarchy_exp_v8`，DLL `runs/full_api_20261112/army_organization/build_hierarchy_exp_v8/iron_army_hierarchy_exp_v8.dll`，wire `status` / `list TAG`，Python `list_army_hierarchy(...)`。独立于正式create4和reassignment7，不改变旧division-derived列表合同，也没有写入口。

## 目录依据与边界

正常country加载/新建CTheatre登记路径74f652把theatre存入CCountry+168数组（+170capacity/+174count）；CTheatre ctorf68bf0将owner country index存+48。

- 普通group工厂f702d0将新组同时登记theatre+80和+b0。
- ArmyGroup工厂f70110、derived ctorc3f430使用type53/CArmyGroup vtable29cee58、marker39=1、child数组+230；普通COrdersGroup为vtable29cedc0、marker0。
- 普通删除f7f930从+80和+b0移除；ArmyGroup删除f7f360从+98和+b0移除。因此+80普通组与+98 ArmyGroup的精确并集应等于+b0全部登记组。

exp8枚举完整country→theatres→all registered groups，包含空普通组、空ArmyGroup、child组和没有师的theatre。每个group核对vtable/kind/fulltype53handle/resolver/owner/theatre；成员必须对应完整own-unit列表及member_subobject/backlink。parent+1b8必须指向同theatre登记ArmyGroup，其child数组与backlink双向一致；循环、重复、外来成员或不一致登记明确失败。既有division-derived非空组/战区也必须完整出现在新目录。

`complete_for_country_registered_groups=true`只指上述登记入口，不等于全局registry或不可达heap对象普查。Root的当前ITA只读样本live_v6/full_theatre_groups_vm.json显示1theatre、+80/+b0均仅1662/1663/1664三组，无额外**登记**空组；不能把此边界扩成全世界未改变。

## 验证与使用

```powershell
./native/iron_bridge/build-army-hierarchy-exp-v8.ps1 -OutputDirectory <fresh-directory>
```

实际固定PE11literalpins全匹配；actual included-sidecar host含无师theatre、empty普通组、ArmyGroup-child关系，以及foreign owner/member、duplicate registration、坏parent拒绝。Python12tests通过。默认真实PE核验；CI可显式OfflineBuild，DLL运行时hash/pins仍必验；已有DLL/host不可覆盖。

返回groups含army_handle、theatre_handle、kind、parent_army_group_handle、member_handles、child_handles；theatres含完整registered_group_handles。只有当前受控国家且暂停时才给出完整snapshot。能力仍experimental，Root接手纯读实机对照。
