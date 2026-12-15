from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import native_province_construction as sdk
import native_province_construction_actions as domain
from test_native_province_construction import DATE, DAY, line, native


def queue(*lines):
    return dict(native(*lines), operation=sdk.SUPPLY_OPERATION)


def save(*lines, built_node=None):
    rows = [
        {"id": {"id": item["id"], "type": item["type"]}, "priority": item["priority"],
         "amount": item["amount_raw"], "building": {"template": "supply_node", "location": 3604},
         "cost": 20000, "created_date": DAY}
        for item in lines
    ]
    buildings = {"rail_way": {"level": 2, "healthy_levels": 2, "partial_health": 0}}
    if built_node is not None:
        buildings["supply_node"] = built_node
    return {"player": "ENG", "date": DAY,
            "provinces": {"3604": {"buildings": buildings}},
            "countries": {"ENG": {"production": {"general_lines": {"building": rows}}}}}


class SupplyNodeConstructionTest(unittest.TestCase):
    def setUp(self):
        self.item = line(101, 0, 1, sdk.SUPPLY_NODE_TYPE, 3604)
        self.marker = {"level": 0, "healthy_levels": 0, "partial_health": 0}

    def test_distinct_profile_rejects_ports_duplicates_and_non_single_level_cancels(self):
        with self.assertRaisesRegex(ValueError, "enabled stock"):
            sdk.quote_enqueue(queue(), 3604, 12790)
        with self.assertRaisesRegex(ValueError, "already has queued"):
            sdk.quote_enqueue(queue(self.item), 3604, sdk.SUPPLY_NODE_TYPE)
        wrong_amount = queue(dict(self.item, amount_raw=2))
        with self.assertRaisesRegex(ValueError, "exact one-level"):
            sdk.quote_remove(wrong_amount, self.item["handle"])
        with self.assertRaisesRegex(ValueError, "quote belongs"):
            api = sdk.NativeProvinceConstruction(None)
            api.build(sdk.quote_enqueue(queue(), 3604, sdk.SUPPLY_NODE_TYPE), request_id="wrong")

    def test_normal_append_and_cancel_proof_checks_script_key_and_zero_level(self):
        before = queue()
        after = queue(self.item)
        quote = sdk.quote_enqueue(before, 3604, sdk.SUPPLY_NODE_TYPE)
        old = save()
        new = save(self.item, built_node=self.marker)
        effect = sdk.verify_effect(quote, before, after, old, new, expected_date=DAY)
        self.assertEqual(("appended", False, "supply_node"),
                         (effect["effect"], effect["completed"],
                          effect["after_saved_line"]["row"]["building"]["template"]))
        fake = deepcopy(new)
        fake["countries"]["ENG"]["production"]["general_lines"]["building"][0]["building"]["template"] = "naval_base"
        with self.assertRaisesRegex(ValueError, "target differs"):
            sdk.verify_effect(quote, before, after, old, fake, expected_date=DAY)
        with self.assertRaisesRegex(ValueError, "without a completed"):
            sdk.verify_effect(quote, before, after, old,
                              save(self.item, built_node={"level": 1, "healthy_levels": 1, "partial_health": 0}),
                              expected_date=DAY)
        cancel = sdk.quote_remove(after, self.item["handle"])
        result = sdk.verify_effect(cancel, after, before, new, save(built_node=self.marker), expected_date=DAY)
        self.assertEqual("cancelled", result["effect"])

    def test_formal_proposal_does_not_take_type_or_reuse_old_domain(self):
        raw = queue()
        status = {"operation": sdk.SUPPLY_OPERATION, "ok": True, "ready": True, "normal_command_queue": True,
                  "province_enqueue": True, "province_remove": True, "building_type_ids": [sdk.SUPPLY_NODE_TYPE],
                  "enqueue_step": 1, "new_supply_node_only": True, "building_script_key": "supply_node"}
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "baseline.json"
            world = {"date_raw": DATE, "provinces": {"3604": {"controller": "ENG"}}}
            ref = domain.write_evidence(save(), "ENG", DATE, path, native_world=world)
            block = dict(enabled=True, state=raw, capabilities=status, private_evidence=ref)
            args = domain.bind(domain.SUPPLY_ENQUEUE, {"province_id": 3604}, block, "ENG", DATE)
            self.assertEqual((sdk.SUPPLY_OPERATION, f"province_enqueue_build ENG {DATE} 0 3604 19646 0 1"),
                             domain.payload("ENG", domain.SUPPLY_ENQUEUE, args, build=True))
            self.assertEqual({"native_supply_node_construction_queue": []}, domain.collections(block, "ENG", DATE))
            self.assertFalse(domain.ready(status, domain.ENQUEUE))
            with self.assertRaisesRegex(ValueError, "exact target-only"):
                domain.bind(domain.SUPPLY_ENQUEUE, {"province_id": 3604, "building_type_id": 12790}, block, "ENG", DATE)
