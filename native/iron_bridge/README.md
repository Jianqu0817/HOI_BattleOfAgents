# IRON native bridge

This Windows x64 DLL calls the game's ordinary command queue from the game's
main thread. It does not open the console or send keyboard/mouse input.

The bridge selects an exact executable profile from [game_build.hpp](game_build.hpp).
HOI4 1.19.4.2 (`6ae9f874_35ea878`) retains its window tick.
HOI4 1.19.5.0 (`6aec984b_35ea878`) dispatches through the active
gameplay idler: the old window tick has matching bytes but does not pump requests
in the loaded 1.19.5.0 game. The bridge checks the idler slot and function bytes
before installing the detour. An unknown executable or an existing detour is
refused. Each sidecar still opts into its own verified builds.

Run `./native/iron_bridge/setup-dependency.ps1` to fetch the pinned MinHook
source, then `./native/iron_bridge/build.ps1`. Default build output is
`runs/native-build` and is not tracked.
The build only compiles. It does not access or inject a game process.
`python tools/test_native_rpc.py` injects only the owned synthetic test host.
`iron_injector.exe PID ABSOLUTE_DLL_PATH` loads a DLL once into an explicitly
selected process. Successful loading is separate from bridge readiness; query
`ping` and `main_status` afterwards. A loaded bridge remains until process exit;
live unloading/rebuilding is unsupported.

Additional native modules may register versioned operations without replacing
this loaded DLL. Resolve the C export `IronRegisterOperation` with
`GetProcAddress`; its ABI is in `bridge_api.h`. Call registration outside
`DllMain`. A handler receives the game image base and payload on the same tick
thread as builtin operations, with no registration mutex held. It returns JSON
in static or thread-local storage, which the bridge immediately copies.
Registration returns 0 on success, 1 for invalid/reserved names or null callbacks,
and 2 for duplicate names. Registered modules must stay loaded until process
exit. There is no operation to load arbitrary modules over RPC.
`python tools/test_native_registration.py` verifies this ABI in an owned host.

## RPC protocol 1

The local pipe is `\\.\pipe\iron-native-<PID>`. One UTF-8 line per connection:

```text
request_id<TAB>operation<TAB>payload<LF>
```

The response is one JSON line containing `id`, `ok`, `kind`, `result` or `error`,
`thread_id`, `main_thread_id`, and `tick`. Request IDs are 1–64 ASCII letters,
digits, `-`, `_`, or `.`. Requests are at most 65536 bytes. The Python transport
is `tools/native_rpc.py`; it never retries a submitted operation automatically.

Operations:

| Operation | Payload | Meaning |
|---|---|---|
| `ping` | empty | Transport availability; worker thread, no game calls. |
| `main_status` | empty | Build/hash/image base and tick thread; queued after original tick. |
| `native_move` | `units TAG` | Read current played country's division snapshots. |
| `native_move` | `inspect_unit TAG UNITID` | Read one owned division. |
| `native_move` | `build_unit TAG UNITID FROM TO` | Construct, verify, and destroy a native move without posting. |
| `native_move` | `post_unit TAG UNITID FROM TO` | Construct and post one normal native move. |

`TAG` must identify the currently played country. IDs and provinces are decimal.
`native_move` returns a nested result whose own `ok` must also be checked. An
acknowledged queue post is not evidence that a division moved: inspect its path
and subsequent province separately. There is no generic console/script effect
operation. Synthetic hosts reject every game operation.

The bridge retains request IDs and original receipts for its lifetime. Reusing
the same ID and content retrieves the original receipt; changing the content
under an existing ID is rejected. A 5-second pending queue timeout cancels the
operation before dispatch (`kind: not_dispatched`). A client transport timeout
has an **unknown** outcome: retain the ID and query the same request for its
receipt. Receipt deduplication does not persist across a game restart.

## Native clock sidecar

