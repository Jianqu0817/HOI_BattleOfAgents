# Frozen player targets and native candidates

Use `show.native_projection_version = "iron.native-brief.v6"` in a new or explicitly migrated campaign. Versions v1–v5 retain their existing prompt and cache contracts.

The decision model may return its final sealed decision immediately. If it needs details or a target absent from its current menu, it may instead return one envelope:

```json
{
  "queries": [{"collection": "native_construction_lines", "limit": 50}],
  "proposals": [{"type": "construction.priority", "args": {"line_handle": "0x1230000003b", "priority": 0}}]
}
```

Either collection is optional. There are at most three queries and six proposals. The model supplies targets, not current-state guards, memory pointers, dates, source locations, or replacement paths. `model_trial.native_proposal_targets()` publishes the currently supported target fields. Construction targets require `native_construction=true`; normal decisions require `native_decisions=true`; continuous focus requires `native_progression=true`, alongside the enabled management path. Country-system read collections separately require `native_country_systems=true`.

## One control and execution chain

1. Freeze the original observation and native snapshot. Queries read this base version.
2. The campaign serializes access to the game, temporarily selects the proposing country, and checks the same paused native date. It restores the original country afterward.
3. `native_proposals.build_player_proposals()` fills exact current-state guards and calls the normal native constructors and `CanExecute`, without posting.
4. Each accepted candidate is appended without changing the original menu. The revised observation has a new identity. Rejected targets retain their reason.
5. The model receives its private query/proposal results and submits one final decision using that revised identity. It copies complete candidates unchanged.
6. The existing referee, seal validation and `NativeTurn` perform normal execution and independent effect readback. A build receipt proves neither posting nor a completed objective.

This does not add a mandatory extra model call: direct decisions use one provider call. A query/proposal envelope adds one continuation. A transport outcome without a reconciled receipt stops the affected build; the system does not resubmit it with a new request ID.

Supported action families are research, ordinary focus, production allocation/order and laws; construction queue order/removal; ordinary decisions (`decision.select {decision}`); individual division move/replace/transport/stop; and existing air/navy mission and region assignments. Decision targets must belong to the native own-country normal pool, be non-targeted/nonmission and have a known quote. A naval region assignment affects the parent fleet and its recorded sibling task forces. Unknown mission names, range, reachability and actual sorties remain unknown; assigning a region does not enable a mission.

Continuous-focus proposals are `focus.continuous.select {focus}` and `focus.continuous.drop {}`. Their current ordinary/continuous focus identities and PP guard come from the native snapshot. Availability, enable and CanExecute are distinct; selecting cancels the ordinary focus, and dropping does not restore it. The base daily fee is not total national PP change.

With `native_construction_enqueue=true`, `construction.enqueue_state {state_id,building_type_id,amount:1}` uses the separate `construction_add` module. Own states are discoverable through `management_owned_state_buildings`; native building IDs through `native_building_types`. Binding freezes both queue count and the target's total queued amount, so same-line merges cannot evade stale-state checks. Do not combine enqueue with another construction action in the same country batch. The effect is a queued building, not a completed factory; province/slot and railway construction are not included.

With `native_research_replace=true`, `research.replace {slot_id,technology}` replaces an occupied slot through the separate `research_replace` module. It binds the exact old project and shares slot/target resources with research selection. Native eligibility and independent selection readback are required; the legacy empty-slot selection contract remains unchanged. See [research replacement](RESEARCH_REPLACE.md).

With `native_army_organization=true`, `army.create {unit_ids:[...]}` creates one army from currently unassigned own divisions in one theatre. This capability is independent of economic management. The binder freezes full native division/theatre handles, membership and inventory counts; build-only, sealing and execution recheck them. One organization creation per country batch is allowed, and selected divisions cannot also receive movement orders in that batch. Read collections `native_organization_units`, `native_organization_armies` and `native_organization_theatres` cover controlled divisions and their nonempty armies, not a complete empty-army or marshal-group tree. Immediate readback checks exact new membership and preservation of existing groups; post-clock verification tracks the recorded new army handle. See [army creation](ARMY_ORGANIZATION_V4.md).

With `native_diplomacy_requests=true`, each country receives its own frozen supported inbox through formal `native_diplomacy_requests_v5`. The short brief shows request counts; `native_diplomacy_inbox` supports pagination and exact incoming-handle `ids` / `action_type` filters. The native incoming/action identities and sender index are preserved even when an optional literal country tag is unknown. Unsupported native action families are counted, not exposed as understood terms. This flag publishes information only: send/reply actions are not yet in the sealed player menu, and a queue receipt is not delivery or an accepted treaty. Real own-recipient capture evidence is `runs/full_api_20261112/diplomacy_requests/player_read/live_acceptance.json`.

