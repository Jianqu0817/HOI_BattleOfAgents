import unittest

from native_occupation_actions import (
    baseline, bind, collect, effect_with_save, matches_receipt, native_effect, payload,
    resources, saved_effect, validate_proposal_scope,
)
from native_subject_actions import FEATURES, PROMOTE, REDUCE, RELEASE, effect_wire, observe_effect, validate_scope

DATE = 60794089
GER, LUX, SLO = 1, 6, 77
RELEASE_ARGS = {"target": "LUX", "puppet": True, "retain_cores": True}
PROMOTE_ARGS = {"overlord": "GER"}


def runtime(actor, peer, verb, peer_field, **fields):
    return {"date_raw": DATE, "played_index": actor, peer_field: peer, "kind": verb, **fields}


def capture(tag, actor, scope, replies, *, capabilities=None):
    identity = {"country_index": actor, "played_index": actor, "date_raw": DATE, "paused": True}
    peers = {"LUX": LUX, "GER": GER, "SLO": SLO}
    capabilities = capabilities if capabilities is not None else dict.fromkeys(FEATURES.values(), True)
    return collect(tag, identity, None, lambda peer: {**identity, "country_index": peers[peer]},
                   replies.__getitem__, subject_scope=scope, features=capabilities)["snapshot"]