`build-clock.ps1` builds the separate `runs/native-clock-v1/iron_clock_v1.dll`.
It registers `native_clock_v1` from an initialization worker; initialization
verifies the production executable hash and exact function prologues without
calling game functions. The existing bridge remains loaded.

| Payload | Meaning |
|---|---|
| `status` | Read actual pause flag, remaining native auto-pause hours, and canonical player name. |
| `build_pause` | Construct, verify, and destroy the ordinary pause command without posting it. |
| `arm HOURS` | Require paused state; call the native bounded-time method and verify its hour counter. |
| `pause EXPECTED DESIRED` | States are `0`/`1`. Verify expected state before posting a toggle; already desired means no post. |
| `step HOURS` | Require paused state; arm and verify the bound before enqueueing ordinary unpause. |

Hours must be positive. Date is currently explicitly unavailable. Pause post
receipts acknowledge the queue, so poll `status` to observe the actual result.
After `step`, the game's own hourly path decrements the armed counter and pauses
at zero. The sidecar does not use host sleeps to decide when to pause.
`python tools/test_native_clock.py` checks registration and command sequencing in
an owned synthetic process, with game operations represented by a local model.
Native constructor ABI is separately checked by `build_pause` in the game.

Clock ABI pins for this executable: `CPauseGame` constructor `0xE52520`, size
`0x50`, vtable `0x29E6E10`, scalar deleting destructor `0xE52A30`; canonical
player getter `0x1F1A40`; command queue post `0x22C4250`; bounded-hour method
`0x204770`. The constructor receives the canonical player's native string and
two zero flag bytes, matching the game's normal pause caller. Pause status is
read at idler `+0x6C1`; the bounded counter is game state `+0x928`.

## Native country, AI, and save sidecar

`build-control.ps1` builds `runs/native-control-v1/iron_control_v1.dll` and
registers `native_control_v1`. It verifies the same executable hash and exact
callee prologues before registration. Supported payloads:

| Payload | Meaning |
|---|---|
| `status TAG` | Read played country index, requested country index, actual pause flag, AI override/global/effective state, and current game date. |
| `tag EXPECTED_TAG TARGET_TAG` | Require paused state and expected played country; call the game's country-control routine and verify the result. |
| `ai TAG EXPECTED DESIRED` | Require paused state; toggle the game's country AI handler only when needed, then verify the exact effective state. States are `0`/`1`. |
| `save NAME` | Require paused state; invoke the native save handler with a safe basename. Verify the resulting file separately. |

Save names allow 1–96 letters, digits, hyphens, or underscores, with no path or
extension. There is no generic console-command operation. Tag/AI requests
already in the desired state return without toggling. Reusing a request ID
retrieves the original receipt rather than repeating an AI toggle.

The tag implementation calls `0x1339360`, the same native routine the vanilla
tag handler `0x2A4570` uses. Its target preflight matches that handler's
`0x73EBF0` getter (`country+0x410`, count at `+0x0C`). AI uses the exact handler
`0x2A9630`, with global flag `0x33DDAAC` and country override list
`0x33DDAD8`/count `0x33DDAE4`. The effective switch is global XOR membership.
Save uses handler `0x297C90`; both handlers receive the proven native action
result/vector/string ABI. Result text is copied and then destroyed by the
game's string destructor `0x120530`.

Date reads game state `+0x468`, subtracts the game's verified
`5000*365*24` epoch, then uses the game's fixed 365-day calendar. Current binary
function `0x1EDD80` proves this field and epoch; no wall-clock estimate is used.
`python tools/test_native_control.py` exercises five-country switching,
per-country AI state/readback, receipt reuse, date conversion, and save-name
restrictions in the owned synthetic host.

Tick ABI/address evidence: CAPIE source revision
`0350d1f6cd662d75936f8cce43afedbcc6b81544`,
`plugin/capie/src/core/signature_table.hpp` and
`plugin/capie/src/dll/capie_editor.cpp`. The bridge implementation is independent
of CAPIE. MinHook retains its upstream license; no game executable or external
DLL is included in this source tree.

