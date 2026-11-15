# H4：正常单州正当化创建／fresh本国实例取消

## 正式独立产物

- DLL：`runs/full_api_20261112/justification/build-v4b/iron_justification_v4.dll`
- op：`native_justification_v4`
- SDK：`tools/native_justification_v4.py`
- 纯正式adapter：`tools/native_justification_actions.py`
- build：`native/iron_bridge/build-justification-v4.ps1 -OutputDirectory <fresh-directory>`
- 24实际PE pins＋actual-sidecar host：`runs/full_api_20261112/justification/build_v4b.log`通过。
- H4纯测试：`python -m unittest discover -s tools -p test_native_justification_v4.py -v`，14项通过。

新4沿用已经实机通过的3c正常ctor/GUI/Can/queue，并修复正式生命周期：去掉按actor/recipient/CB/state永久封锁的input-tuple attempted表。合法Create→观察→Cancel→观察后，同输入可以重新fresh报价／做新决策。不是纯metadata晋升；不覆盖exp1/2/3。status为ready/abi_ready/live_validated/live_effect_verified/normal_ctor_queue=true、experimental=false，cross_hour与fresh_unique_own_instance_cancel已验。跨重启取消、自然20天完成、其他CB实局明确未验，仍为false；长期完成／取消费用报价与冷却保持unknown/null。

底层实机证据：`runs/full_api_20261112/resume_20261113_night/justification3_cross_hour/live_acceptance.json`。raw60793856正常ITA→SWI cb1/state3创建一个新任务，实扣4PP；原生step1h至857；fresh同handle完整before正常取消，取消PP差0，旧活动／全goals保持，保存完整parse且无pending。普通UI预计结束随当前小时变动，不能当固定完成日。client wrapper恢复未重做任何Post或clock。最终v4b已由Root加载并完成正式玩家两phase：`resume_20261113_night/H4_player/create/live_acceptance.json`和`cancel/live_acceptance.json`，ITA→非participant SWI，正常Create→1h/save→fresh同实例Cancel→1h/save，各70审计通过。未更改SWI AI。

## Root smoke：只读，不增加新副作用

Root按新路径fresh load一次新4后，用现有game client显式导入：

```python
import native_justification_v4 as j
cap = j.status(game)
read = j.list_tasks(game, fresh_date_raw, current_actor)
```

外层仍由Root核当前clone PID/creation、paused actor、fresh raw小时。冻结状态不写回已载DLL。无需重做已通过的3c同输入实机动作；下一次实际Post留给新正式玩家链。

原始list返回wrapper，snapshot与baseline_token均原样保留。新4 payload与3c完全相同；创建报价仍是普通动态PP quote（scale100000），task total_cost/daily_cost/points是活动固定点，不等于PP。可空存储日期、storage guard与普通UI估计语义见`JUSTIFICATION_V2.md`；Create→normal1h→freshCancel的SDK最小consumer见`JUSTIFICATION_V3.md`，将import替换为v4即可。

取消是fresh本国唯一、单州CTimedWargoalActivity：精确handle／actor／recipient／CB／州／storage guard／全before／fresh date／PP／普通GUI／Can。**不要求local-created、同小时、points0、创建时的州所有权或CB enabled。** 多州或同pair多实例拒绝。Root测试仍只取消自己新建的实例，旧stage_coup和已有CWargoal不动。

## 正式纯合同与typed opt-in

block=`justification_native`，flag=`native_justification`，`DEFAULT_FLAGS={native_justification:false}`。kind：

- `diplomacy.justification.create`，target严格`{recipient, cb_type_index, state_id}`。
- `diplomacy.justification.cancel`，target严格`{recipient, handle}`。

`domain/check_process/state/collect/collections/bind/payload/baseline/build_ready/receipt_ready/effect/resources/read_wires/frozen_args`已经准备。collection全部为独立list，兼容成熟runner分页接口：`native_justifications`、`native_justification_activity_inventory`、`native_justification_cb_types`、`native_justification_recipients`、`native_justification_quotes`、`native_justification_target_history`、`native_justification_target_status`。

资源保持既有本国PP键`("political_power", None)`；共享接线仅外交pair global，PP必须保留`(actor, "political_power", None)`，与同actor advisor/law/decision/CF互斥、不同actor不误冲突。当前只有域级对照测试，共享实际锁路由测试留到获权后。

