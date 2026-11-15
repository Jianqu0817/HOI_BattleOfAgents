"""Wire and stale-state tests for the experimental army-creation slice."""
import unittest

from native_army_organization import (
    create_army, create_army_payload, delete_army, delete_army_payload,
    list_armies, list_army_hierarchy, lifecycle_payload, detach_army_members, delete_registered_army,
    reassign_army_members, reassign_members_payload,
)


def list_reply():
    return {
        "ok": True,
        "operation": "native_army_organization_snapshot",
        "snapshot": {
            "country": "GER", "country_index": 8, "played": True,
            "date_raw": 60793795, "paused": True,
            "units": [
                {"unit_id": 1, "unit_handle": "0x100000033", "army_handle": "0xb00000035", "theatre_handle": "0x100000043"},
                {"unit_id": 2, "unit_handle": "0x200000033", "army_handle": "0xb00000035", "theatre_handle": "0x100000043"},
                {"unit_id": 3, "unit_handle": "0x300000033", "army_handle": None, "theatre_handle": "0x100000043"},
            ],
            "armies": [{"army_handle": "0xb00000035", "theatre_handle": "0x100000043",
                        "member_count": 2, "member_handles": ["0x100000033", "0x200000033"]}],
            "theatres": [{"theatre_handle": "0x100000043"}],
        },
    }


def reassignment_reply():
    return {
        "ok": True,
        "operation": "native_army_organization_snapshot",
        "snapshot": {
            "country": "GER", "country_index": 8, "played": True,
            "date_raw": 60793795, "paused": True,
            "units": [
                {"unit_id": 1, "unit_handle": "0x100000033", "army_handle": "0xb00000035", "theatre_handle": "0x100000043"},
                {"unit_id": 2, "unit_handle": "0x200000033", "army_handle": "0xb00000035", "theatre_handle": "0x100000043"},
                {"unit_id": 3, "unit_handle": "0x300000033", "army_handle": "0xc00000035", "theatre_handle": "0x100000043"},
                {"unit_id": 3939, "unit_handle": "0xf6300001269", "army_handle": None, "theatre_handle": "0x100000043"},
            ],
            "armies": [
                {"army_handle": "0xb00000035", "theatre_handle": "0x100000043",
                 "member_count": 2, "member_handles": ["0x100000033", "0x200000033"]},
                {"army_handle": "0xc00000035", "theatre_handle": "0x100000043",
                 "member_count": 1, "member_handles": ["0x300000033"]},
            ],
            "theatres": [{"theatre_handle": "0x100000043"}],
        },
    }


class FakeGame:
    def __init__(self, reply=None):
        self.calls = []
        self.reply = reply or list_reply()

    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        if payload == "list GER": return self.reply
        return {"ok": True, "queue_accepted": True, "effect_verified": False}