## Native diplomacy and air/navy sidecars

Build the separate sidecars with `build-diplomacy.ps1` and
`build-air-navy.ps1`; they register `native_diplomacy_v2` and
`native_air_navy_v2` respectively. Load each DLL into the explicitly selected
game PID with `iron_injector.exe`, then verify operation readiness with a
read-only request. DLL loading success alone is not registration readiness.
All posts require the game to be paused and the requested country to be the
currently played country.

Build commands (each only compiles its module):

```powershell
pwsh -File native/iron_bridge/build.ps1
pwsh -File native/iron_bridge/build-clock.ps1
pwsh -File native/iron_bridge/build-control.ps1
pwsh -File native/iron_bridge/build-diplomacy.ps1
pwsh -File native/iron_bridge/build-air-navy.ps1
```

Diplomacy payloads: `goals TAG`, `read TAG RECIPIENT`, and
`build_declare TAG RECIPIENT GOAL_HANDLE` / `post_declare TAG RECIPIENT
GOAL_HANDLE`. The handle must be an available goal owned by the actor for that
recipient. A post receipt is not proof of war; read again and check the shared
war relation. Actual AUS-to-ITA declaration was posted and verified with the
v1 implementation. The current v2 build was read against all five controlled
countries and constructed a GER-to-FRA declaration with `CanExecute=true`
without posting it.

Air/navy read payloads include `air_list TAG`, `navy_list TAG`, and `regions`.
The supported command families are `air_build`/`air_post`,
`navy_build`/`navy_post`, `air_region_build`/`air_region_post`, and
`navy_regions_build`/`navy_regions_post`; build operations construct and
validate without posting. Region-post forms carry an expected prior assignment
to detect stale state. See `command_air_navy.cpp` for exact argument order.
Mission payloads are `air_post TAG WING_ID EXPECTED_MASK MISSION ENABLED` and
`navy_post TAG TASK_FORCE_ID EXPECTED_MISSION MISSION` (use the corresponding
`*_build` name to construct without posting). Region payloads are
`air_region_post TAG WING_ID EXPECTED_REGION TARGET_REGION` and
`navy_regions_post TAG TASK_FORCE_ID EXPECTED_REGIONS TARGET_REGIONS`; a region
list is comma-separated, and `-` means empty. Their `*_build` forms do not post.
Acceptance changed an air wing task and region, and a naval task force type
and its parent fleet's sea region. Sibling task forces share fleet regions;
these checks do not demonstrate actual air or naval combat.

## Native recording view

`build-view.ps1` builds `runs/native-view-v3/iron_view_v3.dll`. Load it with the
existing injector, then use `tools/native_view.py` with a per-process journal.
`native_view_v3` runs on the bridge's tick thread; it does not send input, open
the console, change focus, or advance the game clock.

| Payload | Meaning |
|---|---|
| `status` | Read pause/date, actual HUD-hidden flag, camera lock, position and target. |
| `hud EXPECTED DESIRED` | Set the hidden state (`1` hidden, `0` visible); already-desired requests do not toggle. |
| `lock_camera EXPECTED DESIRED` | Set the native camera-input lock; prevents edge scrolling while recording. |
| `center_province ID` | Request the ordinary province-camera transition. Inspect the settled image afterwards. |
| `frame_province ID HEIGHT` | Center a province and set camera height, an integer 50–1200. Use 90 for a Tyrol military close view; 310 is the central-European overview. |

Mutations require a paused game. The module pins the production executable and
callee bytes. HUD uses the vanilla `debug_nogui` handler at `0x263D70`, whose
body only toggles the flag at `0x33DDB19`. Camera lock uses the vanilla handler
at `0x263AD0`, with readback at camera `+0x6F0`. Province centering calls the
idler method `0xE347C0` used by vanilla `goto_province` (idler vslot `0x1B8`).
The idler camera getter is `0xE33A10`; current position is camera `+0x680`,
target is `+0x698`. `frame_province` uses the ordinary camera-target setter
`0x12F15C0`, retaining the resolved province's world position. No arbitrary
command strings or memory-write API is exposed.

