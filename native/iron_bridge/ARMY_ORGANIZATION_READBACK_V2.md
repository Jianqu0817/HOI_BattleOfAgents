# Army membership readback v2

v1's create command was built and `CanExecute` passed. Root's normal Post was accepted once. The following `list` failed because the v1 reader treated `COrdersGroup+0x50` member pointers as `CArmy` bases. The army has already been created; v2 is readback-only and cannot build or Post another order.

## The Windows member pointer is a CArmy subobject

Root's read-only sample is `runs/full_api_20261112/army_organization/live/new_army_vm_read.json`, tied to PID `37728`, creation time `134389610409820437`, date `60793796`. The new group is handle `0x67e00000035`, vtable RVA `0x29cedc0`, and its member vector contains `0x2cfabcb4028` and `0x2cfabcb3998`. Both are `CArmy+0xb8`, with subobject vtable RVA `0x29d6fe8` and `member+0x8 == parent COrdersGroup`.

The same layout follows from the normal Windows path:

- `COrderGroupCommand::Execute` at `0x18d6560` calls the group-creation helper `0xc417a0`.
- `0xc417a0` calls the normal member-add function `0xc45630` for each selected division.
- In `0xc45630`, the member pointer is calculated by `lea rsi,[rdi+0xb8]`, inserted into the order-group `+0x50` member array, and the owning group is written to the CArmy base's `+0xc0` field.

So v2 accepts a group member only when all four facts agree: the pointer is exactly an owned `CArmy+0xb8`, its vtable is `0x29d6fe8`, its `+8` backlink equals the parent group, and the CArmy base's `+0xc0` parent is that same group. Foreign entries, wrong subobjects, duplicate members, stale handles, and incomplete arrays fail the snapshot.

## Use `native_army_organization_exp_v2` only to read

Build a distinct DLL; the build does not overwrite v1:

```powershell
.\native\iron_bridge\build-army-organization-readback-v2.ps1
```

It writes `runs/full_api_20261112/army_organization/build_exp_v2/iron_army_organization_exp_v2.dll`. The registered operation accepts only:

```text
status
list ITA
```

The v2 status explicitly reports `readback_only:true` and `post_enabled:false`. `list` returns the same own unit, army, theatre, and complete member-handle projection as v1, with specific errors when a subobject or owner check fails. Root should load this distinct sidecar and query `list ITA` once to reconcile the already accepted request. No create command should be repeated.

The included fake-memory host models two CArmy bases and their `+0xb8` members. It verifies a successful complete readback and rejects a corrupt subobject vtable, a foreign-but-well-formed member, a wrong parent backlink, and a CArmy base pointer substituted for a member subobject. It makes no command-queue or mutation calls.

The v2 DLL remains `ready:false` until Root confirms the actual group handle and both member handles in the private process. The original v1 DLL remains loaded and untouched by this repair.