## Records and audit

Under `trials/turn_NNN/`:

- `model_calls/native_request_TAG.json`: original provider response, including the envelope or direct decision.
- `native_proposals/base/TAG.json`: original complete observation.
- `native_proposals/TAG.json`: targets, complete native snapshot, build receipts/refusals, accepted candidates, revised observation and identity links.
- `observations/TAG.json`: exact final version used for sealing.
- `model_calls/decision_TAG.json`: final provider response, or an explicitly marked local projection of a direct decision.
- `model_calls/query_decision_TAG.json`: local frozen-query result, when requested.

Local records declare `actual_model_call=false`, `record_kind` and `derived_from`; they are excluded from provider usage only after their provenance is audited. Actual calls retain independent provider response IDs. Old unmarked records retain the original accounting meaning.

`verify_native_campaign.py` reconstructs proposal guards and exact builder payloads from the original capture and global native request journals, checks the revised observation, and audits phase-specific delivery. Hash consistency alone is not sufficient. `native_proposal_audit.py` performs this offline replay without attaching to a game.

## Acceptance evidence

`runs/full_api_20261112/proposals/live_acceptance.json` records a real independent game: frozen capture, one accepted priority target and one rejected zero-amount target, query results, native build-only, revised observation, exact seal, normal post, independent effect, one private game hour and a verified private save. Selection was a deterministic offline fixture, not a paid model-quality trial. The original programme was not advanced.

`runs/full_api_20261112/army_organization/player_chain/live_acceptance.json` records the same complete chain for formal `native_army_organization_v4`: two unassigned divisions with different native handle types created a third Italian army, preserving both existing armies. The one-hour readback retained the exact new army instance and a verified private save. Selection was an explicit offline fixture, not a provider strategy test.

Offline tests cover provider-call accounting, base/revised prompt separation, private result delivery, journal/guard/capability tampering, interrupted build resource conflicts and the existing campaign entry point. New native action families must still supply their own backend and live acceptance before being added here.

## Registered army membership extension

`native_army_reassignment=true` enables `army.reassign {target_army_handle,unit_ids}` against formal reassignment7 plus hierarchy8. The frozen software binds the complete own membership and registered inventory, full target members and each selected division's old parent. Sources and target must be normal top-level armies in one theatre; source armies must retain a member. All organization changes share one country-level resource, and selected divisions also conflict with movement/stop orders. NativeTurn checks full inventory effects and the same parents after clock; native proposal audit replays the standard binding/wire against exact original journals.

`native_army_hierarchy=true` publishes frozen `native_registered_army_groups/theatres/units`; this includes country-registered empty groups, not global unreachable heap. The original `native_army_organization=true` create4 path remains independent and does not require7/8/10.

`native_army_lifecycle=true` enables formal11 `army.detach {source_army_handle,unit_ids}` and `army.delete {source_army_handle}` for normal top-level armies. The last-member detach and Delete unregister the original source ID; recreation has a new ID. Exp9 is withdrawn after an actual build-only ctor crash. Exp10 corrected the CArmy-pointer input ABI and passed actual subset detach/restore, nonempty Delete and last-member automatic unregister; formal11 changes metadata only. The shared software chain passes synthetic proposal/build/revision/seal/Post/effect/clock tests; The real player chain has passed reassign, detach, reassign restoration and Delete, each with capture/propose/build/revision/audit/seal/NativeTurn, one hour and an independent private save. Evidence: `runs/full_api_20261112/resume_20261112/army_player_chain/live_acceptance.json`. See [formal11](ARMY_LIFECYCLE_V11.md).

## Existing manual resource imports

With `native_resource_trade=true`, formal `native_resource_trade_v4` exposes a separate `trade_native` frozen block, independent of economic-management flags. Query `native_trade_contracts` for all own incoming contracts and `native_trade_candidates` for the currently selected resource's normal UI rows. A cached gate is discovery data, not fresh eligibility.

```json
{"type":"trade.import.quantity","args":{"resource_native_index":7,"exporter_native_index":1,"quantity":8}}
```

These numbers illustrate the validated coal sample, not a country/resource whitelist. The binder adds the current own native index, date and exact observed existing e0. Quantity is the positive total resource quantity. New contracts and zero/cancellation are rejected. The standard proposal builder, revised identity, referee/seal and NativeTurn remain the only execution chain; explicit plan `native_resource_trade=true` is generated from the selected sealed action.

