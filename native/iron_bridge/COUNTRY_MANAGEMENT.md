# Country management: native API contract

The original Windows build is `6ae9f874_35ea878` (1.19.4.2). On `6aec984b_35ea878` (1.19.5.0), ordinary military production, state construction, ordinary research and focus selection, and ordinary law changes use the same player path. These adapters use normal engine commands and the existing main-thread queue. They do not use console effects, save editing, instant completion, or raw country-stat writes.

## Build and capabilities

```powershell
./native/iron_bridge/build-research-focus.ps1 -InterfaceVersion 2
./native/iron_bridge/build-production.ps1
./native/iron_bridge/build-politics.ps1 -ValidatedV2
```

The outputs register `native_research_focus_v2`, `native_production_v1`, and `native_politics_v2`. Load into an explicitly selected game process, then query each `status`; DLL injection alone does not establish readiness. Do not overwrite a DLL loaded into a process.

For 1.19.5.0 research/focus writes, build with `-InterfaceVersion 2 -FocusLiveValidated -Enable1195Writes`; otherwise the module only exposes the paused snapshot on that version. For 1.19.5.0 law changes, build with `build-politics.ps1 -ValidatedV2 -Enable1195Writes`; without that explicit option it only exposes the paused snapshot. The ordinary economy-law path was verified in a private 1.19.5.0 turn: Italy switched from Partial Mobilization to War Economy and paid 126.5 political power.

Research/focus and politics require top-level `ready`, `abi_ready`, `live_validated`, and `normal_command_queue` plus their feature flag. Production requires `ready`, `normal_command_queue`, and its feature flag. Original features: `research_select`, `focus_select`, `factories_delta`, `queue_priority`, `law_replace`.

Optional modules add `native_construction_v2` queue sorting/removal, `native_construction_add_v5` state-building enqueue, `native_decisions_v5` normal decision selection, `native_progression_v4` continuous-focus selection/drop, and `native_research_replace_v2` occupied-slot replacement, with the same full readiness checks and their specific feature flags. See [construction queue](CONSTRUCTION_EXPERIMENT.md), [state enqueue](CONSTRUCTION_ADD_EXPERIMENT.md), [decisions](DECISIONS.md), [continuous focus](CONTINUOUS_FOCUS_EXPERIMENT.md) and [research replacement](RESEARCH_REPLACE.md). Province/slot construction, railway kinds, advisors, targeted decisions and missions remain separate work.

## Python entry points

`NativeGame.management_status(module, request_id=...)` and `management_state(module, country, request_id=...)` are read-only. Module keys are `research_focus`, `research_replace`, `production`, `politics`, `construction`, `construction_add`, `decisions`, `progression`. `management_snapshot(module, raw)` normalizes the new decision/progression/construction-target wire wrappers; existing module snapshots retain their shape.

`management_action(country, kind, args, request_id=..., enable_management_actions=True, construct_only=True)` builds and checks a command without posting it. Set `construct_only=False` only with execution authorization. Calls retain durable request IDs; an unknown outcome must be reconciled, not retried under a new ID.

Every action has `expected_date` from the paused native clock. The remaining exact args are:

| Kind | Args |
|---|---|
| `research.select` | `slot_id`, `expected_technology`, `technology` |
| `research.replace` | `slot_id`, nonempty `expected_technology`, different `technology` |
| `focus.select` | `expected_focus`, `focus` |
| `production.factories` | `line_handle`, `expected_requested`, signed nonzero `delta` |
| `production.priority` | `line_handle`, `expected_priority`, absolute `priority` |
| `politics.law` | `expected_idea`, `idea`, `expected_pp_raw`, `expected_cost_raw` |
| `construction.priority` | `line_handle`, `expected_priority`, absolute `priority` |
| `construction.remove` | `line_handle`, `expected_amount`, positive `amount` |
| `construction.enqueue_state` | `state_id`, `building_type_id`, `amount=1`, `expected_queue_count`, `expected_target_amount` |
| `decision.select` | `decision`, `expected_pp_raw`, `expected_cost_raw` |
| `focus.continuous.select` | `focus`, `expected_regular_focus`, `expected_continuous_focus`, `expected_pp_raw` |
| `focus.continuous.drop` | `expected_regular_focus`, `expected_continuous_focus`, `expected_pp_raw` |

Use actual native slot IDs, never save-record iteration order. Production handles are full hexadecimal typed identities from the current process, not GUI indices or truncated IDs. Empty research/focus engine IDs are represented by `-`.

Law quote payload: `law_quote TAG OLD_ID NEW_ID`. This returns actual `cost_raw` and eligibility `affordability_cost_raw`, which can differ due to the old law's removal cost. Raw political power uses scale100000. Law switching is restricted to `economy`, `trade_laws`, `mobilization_laws`; restoring an old law is a new paid switch, not a refund.

## Frozen campaign integration

Existing callers remain unchanged by default. New campaigns opt in with `native_country_management: true` for save-based information, and `enable_management_actions: true` for native inventories and action candidates. Separately enable `native_construction`, `native_construction_enqueue`, `native_decisions`, `native_progression` and/or `native_research_replace` for these additional modules. V5 has compact summaries/read-only queries; [v6](PLAYER_PROPOSALS.md) also supports player-directed targets.

`management_proposals` maps selected country tags to lists of `{type,args}`. Proposal args contain only target choices:

