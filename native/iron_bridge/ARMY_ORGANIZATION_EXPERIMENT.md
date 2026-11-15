# Army organization: experimental new-army slice

This module creates one top-level army from one or more **unassigned** divisions in the same theatre. It uses `COrderGroupCommand` through the ordinary game constructor, `CanExecute`, and command queue. A successful Post is still only queue acceptance; the reply separately checks the own-country member lists.

The operation stays `ready:false` until Root's private-copy test confirms the live command and readback. It does not reassign divisions already in an army, remove a division from an existing army, delete empty armies, create army groups, or assign commanders. Those are separate normal actions, not movement batches.

## Build and wire

Build the new DLL and run the included fake-memory host:

```powershell
.\native\iron_bridge\build-army-organization-exp.ps1
```

The host executes the included sidecar against synthetic process memory and stubbed engine entrypoints. It verifies the sidecar's live-memory projection, guards, constructor-field contract, normal-queue call, and member readback; it does not execute the game's original constructor or `CanExecute` machine code.

The build writes new artifacts to `runs/full_api_20261112/army_organization/build_exp_v1/` and refuses to overwrite the DLL or test host.

The bridge operation is `native_army_organization_exp_v1`:

```text
status
list GER
build_create_army DATE GER THEATRE_HANDLE EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT MEMBER_COUNT UNIT_ID UNIT_HANDLE ...
post_create_army  DATE GER THEATRE_HANDLE EXPECTED_UNIT_COUNT EXPECTED_ARMY_COUNT MEMBER_COUNT UNIT_ID UNIT_HANDLE ...
```

`list` returns each own division's native typed handle, current army handle (or `null`), and theatre handle. Each observed army includes the full member-handle list. Use the returned native handles; save IDs are not command handles.

For example, `build_create_army 60793795 GER 0x100000043 133 15 1 9172 0x23d4000001269` builds a command for one selected division. The example is illustrative only; use the current `list` snapshot's date, inventory counts, handles, and theatre.

Build requires the exact paused date, own unit count, non-empty army count, selected unit IDs and handles, and theatre handle from the same snapshot. This first slice rejects a division that currently belongs to an army. `post_create_army` repeats the same guards and requires the native command's `CanExecute` check before Post.

The result keeps these stages distinct:

- `constructed_verified`: the native object and its selected division handles match the request.
- `can_execute`: the game's normal `COrderGroupCommand::CanExecute` accepted the command.
- `queue_accepted`: normal Post accepted the command.
- `effect_verified`: a fresh own-country snapshot found exactly one new army with the selected members, preserved every old army's member list, and changed no other division's parent.

If Post accepts before the game exposes the new group, the response reports `effect_verified:false` and includes the readback state it could obtain; query `list` again before claiming the army exists.

## Windows ABI evidence

The PE is pinned to build `6ae9f874_35ea878` with SHA-256 `bccc62909b6a1ec2c1d5a46ef18608e4d0c7cdc89ad341b7402a23c40f7a8037`. Literal bytes in `army_organization_exp_sidecar.cpp` were checked by `tools/native_pe_inspect.py --exe "F:/SteamLibrary/steamapps/common/Hearts of Iron IV/hoi4.exe" pins native/iron_bridge/army_organization_exp_sidecar.cpp`; all 15 pins matched. The checked pin record is saved beside this document as `runs/full_api_20261112/army_organization/army_organization_windows_pe.txt`.

The Windows constructor at `0x18c8f70` takes a `CPdxArray<CArmy*>*`, a `CTheatre*`, and a nullable parent army-group pointer. It stores the theatre's own typed handle at command `+0x48`, the optional army group's typed handle at `+0x50`, and a null source-group ref at `+0x58`; helper `0x18e0810` copies selected `CArmy+0x18` handles into command `+0x30`. The top-level slice passes a null parent army group and accepts only divisions whose current army handle is null.

`CanExecute` is `0x18df050`; its second argument is a native `std::string*` for rejection detail. The adapter supplies an empty MSVC string and releases any allocated message buffer. The command-specific deleting destructor is the vtable's first slot, `0x18cc730`; it must run for build-only and pre-Post failures. Successful or rejected normal Post owns the command. `0x22c4250` is the normal command-queue Post.

The current Windows accessors are distinct: `CArmy+0xc0` is the current `COrdersGroup*` (read directly by `0xc50dc0`), and `0xc4f0e0` returns `CArmy+0x2a0`, the theatre pointer used by `CanExecute`. The `COrdersGroup` member array is at `+0x50` with capacity/count at `+0x58/+0x5c`; `+0x40` points to its theatre. The adapter reconciles that full vector against every own division's `+0xc0` parent before returning a list.

Root's read-only snapshot at `runs/full_api_20261112/army_organization/root_membership_vm_read.json` covers 133 own GER divisions and 15 non-empty `COrdersGroup` objects at date `60793795`; it confirms group vtable RVA `0x29cedc0`, theatre vtable RVA `0x29f22b8`, and typed handles at object `+8`. It is structural evidence, not a live command result. Empty armies are not discoverable through this division-derived inventory and are not included in this slice's count.

The local `third_party/clausewitz_mcp/calling/armyops.py` was used only as a naming/intent cross-check for `COrderGroupCommand` as the normal new-army action. No source from that implementation is copied; the Windows constructor, field offsets, native handles, getters, and pins above come from this Windows PE and Root's own-country snapshot.

## Root-owned live acceptance

Root should use the current private-copy process only:

1. Query `status` and `list` for the current played country at the current paused date.
2. Choose one or more unassigned divisions sharing one theatre; build the exact returned payload first.
3. If `constructed_verified` and `can_execute` are true, Post once with a fresh request ID.
4. Query `list` again and verify the new army handle, every selected member, unchanged old member lists, and unchanged unselected division parents. Queue acceptance alone does not promote `ready`.

The current root-owned membership snapshot may be used to choose a safe private test, but its date and handles are not reused after the game changes. No formal recording process or current sidecar is modified by this module.