Trade actions share own-country manual-trade/CIC resources. Effects compare the complete keyed native contract inventory, preserve non-target rows and match target e4 to native rounded CIC; ordering/ordinal is not identity. Journal-bound readback and post receipt are reconstructed by the auditor. After-clock reporting tracks the immediately verified target fields; matching save resource quantities remain separate evidence. Contract object IDs and recalc metadata can change during normal restoration.

The backend passed real 16→8→16 coal and 2→1→2 CIC readback without clock advance. Formal4 registration/status/inspect also passed. The new shared player chain passes offline fake capture/proposal/revision/audit/seal/turn/clock/save and no-replay recovery tests; Root owns its new live player-chain acceptance. Other resources are not yet covered by this real sample. Native-index trade identities include dynamic exporters; the existing full player-tag control contract is unchanged, so D01 player-chain support is not claimed. See [formal4](RESOURCE_TRADE_V4.md).

## Advisor role changes

`native_advisors=true` independently enables formal `native_advisors_v9`; it is false by default. The frozen `advisor_native` block currently captures `army_chief`, with explicit non-exhaustive role coverage. Queries are `native_advisor_candidates` and `native_advisor_roles`.

```json
{"type":"advisor.change","args":{"role":"army_chief","old":"CURRENT_RUNTIME_ID","new":"TARGET_RUNTIME_ID"}}
```

Add uses old `-`; Remove uses new `-`. The native quote, not the model, supplies the date, entire selected set, old-removal plus new-appointment PP, one-off CP, signed allocation context and complete predicted CP balance. Quotes and non-posted builds are journaled before the revised candidate is sealed. The action shares PP, CP and role resources; an advisor action also rejects same-batch focus side effects without changing legacy batches.

Effects independently check the exact selected set, same-date PP/CP, signed total allocation and both CP caps. A zero one-off CP fee does not promise an unchanged balance: removing a negative allocation may temporarily lower the cap and permanently clamp balance. NativeTurn and the auditor bind the quote, build, single normal Post and separate list receipts. Unknown Post stops without clock or replay; interrupted-clock recovery never sends it again.

Only empty applied advisor effects and resource-neutral plain trait modifiers are modeled; scripted/dynamic or cap/fee-changing traits explicitly reject. No country, character-name or ID-prefix whitelist is used. Formal9 filters a validated non-target-role CCharacter before requiring its ASCII script ID, fixing a real GER generated-Chinese-general read failure; a target advisor lacking a stable script ID still explicitly rejects. ITA Replace/Remove/Add has real complete resource readback; GER has real candidate-read coverage, not all-role effect coverage. See [formal9 and evidence](ADVISORS_V9.md).

The real formal9 player chain passed GER/ITA capture and ITA Replace→Remove→Add, each with native quote/build, revised identity, exact seal, proposal journal reconstruction, normal Post, independent full resource/state readback, one private hour and a verified save. Evidence: `runs/full_api_20261112/resume_20261112/advisor_player_chain/live_acceptance.json`. Final Ugo selection and the historical CP142 balance were preserved at raw60793809; no provider calls or resource compensation occurred.
## Explicit player send and reply (v5 backend)

The existing `native_diplomacy_requests=true` flag remains **recipient read-only**. It does not enable proposals, builds, or writes and requires no new write prerequisite. New campaigns opt into each action separately:

```json
{"native_diplomacy_send": true, "native_diplomacy_reply": true}
```

Use v6 proposals, then choose the exact returned candidate in the revised observation:

```json
{"type":"diplomacy.access.send","args":{"recipient":"ITA"}}
{"type":"diplomacy.access.reply","args":{"incoming_handle":"0x...","decision":"accept"}}
```

`decision` is `accept` or `reject`. `native_diplomacy_outgoing` contains captured send targets and sender-only observations; send may also name a native TAG outside the campaign participants. For one uncaptured target, propose reads only its public identity, current sender Post evidence and directed relation at the same paused date. These three exactly journalled reads form `sender_target_baseline` and enter the revised observation when its candidate is accepted. The original capture is preserved; the target is not added to participants, selected as controller, or subjected to AI changes; `native_diplomacy_pending` contains only the currently controlled recipient's requests. Query either frozen collection with normal pagination. Send-only capture does not read any inbox. Reply binds the selected wrapper to its exact action handle, native sender/recipient indices, verified sender TAG, original action date and unknown-type inventory. The current paused date is separate from the original action date: a newly captured pending request can be answered in a later turn. The request direction is actor → recipient, owned by the actor country; a reverse-only relationship cannot prove acceptance.