`python tools/test_native_view.py` tests registration, thread dispatch, state
guards, receipt reuse, province bounds and date preservation in the owned host.
On 2026-11-10, the production bridge read back hidden HUD and a locked camera,
centered province 671, and OBS confirmed a clean central-European map at the
unchanged opening date. Per-process receipts and preview are in
`runs/tyrol_new_table_20261110/preflight_18992/` and
`runs/tyrol_new_table_20261110/native_clean_locked_preview.png`.

Use `hud 1 0` and `lock_camera 1 0` to restore normal manual viewing, with new
request IDs after reading the current state. As with other sidecars, do not
unload or overwrite an already-loaded DLL.

Use `tools/native_campaign.py` for campaign execution. The legacy desktop executor has been removed.

### Map modes with the full HUD

Build with `build-map-view.ps1`, then load `iron_map_view_v1.dll` into the
verified private session. Use `tools/native_view.py map_status` to read the
current mode, controller and paused hour. Use `map_mode default supply DATE COUNTRY`
with those exact values; the CLI requires a fresh readback after the engine request.

A native-rendered London sample shows the supply rails, hubs and routes appearing
while the date, division counters and army composition remain visible.
[Default frame](../../runs/api_completion_20261126/recording_view/stock_frame_probe/london_default.json) ·
[Supply frame](../../runs/api_completion_20261126/recording_view/stock_frame_probe/london_supply.json).
To remove tooltips while keeping the HUD, use the existing recording option
`--suppress-tooltips`. Selective HUD layer hiding is not available.

For the owned province panel, build `build-map-view.ps1 -ProvincePanel` and load
`iron_map_view_v2.dll`. Read `province_panel_status`, then call
`show_province OLD_OR_DASH NEW DATE_RAW COUNTRY_INDEX` on the paused default map.
The native report reads the actual province and state in the opened panel.
It does not move the camera or hide the HUD. The Padua sample verified that panel
and the troops/date in one [stock-rendered frame](../../runs/api_completion_20261126/event_deadline_scope/reload_news/userdata/Screenshots/hoi4_2.png).

## Native advisor lifecycle

Build `build-advisors-v9.ps1` and load the new `iron_advisors_v9.dll` without replacing an already-loaded DLL. `native_advisors_v9` exposes runtime-role list/quote and guarded normal Add/Replace/Remove. Campaign use requires explicit `native_advisors=true`; the pure shared adapter is `tools/native_advisor_actions.py`. Complete PP and signed CP allocation/cap-clamp semantics, the empty-effect/resource-neutral-trait scope, GER non-role token fix and separate effect evidence are documented in [ADVISORS_V9.md](ADVISORS_V9.md).

## Formal sea/air policy and wing lifecycle slices

`build-air-operations-v5.ps1`, `build-air-lifecycle-v2.ps1` and `build-navy-operations-v4.ps1` register separate formal operations. Explicit campaign flags `native_air_operations`, `native_air_lifecycle`, `native_navy_operations` enable only period changes, same-pool/equal-experience split/consolidation, and non-immediate reinforcement/repair policies. Home-port, move, intensity and transfer remain separate unvalidated features. The pure shared adapter is `tools/native_air_navy_actions.py`; [AIR_NAVY_OPERATIONS.md](AIR_NAVY_OPERATIONS.md) contains ABI and effect contracts. Wing lifecycle requires a same-date private save baseline and one normal post-action save before clock advance to prove equipment and whole-stock conservation. Native member/count readback alone is insufficient.

正式7资源贸易独立操作 `native_resource_trade_v7`，保留4/5原合同；跨资源正常tab选择、全候选目录及单一本国合同取消详[RESOURCE_TRADE_V7.md](RESOURCE_TRADE_V7.md)。共享入口显式 `native_resource_trade_all_resources`，构建CI使用 `build-resource-trade-exp.ps1 -InterfaceVersion 7`。

