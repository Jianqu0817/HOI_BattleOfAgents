# Native state construction Add

## Current interface: native_construction_add_v5

`iron_construction_add_v5.dll` promotes the root-accepted v4 implementation through `IRON_CONSTRUCTION_ADD_VERSION=5`; the reader, target guard, normal reference factory, command construction and Post paths are shared unchanged. `build-construction-add.ps1` builds the formal module. Loaded experimental v3/v4 binaries remain separate.

The module supports **one queued level of a normal state-type building** for the paused currently played country. It reads the complete general queue and each building row's real target, checks a quote bound to date, queue count and aggregate target amount, then uses normal `CAddConstructionCommand`. It does not implement province/slot/railway enqueue, multi-level requests, reorder or remove; the separately accepted general-queue module keeps those original reorder/remove contracts.

Status reports `ready`, `abi_ready`, `live_validated`, `normal_command_queue`, `construction_enqueue`, `building_catalog`, `line_target_getter` and `expected_target_amount_required`. Formal v5 catalog and command receipts use the same ready metadata. Queue acceptance is still separate from observed queue changes, completed construction, and save/reload persistence.

The civilian/military state-building test queues were subsequently saved and loaded in a new private process, with exact complete target/amount readback unchanged at the same paused date: `runs/full_api_20261112/recovery/acceptance.json`. The frozen v5 metadata's broader `save_reload_persistence_validated=false` remains: this sample does not cover every building kind or long-running completion.

### Quote, build, post, read back

```text
status
building_catalog
list TAG
line_targets TAG
construction_enqueue_state_build TAG DATE_RAW QUEUE_COUNT EXPECTED_TARGET_AMOUNT STATE_ID BUILDING_TYPE_ID 1
construction_enqueue_state_post  TAG DATE_RAW QUEUE_COUNT EXPECTED_TARGET_AMOUNT STATE_ID BUILDING_TYPE_ID 1
```

1. Read `line_targets TAG`. Its snapshot preserves the old complete mixed-queue shape: `country`, `country_index`, `played`, `date_raw`, `paused`, `lines`, plus explicit `queue_count`.
2. For every building line, `reference` contains native `location_id`, `building_type_id`, `slot_id`, and `location_kind` (`state`, `province`, or `slot`). Nonbuilding rows retain their kind/amount/handle fields and have `reference:null`. `targets_complete=true` means every building row was resolved successfully.
3. Compute `EXPECTED_TARGET_AMOUNT` as the int64 sum of `amount_raw` across **all** lines matching `location_kind=state`, the requested state/building IDs, and slot0. It is queued amount, not built levels or progress.
4. Use that snapshot's date and full queue count for `build`. This validates native identity and current eligibility, then destroys its command without posting.
5. Submit `post` with the same quote and a durable caller request ID. Read `line_targets` independently afterwards: successful enqueue raises the matching target sum by exactly1. It may create a row or merge into an existing row without changing the queue count.

The initial guard refuses an old aggregate quote before construction. Immediately before Post, the adapter checks pause/played/date, full queue count and identities, re-reads every current building amount and runs the normal target getter again. A same-date, same-count merge therefore invalidates the old quote.

## State coverage extends beyond the two factories

`building_catalog` enumerates the complete active CBuildingDatabase: native IDs, current localized names, and the normal reference factory's type guards. `state_applicable` / `province_applicable` mean **reference-factory compatibility**, as stated by `applicability_evidence=native_reference_factory_type_only_not_current_executability`. Current-country unlock, DLC, capacity and other conditions are decided by normal `build` / CanExecute, not by those type flags or the localized name.

The frozen observed catalog contains55 templates: **17 state-reference types** and38 province-reference types. The state interface can construct a reference for each of the17; only civilian and military factories have root-owned live enqueue acceptance so far.

| Native ID | Observed localized name | Root live enqueue |
|---:|---|---|
|12203|基础设施|—|
|20002|军用工厂|new row|
|20013|民用工厂|new row and merge|
|12214|空军基地|—|
|30280|要塞群|—|
|19446|海军船坞|—|
|30379|防空阵地|—|
|20036|合成炼油厂|—|
|15503|储油罐|—|
|30527|雷达站|—|
|30577|多级加速大口径火炮|—|
|13303|火箭基地|—|
|12980|核反应堆|—|
|30827|重水核反应堆|—|
|30877|民用核反应堆|—|
|31329|强化电网|—|
|31380|大容量电网|—|

IDs/names above come from this process's runtime catalog and can differ with the build/mod set. Discover them again with `building_catalog`; do not treat the table as an ID allowlist. Full55-item coverage evidence is `runs/full_api_20261112/construction/sol/STATE_BUILDING_COVERAGE.json`, joining root's `sol_vm1.json` type flags to its actual catalog receipt. Existing province targets are readable for complete queue accounting; their enqueue remains disabled.

## Native identities and normal eligibility

Formal v5 supports the pinned builds `6ae9f874_35ea878` (1.19.4.2) and `6aec984b_35ea878` (1.19.5.0). Experimental variants remain on 1.19.4.2. On 1.19.5.0, an ordinary player turn enqueued a civilian factory in Tuscany, moved the same queue item to first place through `native_construction_v2`, and removed it in a fresh turn; all three effects were read back and saved.

