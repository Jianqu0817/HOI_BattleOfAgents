# 正式计划生命周期35：整section前线与同实例删除

## 已验路径与范围

op `native_army_plan_lifecycle_v35`，DLL `runs/full_api_20261112/army_organization/build_plan_lifecycle_v35/iron_army_plan_lifecycle_v35.dll`。只晋升已实机29 NewRoot和31b正常type2 Delete：普通unparented army、无旧own plan、全部成员、同本国CTheatre登记front与完整section、有序province冻结；Create范围固定0..100000（status full_section_only仅指CREATE）；Delete仅唯一停止、无child/特殊标记的type2 root，全army成员须精确绑定。Delete的from/to是冻结source geometry守卫，不是正常ctor输入或额外full-range资格；允许精确匹配的partial range停止type2。partial Delete只有native/纯host回归，没有额外实机样本；已实测样本仍为0..100000。type5虽然有旧host覆盖，未晋升为实际支持。旧29/31/33合同不变，35不是完整F或parented支持。

Root原生实局 `continuous_20261113/plan29_ITA/live_acceptance.json`：ITA67e/frontb3/section2/[3943]，创建新55、stopped、2个全成员；独立27图仅新增该root，8/7/native_move74单位含path不变；31b build全量无变后删除同55，完整图/树/成员/path恢复。无clock，不回滚ID计数。

正式35完整玩家两phase也已通过：`continuous_20261113/plan35_player/live_acceptance.json`。创建独立读回的新order56，再从phase1结果取得同56正常删除；各phase包含fresh capture/分页查询、proposal build、revision/seal、NativeTurn完整立即效果、1h推进／保存与两审计，provider_calls=0。最终raw60793844暂停ITA，新56已删除，不能把历史55/56硬编码到下一次请求。

## 显式玩家接口

`native_army_plan_lifecycle=true`默认关闭；加载基础7/8、front26以及35。不需要33写模块或旧编制flags。

```json
{"type":"army.plan.front.create","args":{"group_handle":"0x67e00000035","front_handle":"0xb300000042","section_id":2}}
{"type":"army.plan.front.delete","args":{"group_handle":"0x67e00000035","order_id":56}}
```

这里删除56仅示意；必须使用此次创建独立读回的真实ID，不照抄历史55。查`native_army_fronts`和`native_army_plan_lifecycle`。捕获块为`army_plan_lifecycle_native`，含35完整geometry图、26完整own fronts、7/8完整编制和native_move完整unit/path。纯adapter持有完整before和guards，不让模型填写费用、原始wire或快照。

正常build/Post使用与已验29和type2删除同构的wire：

```
build_new_root DATE TAG UNITCOUNT GROUPCOUNT GROUP FRONT SECTION 0 100000 MEMBER_COUNT MEMBERS... PROVINCE_COUNT ORDERED_PROVINCES...
build_delete_root DATE TAG UNITCOUNT GROUPCOUNT GROUP ORDER_ID FRONT SECTION FROM TO MEMBER_COUNT MEMBERS...
```

Post只换post_前缀。GUI资格、ctor、Can、正常queue、独立跟随RPC effects分别记录。35的实际回执字段是normal_constructor_verified、posted、probe_snapshot_unchanged、can_execute（Create还有gui_eligibility_verified），没有constructed_verified/queue_accepted；软件显式验证这个已知backend的真实schema，不制造这两个字段。异步回执effect_verified=false/created_order_id=0不等于失败或可重发；创建ID仅由独立完整读回定位，clock及审计跟踪相同group/order ID。未知结果保留原journal，不再次Post。

立即效果精确检查完整own计划图、front几何、编制及全部unit/path；Create只增加新type2 root及全成员绑定，Delete只移除此已冻结root。clock后仍核完整编制、全部own计划与相同创建ID/geometry/assigned；世界front几何和正常路径可演进，不据此宣称推进或到达。删除不会回滚全局计划计数。

## Root两phase验收

复用`tools/native_army_ef_acceptance.py`，它fresh capture/分页冻结query→正常proposal build→原journal重构→revision/exact seal→NativeTurn/独立effect→1h/verified save→after capture/两审计；默认不执行，只有--execute才运行。不调用模型。

初始匹配缓存已由Root一次完整解析，直接复用`continuous_20261113/plan29_ITA/parsed_restored_private.json`（wrapper source_path/parsed），其source是live_acceptance.json的save.path。不要因日期相同复用production17旧cache。

Phase1用`configs/army.plan-lifecycle.acceptance.example.json`（仍须Root确认fresh对象），全新output，--matching-save为上述restored save，--parsed-cache为上述新cache，--participants GER,ITA、--step-hours 1、--save-dir私有目录、--pid当前。

Phase2从phase1/native_result.json的effects里读取created_order_id，生成delete target；matching-save改为phase1的save.path，parsed-cache改为phase1/live_acceptance.json的parsed_cache。使用新output，绝不重放phase1。若NativeTurn已成功、仅后处理失败，用同模块finish_fixture_postprocessing续审，不再次Post/clock。

## 离线验证

35固定PE pins与included host通过；补充partial stopped type2精确range build/Delete及错误range在allocation前拒的host回归，只编新host、不重建或修改Root已加载DLL。支持kind2，actual-kind1/5/6在分配前拒。纯adapter消费实际29/31 before/after/restored全量记录，异步receipt保留false/0仍用跟随RPC验证，新ID错误和kind1/5/6反例拒绝。共享fake create/delete全链包含frozen query、flags默认off、capture隔离、原journal正重构/篡改拒绝、exact seal、正常回执schema、独立effects、clock ID追踪与原Post单次审计。旧21/24/33、prod17、trade7、G/I合同保持。