## Formal production17 player scope

`build-production-v17.ps1` builds `native_production_v17`, retaining legacy8. Native scope/ABI: [PRODUCTION_V17.md](PRODUCTION_V17.md); independent `native_production_extended` player flag, frozen queries, proposal/seal/turn/two-journal audits and explicit no-model acceptance: [PRODUCTION17_PLAYER.md](PRODUCTION17_PLAYER.md). Naval Set/Remove bind actual requested count (tested1), require active0 and no MIO; refit is read-only.


## Observer-bound country intelligence (read-only)

`native_country_intelligence_v2` uses the normal army-intelligence ledger and its disclosure flag, with expanded current TAG lookups. `read OBSERVER TARGET DATE` requires the paused played observer. It returns permitted division-count ranges, not foreign unit data or a fabricated estimate from save truth. Explicit capture targets, v1 correction, host checks and actual two-observer results: [I4](../../docs/I4_本国视角情报估计接续.md).

## 契约文档索引

各模块合同按版本链归档：加粗且标"正式"者为当前接入软件玩家的版本；历史版本保留作接续溯源，链内互引不改链接。开关与接线说明见 [tools/README.md](../../tools/README.md)。

### 军队命令、编成与改编

- 正式：**[ARMY_ORDERS.md](ARMY_ORDERS.md)**（正常停令/改令/跨盟友陆路调防/港到港海运）；实机验收入口：**[ARMY_EF_PLAYER.md](ARMY_EF_PLAYER.md)**
- 编成链：[ARMY_ORGANIZATION_EXPERIMENT.md](ARMY_ORGANIZATION_EXPERIMENT.md) → [ARMY_ORGANIZATION_EXP_V3.md](ARMY_ORGANIZATION_EXP_V3.md) → [ARMY_ORGANIZATION_EXP_V5.md](ARMY_ORGANIZATION_EXP_V5.md) → [ARMY_ORGANIZATION_EXP_V6.md](ARMY_ORGANIZATION_EXP_V6.md) → [ARMY_ORGANIZATION_READBACK_V2.md](ARMY_ORGANIZATION_READBACK_V2.md) → **[ARMY_ORGANIZATION_V4.md](ARMY_ORGANIZATION_V4.md)**（正式4）
- 改编：**[ARMY_REASSIGNMENT_V7.md](ARMY_REASSIGNMENT_V7.md)**（正式7）；层级只读：**[ARMY_HIERARCHY_EXP_V8.md](ARMY_HIERARCHY_EXP_V8.md)**（只读8）
- 生命周期链：[ARMY_LIFECYCLE_EXP_V9.md](ARMY_LIFECYCLE_EXP_V9.md) → [ARMY_LIFECYCLE_EXP_V10.md](ARMY_LIFECYCLE_EXP_V10.md) → **[ARMY_LIFECYCLE_V11.md](ARMY_LIFECYCLE_V11.md)**（正式11）
- 集团军树链：[ARMY_TREE_12_13.md](ARMY_TREE_12_13.md) → **[ARMY_TREE_V14.md](ARMY_TREE_V14.md)**（正式树14）；树扩展：**[ARMY_TREE_EXTENSION_V24.md](ARMY_TREE_EXTENSION_V24.md)**（正式24）
- 指挥官链：[ARMY_COMMANDERS_16_17.md](ARMY_COMMANDERS_16_17.md) → **[ARMY_COMMANDERS_V21.md](ARMY_COMMANDERS_V21.md)**（正式21）
- 计划：**[ARMY_PLANS_23_26.md](ARMY_PLANS_23_26.md)**；分配链：[ARMY_PLAN_MANAGEMENT_EXP_V39.md](ARMY_PLAN_MANAGEMENT_EXP_V39.md) → **[ARMY_PLAN_MANAGEMENT_V40.md](ARMY_PLAN_MANAGEMENT_V40.md)**（正式40）；进攻链分配：[ARMY_PLAN_CHAIN_ASSIGNMENT_EXP_V41.md](ARMY_PLAN_CHAIN_ASSIGNMENT_EXP_V41.md) → **[ARMY_PLAN_CHAIN_ASSIGNMENT_V42.md](ARMY_PLAN_CHAIN_ASSIGNMENT_V42.md)**（正式42）；前线生命周期：**[ARMY_PLAN_LIFECYCLE_V35.md](ARMY_PLAN_LIFECYCLE_V35.md)**（正式35）
- 进攻子图链：[ARMY_OFFENSIVE_EXP_V36.md](ARMY_OFFENSIVE_EXP_V36.md) → [ARMY_OFFENSIVE_EXP_V37.md](ARMY_OFFENSIVE_EXP_V37.md) → **[ARMY_OFFENSIVE_V38.md](ARMY_OFFENSIVE_V38.md)**（正式38）