class NativeArmyOrganizationTests(unittest.TestCase):
    def test_payload_uses_current_native_handles_and_unassigned_member(self):
        payload = create_army_payload(list_reply(), "GER", [3])
        self.assertEqual(payload,
                         "build_create_army 60793795 GER 0x100000043 3 1 1 3 0x300000033")
        self.assertIn("post_create_army", create_army_payload(list_reply(), "GER", [3], post=True))

    def test_refuses_assigned_foreign_duplicate_and_cross_theatre_members(self):
        with self.assertRaisesRegex(ValueError, "unassigned"):
            create_army_payload(list_reply(), "GER", [1])
        with self.assertRaisesRegex(ValueError, "duplicates"):
            create_army_payload(list_reply(), "GER", [3, 3])
        with self.assertRaisesRegex(ValueError, "current own-country"):
            create_army_payload(list_reply(), "GER", [99])
        other = list_reply(); other["snapshot"]["units"][2]["theatre_handle"] = "0x100000043"
        other["snapshot"]["units"].append({"unit_id": 4, "unit_handle": "0x400000033",
                                            "army_handle": None, "theatre_handle": "0x200000043"})
        other["snapshot"]["theatres"].append({"theatre_handle": "0x200000043"})
        with self.assertRaisesRegex(ValueError, "one theatre"):
            create_army_payload(other, "GER", [3, 4])

    def test_native_calls_keep_build_and_post_distinct(self):
        game = FakeGame()
        build = create_army(game, "GER", [3], request_id="army.build")
        self.assertTrue(build["ok"])
        self.assertEqual([call[0] for call in game.calls], ["native_army_organization_exp_v1"] * 2)
        self.assertEqual(game.calls[-1][1], "build_create_army 60793795 GER 0x100000043 3 1 1 3 0x300000033")
        self.assertEqual([call[2] for call in game.calls], ["army.build.list", "army.build.build"])

        game = FakeGame()
        post = create_army(game, "GER", [3], request_id="army.post", construct_only=False)
        self.assertTrue(post["queue_accepted"])
        self.assertFalse(post["effect_verified"])
        self.assertTrue(game.calls[-1][1].startswith("post_create_army "))
        self.assertEqual(game.calls[-1][2], "army.post.post")

    def test_new_operations_are_explicit_and_v2_stays_read_only(self):
        for operation in ("native_army_organization_exp_v3", "native_army_organization_v4"):
            with self.subTest(operation=operation):
                game = FakeGame()
                self.assertTrue(list_armies(game, "GER", request_id="snapshot", operation=operation)["ok"])
                result = create_army(game, "GER", [3], request_id="create", operation=operation)
                self.assertTrue(result["ok"])
                self.assertEqual([call[0] for call in game.calls], [operation] * 3)
        game = FakeGame()
        self.assertTrue(list_armies(game, "GER", request_id="v2.list",
                                    operation="native_army_organization_exp_v2")["ok"])
        with self.assertRaisesRegex(ValueError, "unsupported"):
            create_army(game, "GER", [3], request_id="v2.create",
                        operation="native_army_organization_exp_v2")

    def test_dynamic_handle_type_4713_is_preserved(self):
        snapshot = list_reply()
        snapshot["snapshot"]["units"].append({"unit_id": 3939, "unit_handle": "0xf6300001269",
                                              "army_handle": None, "theatre_handle": "0x100000043"})
        payload = create_army_payload(snapshot, "GER", [3939])
        self.assertEqual(payload, "build_create_army 60793795 GER 0x100000043 4 1 1 3939 0xf6300001269")

    def test_rejects_stale_or_unpaused_snapshot(self):
        stale = list_reply(); stale["snapshot"]["date_raw"] = 0
        with self.assertRaisesRegex(ValueError, "paused date"):
            create_army_payload(stale, "GER", [3])
        running = list_reply(); running["snapshot"]["paused"] = False
        with self.assertRaisesRegex(ValueError, "paused"):
            create_army_payload(running, "GER", [3])

    def test_reassignment_wire_carries_complete_target_and_expected_old_parent(self):
        snapshot = reassignment_reply()
        payload = reassign_members_payload(snapshot, "GER", "0xc00000035", [1])
        self.assertEqual(payload,
                         "build_reassign_members 60793795 GER 4 2 0xc00000035 1 0x300000033 "
                         "1 1 0x100000033 0xb00000035")
        with self.assertRaisesRegex(ValueError, "expected current parent"):
            reassign_members_payload(snapshot, "GER", "0xc00000035", [1],
                                     expected_current_parents={1: "0xc00000035"})
        with self.assertRaisesRegex(ValueError, "already belongs"):
            reassign_members_payload(snapshot, "GER", "0xc00000035", [3])
        dynamic = reassign_members_payload(snapshot, "GER", "0xc00000035", [3939])
        self.assertIn("3939 0xf6300001269 0x0", dynamic)

    def test_reassignment_wrapper_uses_corrected_v6_native_operation(self):
        game = FakeGame(reassignment_reply())
        result = reassign_army_members(game, "GER", "0xc00000035", [1], request_id="move")
        self.assertTrue(result["ok"])
        self.assertEqual([call[0] for call in game.calls], ["native_army_organization_exp_v6"] * 2)
        self.assertEqual([call[2] for call in game.calls], ["move.list", "move.build"])
        self.assertIn("0xb00000035", game.calls[-1][1])

    def test_v10_lifecycle_uses_full_inventory_and_exact_source_guards(self):
        state = {"ok": True, "kind": "own_registered_army_hierarchy", "country": "GER",
                 "paused": True, "date_raw": 60793797, "complete_for_country_registered_groups": True,
                 "unit_count": 73, "groups": [
                     {"army_handle": "0xb00000035", "kind": "army", "parent_army_group_handle": None,
                      "child_handles": [], "member_handles": ["0x100000033", "0xf6700001269"]}]}
        self.assertEqual(lifecycle_payload(state, "GER", "0xb00000035", [3943]),
                         "build_detach_members 60793797 GER 73 1 0xb00000035 2 0x100000033 0xf6700001269 1 0xf6700001269")
        game = FakeGame(state)
        detach_army_members(game, "GER", "0xb00000035", [3943], request_id="detach")
        delete_registered_army(game, "GER", "0xb00000035", request_id="delete-new", construct_only=False)
        self.assertEqual([c[0] for c in game.calls], ["native_army_lifecycle_v11"] * 4)
        self.assertTrue(game.calls[-1][1].startswith("post_delete_army "))
        state["groups"][0]["parent_army_group_handle"] = "0xc00000035"
        with self.assertRaises(ValueError):
            lifecycle_payload(state, "GER", "0xb00000035", None)

    def test_hierarchy_uses_its_read_only_distinct_operation(self):
        game = FakeGame(reassignment_reply())
        list_army_hierarchy(game, "GER", request_id="full-hierarchy")
        self.assertEqual(game.calls, [("native_army_hierarchy_exp_v8", "list GER", "full-hierarchy")])
        with self.assertRaises(ValueError):
            list_army_hierarchy(game, "GER", request_id="wrong", operation="native_army_organization_v4")

    def test_formal_v7_is_explicit_and_does_not_change_the_v6_default(self):
        game = FakeGame(reassignment_reply())
        reassign_army_members(game, "GER", "0xc00000035", [1], request_id="formal", operation="native_army_reassignment_v7")
        self.assertEqual([call[0] for call in game.calls], ["native_army_reassignment_v7"] * 2)
        self.assertTrue(game.calls[-1][1].startswith("build_reassign_members "))

    def test_refuted_v5_reassignment_stops_before_rpc(self):
        game = FakeGame(reassignment_reply())
        with self.assertRaises(ValueError):
            reassign_army_members(game, "GER", "0xc00000035", [1], request_id="old", operation="native_army_organization_exp_v5")
        self.assertEqual(game.calls, [])

    def test_delete_wire_carries_the_complete_expected_member_list(self):
        payload = delete_army_payload(reassignment_reply(), "GER", "0xc00000035")
        self.assertEqual(payload,
                         "build_delete_army 60793795 GER 4 2 0xc00000035 1 0x300000033")
        game = FakeGame(reassignment_reply())
        result = delete_army(game, "GER", "0xc00000035", request_id="delete", construct_only=False)
        self.assertTrue(result["queue_accepted"])
        self.assertTrue(game.calls[-1][1].startswith("post_delete_army "))
        self.assertEqual(game.calls[-1][2], "delete.post")


if __name__ == "__main__":
    unittest.main()