Both actions freeze the originating PID and process creation time. Build, execution, and interrupted-clock resume reject cross-process reuse. Fresh inbox changes, already answered requests, altered identities, and stale dates stop before Post. An unknown transport result stops the turn and is never resent. An interrupted turn with a verified send submission may resume only its remaining clock budget; it does not send again.

### Send completion is submission, not delivery

A successful send ends at a separate queue-submission milestone. A native Post acknowledgement plus an independently journalled sender read must match the current pair, original Post date and this module's local record. The resulting fields are:

- `action_effect.submission_verified=true`, `submission_scope="this_module_local_queue_evidence"`;
- `action_effect.effect_verified=false`, `access_effect_verified=false`;
- `after_clock_effect.submission_record_present_after_clock=true`, `effect_observed_after_clock=false`;
- compatibility result `status="submitted"`, `effect_status="unknown"`;
- `delivery_status="unknown"`, `recipient_decision="unknown"`, costs and cooldown `null`.

The recipient's next independent capture establishes receipt. No sender result borrows that private inbox or infers rejection from an absent access relationship. DLL-local Post evidence is not a persistent outbox and does not describe whether a reloaded save contains that request. After restart, missing evidence means unavailable, not unsent. Existing records block automatic resend; old journals and process-local handles are not migrated into new submissions. When send is enabled, later captures reuse the existing NativeGame journal to retain own previously submitted or unresolved target TAGs, including non-participants. The versioned `outgoing_target_index` is historical discovery only. Frozen outgoing rows expose `historical_submission_sources` and `historical_target_index_schema`; current DLL Post evidence remains separate. After restart, the target remains queryable while local evidence may be unavailable; a historical submitted/unknown target blocks automatic resend. Foreign senders and explicitly non-posted rejections are excluded. The old recipient-read-only flag does not scan journals.

An accepted reply requires the exact pending instance to disappear and an actor-owned requested-direction relation count of one, with the reverse count unchanged. A rejected reply requires that exact pending instance to disappear, the unknown inventory to remain unchanged, and both relation counts to retain their pre-reply values. Reply fees and cooldown remain unknown. Only `ask_military_access` is enabled; other action families remain incomplete.

`tools/native_diplomacy_actions.py` owns this pure contract. `tools/test_diplomacy_player_execution.py` exercises capture, frozen query, proposal/build, journal reconstruction, revised observation, exact seal, NativeTurn, independent observations, clock/save and execution audit for both outcomes, plus stale/answered/wrong-direction/process-restart/unknown/no-replay cases. A fixture also preserves Root-owned real sender readbacks after acceptance (`effect_active`) and rejection (`queue_accepted_delivery_unknown`); both remain submission evidence with unknown delivery/decision and no request attribution. Existing CI discovers this test automatically. The v5 DLL and native command path are unchanged; a future native behavioral fix must use a fresh version and artifact.

### Current player-chain live acceptance

Root's private-copy evidence is in `runs/full_api_20261112/diplomacy_player_20261112/`:

- `final_schema_chain/live_acceptance.json`: FIN→ITA accept and IRE→GER reject, complete send/reply player chains with real process/inventory guards, independent effects, one hour and save per phase, actual compatibility adaptation and proposal/execution audits. Send remains submitted/unknown; reply effects are independently confirmed.
- `outside_target_chain/live_acceptance.json`: BEL→ENG with participants BEL/GER only; same-date external-target supplementation, revision, native build/Post, clock/save and 74 audit checks passed. ENG's AI remained on.
- `outside_target_chain/followup_acceptance.json`: a later read-only capture, without another proposal or Post, retains ENG in BEL's frozen outgoing query through the own-journal index. GER does not see BEL's historical target; send_count remains one and ENG AI remains on.

All selections are explicitly manual fixtures with zero provider calls. Development-time old-schema plans remain unchanged and are not substituted for the current-schema evidence.

## Formal ArmyGroup tree14

Independent `native_army_tree=true` exposes `army_group.create {army_handles}`, `army_group.assign {target_group_handle,army_handles}` and `army_group.remove {target_group_handle,army_handles}`. Formal7 membership plus hierarchy8 bind every own division and registered group; formal14 dispatches normal commands already accepted as12/13. Sources for create/assign must be normal top-level armies in one theatre. Remove requires current children; removing the last child unregisters the parent ID. Division→army membership remains unchanged.

