"""Ownership layout and capture recovery tests without a running game."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from native_capture import (BUILD, GAME_SHA256, SUPPORTED_BUILDS, _save_date, capture,
                            read_world, read_trajectories, read_campaign_world, supported_game_layout)


class Memory:
    def __init__(self, _pid=123):
        self.bytes = {}

    def put(self, address, fmt, *values):
        for offset, byte in enumerate(struct.pack("<" + fmt, *values)):
            self.bytes[address + offset] = byte

    def read(self, address, size):
        return bytes(self.bytes.get(address + offset, 0) for offset in range(size))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


class FakeGame:
    pid, creation_time = 123, 7

    def __init__(self):
        self.current, self.fail = "AUS", None
        self.switches = []

    def status(self, **_):
        return {"synthetic": False, "build": BUILD, "sha256": GAME_SHA256,
                "image_base": "0x10000000"}

    def country_status(self, tag, **_):
        return {"state": {"tag": tag, "country_index": {"AUS": 1, "ITA": 2}[tag],
                           "played_index": {"AUS": 1, "ITA": 2}[self.current],
                           "paused": True, "ai_enabled": False,
                           "date_raw": 60762795, "date": "1936-05-24T03:00:00"}}

    def control(self, expected, target, **_):
        assert self.current == expected
        self.current = target
        self.switches.append((expected, target))
        return {"ok": True}

    def units(self, tag, **_):
        return {"country": tag, "units": []}

    air = units

    def navy(self, tag, **_):
        if self.fail == tag:
            raise RuntimeError("injected read failure")
        return self.units(tag)

    def war_goals(self, tag, **_):
        return {"country": tag, "goals": []}

    def war_status(self, tag, other, **_):
        return {"at_war": True, "actor_index": {"AUS": 1, "ITA": 2}[tag],
                "recipient_index": {"AUS": 1, "ITA": 2}[other], "goals": []}


class NativeCaptureTests(unittest.TestCase):
    def test_only_exact_supported_build_and_hash_pairs_are_accepted(self):
        newer = "6aec984b_35ea878"
        for build in (BUILD, newer):
            self.assertTrue(supported_game_layout({"build": build, "sha256": SUPPORTED_BUILDS[build], "synthetic": False}))
        self.assertFalse(supported_game_layout({"build": newer, "sha256": GAME_SHA256, "synthetic": False}))
        self.assertFalse(supported_game_layout({"build": newer, "sha256": SUPPORTED_BUILDS[newer], "synthetic": True}))
        self.assertFalse(supported_game_layout({"build": "other", "sha256": GAME_SHA256, "synthetic": False}))

    def test_public_observer_labels_do_not_control_or_disable_vanilla_country(self):
        game = FakeGame()
        controls = {tag: game.country_status(tag)['state'] for tag in ('AUS', 'ITA')}
        observer = dict(controls['ITA'], tag='FRA', country_index=44, ai_enabled=True)
        original = game.country_status
        game.country_status = lambda tag, **kw: {'state': observer} if tag == 'FRA' else original(tag, **kw)
        world = {'source': {}, 'public_wars': []}
        wars = [{'first': 'AUS', 'second': 'FRA'}]
        with patch('native_capture.read_world', return_value=world) as read, \
                patch('native_capture.read_trajectories', return_value={'public_wars': wars}) as relations:
            result = read_campaign_world(game, game.status(), controls, ['FRA'])
        self.assertEqual(set(read.call_args.args[2]), {'AUS', 'ITA', 'FRA'})
        self.assertTrue(read.call_args.args[2]['FRA']['ai_enabled'])
        self.assertEqual(relations.call_args.args[3], [{'tag': 'AUS', 'actions': []}, {'tag': 'ITA', 'actions': []}])
        self.assertEqual(result['public_wars'], wars)
        self.assertEqual(game.switches, [])

    def setUp(self):
        self.game = FakeGame()
        self.memory = memory = Memory()
        base, state, idler, table = 0x10000000, 0x20000000, 0x21000000, 0x22000000
        memory.put(base + 0x33DD6B0, "Q", state)
        memory.put(base + 0x33DDB10, "Q", idler)
        memory.put(state + 0x468, "i", 60762795)
        memory.put(idler + 0x6C1, "B", 1)
        memory.put(state + 0x310, "Qii", table, 3, 3)
        memory.put(table, "QQQ", 0, 0x23000000, 0x24000000)
        for index, country, data in ((1, 0x23000000, 0x25000000), (2, 0x24000000, 0x26000000)):
            memory.put(country, "Qi", base + 0x2864730, index)
            memory.put(country + 0x460, "Qii", data, 1, 1)
            memory.put(data, "Q", 0x27000000)
        # An occupied state may appear in another country's state list; its own
        # owner/controller fields are authoritative, and shared pointers dedupe.
        memory.put(0x27000000, "Q", base + 0x29B4D58)
        memory.put(0x27000018, "Qii", 0x28000000, 1, 1)
        memory.put(0x27000058, "i", 153)
        memory.put(0x270000C8, "ii", 1, 2)
        memory.put(0x28000000, "Q", 0x29000000)
        memory.put(0x29000000, "Q", base + 0x29EE358)
        memory.put(0x290000A4, "i", 673)
        memory.put(0x290000C0, "Q", 0x27000000)
        # Province controller 0 is inside the country table but unwitnessed, so
        # it keeps an IDX_ label; out-of-table values are rejected in read_world.
        memory.put(0x29000188, "i", 0)
        identity = patch("native_capture.process_creation_time", return_value=7)
        identity.start()
        self.addCleanup(identity.stop)
        from native_events import unavailable
        events = patch("native_events.read_pending", return_value=unavailable("fake capture"))
        events.start()
        self.addCleanup(events.stop)

    def test_read_trajectories_resolves_owned_units_without_player_switch(self):
        memory, country, array, army, path = self.memory, 0x23000000, 0x30000000, 0x31000000, 0x32000000
        memory.put(country + 0x290, "Qii", array, 1, 1)
        memory.put(array, "Q", army)
        memory.put(army, "Q", 0x10000000 + 0x29D6D98)
        memory.put(army + 0x18, "Q", (7 << 32) | 51)
        memory.put(army + 0x1F0, "Q", 0x29000000)
        memory.put(army + 0x200, "Qii", path, 1, 1)
        memory.put(path, "i", 9398)
        memory.put(country + 0xF88, "Q", 0x33000000)
        memory.put(0x33000000, "Q", 0x10000000 + 0x29DE5E8)
        controls = {tag: self.game.country_status(tag)["state"] for tag in ("AUS", "ITA")}
        plans = [{"tag": "AUS", "actions": [{"id": "move7", "kind": "division.move", "unit_id": 7},
                                                {"id": "missing", "kind": "division.move", "unit_id": 8}]}]
        result = read_trajectories(self.game, self.game.status(), controls, plans, reader_factory=lambda _: memory)
        self.assertEqual(result["actions"]["move7"]["observed"]["path"], [9398])
        self.assertEqual(result["actions"]["move7"]["observed"]["province"], 673)
        self.assertFalse(result["actions"]["missing"]["available"])
        self.assertEqual(self.game.switches, [])

    def world(self):
        return read_world(self.game, self.game.status(),
                          {tag: self.game.country_status(tag)["state"] for tag in ("AUS", "ITA")},
                          reader_factory=lambda _: self.memory)

    def test_occupied_state_owner_province_count_and_unknown_controller(self):
        state = self.world()
        self.assertEqual(state["states"], {"153": {"owner": "AUS", "controller": "ITA"}})
        self.assertEqual(state["provinces"], {"673": {"controller": "IDX_0"}})
        self.assertEqual(state["public_wars"], [])

    def test_new_peace_government_uses_tag_alias_without_disclosing_other_country_names(self):
        memory = self.memory
        memory.put(0x20000310, "Qii", 0x22000000, 4, 4)
        memory.put(0x22000018, "Q", 0x2a000000)
        memory.put(0x2a000000, "Qi", 0x10000000 + 0x2864730, 4)
        memory.put(0x2a000460, "Qii", 0, 0, 0)
        memory.put(0x20000358, "Qii", 0x2b000000, 5, 5)
        for index, tag in enumerate((b"", b"AUS", b"ITA", b"D02", b"D02")):
            memory.put(0x2b000000 + 32 * index, "16sQQ", tag, len(tag), 15)
        memory.put(0x270000C8, "ii", 3, 3)
        self.assertEqual(self.world()["states"]["153"], {"owner": "IDX_3", "controller": "IDX_3"})
        controls = {tag: self.game.country_status(tag)["state"] for tag in ("AUS", "ITA")}
        def settlement():
            return read_world(self.game, self.game.status(), controls,
                              reader_factory=lambda _: memory, dynamic_owners=["D02"])
        self.assertEqual(settlement()["states"]["153"], {"owner": "D02", "controller": "D02"})
        memory.put(0x2b000080, "16sQQ", b"D03", 3, 15)
        with self.assertRaisesRegex(RuntimeError, "country table identity mismatch"):
            settlement()

    def test_out_of_range_province_controller_rejected(self):
        # Corrupt controller values must fail loudly, never become IDX_<negative>
        # labels in world.json; the state layer applies the same range rule.
        for bad in (-1, 44):  # both outside the 3-entry country table built in setUp
            with self.subTest(bad=bad):
                self.memory.put(0x29000188, "i", bad)
                with self.assertRaisesRegex(RuntimeError, "province controller index mismatch"):
                    self.world()

    def test_bad_array_count_rejected_before_pointer_reads(self):
        self.memory.put(0x27000024, "i", 20001)
        with self.assertRaisesRegex(RuntimeError, "invalid native array"):
            self.world()

    def test_unpaused_world_rejected(self):
        self.memory.put(0x210006C1, "B", 0)
        with self.assertRaisesRegex(RuntimeError, "world changed or unpaused"):
            self.world()

    def test_clock_change_during_world_read_discards_snapshot(self):
        original = self.memory.read
        date_reads = 0

        def advancing(address, size):
            nonlocal date_reads
            if address == 0x20000468:
                date_reads += 1
                if date_reads == 2:
                    return struct.pack("<i", 60762796)
            return original(address, size)

        with patch.object(self.memory, "read", side_effect=advancing):
            with self.assertRaisesRegex(RuntimeError, "world changed or unpaused"):
                self.world()

    def test_restarted_process_rejected(self):
        with patch("native_capture.process_creation_time", return_value=8):
            with self.assertRaisesRegex(RuntimeError, "restarted"):
                self.world()

    def test_wrong_build_rejected(self):
        status = self.game.status()
        status["sha256"] = "changed"
        with self.assertRaisesRegex(RuntimeError, "pinned native game build"):
            read_world(self.game, status, {})

    def test_capture_wars_and_manifest_and_original_player(self):
        world = self.world()
        with tempfile.TemporaryDirectory() as directory, patch("native_capture.read_world", return_value=world):
            result = capture(self.game, ["AUS", "ITA"], directory, "match", 1, map_context={})
            self.assertEqual(self.game.current, "AUS")
            self.assertEqual(self.game.switches, [("AUS", "ITA"), ("ITA", "AUS")])
            self.assertEqual(result["state"]["public_wars"], [{"first": "AUS", "second": "ITA"}])
            self.assertEqual(result["observations"]["AUS"]["army"]["wars"][0]["enemy"], "ITA")
            self.assertEqual(result["observations"]["AUS"]["date"], "1936.5.24.4")
            manifest = json.loads((Path(directory) / "capture.json").read_text())
            self.assertEqual(manifest["date_raw"], 60762795)
            self.assertIn("observations.json", manifest["files"])

    def test_capture_publishes_only_frozen_explicit_absent_war_pairs(self):
        for date_raw, expected in ((60762795, [["AUS", "ITA"]]), (60762794, [])):
            with self.subTest(date_raw=date_raw), tempfile.TemporaryDirectory() as directory, \
                    patch("native_capture.read_world", return_value=self.world()), \
                    patch.object(self.game, "war_status", return_value={
                        "at_war": False, "paused": True, "date_raw": date_raw, "shared_war_relation_count": 0}):
                captured = capture(self.game, ["AUS", "ITA"], directory, "match", 1, map_context={})
                self.assertEqual(captured["state"]["public_wars_confirmed_absent"], expected)

    def test_optional_army_capabilities_queries_once_and_publishes_raw_status(self):
        capabilities = {'operation': 'native_army_v1', 'ready': True,
                        'division_stop': True, 'division_replace': True}
        with tempfile.TemporaryDirectory() as directory, \
                patch('native_capture.read_world', return_value=self.world()), \
                patch.object(self.game, 'call', create=True, return_value=capabilities) as rpc:
            result = capture(self.game, ['AUS', 'ITA'], directory, 'match', 1,
                             map_context={}, native_army_orders=True)
        rpc.assert_called_once()
        self.assertEqual(rpc.call_args.args, ('native_army_v1', 'status'))
        self.assertTrue(rpc.call_args.kwargs['request_id'].endswith('.call'))
        for row in result['snapshots'].values():
            self.assertEqual(row['native_order_capabilities'], capabilities)

    def test_army_status_failure_stops_and_default_does_not_call(self):
        with tempfile.TemporaryDirectory() as directory, \
                patch('native_capture.read_world', return_value=self.world()), \
                patch.object(self.game, 'call', create=True, side_effect=RuntimeError('status unavailable')) as rpc:
            result = capture(self.game, ['AUS', 'ITA'], directory, 'match', 1, map_context={})
            rpc.assert_not_called()
            self.assertNotIn('native_order_capabilities', result['snapshots']['AUS'])
            with self.assertRaisesRegex(RuntimeError, 'status unavailable'):
                capture(self.game, ['AUS', 'ITA'], directory, 'match', 1,
                        map_context={}, native_army_orders=True)

    def test_read_failure_restores_original_player(self):
        self.game.fail = "ITA"
        with tempfile.TemporaryDirectory() as directory, patch("native_capture.read_world", return_value=self.world()):
            with self.assertRaisesRegex(RuntimeError, "injected read failure"):
                capture(self.game, ["AUS", "ITA"], directory, "match", 1, map_context={})
        self.assertEqual(self.game.current, "AUS")

    def test_save_date_retains_one_based_midnight_hour(self):
        self.assertEqual(_save_date({"date": "1936-05-24T00:00:00"}), "1936.5.24.1")
        self.assertEqual(_save_date({"date": "1936-05-24T23:00:00"}), "1936.5.24.24")




class MatchingMilitaryTests(unittest.TestCase):
    def snapshot(self):
        return {"ITA": {"date": "1939.11.15.14", "control": {"date_raw": 200},
                        "divisions": {"units": [{"unit_id": 1098, "province": 611, "path": [778]}]}}}

    def state(self):
        return {"date": "1939.11.15.14", "countries": {"ITA": {"units": {"division": [
            {"id": {"id": 1098}, "location": 611, "organisation": 12.4848, "strength": 206.1, "path": {"__items__": [778]},
             "army_current_supply_ratio": 35.7},
            {"id": {"id": 999}, "logical_country": "GER", "location": 611, "organisation": 100}]}}},
            "combat": {"land_combat": {"id": {"id": 3436}, "location": 778, "duration": 138,
                                       "attacker": {"unit": [{"id": 1098}, {"id": 999}]},
                                       "defender": {"unit": {"id": 888}}}}}

    def test_matching_save_is_own_only_and_preserves_raw_scale(self):
        from native_capture import read_matching_military
        with patch('parse_save.load_save', return_value=self.state()) as loader:
            result = read_matching_military('explicit.hoi4', self.snapshot())['ITA']
        self.assertEqual(loader.call_args.args[1], ['ITA'])
        self.assertEqual([row['id'] for row in result['divisions']], [1098])
        self.assertEqual(result['divisions'][0]['organisation'], 12.4848)
        self.assertEqual(result['divisions'][0]['strength_raw'], 206.1)
        self.assertIsNone(result['divisions'][0]['manpower'])
        self.assertEqual(result['active_battles'][0]['own_division_ids'], [1098])
        self.assertNotIn('defender', result['active_battles'][0])

    def test_same_date_old_order_is_not_projected_after_native_stop(self):
        from native_capture import read_matching_military
        snapshot = self.snapshot()
        snapshot['ITA']['divisions']['units'][0]['path'] = []
        with patch('parse_save.load_save', return_value=self.state()) as loader:
            result = read_matching_military('before_stop.hoi4', snapshot)['ITA']
        self.assertEqual(result['divisions'], [])
        self.assertEqual(result['unmatched_native_unit_ids'], [1098])
        self.assertEqual(result['active_battles'], [])
        self.assertEqual(loader.call_count, 1)

    def test_absent_save_and_missing_combat_are_unknown_not_zero(self):
        from native_capture import read_matching_military
        unknown = read_matching_military(None, self.snapshot())['ITA']
        self.assertIsNone(unknown['active_battles'])
        state = self.state(); del state['combat']
        with patch('parse_save.load_save', return_value=state):
            result = read_matching_military('explicit.hoi4', self.snapshot())['ITA']
        self.assertIsNone(result['active_battles'])
        self.assertFalse(result['combat_observation_available'])

    def test_date_and_unit_identity_mismatch_never_injected(self):
        from native_capture import read_matching_military
        state = self.state(); state['date'] = '1939.11.14.14'
        with patch('parse_save.load_save', return_value=state):
            with self.assertRaisesRegex(ValueError, 'date'):
                read_matching_military('stale.hoi4', self.snapshot())
        state = self.state(); state['countries']['ITA']['units']['division'][0]['location'] = 777
        with patch('parse_save.load_save', return_value=state):
            result = read_matching_military('explicit.hoi4', self.snapshot())['ITA']
        self.assertEqual(result['divisions'], [])
        self.assertEqual(result['active_battles'], [])
        self.assertEqual(result['unmatched_native_unit_ids'], [1098])


if __name__ == "__main__":
    unittest.main()