### 生产、建设与征募

- 建设队列：**[CONSTRUCTION_EXPERIMENT.md](CONSTRUCTION_EXPERIMENT.md)**（queue_v2）；州建筑入队：**[CONSTRUCTION_ADD_EXPERIMENT.md](CONSTRUCTION_ADD_EXPERIMENT.md)**（正式5）
- 生产生命周期链：[PRODUCTION_LIFECYCLE_EXPERIMENT.md](PRODUCTION_LIFECYCLE_EXPERIMENT.md) → [PRODUCTION_LIFECYCLE_V2_REGISTRATION.md](PRODUCTION_LIFECYCLE_V2_REGISTRATION.md) → **[NEWPRODUCTION_LIFECYCLE_V8.md](NEWPRODUCTION_LIFECYCLE_V8.md)**（正式8）；扩展生产：**[PRODUCTION_V17.md](PRODUCTION_V17.md)** 与 **[PRODUCTION17_PLAYER.md](PRODUCTION17_PLAYER.md)**（正式17）
- 生产探索：**[PRODUCTION_DISCOVERY_V12.md](PRODUCTION_DISCOVERY_V12.md)**、**[PRODUCTION_EFFICIENCY_V13.md](PRODUCTION_EFFICIENCY_V13.md)**
- 舰线链：[PRODUCTION_NAVAL_V9.md](PRODUCTION_NAVAL_V9.md) → [PRODUCTION_NAVAL_V14.md](PRODUCTION_NAVAL_V14.md) → **[PRODUCTION_ACTIVE_NAVAL_V19.md](PRODUCTION_ACTIVE_NAVAL_V19.md)**（正式19）与 **[PRODUCTION19_PLAYER.md](PRODUCTION19_PLAYER.md)**
- 港口铁路：**[logistics_construction_v3.md](logistics_construction_v3.md)**（正式3）、[logistics_construction_route.md](logistics_construction_route.md)
- 征募链：[recruitment_v1.md](recruitment_v1.md) → [recruitment_v2.md](recruitment_v2.md) → **[recruitment_v3.md](recruitment_v3.md)**（正式3）

### 科研、国策、决议与国家经营

- 科研焦点：**[research_focus_README.md](research_focus_README.md)**；替换占用槽：**[RESEARCH_REPLACE.md](RESEARCH_REPLACE.md)**（正式2）
- 连续国策：**[CONTINUOUS_FOCUS_EXPERIMENT.md](CONTINUOUS_FOCUS_EXPERIMENT.md)**（v4契约）；经营总纲：**[COUNTRY_MANAGEMENT.md](COUNTRY_MANAGEMENT.md)**；决议：**[DECISIONS.md](DECISIONS.md)**（正式5）；本国系统：**[COUNTRY_SYSTEMS.md](COUNTRY_SYSTEMS.md)**

### 政治、外交与玩家提议

