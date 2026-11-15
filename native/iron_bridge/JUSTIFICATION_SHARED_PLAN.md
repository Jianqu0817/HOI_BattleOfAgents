# H4 共享接线 — 已实施候选，等待Root实机

## 决策与真实输入

复用成熟E/F runner的`domain_module`入口，不复制整套fixture。使用正式`native_justification_v4`，保留exp1/2/3。Root已证明3c原生Create→正常1h→fresh同实例Cancel；新4只需load/status smoke。下一玩家链participants GER/ITA，actor ITA，目标SWI不加入participants、不关SWI AI、不读其inbox；不重置已花PP/XP，不改旧stage_coup／已有CWargoal。

Root在F40清理完成后已移交共享唯一写权；以下capture到双审计和薄CLI已经实施，未改主STATUS／主计划。最终native产物为build-v4b，额外修复永久input-tuple锁，不再只作metadata晋升。

## 首次capture不漏外部目标

`native_capture.py`增加默认false flag和bool校验、v4 status及own list/types采集。false不增加status／read RPC。开启也不遍历participants自动读对外states；自己原journal历史target经验证后才补fresh公共target。各国block只包含自己的活动／自己的原journal索引。

`native_information.py/native_capabilities.py/model_trial.py`加入域collection、上述两kind及typed target。每个collection是list可分页；查询外部目标明确unrequested与known_empty。`native_observation.py`深拷贝／菜单／bind重算／exact seal／to_plan flag加入H4，不改变已有E/F/H2 schema。

## proposal补读与报价必须先成为观察revision

`native_proposals.py`先按actor验证process/date；若target未冻结，调用H4 `supplement_wires`的v5 public identity和v4 states，无Post；`extend_target`生成明确revision。随后对create正常quote，`with_quote`再形成同日明确quote revision；cancel不加create州所有权或CB enabled前提。最终用完整新观察bind/probe/build。

记录建议`justification_revision_request_ids={identity,states,quote}`（已有target时仅实际新请求键），逐项保留原op/payload/raw回执；不假填从未调用的request。结果带目标补读／quote数据及新观察，但不得修改base_observation或raw native snapshot来掩盖依赖。

merge/rebuild/exact seal必须用原始journal经`revision_from_journals`重建补读和quote，与保存的新观察逐字段一致，再重做bind/payload。`proposal_request_ids(record)`收齐这些额外ID、原有最终buildID及own targethistory原Post来源ID；避免E曾漏quote journal的同类问题。默认不开H4时旧proposal行为不变。

## execute与clock只消费真实attempt

`native_turn.py`接入typed flag/FIELDS、op/payload、status/process preflight、own list observe和全before baseline。probe/build确认用H4 receipt_ready；actual Post后保留原native attempt，独立list重算即时effect。action_effect记录完整before/after/actual attempt（以及create的新handle），不把构造／排队当生效。

clock终态重算同时传原actual attempt与对应即时观察给H4.effect(after_clock=True)。既有逻辑若只保留Post receipt还不足以验证create的跨clock同handle；从唯一对应action_id/country的action_effect取即时after，不能合成。cancel即刻只删精确任务，clock后保持不存在；所有旧活动／goals保留。

`verify_native_campaign.py`和proposal audit两侧按原journal重算同一native Post及读回，收到unknown不补造postedtrue；需要的baseline list、quote、probe、Post、即时list、clock后list ID均收齐。create/cancel有真实constructed_verified/posted字段，无需照抄H2的特殊字段改名。

外交pair使用现有外交全局锁路由；把新justification pair加入同一规范化，防止跨actor／外交族同pair并发。只处理外交pair，不全局化其他资源；PP已改为既有`("political_power", None)`；共享时必须只把pair global，PP保留`(tag, "political_power", None)`，不能把整组资源global。必须用真实shared validate_plan证明H4与同actor advisor/law/decision/CF的PP动作冲突、不同actor不冲突。native action带id/kind时使用H4.frozen_args显式提取完整真实guard，再交严格payload；不放宽FIELDS。

## runner、CLI、两审计与恢复

域已提供`domain/check_process/collections`，复用`native_army_ef_acceptance.run_fixture(..., domain_module=H4)`以及finish_fixture_postprocessing；不复制生命周期，不修改E3/F38/F40候选合同。新H4专用薄CLI封装proposal与matching save/cache；无execute不连游戏。

两phase：先ITA→SWI创建，执行正常1h并读实际handle；第二phase重新fresh捕获／按自己的历史target补public identity/states，以实际同handle取消，再执行有界clock／save／独立读回。每phase两审计均过才接受。Root已保持participants GER/ITA AIoff；SWI只作target，不需要prepare_ai，也不应把H2 actorSWI的准备逻辑复制过来。

fixture失败只续postprocessing：沿用已持久native_result、原journals与已发生的clock；不要因clock wrapper解析错误重step。未知队列或未知clock停止对应阶段，Root做独立read恢复，不重Post。最终报告本次实际费用、旧活动／目标保持、最终matching save/cache和真实pending状态。

## 必要回归与验收缺口

只跑受影响H4/shared fullfake、send/reply/H2和E/F必要回归，不重复全集。fullfake必须覆盖GER/ITA→外部SWI的capture/query→target+quote revisions→probe/build→seal→正常Post→即时+clock→原journal两审计；原participants集合、其他玩家不可见、missing quote journal拒绝、stale/process/full-before/ambiguous/unknown不Post、历史known_empty查询与全外交pair互斥。

完成共享稳定候选后交回Root唯一live。50项必要回归通过；formal4b永久tuple修复后H4完整同输入Create→Cancel→新Create及原ID／unknown保护通过。新的H4正式非participant玩家正链目前未实机；先前3c真实跨小时原生效果保持有效，不能把它写成H4完整玩家验收。跨重启、自然20天完成和其他CB实局不补猜数据。
