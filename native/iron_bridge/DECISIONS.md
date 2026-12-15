# Native ordinary decisions

## Accepted v5 interface

`native_decisions_v5` / `iron_decisions_v5.dll` is the metadata-only promotion of the root-accepted v4 command core. `build-decisions-v5.ps1` compiles the same `decision_sidecar_v4.cpp`, `command_decision_v4.cpp`, and actual-core synthetic host with `IRON_DECISIONS_VERSION=5`. Version 4 keeps its experimental metadata and loaded DLL; v1/v2/v3 contracts are unchanged.

Formal v5 supports HOI4 `6ae9f874_35ea878` (1.19.4.2) and `6aec984b_35ea878` (1.19.5.0); experimental v4 remains on 1.19.4.2. Initialization verifies executable identity, byte pins, ordinary-command vtable slots, and the native ordinary/targeted classification branch.

### Scope and receipts

The interface selects **normal, non-targeted, nonmission decisions for the paused currently controlled country**. It reads the entire native decision database, binds IDs to native indices, and qualifies every row against the actual country's normal candidate pool:

- `CCountry+0xfa0` status object, vtable `0x2868760`, owner at `+8`;
- normal candidate vector at `+0x10` data / `+0x18` capacity / `+0x1c` count;
- decision target flag `+0x20` (`CScriptTargets+8`), mission flag `+0xb00`;
- native visibility and ordinary `CanExecute` remain separate checks.

The game's builder `0x77d060` tests category allowed, definition enabled, decision allowed triggers, and type before admitting a definition to this pool. Raw database visibility and `CanExecute` alone are insufficient: root's v3 trial returned foreign-country definitions. V4/v5 use the native pool, not prefixes, script reconstruction, a DEBUG blacklist, or a fixed ID allowlist.

`list` includes visible, executable, untaken, untimed normal nonmission candidates. A nonmember inspect reports `country_candidate=false`, `can_execute=null`, `constructed_verified=false`; it does not construct a misleading ordinary command. Targeted inspect likewise reports the type without constructing an ordinary command. IDs may contain dots, including mod-defined IDs.

Status v5 reports `ready`, `abi_ready`, `live_validated`, `normal_command_queue`, and `ordinary_decision_select` true for this scope. Missions, targeted selection, and all-country queues remain outside it. Individual native cost evaluation can fail; such an item has `cost_known=false`, and selection cannot pass its required quote guard.

### Wire payloads

```text
status
list TAG
inspect TAG DECISION_ID
build TAG DATE_RAW EXPECTED_PP_RAW EXPECTED_COST_RAW DECISION_ID
post TAG DATE_RAW EXPECTED_PP_RAW EXPECTED_COST_RAW DECISION_ID
```

Political power and fee raw values use scale `100000`. Take country/date/PP from the quote snapshot and fee from the decision's `cost_raw`; do not derive a fee from vanilla text. `build` constructs, validates the native fields, checks the current quote and `CanExecute`, then destroys the command without Post. `post` rechecks native country ownership, date, PP, candidate membership, database/definition binding and status before queue transfer. A same-day fee change rejects the selection even if date and PP are unchanged.

Normal command ABI: size `0x38`, ctor `0x11d07b0`, vtable `0x2a12d48`, CanExecute `0x11f1dc0`; source country at command+0x28, decision pointer +0x30. It uses normal queue Post `0x22c4250`, not an effect/console/UI fallback. Receipts distinguish command construction, CanExecute, posted, queue_accepted, and later taken/timed status readback. An accepted Post is not the final effect receipt. Durable request IDs belong to the caller; same-day instance duplicates are also blocked in-process until independent native status resolves them.

## Verification

```powershell
powershell -NoProfile -File native/iron_bridge/build-decisions-v5.ps1
python -m unittest discover -s tools -p test_native_decisions.py -v
```

The actual-core synthetic host tests native pool filtering against a foreign allowed=false fixture with otherwise visible/executable definition, pool membership changes after snapshot, target/mission rejection, dotted IDs outside the old allowlist, same-day cost50→75 rejection, normal queue ownership, refusal destruction, duplicates, and taken-status readback. V5 additionally tests its promoted metadata. Python keeps v2/v3/v4 contracts covered.

Root live evidence: `runs/full_api_20261112/decisions/ordinary_v4_live_acceptance.json`. On private save `IRON_decisions_v4_accepted`, ITA's candidate list fell from v3's 71 to 25; the foreign definition was excluded, incorrect fee refused, correct build left state unchanged, and normal `improved_worker_conditions` Post reduced PP from `46448144` to `36448144` at the same date `60793791`, exactly 100 PP, with native membership/status change. V5 uses this same command core; its subsequent registration and execution are recorded below.

Detailed disassembly and handoffs: `runs/full_api_20261112/sol_abi/DECISION_V4_HANDOFF.md` and `DECISION_V3_HANDOFF.md`.

V5 registration and the full player-target pipeline were subsequently verified: `runs/full_api_20261112/decisions/player_chain/live_acceptance.json`. Frozen capture and an explicit `ITA_bop_military_parade` proposal supplied exact PP/cost guards, the original build journal reconstructed successfully, and the exact sealed request passed NativeTurn normal execution, status/fee readback, one private game hour and a verified save. Selection was manual, not a provider call. Enable `native_decisions=true` and use the common management/v6 entry points; legacy `native_decisions.py` functions retain their earlier experimental operation versions.

The selected parade's native membership and cost status also matched after an actual private-process restart at the same paused date; see `runs/full_api_20261112/recovery/acceptance.json`. This is persistence evidence for that selected decision, not proof of all scripted outcomes or targeted/mission support.

On 1.19.5.0, Germany selected the existing normal radio-industry propaganda decision through the player proposal and normal queue. The turn verified the exact 75 PP debit and the engine's taken flag, then advanced one hour and saved. The claim is selection, not verification of every script effect.
