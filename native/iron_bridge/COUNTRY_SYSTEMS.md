# Own-country systems in frozen queries

Set `native_country_systems=true` in a native campaign. This reuses the same explicit, matching-date text save as military observation. It does not make an extra save, launch a model call, or post an order. Default callers keep the previous parsing/projection contract.

The brief contains only a small summary and query counts. Read full records with the existing frozen query API and exact observation identity:

```json
{"collection":"systems_division_templates","ids":["52:60"],"limit":1}
```

## Query collections

| Collection | Meaning |
|---|---|
| `systems_command_resources` | Saved XP, command power, convoy/nuclear structures; original units and source paths. |
| `systems_recruitment` | Deployment conveyors/lines, saved template references, equipment and raw training; not a count of completed divisions. |
| `systems_character_roles` | Own saved character role records. Saved handles are not native pointers. |
| `systems_occupation` | Own occupied countries and active states. `state_rows` reports each state's explicitly recorded law, template override and available garrison strength, manpower and equipment needs. The occupied-country template appears when recorded. Inactive states from old records are excluded, and metrics keep their original units. |
| `systems_garrison_policy` | Own recorded country-wide priority and saved garrison template handle. Missing priority stays unknown; the saved template handle is not native command authority. |
| `systems_garrison_support` | Own active agreements. Receiving records carry the exact saved manpower; providing records carry the recipient and start date, not the amount. Pending requests are only available through the separate scoped native player interface. |
| `systems_subject_relations` | Current government's subject and overlord relationships, level and start date. Own autonomy progress and adjacent levels are available only to the subject; no other country's effects or private progress are included. Ambiguous records stay unknown. |
| `systems_agency` | Limited own agency fields. The raw `building` field is not a ready flag. Enemy cryptology is excluded. |
| `systems_land_theatres` | Saved theatres and members matched to the own force inventory. |
| `systems_army_groups` | Own saved armies, matched members, leader reference and limited order metadata. Raw order types are not translated into unverified commands. |
| `systems_division_templates` | Own template names, regiment/support composition, equipment restrictions and matching own division links. Obsolete templates are retained. |
| `systems_doctrine_folders` | Current-version folders, selected grand/sub doctrines, saved track ordinals, rewards and raw mastery/bank/daily values. |
| `systems_doctrine_bonuses` | Own recorded reductions, daily mastery bonuses and tactic IDs; not executable choices or engine cost quotations. |
| `systems_battle_equipment_changes` | Nonnegative differences between comparable own cumulative battle logs. Missing/reset/incomparable logs remain unknown. |

Filtering to the own country and matched inventory precedes counts and pagination. Missing collections are `null`; observed empty collections are `[]`. A template without a supplied unit inventory has unknown links, rather than invented membership. A saved track ordinal, character ID, army ID or template handle is not sufficient authority to post a native command.

## Global save records remain private

This version stores doctrines and division templates outside the `countries` block. `parse_save.load_save(..., country_systems=True)` explicitly reads those sections and retains only requested country-owned records. The default parser still skips them. The projector filters again for its particular country. Anonymous defaults and foreign progress/template records are not player data.

The capture path shares one parse across military, economy and these collections. It binds the result to the same country/date and observation ID. Queries never re-read the live game after the observation is sealed.

## Acceptance and remaining work

`runs/full_api_20261112/doctrine_read_acceptance.json` confirms four folders for each of GER/ITA, with 12/14 saved tracks. `templates_read_acceptance.json` confirms 11/15 country-owned templates and actual regiment/support composition in the explicit private save. Capture-to-query scope, missing/empty semantics, duplicate-ID representations and linked membership have offline tests.

These are read interfaces. Native template editing and its XP quotations, recruitment control, military organization/plan writes, doctrine selection/rewards, intelligence visibility, full market contracts and scientist/project instances remain separate implementation work.
