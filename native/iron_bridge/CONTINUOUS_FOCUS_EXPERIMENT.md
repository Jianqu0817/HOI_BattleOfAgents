# Continuous-focus command backend

The V2, V3, and V4 operation names are compiled from the same core and sidecar. The macro selects operation metadata; it does not copy or fork the command implementation.

- `native_progression_exp_v2` retains the accepted set/drop path. Root's private-copy evidence covers the normal queue and regular-focus replacement behavior in `runs/full_api_20261112/progression_exp_v2/live_cycle_acceptance.json` and `regular_replacement_acceptance.json`.
- `native_progression_v3` added native per-definition diagnostics and remained experimental while those fields were being checked.
- `native_progression_v4` is the formal readiness variant. Root accepted the V3 diagnostic path in `runs/full_api_20261112/progression_exp_v3/live_diagnostics_acceptance.json`; all 14 definitions returned boolean `available`, `enabled`, and `can_execute`, and integer `daily_cost_raw` at scale 100000. `continuous_repair` returned all three booleans true with raw daily fee 100000; the DEN definition returned false for all three. The diagnostic query took 0.015 seconds. V4 promotes only status metadata on the same tested implementation.

## Inspect the loaded definitions before choosing one

Call `inspect TAG` to read the played country's date, pause state, regular focus, continuous focus, political power, and the native continuous-focus definitions. V3 and V4 return these fields for each definition:

- `daily_cost_raw` and `daily_cost_scale: 100000`: the loaded definition's base recurring daily fee in engine fixed-point units.
- `available` and `enabled`: the definition's native triggers evaluated in the current country scope.
- `can_execute`: the result of constructing the normal set-focus command and calling its engine `CanExecute`; this query destroys the temporary command and never posts it.
- `palette_matches`: owner-palette identity only. It does not determine availability or command legality.

The daily-fee field is read from continuous-focus object `+0x358`. Offline image inspection shows the focus loader initializes this qword to `0x186a0` (100000), scales numeric constants by `0x186a0`, and dispatches the parsed value into `+0x358`. The native object is the source for each returned value; a PP delta is not used to infer the recurring fee. `daily_cost_raw` is the definition's base daily fee, not the country's net PP change after other income or spending. The immediate command receipt keeps `cost_raw: null` because no separate immediate-cost getter was established.

`available` and `enabled` are evaluated from trigger objects at `+0xd8` and `+0x130` using a native country scope. `CanExecute` remains the full engine decision: a palette match or a true trigger alone does not make a command executable. If an evaluator cannot be safely resolved, the field is `null`, not false.

## Build the formal V4 variant

The build script defaults to V4. It refuses to overwrite existing output and keeps V2/V3 selectable from the same sources:

```powershell
./native/iron_bridge/build-progression-exp.ps1 -Variant v4
$env:IRON_PROGRESSION_TEST_VARIANT = 'v4'
python -m unittest tools.test_native_progression -v
```

Artifacts go to `runs/full_api_20261112/progression_exp_v4/out/`, including `iron_progression_v4.dll` and a synthetic host that includes the actual sidecar. The offline host exercises native reads, trigger evaluation, per-item `CanExecute`, set/drop constructors, normal queue posting, command ownership, and independent readback against a fake image and fake engine.

The wrapper keeps V2 as its default. Choose a newer operation explicitly:

```powershell
python tools/native_progression.py --pid PID --journal runs/session/native_requests --request-id focus.inspect --variant v4 inspect ITA
```

## Build and post against a frozen baseline

Copy exact guard values from `inspect` into the action. `-` means a focus is absent.

```text
set_build DATE_RAW TAG EXPECTED_REGULAR_FOCUS EXPECTED_CONTINUOUS_FOCUS EXPECTED_PP_RAW TARGET_CF_ID
set_post  DATE_RAW TAG EXPECTED_REGULAR_FOCUS EXPECTED_CONTINUOUS_FOCUS EXPECTED_PP_RAW TARGET_CF_ID
drop_build DATE_RAW TAG EXPECTED_REGULAR_FOCUS EXPECTED_CONTINUOUS_FOCUS EXPECTED_PP_RAW
drop_post  DATE_RAW TAG EXPECTED_REGULAR_FOCUS EXPECTED_CONTINUOUS_FOCUS EXPECTED_PP_RAW
```

Build commands construct and verify the native command, ask `CanExecute`, then destroy it without posting. Post commands use the normal queue; queue acceptance is not effect proof. Re-inspect independently afterward. Setting a continuous focus clears the regular national focus, so actions guard both focus identities and political power immediately before construction. The action receipt's `cost_raw: null` remains the immediate-cost field; the selected definition's recurring daily fee is reported separately as `daily_cost_raw`.

## Player pipeline and restart evidence

`native_progression=true` opts into the common management capture and v6 proposals: `focus.continuous.select {focus}` or `focus.continuous.drop {}`. Guard values come from the frozen native state; neither action can share exact PP/focus resources with a law, decision, ordinary focus or another continuous-focus action.

`runs/full_api_20261112/progression_exp_v4/player_chain/live_acceptance.json` records actual private-game capture, explicit manual target selection, real non-posting build, revised observation, reconstructed native-journal audit, exact seal, normal NativeTurn execution, independent set/drop effects, and a verified save after each one-hour turn. No provider was called. The separate regular-focus replacement experiment confirms that drop does not restore the cancelled ordinary focus.

`runs/full_api_20261112/recovery/acceptance.json` additionally records saving with ITA's `continuous_repair` active, restarting only the private process, fresh module registration, and the same paused date/active continuous focus after loading. Runtime AI overrides were separately restored. This does not measure the country's net daily political-power rate.