- Country/queue: game-state global `0x33dd6b0`; country table+0x310/count+0x31c. Production manager is country+0xf68, owner+0x2a8, complete queue+0x70/capacity+0x78/count+0x7c. Owned CStates are country's CPdxArray+0x460, CState vtable0x29b4d58, ID+0x58.
- Templates: database global0x33dd268, vtable0x28618b8, main data+0x40/count+0x4c. Skip sentinel vtable0x2861a70; real CBuildingTemplate vtable0x2861988, native ID+8, localized names+0x210/+0x230.
- State reference: normal factory **145b700(out, template, verified CState)** requires template+0x20 enabled and +0x2bc nonpositive. It returns vtable0x29ee730, state ID at+8, building ID+0xc, slot0 at+0x10.
- Existing queue target: line vtable0x29f8268 and line+0x78 identify CBuilding (vtable0x2a065c8). The normal save writer ff2b50 obtains its reference through **11632b0(building, out)**. That getter uses building context+0x1d8 and template+0x1e0 and invokes normal helper1204e40. The adapter validates returned reference identity and classifies the location union from its native context/type.
- CAdd: ctor11cc8c0(self, kind:u8, country_tag*, reference*, amount:i32), allocation0x50, vtable0x2a10b88, CanExecute11ecdb0, Execute11daef0, destructor e22120. Reference fields are copied to command+0x38/+0x3c/+0x40, amount+0x48, kind+0x4c. Post uses getter b8e400 and normal queue22c4250.

CanExecute callsite **11ecf7b** and Execute callsite **11db08c** invoke the same normal eligibility entry **1201580(context, template, country_tag*, true)** as UI callsite157f8f6. It delegates to12001c0 for template, location, country and remaining native building conditions. No console/effect, field-writing, static script reconstruction, country-prefix rule, or fixed factory allowlist substitutes for that path.

The earlier province-context mismatch is resolved: helper1204e40 dispatches by context, and province+0x190 selected its province factory, which correctly rejected a state template and retained invalid sentinel19479. The current state route calls the same helper's state factory directly. Historical disassembly and failed receipts remain linked in `runs/full_api_20261112/construction/sol/V4_HANDOFF.md` and `LINE_TARGET_GETTER.md`.

## Accepted live behavior and offline checks

Root's private-game evidence:

- `construction/add_live/v3_post_acceptance.json`: state2 civilian factory queued amount1, with independent parsed saves confirming `industrial_complex`, location2 and amount1.
- `construction/add_live/v4_post_acceptance.json`: at unchanged date60793794, civilian target amount1→2 with queue4→4 (merge), military target amount0→1 with queue4→5 (new row). Each build left state unchanged; normal Post, independent normal getter readback and stale-quote rejection passed. Saved checkpoint: `IRON_construction_add_v4_accepted`.

- `construction/add_player_chain/live_acceptance.json`: formal v5 completed actual capture → explicit manual selection → native build → exact guard sealing → audit reconstruction → NativeTurn. State2 civilian target amount2→3 was independently read back, then the authorized one-hour step and verified save completed at raw60793795. Checkpoint: `IRON_construction_enqueue_player_1_1c45ff7a5b9c4065`.

V5 is the metadata-only promotion of the accepted v4 core. Enqueue/target readback and the player execution path are live-accepted; completed construction and reload persistence remain separate capabilities.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File native/iron_bridge/build-construction-add.ps1 `
  -OutputDirectory 'D:/DS_workspace/IRON/runs/full_api_20261112/construction/sol/FRESH_OUTPUT'
D:/conda/python.exe tools/native_pe_inspect.py --exe 'F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe' pins native/iron_bridge/construction_add_sidecar.cpp
```

The build refuses an existing DLL and runs the actual included-sidecar engine host. Its fake image executes copied original PE bytes for getter11632b0, helper1204e40, reference factories and CAdd leaf ctor. World resolvers, CanExecute/Post endpoints are simulated; this test supplements the live evidence. It covers new-row/merge readback, full mixed-queue identity, aggregate staleness including mutation during CanExecute, native rejection, ownership and refusal destruction. Formal-v5 status/catalog metadata is also checked.

MSVC `/W4 /WX` and that host passed. The final source's real-PE literal pins were checked with the command above and exit0; see `construction/sol/v5_pins.json`. No redundant broader matrix was run for the metadata-only promotion.

## Formal v5 Python host tests

The old `test_native_construction_add.py` stays on its frozen v3 wire and host. Do not point its old environment variable at a v5 binary. The separate `test_native_construction_add_v5.py` uses **IRON_CONSTRUCTION_ADD_V5_TEST_HOST** and the formal builder's `construction_add_v5_test_host.exe`:

```powershell
$env:IRON_CONSTRUCTION_ADD_V5_TEST_HOST = 'D:/DS_workspace/IRON/runs/full_api_20261112/construction/sol/v5_test_build/construction_add_v5_test_host.exe'
D:/conda/python.exe -m unittest discover -s tools -p test_native_construction_add_v5.py -v
```

For CI set that variable to `<fresh formal build output>/construction_add_v5_test_host.exe`. The interactive host reuses the actual included sidecar and original-PE getter/factory/constructor fixture, with simulated normal queue endpoints. Three Python tests passed: formal status/catalog and complete mixed targets; construct-only then new-row and same-count merge readback; stale aggregate quotes and old-wire refusal without another Post. The formal builder compiles this interactive host and the direct engine host; the latter is automatically executed during the build.
