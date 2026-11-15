import unittest

from native_decisions import (OPERATION, build_decision, inspect_decision,
                              list_decisions, post_decision, status)


class FakeGame:
    def __init__(self): self.calls = []
    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        return {"ok": True, "target_type": "unverified"}


class NativeDecisionClientTests(unittest.TestCase):
    def test_status_and_read_operations_use_v2_and_surface_unverified_type(self):
        game = FakeGame()
        result = status(game, request_id="status-read-1")
        self.assertTrue(result["ok"])
        self.assertEqual(game.calls[-1], (OPERATION, "status", "status-read-1"))

        list_decisions(game, "ITA", request_id="list-1")
        inspect_decision(game, "GER", "DEBUG_MUN_fire_MUN_czech.3", request_id="inspect-1")
        self.assertEqual(game.calls[-2], (OPERATION, "list ITA", "list-1"))
        self.assertEqual(game.calls[-1], (OPERATION, "inspect GER DEBUG_MUN_fire_MUN_czech.3", "inspect-1"))

    def test_build_is_construct_only_and_post_requires_durable_id(self):
        game = FakeGame()
        build_decision(game, "ITA", 60793429, 15000000, "war_bonds", request_id="build-1")
        self.assertEqual(game.calls[-1], (OPERATION, "build ITA 60793429 15000000 war_bonds", "build-1"))

        with self.assertRaises(ValueError):
            post_decision(game, "ITA", 60793429, 15000000, "war_bonds", request_id="")
        post_decision(game, "ITA", 60793429, 15000000, "war_bonds", request_id="post-once-1")
        self.assertEqual(game.calls[-1], (OPERATION, "post ITA 60793429 15000000 war_bonds", "post-once-1"))

    def test_inputs_are_checked_before_rpc(self):
        game = FakeGame()
        invalid = [
            lambda: list_decisions(game, "ita"),
            lambda: inspect_decision(game, "GER", "bad-id!"),
            lambda: inspect_decision(game, "GER", "décision"),
            lambda: build_decision(game, "GER", True, 1, "war_bonds"),
            lambda: build_decision(game, "GER", 0, 1, "war_bonds"),
            lambda: build_decision(game, "GER", 60793429, False, "war_bonds"),
        ]
        for invoke in invalid:
            with self.subTest(invoke=invoke), self.assertRaises(ValueError): invoke()
        self.assertEqual(game.calls, [])

class NativeDecisionV3ClientTests(unittest.TestCase):
    def test_v3_cost_binding_and_separate_operation(self):
        import native_decisions as d
        game = FakeGame()
        d.status_v3(game, request_id="v3-status")
        d.list_decisions_v3(game, "GER", request_id="v3-list")
        d.inspect_decision_v3(game, "GER", "mod.decision.3", request_id="v3-inspect")
        d.build_decision_v3(game, "GER", 60793429, 15000000, 7500000, "war_bonds", request_id="v3-build")
        d.post_decision_v3(game, "GER", 60793429, 15000000, 0, "mod.decision.3", request_id="v3-post")
        self.assertTrue(all(c[0] == "native_decisions_v3" for c in game.calls))
        self.assertEqual(game.calls[-2][1], "build GER 60793429 15000000 7500000 war_bonds")
        self.assertEqual(game.calls[-1][1], "post GER 60793429 15000000 0 mod.decision.3")
        self.assertEqual(d.OPERATION, "native_decisions_v2")

    def test_v3_rejects_missing_cost_and_durable_id(self):
        import native_decisions as d
        game = FakeGame()
        for cost in (None, True, 5.0, "5000000"):
            with self.subTest(cost=cost), self.assertRaises(ValueError):
                d.build_decision_v3(game, "GER", 1, 1, cost, "war_bonds")
        with self.assertRaises(ValueError):
            d.post_decision_v3(game, "GER", 1, 1, 0, "war_bonds", request_id="")
        self.assertFalse(game.calls)


class NativeDecisionV4ClientTests(unittest.TestCase):
    def test_v4_uses_qualified_pool_operation_without_changing_older_contracts(self):
        import native_decisions as d
        game = FakeGame()
        d.list_decisions_v4(game, "ITA", request_id="pool")
        d.post_decision_v4(game, "ITA", 1, 10000000, 5000000, "mod.decision", request_id="pick")
        self.assertEqual(game.calls[0], ("native_decisions_v4", "list ITA", "pool"))
        self.assertEqual(game.calls[1], ("native_decisions_v4", "post ITA 1 10000000 5000000 mod.decision", "pick"))
        self.assertEqual(d.OPERATION, "native_decisions_v2")
        self.assertEqual(d.OPERATION_V3, "native_decisions_v3")


if __name__ == "__main__":
    unittest.main()