- research: `slot_id`, `technology`
- occupied-slot research replacement: `slot_id`, `technology` (separate `research_replace` module and `native_research_replace=true`; [contract](RESEARCH_REPLACE.md))
- focus: `focus`
- factories: `line_handle`, `delta`
- priority: `line_handle`, `priority`
- law: `expected_idea`, `idea`
- construction order/removal: `line_handle`, `priority` or `amount`
- state enqueue: `state_id`, native `building_type_id`, `amount=1`
- ordinary decision: `decision`
- continuous focus: `focus`; drop: empty args

Up to24 configured proposals per country. Capture binds old state/date from the native inventory, quotes fees, and runs an actual non-posting build. Only accepted builds enter `{id,type,args}` candidates. Coverage explicitly means a proposal subset, not all legal actions. A static definition does not grant permission to execute it. V6 permits one optional player query/proposal envelope before sealing; v1–v5 keep their original contracts.

Candidates travel through the existing sealed request and referee path. New `NativeTurn` plans require `enable_management_actions: true`. The maximum remains six actions per country. Reject duplicate research slots or technology targets, conflicting production-line actions, multiple priority changes, or multiple laws for one country. If a law and focus are selected together, the law must precede the focus: selecting a focus may debit political power. Requests are rejected rather than silently reordered.

A decision binds exact PP and cost and cannot share a batch with a law or another decision. If paired with ordinary focus selection, select the decision first. Construction priority changes precede removal, which renumbers the queue. NativeTurn preserves the sealed order.

State enqueue must be the only construction action in that country's batch. Its queue count and sum of amounts for the exact state/building/slot-zero reference are frozen separately: adding to an existing line can change the amount without changing queue count. The native normal building-reference getter supplies the targets; save-record IDs are not command handles. Query `management_owned_state_buildings` for own states and `native_building_types` for current native building IDs. Static compatibility is not permission; the normal engine constructor and eligibility chain decide each target.

Continuous-focus set/drop share the focus resource and an exact PP guard, so they cannot be batched with ordinary focus selection, a law, a decision or another continuous-focus action. Selection normally clears the old regular focus; dropping a continuous focus does not restore it. Reports distinguish the native definition's base daily fee from the country's net PP rate and measure, rather than assume, immediate PP change.

## Information and effects

`country_management.py` reuses one matching save parse. Compact v5 briefs include only the summary, query index, candidate coverage and order constraints. Detailed information is available by frozen country/date/observation identity with pagination1..50:

- `management_ideas`, `management_research_slots`, `management_researched_technologies`
- `management_technology_static_catalog`, `management_completed_focuses`, `management_focus_static_options`
- `management_military_production`, `management_naval_production`, `management_construction_queue`
- `management_owned_state_buildings`, `management_resource_shortages`, `management_resource_observations`
- `native_research_slots`, `native_focus`, `native_production_lines`, `native_laws`
- `native_replace_research_slots`, `native_research_replace_state`
- `native_research_focus_state`, `native_production_state`, `native_politics_state`
- `native_construction_lines`, `native_construction_state`, `native_decisions`, `native_decisions_state`
- `native_construction_targets`, `native_building_types`, `native_construction_add_state`
- `native_continuous_focuses`, `native_progression_state`

Save-record research identities are read-only query keys, not command slot IDs. Missing data remains unknown; a known empty collection is distinct from an unavailable one. Static definitions are not engine-verified options. Do not treat owned building levels as available factories, raw efficiency arrays as a proven mean, or unverified manpower structures as a reserve count.

Receipts separate construction, CanExecute, post/queue acknowledgment, and independent effects. Research/focus selection is not completion. Factory-request changes are not proof of increased output: the allocator can retain another line's factories, so reversing the request does not guarantee restoring actual allocation. Production effects retain the whole own-country before/after inventory to reveal reallocation.

Decision execution reads back the selected definition's native taken/timed membership and exact immediate PP debit. This verifies selection, not every scripted outcome. If a decision has no observable status transition, the generic executor stops without advancing rather than treating its queue acknowledgment as a completed effect.

## Tests and remaining work

The three native build scripts produce synthetic hosts. Their Python tests skip when a default host is absent; an explicitly configured missing host is a failure. The dedicated Windows CI job builds all three and supplies explicit `IRON_*_TEST_HOST` paths. Python stateful tests cover capture→native build→candidate→query→plan and execution/readback; they do not call a model or game.

Live acceptance used a separate game/userdir and copied save. All five action types passed capture→candidate→sealed validation→NativeTurn execution→readback, followed by one game hour and a verified save. This is interface validation, not an autonomous-model strategy result. The programme save and original process were not advanced by the test.

Additional full-chain evidence: construction queue reorder/removal in `runs/full_api_20261112/construction/native_turn/result.json`; ordinary decision in `runs/full_api_20261112/decisions/player_chain/live_acceptance.json`; continuous-focus selection/drop in `runs/full_api_20261112/progression_exp_v4/player_chain/live_acceptance.json`; state enqueue in `runs/full_api_20261112/construction/add_player_chain/live_acceptance.json`. These tests used explicit manual/deterministic selection in the private copy, not a paid autonomous-model strategy trial.

Remaining write capabilities include province/slot and railway construction, character/role-based advisors, targeted decisions/missions, and new production/trade commands. They are not exposed as working actions.
