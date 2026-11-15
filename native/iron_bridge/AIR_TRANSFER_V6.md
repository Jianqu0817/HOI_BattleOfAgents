# 将联队调往另一个本国机场

启用`native_air_transfer:true`后，玩家先查`native_air_transfer`选联队，查`native_air_transfer_bases`选目标州，再提议：

```json
{"type":"air.base.transfer","args":{"wing_handle":"0x6900000045","target_state_id":115}}
```

示例ID仅对应本批记录；实际使用当前冻结查询的ID。软件填写基地handle、源基地、已有目的地、日期和状态守卫，正常引擎Can决定最终资格。查询提供联队名称、机型、飞机数、当前基地州，以及本国已知可用地面机场。`healthy_levels`是保存的完好等级，不是已验证的容量或航程承诺。

## 结果分清调动和抵达

- `transfer_order_verified=true`：真实提交后独立读回目标机场，与原指令一致。
- `arrival_status=in_transit`：仍在调动；不能称作已到达或已支援作战。
- `arrival_status=arrived`且`arrival_verified=true`：同一联队已在目标基地、在途目的地已清空。
- `support_status`与费用保持unknown；换机场不是制空／近距支援任务完成。

当前仅发布本国拥有、保存中确有完好等级的地面机场；盟友机场、占领机场和航母未加入这一菜单。在途向当前源机场取消的正常Can实测拒绝，未提供伪造取消；抵达后可正常调回。

## 原生和软件接线

op `native_air_operations_v6`，DLL `runs/full_api_20261112/priority5_20261113/build_air6/iron_air_operations_v6.dll`。旧4／5源码、DLL、默认SDK和时段flag保持不变。6复用原有normal transfer ctor19cccf0／Can19d4cc0／主线程队列，只增加已核自身飞机计数及显式6身份／能力声明。

纯合同`tools/native_air_transfer.py`注册到既有`native_air_navy_actions`，沿用capture→query/propose→原生build→观察revision→密封→NativeTurn→实际效果→clock/save→两审计。维护者仍用`tools/native_air_navy_acceptance.py`，没有另建平台。默认flag关闭时无新增RPC；开启时复用同一次匹配保存解析。完整原生基地目录仅留私有journal，先按本国所有权及已知机场过滤，再生成冻结查询和分页。

## 独立副本证据

- 早期5正常调动：`priority5_20261113/air_transfer_probe/live_acceptance.json`，ITA第5航空队80架，从州2调到115、实际抵达，再正常返回州2；每向在24小时内确认抵达，没有把该预算当固定耗时。
- 新6正式玩家链：`priority5_20261113/air6_player/{1_outward,2_return}/live_acceptance.json`，两phase各97项审计、各24小时预算，均确认抵达。总索引`air6_player/live_acceptance.json`，最新完整保存／解析由其path／parsed_cache给出，正常返回完成，无pending调动。
- 两phase都遇到真实新闻事件暂停，分别在原run／原journal上续完剩余6／18小时；没有重发调动。`bba_news.0`后来已不在待决目录，原因未知，未提交该事件选择；`news.12`的正常选择／正常关闭有独立证据，见`event_news12/native_acceptance.json`。
- 构建／included-sidecar host通过，`build_air6.log`。SDK／完整玩家fake覆盖本国过滤、数量／身份、默认off、一次解析、在途／抵达、篡改拒绝、unknown不重Post／不推进。更完整事件选择和海军母港仍是下一工作项。

## 暂停后接续

fixture遇到待决事件返回`status=interrupted, accepted=false`并保留原native_result，不再误取不存在的save。事件已通过正常路径处理后，复用`NativeTurn.resume_interrupted()`续原时钟；只有status completed后才用`finish_fixture_postprocessing()`接续观察／适配／审计。后处理失败只重做相应后处理，并复用精确匹配的parsed cache，不重新发送动作或推进原预算。