The pure adapter `native_army_tree_actions.py` supplies the frozen before/guards, full-tree effects and exact created-instance tracking. Capture owns `army_tree_native`; tree-only flag publishes the existing registered-army query collections without enabling old organization flags. NativeTurn requires explicit plan flag; proposal audit reconstructs exact original build journals. Synthetic full player chains and journal-tampering regressions pass; Root owns pending real player capture/build/audit/seal/Post/clock/save acceptance. See [tree14](ARMY_TREE_V14.md).

Trade5 new/cancel player targets require both `native_resource_trade` and `native_resource_trade_lifecycle`; old adjustment-only flag keeps formal4 and no new dependencies. The full actual player lifecycle is accepted; current-resource and exporter-gate restrictions remain. See [trade5](RESOURCE_TRADE_V5.md).

## Explicit sea/air policy and wing lifecycle targets

The v6 proposal loop supports the following opt-in targets through `native_air_navy_actions.py`:

| Flag | Proposal targets | Formal operation |
|---|---|---|
| `native_air_operations=true` | `air.period.set {wing_handle,period}`; 0 day, 1 night, 2 both | `native_air_operations_v5` |
| `native_navy_operations=true` | `navy.reinforcement.set {task_force_handle,enabled}`; `navy.repair.mode {task_force_handle,mode}`; `navy.repair.split {task_force_handle,enabled}` | `native_navy_operations_v6b` |
| `native_air_lifecycle=true` | `air.wing.split {wing_handle}`; `air.wings.consolidate {wing_handles}` | `native_air_lifecycle_v2` |

`enabled` is a boolean. Repair mode is 0 never, 1 low, 2 medium, 3 high; these policies do not request immediate repair. Query collections are `native_air_operations`, `native_air_lifecycle`, `native_navy_operations`; rows carry complete own native handles. Consolidation is currently restricted to one native equipment pool and equal experience. Native `CanExecute` still decides executability.

Capture retains the complete native inventory and a sealed private `air_lifecycle_private/TAG.json` from its existing one matching-save parse. Proposals carry only its opaque reference, not whole stock or saved equipment bodies. Lifecycle execution requires `NativeTurn(..., save_dir=...)`: after the normal Post and independent native readback, a same-date normal save is verified and parsed once before clock advancement. The private post projection and exact equipment/manpower/whole-stock checks remain in `air_inventory_private/` and the action event. A failed inventory check stops before clock; the original Post is never retried. After clock, checks concern the same created instance/member/configuration, not stock equality. Fees, arrival and mission-support outcomes remain separate unknown fields.

Local fixture coverage exercises all six proposals, exact revision/seal, NativeTurn, journal replay, original receipts and execution audit, including stock loss and unknown-outcome failures. Formal metadata promotes only the command slices already exercised by Root; the complete real player chain is a separate acceptance step.

## 正式7全资源贸易

场次独立启用 `native_resource_trade_all_resources=true`，旧4/5开关不升级。动作类型继续 quantity/create/cancel，但 `trade_native.backend=native_resource_trade_v7` 是冻结输入的一部分；提议build、修订及离线重构据此选7，密封plan必须有同名flag，NativeTurn与执行审计按plan选7。不能从不可信build/post回执的operation反推backend。候选查询 `native_trade_candidates` 的ID是RESOURCE:EXPORTER，完整本国合同查询保持 `native_trade_contracts`。quantity为请求总量，非抵达量或工厂数。全部正常资源可主动选择，完毕恢复展示；取消精确本国合同不要求卖方仍在候选中。未知Post结果不重发。


## 普通军队将领／集团军扩展／计划flags：21／24／33

默认关闭，分别启用`native_army_commanders`、`native_army_tree_extension`、`native_army_plan_execution`。加载7/8及相应21/24/33；旧create4、reassign7、lifecycle11、tree14无需新增模块。

- `army.commander.set {group_handle,leader_handle}`：null解除；仅普通army，正常GUI资格与原生CP报价/精确扣费。查`native_army_commanders/native_group_commanders`；实际费用样本0，正费用未实测。
- `army_group.delete {group_handle}`、`army_group.reparent {target_group_handle,army_handles}`：同战略战区，父无将领/计划、所选child无计划；查`native_registered_army_groups/theatres/units`。末child转出正常注销旧父ID，Delete保留普通children。
- `army.plan.execution.set {group_handle,enabled}`：仅普通顶层army全部直接leaf一起执行/停止；查`native_army_plans`。立即核对完整图、编制与unit/path；clock后核相同对象/flags和编制，允许路径正常演进，不代表进攻/推进/到达。

