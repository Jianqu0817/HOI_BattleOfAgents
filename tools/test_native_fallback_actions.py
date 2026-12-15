from copy import deepcopy
import unittest

import native_fallback_actions as fallback


class FallbackReplacementTests(unittest.TestCase):
    def test_replace_requires_every_root_and_cannot_clear_other_order_types(self):
        group = "0x1200000035"
        unit = "0x2300000033"
        date = 60794237
        rows = [
            {"order_id": root, "province_ids": [province], "executing": False,
             "assigned_unit_handles": [unit] if root == 59 else [],
             "segments": [{"order_id": root + 1, "province_ids": [province],
                           "assigned_unit_handles": [unit] if root == 59 else []}]}
            for root, province in ((59, 771), (61, 3772))
        ]
        block = {
            "capabilities": dict(ok=True, operation=fallback.OPERATION, ready=True, normal_command_queue=True,
                                 create=True, replace_group_lines=True, delete=True),
            "state": dict(ok=True, operation=fallback.OPERATION, country="ITA", date_raw=date, paused=True, played=True,
                          memberships=[{"unit_handle": unit, "group_handle": group}],
                          armies=[{"group_handle": group, "selectable_unit_handles": [],
                                   "replace_only_fallback": True, "plans": rows}]),
        }
        target = dict(group_handle=group, old_root_ids=[61, 59], province_ids=[3772, 6788], unit_handles=[unit])
        args = fallback.bind(fallback.REPLACE, target, block, "ITA", date)
        self.assertEqual(args["old_root_ids"], [59, 61])
        self.assertIn(" replace 59,61 3772,6788 ", fallback.payload("ITA", fallback.REPLACE, args, build=True)[1])
        with self.assertRaisesRegex(ValueError, "every old root"):
            fallback.bind(fallback.REPLACE, {**target, "old_root_ids": [59]}, block, "ITA", date)
        with_unrelated_order = deepcopy(block)
        with_unrelated_order["state"]["armies"][0]["replace_only_fallback"] = False
        with self.assertRaisesRegex(ValueError, "unrelated orders"):
            fallback.bind(fallback.REPLACE, target, with_unrelated_order, "ITA", date)