- 顾问链：[ADVISORS_EXPERIMENT.md](ADVISORS_EXPERIMENT.md) → [ADVISORS_V3.md](ADVISORS_V3.md) → [ADVISORS_V5.md](ADVISORS_V5.md) → [ADVISORS_V6.md](ADVISORS_V6.md) → **[ADVISORS_V9.md](ADVISORS_V9.md)**（正式9）
- 通行请求：**[DIPLOMACY_REQUESTS_EXPERIMENT.md](DIPLOMACY_REQUESTS_EXPERIMENT.md)**（正式v5收件方冻结查询）
- 玩家提议总协议：**[PLAYER_PROPOSALS.md](PLAYER_PROPOSALS.md)**（含显式发送/回复 v5 backend）
- 宣战链：[JUSTIFICATION_EXP_V1.md](JUSTIFICATION_EXP_V1.md) → [JUSTIFICATION_SHARED_PLAN.md](JUSTIFICATION_SHARED_PLAN.md) → [JUSTIFICATION_V2.md](JUSTIFICATION_V2.md) → [JUSTIFICATION_V3.md](JUSTIFICATION_V3.md) → **[JUSTIFICATION_V4.md](JUSTIFICATION_V4.md)**（正式4）
- 通行放弃链：[MILITARY_ACCESS_REVOKE_SHARED_PLAN.md](MILITARY_ACCESS_REVOKE_SHARED_PLAN.md) → [MILITARY_ACCESS_REVOKE_V1.md](MILITARY_ACCESS_REVOKE_V1.md) → **[MILITARY_ACCESS_REVOKE_V2.md](MILITARY_ACCESS_REVOKE_V2.md)**（正式2）

### 贸易

- 链：[RESOURCE_TRADE_EXPERIMENT.md](RESOURCE_TRADE_EXPERIMENT.md) → **[RESOURCE_TRADE_V4.md](RESOURCE_TRADE_V4.md)**（正量调整4）→ **[RESOURCE_TRADE_V5.md](RESOURCE_TRADE_V5.md)**（新建/取消5）→ [RESOURCE_TRADE_V6.md](RESOURCE_TRADE_V6.md) → **[RESOURCE_TRADE_V7.md](RESOURCE_TRADE_V7.md)**（全资源正式7）

### 海空与供给

- **[AIR_NAVY_OPERATIONS.md](AIR_NAVY_OPERATIONS.md)**（air5/airlife2/navy4）、**[AIR_TRANSFER_V6.md](AIR_TRANSFER_V6.md)**（空军6）、**[NAVY_HOME_V1.md](NAVY_HOME_V1.md)**（正式1）、**[supply_motorization_v2.md](supply_motorization_v2.md)**（v2）、[supply_motorization_route.md](supply_motorization_route.md)

### 师模板

- 复制/删除链：[DIVISION_TEMPLATE_V2.md](DIVISION_TEMPLATE_V2.md) → **[DIVISION_TEMPLATE_V3.md](DIVISION_TEMPLATE_V3.md)**（正式3）
- 编辑链：[DIVISION_TEMPLATE_EDIT_V4.md](DIVISION_TEMPLATE_EDIT_V4.md) → **[DIVISION_TEMPLATE_EDIT_V5.md](DIVISION_TEMPLATE_EDIT_V5.md)**（正式5，unused 支援连）→ [DIVISION_TEMPLATE_EDIT_V6.md](DIVISION_TEMPLATE_EDIT_V6.md) → [DIVISION_TEMPLATE_EDIT_V7.md](DIVISION_TEMPLATE_EDIT_V7.md) → [DIVISION_TEMPLATE_EDIT_V8.md](DIVISION_TEMPLATE_EDIT_V8.md) → [DIVISION_TEMPLATE_EDIT_V9.md](DIVISION_TEMPLATE_EDIT_V9.md) → **[DIVISION_TEMPLATE_EDIT_V10.md](DIVISION_TEMPLATE_EDIT_V10.md)**（正式10，含在用营/支援编辑）
