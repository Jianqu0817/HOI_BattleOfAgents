# Replace an occupied research slot

`native_research_replace_v2` reuses the existing research/focus command core with an explicit compile-time extension. The established `native_research_focus_v2` contract still selects only unchanged empty slots. No old caller is required to load this module.

```powershell
./native/iron_bridge/build-research-replace-exp.ps1 -InterfaceVersion 2 -OutputDirectory runs/YOUR_FRESH_OUTPUT
```

Load `iron_research_replace_v2.dll` into the explicitly owned process, then query `status`. The normal payloads are:

```text
inspect TAG
build_research_replace DATE TAG SLOT_ID EXPECTED_TECHNOLOGY TARGET_TECHNOLOGY
post_research_replace  DATE TAG SLOT_ID EXPECTED_TECHNOLOGY TARGET_TECHNOLOGY
```

The slot must be occupied by exactly the expected technology, and the new target must differ. Both identities are native technology keys, not save iteration numbers. Target discovery uses the existing own-country static technology catalog; normal native `CanExecute` decides eligibility. No instant research or unlock flag is used: the pinned normal `CSetResearchCommand` constructor retains flags `0,1,0`.

Enable `native_research_replace=true` together with management actions. The common action is `research.replace {slot_id,expected_technology,technology,expected_date}`; v6 proposals supply only `{slot_id,technology}`. Capture binds the other guards. The action shares the slot and technology-target resources with ordinary research selection. Frozen reads add `native_replace_research_slots` and `native_research_replace_state` without changing the old collections.

Build-only must leave the slot unchanged. After Post, independent native slot readback verifies selection, not completed research. Old-project progress and switching effects remain the game's normal behavior; no rollback or refund is promised.

## Evidence

- `runs/full_api_20261112/research_extension/normal_set_research.txt`: current Windows constructor/CanExecute evidence. Existing empty-slot restriction was in our adapter, not an extra condition of this native command.
- `witness_pins.json` in that directory: all 17 existing command/read/queue witnesses matched the actual pinned executable.
- `live_acceptance.json`: private ITA slot0 normally switched from `improved_infantry_weapons` to `advanced_machine_tools`, build-only unchanged, same-date independent native effect.
- `player_chain/live_acceptance.json`: formal-v2 capture, explicit manual proposal back to the original project, real build, reconstructed journal audit, revised observation, exact seal, NativeTurn effect and one private hour/verified save. No provider call.
- `entry_regression_tests.txt`: 93 related checks passed, including a freshly rebuilt legacy research host and the existing campaign/capture/audit entry points. Two new native-core host tests cover occupied-slot guards and the unchanged legacy empty-slot contract; three stateful execution tests cover proposal binding and unknown-post stop.

Cancellation and research completion are not provided by this extension.
