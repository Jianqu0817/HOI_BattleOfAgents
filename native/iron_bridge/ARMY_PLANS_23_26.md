# 作战计划图、执行flags与前线几何

## 已实机只读

23 `native_army_orders_read_exp_v23`：按完整本国登记army，从+98/+b0/+c8读root，再递归+1f8/+2d0；COrderInstance+244逻辑ID、+248执行flag，经正常c402a0反查。+8是secondary vtable，不是typed handle。ITA3组空，GER20组14非空，见 `continuous_20261113/native_reads/orders23_GER.json`。

26 `native_army_fronts_read_exp_v26`：本国登记theatre+50 fronts，CFront+18反绑、+20 provinces、+58 sections，section+10反绑和+30有序province数组，province+a4 ID；typed front resolve精确。GER15 fronts实机通过，见native_reads/fronts26_GER.json。该几何不代表敌军可见性。

两reader均仅status/list TAG，须正常played本国且暂停；Root实测后恢复ITA，同raw60793823。

## 正常全army叶计划执行25

GUI fcf5d0正常ctor18c8c50(size38)，order_id=0、include_children=0；Can18defb0，queue22c4250，Exec18d64a0。限制top-level普通army、全部直接plan都是leaf且owner反绑正确；冻结所有ID/flags。

```
build_set_plan_execution DATE TAG UNITCOUNT GROUPCOUNT GROUP ORDER_COUNT (ORDER_ID OLD_BOOL)... NEW_BOOL
post_set_plan_execution DATE TAG UNITCOUNT GROUPCOUNT GROUP ORDER_COUNT (ORDER_ID OLD_BOOL)... NEW_BOOL
```

Root `continuous_20261113/plan_execution25/live_acceptance.json`：GER普通army0x5f300000035/order225启动再停止（以selected.json及wire为准）；build完整图/树/133units含path不变，Post独立全图仅所选执行flags改变，正常stop全部恢复。无clock，恢复ITA并save IRON_plan25_restored_ITA。此证据只证明正常计划执行flags，不证明推进、进攻或到达。

正式33沿同一正常命令路径，独立默认关闭的`native_army_plan_execution=true`已贯通玩家链。`continuous_20261113/army_ef_player/commander_plan_acceptance.json`记录真实执行／停止两phase，每次fresh capture/query、build、revision/seal、NativeTurn、独立全图效果、推进一小时、保存和两审计均过，最后恢复停止。clock前完整路径不变；clock后允许正常路径演进，继续核对同一计划、flags和完整编制，不将其算作抵达／战斗胜利。旧32加载产物冻结，当前正式backend为`native_army_plan_execution_v33`。

## 绘线后续

正常newroot GUI fd0895 alloc70→fd08f8 ctor18c9b20→queue22c4250；参数为group指针、front handle地址、section ID、两端归一化范围、CArmy指针数组、flag。范围helper10ce370将两端clamp至0..100000并排序，存实例+268/+270；Exec18d9a30创建type2并存front+258/section+260。该命令会清理既有root，首次安全实现只接受无计划army，且须先有完整几何及绑定独立读回。现仍未交付绘线写入，不以Can通过替代正常GUI门禁。


## 27–31新绘线／删除路线

27完整geometry只读已实机GER20组通过：native_reads/plan_geometry27_GER.json。原字段delete_gui_gate_raw(+ec)是fc5e50空编辑对象取消分支的raw计数，不是所有正常Delete的通用门禁。正常手动删除模式fd3a13..fd3a88校验选中plan所属国家后，alloc38→ctor18c89d0→queue22c4250，不要求+ec=0。

28仅正常NewRoot构造/Can/析构探针，无Post。29增加fd06fe..fd079a正常所选unit资格门禁与正常队列；只允许top-level普通army、无任何既有plan、全部当前成员、同theatre已登记front/section完整有序provinces、0<=from<to<=100000。Root实际GER筛选合法候选0，未build/Post；不能捏造front或绕过无旧plan限制。

30只删type2独立停止front root，31显式支持type2或5的单独停止非special leaf root。两者要求完整assigned正好是该army所有成员；build全geometry及hierarchy不变，Post正常Delete后唯一目标计划删除、其他全部geometry/单位绑定/树精确保持。31不是在30加载文件上改行为。

```
probe_new_root DATE TAG UNITCOUNT GROUPCOUNT GROUP FRONT SECTION FROM TO MEMBER_COUNT MEMBERS... PROVINCE_COUNT ORDERED_PROVINCES...
build_new_root / post_new_root 同28参数
build_delete_root DATE TAG UNITCOUNT GROUPCOUNT GROUP ORDER_ID FRONT SECTION FROM TO MEMBER_COUNT MEMBERS...
build_delete_leaf_root DATE TAG UNITCOUNT GROUPCOUNT GROUP ORDER_ID TYPE FRONT SECTION FROM TO MEMBER_COUNT MEMBERS...
```

30/31的Post换首词post_。模块对应native_army_root_probe_exp_v28、native_army_root_exp_v29、native_army_root_delete_exp_v30、native_army_leaf_delete_exp_v31。每版独立build脚本及included host已过；28–31尚未实机写验收。wrapper tools/native_army_plans.py提供完整冻结输入payload，4测试包含25真实启动/停止回放。既有type5删除后原ID不可恢复；重新画front是新语义，不能称旧计划恢复。


## 后续ITA实际样本与31b修复

新fresh raw60793842的ITA有3普通未隶属army、15 own fronts、69个SDK几何选择；不是GER父计划占用的两组。ITA theatre完整句柄0x1000000043（high32=16），GER为0x100000043（high32=1），不可缩写为同一“1”。26和29按country own登记theatre+48 owner、front+18 backlink和theatre+50包含校验；front数相同不代表跨国共享。

Root已正常build旧29：ITA army67e / front0xb300000042 / section2 / [3943] / range0..100000，ctor/GUI gate/Can通过，未Post，全部27/8/7/native_move74单位精确不变。证据continuous_20261113/plan29_ITA/{selected,build,before,after_build}.json。优先这条已消费路径，不为GER造空计划样本。

31原native parser因替换错误写成expected_kind!=expected_kind，未真正限制kind2/5；Root在加载前发现，无31实际Post。已改明确expected_kind!=2&&expected_kind!=5，fresh输出build_leaf_delete_exp_v31b/iron_army_leaf_delete_exp_v31.dll（op31不变，旧31确认未加载）。host新增实际root与wire同时为kind1/6的反例，构造分配前拒绝，2/5正常build仍过；31 pins/host通过，见build_leaf_delete31b.log。只用31b，不加载原31。

Parented正常GUI判定：fd0771..fd077b接受unit.group==所选普通army，无parent=null要求；29该限制是原安全切片。GER1c0/601各15单位实际都绑定parent602的250/252/253计划，own根空不等于无计划绑定；c45310返回已有assigned order，正常GUI仅允许kind5且owner为所选army，不能挪用旧parent绑定。34曾离线验证parent+sibling守卫，但未加载、未实测，继承旧31 parser缺陷，当前撤回不用，不继续投入；以后若恢复需先修该缺陷。现由29真实新建→独立读回→31b正常删除同实例解决最小闭环，等待Root真实Post/效果证据。