纯adapter→fresh capture/query→v6提议/build→revision/exact seal→NativeTurn→独立全效果→clock/save→原journal重构及执行审计均接通。33仅晋升已实测25正常命令路径，替代已加载但命令回执ready字面旧值的32；25实际样本5f3/order225。21/24/33正式玩家六phase已过，见`continuous_20261113/army_ef_player/commander_plan_acceptance.json`与`army_tree24_player/live_acceptance.json`。29/31保留实验入口，已验type2前线生命周期经正式35发布，见下节。

显式人工实机验收入口`tools/native_army_ef_acceptance.py`，参数与海空入口相同；后处理失败可调用`finish_fixture_postprocessing`续审，禁止重发已成功Post或clock。模块、费用、effects和具体运行合同见[军队玩家接线](ARMY_EF_PLAYER.md)。


## 整section前线生命周期35（显式opt-in）

`native_army_plan_lifecycle=true`默认关闭，backend `native_army_plan_lifecycle_v35`，基础读源7/8/front26。玩家目标`army.plan.front.create {group_handle,front_handle,section_id}`、`army.plan.front.delete {group_handle,order_id}`；查`native_army_fronts/native_army_plan_lifecycle`。Create限普通顶层army无旧plan、全部成员、正常own front完整section 0..100000；Delete限唯一停止type2 leaf、精确实际range与全成员绑定，不额外要求full range。35不含type5/parented/进攻线，旧flags和33执行/停止不变；普通进攻子图由独立38开关提供。

35已过正式玩家create/delete两phase：`continuous_20261113/plan35_player/live_acceptance.json`，同一新order56被正常创建并删除，各1h/save与两审计通过。异步Post的effect=false/created_order_id=0不重发，用独立全量读回定位新ID，核完整图/编制/立即unit/path，再跟踪clock同实例。详[35合同与最新save/cache验收](ARMY_PLAN_LIFECYCLE_V35.md)。

## 普通进攻子图38（显式opt-in）

`native_army_offensive=true`默认关闭，backend `native_army_offensive_v38`，基础读源7/8与完整native_move；旧35/33不升级。Create目标`army.plan.offensive.create {group_handle,parent_order_id,province_ids:[ID]}`：仅普通顶层army唯一停止front、全members、无旧child，目标从fresh `native_army_offensive_targets`中选择一个正常合格相邻land省。Delete目标`army.plan.offensive.delete {group_handle,parent_order_id,auxiliary_order_id}`：正常删除对应aux/arrow/endpoint三实例，保留source front；查询完整`native_army_offensive`图。不含spearhead/空降/两栖和任意多段编辑。

正常队列Post不等于效果：独立全图定位实际三ID，冻结完整own图/编制/立即units/path。三ID映射持久写入即时事件、clock效果与原journal审计，不用连续ID猜测；clock后允许正常单位路径演进，仍精确核同图/实例/assigned。37已实际Create→Delete无clock恢复，38正式status/list/targets已smoke；38完整玩家两phase由Root验收。详见[38完整合同与两phase入口](ARMY_OFFENSIVE_V38.md)。

## 普通计划分配与整图执行40（显式opt-in）

`native_army_plan_management=true`默认关闭，backend `native_army_plan_management_v40`，读取依赖7/8＋完整native_move，不强引management/army1，也不改变33/35/38旧合同。动作`army.plan.assignment.set {group_handle,root_order_id,unit_handles:[own handle,...],assigned:bool}`限唯一停止leaf front的当前成员subset；`army.plan.graph.execution.set {group_handle,root_order_id,enabled:bool}`正常执行/停止sole front或source→arrow→endpoint＋aux真实图，aux不执行。查`native_army_plan_management`与`native_army_plan_management_targets`；targets是结构性输入，正常Ctor/Can仍由builder核验。

首次enable只将unset activation date设为原Post日期，Stop不回滚；clock后保留同group/root/完整图实例、assigned与activation dates，仅单位/path允许正常随时间演进。即时/clock/执行审计持久`verified_plan_management_target`并核完整效果，不以queue ack代替效果。39已实际四次正常动作/清理，40已smoke；完整玩家四phase由Root执行。入口与恢复合同见[40玩家链](ARMY_PLAN_MANAGEMENT_V40.md)。