`frozen_args(action, kind=None)`从真实NativeTurn `{id, kind, ...guards}`形状仅剥离软件id/kind，逐字段深拷贝全部真实FIELDS；kind不一致、未知字段／缺guard拒绝。payload仍严格要求精确FIELDS，不能直接接受带id/kind的action。baseline/build_ready/effect内部使用显式提取，不放宽wire合同。

所有freeze同时绑定process identity、own index/date、完整snapshot与可逆full-before token。原生probe/Post返回真实`constructed_verified/posted/queue_accepted`，不补造字段。即时effect必须对应真实attempt及独立读回；clock必须同时携带真实attempt和已经验证的即时观察，不能由后续“任务不存在”反推曾成功Post。

跨clock静态scope与同实际handle保持；points／progress／普通剩余天数与预计结束可变，PP可正常积累。即时cancel只删精确实例、其他活动与全goals保持，报告真实PP delta，不把退款0或4PP硬编码为取消合同。

## 非participant目标从首次接线即支持

预定真实玩家：participants=`GER,ITA`，actor=`ITA`，target=`SWI`。SWI不加入participants，不读其private inbox，不为目标更改AI；只要actor／既有participants已满足正常capture条件即可。目标的公开身份与州走独立非Post补读，目标不要求匹配私人cache。

默认flagfalse时`collect`在任何调用前拒绝，零新增RPC。开启时基础capture只own `list/types`；不会因为participants里有GER就读取GER states，也不会因为目标不在participants拒绝合法SWI。`requested_targets`与自己有权历史target才触发公共target补读。

按顺序生成新观察，而非nativecall后暗改冻结snapshot：

1. `supplement_wires(actor, recipient, date)`：v5公开`country_identity DATE RECIPIENT`＋v4 `states DATE ACTOR RECIPIENT`。这是新增非participant／公共target usage对v5的依赖；v4的own list/types及正常原生Create/Cancel入口没有新增v5前提。
2. `extend_target(block, recipient, {identity, states})`返回新block；严格核同日TAG/index、public identity没有private inbox，州ID为公开完整本目标列表。保留原block不变。
3. 正常`quote_wires(actor, target, date)`，再`with_quote(block, actor, raw_quote)`生成显式quote观察revision；实际quote的recipient_index、完整before、actor/CB/state必须一致。
4. `bind`→正常probe/build→明确revision→seal。共享接线必须把所有identity/states/quote原request IDs收进原journal集合，不能只拿最终build。
5. `revision_from_journals`已能只用原始同process、精确op/payload/request_id、主线程received回执重构上述补读／quote revision；替换或遗漏quote journal会拒绝。

`target_index_from_records`只从本国v4原Post journal提取target发现线索；proven未Post的preflight拒绝不计，未知保留unknown，不重Post。`validate_target_index`从原journal重构核对；其他玩家的记录不能成为自己的target索引。后续capture并集自己历史target进行fresh公开补读，不把历史当现存任务。

`target_state`区分`unrequested`（没有公开baseline，tasks为null）与`known_empty`（已公开核目标身份且完整own库存无该目标活动，tasks空list）。known_empty可支持正常create报价，但不是cancel候选；必须先正常quote／GUI／Can，并经过完整proposal流程。历史已知成功记录只用于发现本国target，不永久封锁合法新决策。unknown原Post同创建tuple／同process取消handle必须先按原journal reconcile，绝不自动换新ID重Post。原生不再维护重复永久tuple锁，request-ID幂等由现有bridge/RPC原回执与durable intents负责；full-before／当前任务唯一性继续有效。

## 当前覆盖与下一shared窗口

H4十四项纯测试包含GER/ITA集合→外部SWI补读／quote／正常typed Post receipt→独立create effect→clock，FIN版本补读原journal重构、玩家隔离、known-empty/unrequested、flagfalse零调用、unknown不重Post、历史followup和nullable guard。它们是fullfake域合同，不是新的H4真实玩家链。

