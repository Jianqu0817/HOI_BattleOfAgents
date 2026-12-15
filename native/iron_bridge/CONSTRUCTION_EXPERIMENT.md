# Windows construction queue adapter

This sidecar exposes the current general construction queue through the native bridge’s main-tick callback. Formal v2 reads, reorders and removes lines on Windows 1.19.4.2 and 1.19.5.0; experimental v1 remains on 1.19.4.2. Use the separate [formal v5 state enqueue adapter](CONSTRUCTION_ADD_EXPERIMENT.md) to add a state building.

## Build and test

Build the original experimental module with the default variant:

```powershell
powershell -File native/iron_bridge/build-construction-exp.ps1
```

It writes `runs/full_api_20261112/construction/out_v1/iron_construction_exp_v1.dll`. This v1 DLL was loaded for the live test and remains untouched. Build the separate queue-only v2 module with:

```powershell
powershell -File native/iron_bridge/build-construction-exp.ps1 -Variant queue_v2
```

It writes `runs/full_api_20261112/construction/out_v2/iron_construction_v2.dll`; the build script refuses to overwrite an existing DLL. V2 registers `native_construction_v2` and advertises the live-validated queue capabilities. It does not advertise construction enqueue.

Run the v1 synthetic-host tests with:

```powershell
& ./.venv/Scripts/python.exe -m unittest discover -s tools -p test_native_construction.py -v
```

To exercise the v2-built synthetic host, set `IRON_CONSTRUCTION_TEST_HOST` to `runs/full_api_20261112/construction/out_v2/construction_synthetic_host.exe` before running the same command. Synthetic hosts never contact a game process.

## API

`native_construction_exp_v1` stays `ready:false`. `native_construction_v2` reports `ready:true`, `abi_ready:true`, `live_validated:true`, `normal_command_queue:true`, `queue_read:true`, `construction_priority:true`, and `construction_remove:true`; `construction_enqueue:false`.

```text
status
list GER
construction_priority_build GER <date_raw> <full_handle_hex> <expected_priority> <absolute_priority>
construction_priority_post  GER <date_raw> <full_handle_hex> <expected_priority> <absolute_priority>
construction_remove_build   GER <date_raw> <full_handle_hex> <expected_amount_raw> <amount_to_remove>
construction_remove_post    GER <date_raw> <full_handle_hex> <expected_amount_raw> <amount_to_remove>
```

`list GER` returns the complete ordered general queue. It rejects the whole snapshot for an unknown queue-line vtable, invalid country/manager ownership, bad priority index, duplicate handle, or a handle resolver that does not return the exact line object.

Priority uses the full typed handle from the snapshot and an absolute queue position. Remove/reduce is limited to `CBuildingProductionLine`; it requires the exact old amount and a positive amount no greater than the queued amount. Build commands construct and call the engine's `CanExecute` without posting. Post commands go through the normal command queue only if `CanExecute` succeeds. Every post receipt still has `effect_verified:false` and `readback_required:true`; verify a fresh full `list` after the command processes.

## Windows ABI evidence

Source: `F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe`, build `6ae9f874_35ea878`, read-only PE disassembly and RTTI. Runtime checks reuse the executable pin already used by the production sidecar; no Linux offsets are used.

| Contract | Evidence |
|---|---|
| Production status and general queue | Country+`0xf68` points to the production manager; manager+`0x2a8` points back to the country. General queue data/capacity/count are manager+`0x70/+0x78/+0x7c`. |
| Construction line identity | RTTI `CBuildingProductionLine` primary vtable `0x29f8268`; line handle+`0x08`, manager back-pointer+`0x20`, priority+`0x44`, remaining amount+`0x48`. The adapter resolves each full typed handle with `0x2284870` and requires exact pointer equality. Full-read vtables: building `0x29f8268`, ship refit `0x29f8c60`, railway `0x2aa4860`; other types reject the entire snapshot. |
| Reorder | `CChangeProductionLinePriorityCommand` vtable `0x2a11008`; ctor `0x11cdac0(self,line*,absolute_priority)`; `CanExecute` `0x11ee6b0`; `Execute` `0x11df6c0`; deleting destructor `0xe220f0`; allocation size `0x38`. The constructor copies line+`0x08` to command+`0x28` and target priority to command+`0x30`. Execute routes general lines to `0xed6300`, which verifies queue membership by pointer and `priority` at line+`0x44`, shifts entries, and rewrites priorities. |
| Remove/reduce | `CRemoveConstructionCommand` vtable `0x2a10c48`; ctor `0x11d00f0(self,line*,amount)`; `CanExecute` `0x11f17c0`; `Execute` `0x11e2f30`; deleting destructor `0xe220f0`; allocation size `0x38`. The ctor copies line+`0x08` to command+`0x28` and amount to command+`0x30`. A normal-game caller at `0xbbdec0` allocates `0x38`, calls this ctor with the target line and computed amount, then posts to the queue. Execute reduces a construction line through its virtual level/update path and removes it from manager+`0x70` when the remaining amount reaches zero. |
| Normal command queue | Existing idler getter `0xb8e400` and `Post` `0x22c4250`; `Post` consumes the command argument even on queue rejection, so the adapter does not destroy after posting. |
| Session guards | Current played country, complete owned queue membership, paused state, exact `date_raw`, exact old priority or amount, and valid target bounds are checked before constructing the engine command. |

An overloaded `CAddConstructionCommand` ctor at `0x11cc8c0` is used by normal queue callers. Machine code establishes `(self, kind:u8, country_tag_ptr, building_reference_ptr, amount:i32)`: R8's first DWORD goes to command+`0x28`; the three `CBuildingReference` DWORDs at R9+`0x08/+0x0c/+0x10` go to command+`0x38/+0x3c/+0x40`; amount goes to `+0x48`; kind goes to `+0x4c`. Its reference fields correspond to state, building type, and province in this build. The mapping from user-facing building/state/province identifiers through the game's data objects and the four enum meanings still needs completion, so enqueue remains false.

## Live acceptance

The parent agent validated `exp_v1` in the isolated private clone PID 5844, paused on GER at `date_raw=60793789` / `1939.12.6.14`. All nine line handles, priorities, and `amount_raw` values matched the independent text save. All nine entries in this sample were building lines (typed handle kind 59); ship-refit and railway queue types remain statically recognized but were not present in this sample. Evidence: `runs/full_api_20261112/construction/GER_before.json` and `runs/full_api_20261112/construction/queue_live.json`.

The first line (`0xdc60000003b`) was built for priority 0→1 and back to 0. Build-only made no change; each normal post was accepted; a fresh complete readback showed the original order restored. The parent then built a one-unit removal for line ID 3870 (`0xf1e0000003b`). Build-only made no change; after posting through the normal queue, the line disappeared, the queue shrank from nine to eight, the remaining entries were reindexed, and the date stayed unchanged. A fresh readback verified the immediate effect.

The after-state save request returned `Saved`, but the acknowledgement has `file_verified:false`; this validates the immediate in-memory queue action, not persistence across reload. The already loaded v1 DLL was not overwritten. The v2 DLL is built in a separate path; the queue action code is identical, with only operation/readiness metadata changed.
