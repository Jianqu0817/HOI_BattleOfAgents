# Production lifecycle v2 registration repair

The originally delivered v1 DLL is already loaded in the test process and remains untouched. Its operation did not register because the source placed `DllMain` inside the anonymous namespace. V2 is a fresh DLL with the same command grammar, guards, feature limits, and always-false readiness; only the operation name is versioned as `native_production_lifecycle_exp_v2`, and `DllMain` now has global `extern "C"` linkage.

Build a fresh v2 output with:

```powershell
./native/iron_bridge/build-production-lifecycle-exp-v2.ps1 -OutputDirectory 'D:/DS_workspace/IRON/runs/full_api_20261112/production_lifecycle/<fresh-v2-build>/out'
```

The build script refuses to overwrite an existing v2 DLL or host. For the current offline build, use `runs/full_api_20261112/production_lifecycle/exp_v2_delivery/out/iron_production_lifecycle_exp_v2.dll`. Its map lists global `DllMain` at VA `0x18000c410` and `_DllMainCRTStartup` at VA `0x180012258`; PE inspection reports image base `0x180000000` and entry RVA `0x12258`, so the PE entry is the CRT startup that dispatches the global user DllMain. `production_lifecycle_exp_v2.map` preserves these symbol addresses.

The Python wrapper keeps v1 as its default and selects v2 only with `NativeProductionLifecycle(..., operation=OPERATION_V2)` or CLI `--variant v2`. V1/v2 share the exact normal payload grammar; the v2 sidecar host reports the v2 operation. Root confirmed that the fresh v2 operation registers and that add/model-set normal Posts/readbacks changed the intended sample state. The v1 DLL's live registration failure is not repaired in place.

## Remove guard repair in v3

Root's first v2 remove build reached `constructed_verified:true` and `can_execute:true`, but the wrapper returned top-level `ok:false` because the common acceptance gate incorrectly required `target_identity_verified:true` even though remove has no target variant. V3 separates source-line and optional target identity:

- Add: target identity required, source line identity not applicable.
- Set model: source and target identities both required.
- Remove: source line identity required, target identity not applicable.

For a non-applicable identity the receipt now says `*_identity_required:false` and `*_identity_verified:null`; it never fabricates a successful target check. Remove still verifies the exact source line handle through the resolver, current owner, expected priority, requested count, and current equipment-variant handle before constructing `CRemoveProductionLineCommand` and running its native `CanExecute`.

Build the new operation from a fresh path:

```powershell
./native/iron_bridge/build-production-lifecycle-exp-v3.ps1 -OutputDirectory 'D:/DS_workspace/IRON/runs/full_api_20261112/production_lifecycle/<fresh-v3-build>/out'
```

Current offline v3 DLL: `runs/full_api_20261112/production_lifecycle/exp_v3_delivery/out/iron_production_lifecycle_exp_v3.dll`. The wrapper selects it explicitly with `--variant v3` or `operation=OPERATION_V3`; normal action payloads are unchanged. Root's live v3 remove passed: line count went from 9 to 8, the full queue returned to the pre-Add inventory, and the saved result is recorded at `runs/full_api_20261112/production_lifecycle/live_v3/remove_live.json`. V2 remains frozen with its earlier Add/model-set receipts.

## Read-only efficiency correction in v5

V4's getter labels were refuted by the same-date comparison at `runs/full_api_20261112/production_lifecycle/live_v4/semantic_counterevidence.json`. The value from `0x19bef10 / 32768` matches the current active-factory mean; `0x19bf350` does not. The fresh read-only v5 operation therefore uses `0x19bef10` as current line-average efficiency, leaves the cap `null`, and does not call `0x19bf350`. Its current DLL is `runs/full_api_20261112/production_lifecycle/exp_v5_delivery/out/iron_production_lifecycle_exp_v5.dll`; select with `--variant v5`. The synthetic host and offline tests verify the corrected contract, while root retains v5 live operation and catalog discovery.

## Candidate-aware native GUI pool in v6

The fixed executable's production equipment window resolves candidates through the selected country's production manager and the same base filter used by its `equipments_grid`. The static callchain, source RVA pins, country scope, and filter sequence are recorded in `runs/full_api_20261112/production_lifecycle/normal_gui_catalog_static_route.json`. V6 copies that country-scoped pool into the snapshot, verifies every full type-70 native identity, and permits Add/Set only for candidates still in the pool at build time and accepted by the native command's `CanExecute`.

Current offline v6 DLL: `runs/full_api_20261112/production_lifecycle/exp_v6_delivery_r4/out/iron_production_lifecycle_exp_v6.dll`; select with `--variant v6`. `models TAG` includes unproduced native pool variants. The candidate set is complete for this manager pool but is not a global equipment database or the current category-filtered widget display. The v6 host, 23 exact pins, and 17 offline tests are recorded in `runs/full_api_20261112/production_lifecycle/exp_v6_delivery_r4/offline_validation.json`. Live list, unproduced Add/Set, normal post, and independent save checks remain root-owned.