Root已授H唯一共享写权，本阶段已贯通capture/query/propose/revision/seal/NativeTurn/两审计/CLI/config/CI，未碰主STATUS。非participant SWI从第一条fullfake完整链即覆盖；成熟E/F runner复用，全部额外identity/states/quote/build和历史原Post IDs收齐。实际shared validate_plan已证明H4与同actor advisor/law/decision/CF PP冲突、不同actor不冲突；只有外交pair global，PP保持本国tag。

50项必要共享回归通过（H4、send/reply/H2、E/F相关模块）；随后v4b永久tuple修复的H4新host／24 pins通过，H4域／完整shared玩家／薄fixture共24个独立测试覆盖通过。新增完整fake第三phase证明同输入成功Create→Cancel后可fresh重新Create；原request ID返回原回执且不增加Post，unknown原ID仍unknown、不重Post或clock。新H4真实非participant玩家链已按下文CLI完成，两个phase均accepted；当前无pending正当化实例。


## Root正式两phase CLI与恢复

`$Save`、`$Cache`取Root最新已验证matching save/cache，`$PID4`为已核creation的当前独立clone PID。下面不生成或替代Root的DLL注入步骤；先fresh load v4b并status/list smoke。例子选择已验正常SWI cb1/state3，实际资格仍由当场quote/GUI/Can判断，false不Post。

```powershell
$PID4 = 40220
$Run = 'D:/DS_workspace/IRON/runs/full_api_20261112/resume_20261113_night/H4_player'
$SaveDir = 'D:/DS_workspace/IRON/runs/full_api_20261112/sandbox/userdata/save games'
$Baseline = Get-Content -Raw -LiteralPath 'D:/DS_workspace/IRON/runs/full_api_20261112/resume_20261113_night/edit6_sample/live_acceptance.json' | ConvertFrom-Json
$Save = $Baseline.path
$Cache = $Baseline.parsed_cache
# 这是Root新matching输入；其中E专用unused copy保留，不属H清理范围。若Root另有更新，换为最新验收manifest。
New-Item -ItemType Directory -Force -Path $Run | Out-Null
@{country='ITA';type='diplomacy.justification.create';args=@{recipient='SWI';cb_type_index=1;state_id=3}} |
  ConvertTo-Json -Depth 6 | Set-Content -Encoding utf8 -LiteralPath "$Run/create_proposal.json"
D:/conda/python.exe tools/native_justification_acceptance.py --execute --pid $PID4 --participants GER,ITA `
  --proposal-file "$Run/create_proposal.json" --output "$Run/create" --matching-save $Save --parsed-cache $Cache `
  --save-dir $SaveDir --journal-dir "$Run/rpc_requests" --step-hours 1
# 仅在create live_acceptance.accepted=true后执行，自动从真实effect恢复同handle，不选旧任务：
$Created = Get-Content -Raw -LiteralPath "$Run/create/live_acceptance.json" | ConvertFrom-Json
if (-not $Created.accepted) { throw 'Stop: create phase not accepted; reconcile original requests' }
D:/conda/python.exe tools/native_justification_acceptance.py --execute --pid $PID4 --participants GER,ITA `
  --cancel-created-from "$Run/create" --output "$Run/cancel" --matching-save $Created.save.path `
  --parsed-cache $Created.parsed_cache --save-dir $SaveDir --journal-dir "$Run/rpc_requests" --step-hours 1
```

不带`--execute`只离线显示proposal，不打开NativeGame。两个phase使用同一个journal-dir，后续自己history可发现SWI，GER不能借读ITA历史。SWI不入participants、AI原状不变，没有prepare-ai入口。

若已有副作用和clock成功、仅after capture／适配／审计失败，保留原phase目录，调用薄fixture的postprocessing恢复；不能重跑新phase命令：

```powershell
D:/conda/python.exe tools/native_justification_acceptance.py --execute --pid $PID4 `
  --output "$Run/create" --journal-dir "$Run/rpc_requests" --resume-postprocessing --after-directory after_recovered
```

恢复复用已保存native_result/plan/proposal/journal，正常fresh capture和审计，不新Post／clock；若有已解析的精确native保存可另传其matching-save与parsed-cache复用。queue或clock未知、没有完成saved execution时不走此恢复器，Root先独立read对照原ID；不为消除unknown换新ID。最终每phase报告实际两审计、费用、同handle／完整scope与matching save/cache，完成后将shared写权交回Root。