class SubjectPlayerTests(unittest.TestCase):
    def release_state(self):
        return capture("GER", GER, {"release": ["LUX"]}, {
            f"release_scope {DATE} {GER} {LUX}": runtime(GER, LUX, "release_scope", "released_index",
                state_ids=[8, 64], state_ids_retaining_cores=[8], retained_state_ids=[64]),
        })

    def test_release_candidates_and_scope_include_only_sealed_territory(self):
        state = self.release_state()
        with self.assertRaisesRegex(ValueError, "no configured occupation"):
            bind("occupation.garrison_priority", {"priority": 2}, state)
        with self.assertRaisesRegex(ValueError, "outside configured scope"):
            bind(RELEASE, {**RELEASE_ARGS, "target": "SLO"}, state)
        args = bind(RELEASE, RELEASE_ARGS, state)
        self.assertEqual(args["state_ids"], [8])
        self.assertEqual(args["retained_state_ids"], [64])
        self.assertTrue(baseline(RELEASE, args, state))
        self.assertEqual(payload("GER", RELEASE, args)[1], f"release_options {DATE} 1 6 1 1 1 8 1 64")
        receipt = runtime(GER, LUX, FEATURES[RELEASE], "released_index", puppet=True, retain_cores=True,
                          state_ids=[8], retained_state_ids=[64], posted=False, queue_accepted=False,
                          constructed_verified=True, can_execute=True)
        self.assertTrue(matches_receipt(RELEASE, args, receipt, posted=False))
        self.assertFalse(matches_receipt(RELEASE, args, {**receipt, "retained_state_ids": []}, posted=False))

    def test_release_requires_exact_native_result_and_normal_saved_relationship(self):
        control = self.release_state()
        args = bind(RELEASE, RELEASE_ARGS, control)
        raw = runtime(GER, LUX, "release_effect", "released_index", overlord_index=GER, owned_states=[8],
                      states=[{"id": 8, "owner_index": LUX, "controller_index": LUX},
                              {"id": 64, "owner_index": GER, "controller_index": GER}])
        snapshot = {**control, **observe_effect(RELEASE, args, DATE, raw)}
        self.assertEqual(effect_wire(RELEASE, args, DATE), f"release_effect {DATE} 1 6 2 8 64")
        self.assertTrue(native_effect(RELEASE, args, snapshot))
        self.assertFalse(effect_with_save(RELEASE, args, snapshot))
        parsed = {"date": "1939.12.19.2", "countries": {"GER": {}}, "public_subjects": [
            {"overlord": "GER", "subject": "LUX", "level": "autonomy_puppet"}],
            "states": {"8": {"owner": "LUX"}, "64": {"owner": "GER"}}}
        proof = saved_effect(RELEASE, args, parsed, "GER", parsed["date"])
        self.assertTrue(effect_with_save(RELEASE, args, {**snapshot, "saved": proof}))
        self.assertFalse(saved_effect(RELEASE, args, {**parsed, "public_subjects": []}, "GER", parsed["date"])["verified"])
        self.assertFalse(native_effect(RELEASE, args, {**snapshot, "subject_effect": {**raw, "owned_states": [8, 64]}}))

    def test_subject_seals_own_level_and_cost_and_cannot_spend_foreign_points(self):
        raw = runtime(SLO, GER, FEATURES[PROMOTE], "overlord_index", current_level="autonomy_reichsprotectorate",
                      next_level="autonomy_satellite", progress_raw=495000000, political_power_raw=20000000, cost_raw=5000000)
        own = runtime(SLO, GER, "own_subject", "overlord_index", is_subject_of_peer=True)
        replies = {f"own_subject {DATE} 77 1": own, f"read_autonomy {DATE} 77 1": raw}
        state = capture("SLO", SLO, {"overlord": "GER"}, replies)
        args = bind(PROMOTE, PROMOTE_ARGS, state)
        self.assertEqual(payload("SLO", PROMOTE, args)[1], f"promote {DATE} 77 1 autonomy_reichsprotectorate autonomy_satellite 495000000 20000000 5000000")
        self.assertIn(("political_power", None), resources(PROMOTE, args))
        with self.assertRaisesRegex(ValueError, "outside scope"):
            bind(PROMOTE, {"overlord": "LUX"}, state)
        with self.assertRaisesRegex(ValueError, "No affordable"):
            payload("SLO", PROMOTE, {**args, "political_power_raw": 4000000})
        unavailable = capture("SLO", SLO, {"overlord": "GER"}, {
            f"own_subject {DATE} 77 1": {**own, "is_subject_of_peer": False}})
        with self.assertRaisesRegex(ValueError, "no next level"):
            bind(PROMOTE, PROMOTE_ARGS, unavailable)
        observed = {"subject_effect": {**raw, "current_level": "autonomy_satellite", "political_power_raw": 15000001},
                    "date_raw": DATE, "paused": True, "actor_index": SLO}
        self.assertFalse(native_effect(PROMOTE, args, observed))
        self.assertTrue(native_effect(PROMOTE, args, observed, after_clock=True))

    def test_overlord_annex_requires_explicit_disposition_and_checks_every_sealed_state(self):
        raw = runtime(GER, LUX, FEATURES[REDUCE], "subject_index", actual_overlord_index=GER,
                      current_level="autonomy_reichskommissariat", next_level="annexed",
                      progress_raw=0, political_power_raw=65000000, cost_raw=30000000, owned_states=[8, 29])
        state = capture("GER", GER, {"subjects": ["LUX"]}, {f"read_demote {DATE} 1 6": raw})
        with self.assertRaisesRegex(ValueError, "chosen explicitly"):
            bind(REDUCE, {"subject": "LUX", "annex": False}, state)
        args = bind(REDUCE, {"subject": "LUX", "annex": True}, state)
        self.assertEqual(payload("GER", REDUCE, args)[1],
                         f"demote {DATE} 1 6 autonomy_reichskommissariat annexed 0 65000000 30000000 2 8 29")
        self.assertEqual(effect_wire(REDUCE, args, DATE), f"demote_effect {DATE} 1 6 2 8 29")
        after = {**raw, "actual_overlord_index": 0, "current_level": "annexed", "political_power_raw": 35000000,
                 "owned_states": [], "affected_states": [{"id": sid, "owner_index": 1} for sid in (8, 29)]}
        self.assertTrue(native_effect(REDUCE, args, {**state, **observe_effect(REDUCE, args, DATE, after)}))
        after["affected_states"][1]["owner_index"] = 77
        self.assertFalse(native_effect(REDUCE, args, {**state, **observe_effect(REDUCE, args, DATE, after)}))
        date = "1939.12.19.2"
        save = {"date": date, "countries": {"GER": {"politics": {"political_power": 350}}},
                "states": {str(sid): {"owner": "GER"} for sid in (8, 29)}, "public_subjects": []}
        self.assertTrue(saved_effect(REDUCE, args, save, "GER", date)["verified"])
        save["states"]["29"]["owner"] = "SLO"
        self.assertFalse(saved_effect(REDUCE, args, save, "GER", date)["verified"])

    def test_top_level_independence_needs_own_territory_and_no_overlord(self):
        own = runtime(SLO, GER, "own_subject", "overlord_index", is_subject_of_peer=True)
        raw = runtime(SLO, GER, FEATURES[PROMOTE], "overlord_index", current_level="autonomy_satellite",
                      next_level="independent", progress_raw=600000000, political_power_raw=65000000, cost_raw=30000000)
        state = capture("SLO", SLO, {"overlord": "GER"}, {
            f"own_subject {DATE} 77 1": own, f"read_autonomy {DATE} 77 1": raw})
        args = bind(PROMOTE, {"overlord": "GER"}, state)
        after = {**raw, "current_level": "independent", "actual_overlord_index": 0, "political_power_raw": 35000000}
        self.assertTrue(native_effect(PROMOTE, args, {**state, **observe_effect(PROMOTE, args, DATE, after)}))
        after["actual_overlord_index"] = 1
        self.assertFalse(native_effect(PROMOTE, args, {**state, **observe_effect(PROMOTE, args, DATE, after)}))
        date = "1939.12.19.2"
        saved = {"date": date, "countries": {"SLO": {"politics": {"political_power": 350}}},
                 "states": {"70": {"owner": "SLO"}}, "public_subjects": []}
        self.assertTrue(saved_effect(PROMOTE, args, saved, "SLO", date)["verified"])
        saved["states"]["70"]["owner"] = "GER"
        self.assertFalse(saved_effect(PROMOTE, args, saved, "SLO", date)["verified"])

    def test_player_scope_is_separate_and_requires_the_loaded_feature(self):
        scope = validate_scope({"GER": {"release": ["LUX"]}, "SLO": {"overlord": "GER"}}, ["GER", "SLO"])
        validate_proposal_scope(RELEASE, RELEASE_ARGS, None, scope["GER"])
        with self.assertRaisesRegex(ValueError, "configured target"):
            validate_proposal_scope(RELEASE, RELEASE_ARGS, ["LUX"], None)
        with self.assertRaisesRegex(ValueError, "different overlord"):
            validate_scope({"SLO": {"overlord": "SLO"}}, ["SLO"])
        with self.assertRaisesRegex(RuntimeError, "ReleaseOptions"):
            capture("GER", GER, {"release": ["LUX"]}, {}, capabilities={})


if __name__ == "__main__":
    unittest.main()
