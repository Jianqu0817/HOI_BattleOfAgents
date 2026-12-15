from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest

from native_capture import BUILD, GAME_SHA256
from native_frontend import EXIT_OPERATION, NativeFrontend, OPERATION
from native_rpc import NativeRpcError
from show_context import native_date_hours


DATE = "1939.12.21.3"
RAW = native_date_hours(DATE)
FILENAME = "local.hoi4"
EXPECTED = {"filename": FILENAME, "date_raw": RAW, "country_index": 2}
BOOKMARK = "BLITZKRIEG_NAME"
NEW = {"bookmark": BOOKMARK, "date_raw": RAW, "country_index": 2}
CUSTOM_KEY = "RULE_ALLOW_MILITARY_ACCESS"
CUSTOM_FREE = "RULE_OPTION_FREE"
CUSTOM_TARGET = "RULE_OPTION_SAME_IDEOLOGY"


def binary_header(tag="ENG", date=RAW):
    def pair(key, value_type):
        return struct.pack("<HHH", key, 1, value_type)
    return (b"HOI4bin" + pair(0x2A35, 0x000F) + b"\x03\x00" + tag.encode("ascii")
            + pair(0x2E3E, 0x0017) + b"\x04\x00test" + pair(0x284A, 0x000C) + struct.pack("<i", date))


class Game:
    pid = 123
    creation_time = 789

    def __init__(self, userdir):
        self.userdir = str(userdir)
        self.scene = "main"
        self.mode = "frontend"
        self.loaded = EXPECTED.copy()
        self.loaded_tag = "ENG"
        self.save_binary = False
        self.rows = [EXPECTED.copy()]
        self.actual = {"tag": "ENG", "date_raw": RAW, "country_index": 2,
                       "played_index": 2, "paused": True}
        self.posts = []
        self.fail_post = None
        self.reads = []
        self.callsave = []
        self.exit_ready = True
        self.new = None
        self.rules = {"historical_ai": True, "difficulty": 2}
        self.applied_rules = None
        self.custom_selection = CUSTOM_FREE
        self.map_choice = {"tag": "ENG", "country_index": 2, "province_id": 6103}

    def save(self, basename, *, request_id):
        self.callsave.append(request_id)
        path = Path(self.userdir) / "save games" / (basename + ".hoi4")
        if self.save_binary:
            path.write_bytes(binary_header())
        else:
            path.write_text(f'HOI4txt\nplayer="ENG"\ndate="{DATE}"\n')
        return {"ok": True, "basename": basename}

    def status(self, *, request_id):
        self.reads.append(request_id)
        return {"synthetic": False, "build": BUILD, "sha256": GAME_SHA256,
                "dispatch_source": self.mode}

    def country_status(self, tag, *, request_id):
        assert tag == "ENG"
        self.reads.append(request_id)
        return {"state": self.actual.copy()}

    def call(self, op, payload, *, request_id, allow_pending_replay=True):
        if op == EXIT_OPERATION:
            if payload == "status":
                return {"ready": self.exit_ready, "return_to_menu": True,
                        "date_raw": RAW, "country_index": 2}
            assert payload == f"leave {RAW} 2" and not allow_pending_replay and len(self.callsave) == 1
            self.posts.append((request_id, payload))
            if payload == self.fail_post:
                raise NativeRpcError("lost acknowledgement", request_id=request_id, outcome="unknown")
            self.scene, self.mode = "main", "frontend"
            return {"submitted": True}
        assert op == OPERATION
        if payload == "status":
            self.reads.append(request_id)
            return {"operation": OPERATION, "userdir": self.userdir, "scene": self.scene,
                    "loaded_setup": self.loaded.copy() if self.scene == "setup" and self.new is None else None,
                    "new_setup": self.new.copy() if self.scene in ("country_picker", "setup") and self.new else None}
        if payload == "bookmarks":
            return {"bookmarks": [{"key": BOOKMARK, "date_raw": RAW}]}
        if payload == "countries":
            return {"countries": [{"tag": "ENG", "country_index": 2}]}
        if payload == f"map-country ENG {RAW}":
            return self.map_choice
        if payload in ("setup-rules", "gameplay-rules"):
            return {"rules": self.rules.copy() if payload == "setup-rules" else
                    (self.applied_rules or self.rules).copy()}
        if payload == "custom-rules " + CUSTOM_KEY:
            return {"rules": [{"key": CUSTOM_KEY, "current": self.custom_selection,
                               "options": [CUSTOM_FREE, CUSTOM_TARGET]}]}
        if payload == "loaded-save-identity":
            return {**self.loaded, "tag": self.loaded_tag}
        if payload == "local-saves":
            self.reads.append(request_id)
            return {"saves": self.rows}
        assert not allow_pending_replay
        self.posts.append((request_id, payload))
        if payload == self.fail_post:
            raise NativeRpcError("lost acknowledgement", request_id=request_id, outcome="unknown")
        if payload == "open-singleplayer" and self.scene == "main":
            self.scene = "singleplayer"
        elif payload == "open-load" and self.scene == "singleplayer":
            self.scene = "load_browser"
        elif payload == "open-new" and self.scene == "singleplayer":
            self.scene = "scenario"
        elif payload == f"select-bookmark {BOOKMARK} {RAW}" and self.scene == "scenario":
            self.scene, self.new = "country_picker", {**NEW, "country_index": 0}
        elif payload == f"select-country ENG {RAW}" and self.scene == "country_picker":
            self.scene, self.new = "setup", NEW.copy()
        elif payload == f"open-country-map {RAW}" and self.scene == "country_picker":
            self.scene = "setup"
        elif payload == f"select-map-country ENG {RAW} 2 6103" and self.scene == "setup":
            self.new = NEW.copy()
        elif payload.startswith("set-setup-rule ") and self.scene == "setup":
            _, key, old, target, date, country = payload.split()
            assert (int(date), int(country)) == (RAW, 2)
            assert int(self.rules[key]) == int(old) != int(target)
            self.rules[key] = bool(int(target)) if key == "historical_ai" else int(target)
        elif payload.startswith("set-custom-rule ") and self.scene == "setup":
            _, key, old, target, date, country = payload.split()
            assert key == CUSTOM_KEY and (int(date), int(country)) == (RAW, 2)
            assert self.custom_selection == old and target == CUSTOM_TARGET
            self.custom_selection = target
        elif payload == f"start-new {BOOKMARK} {RAW} 2" and self.scene == "setup":
            self.mode = "gameplay"
        elif payload == "load-local " + FILENAME and self.scene == "load_browser":
            self.scene = "setup"
        elif payload in (f"start-loaded {FILENAME} {RAW} 2",
                         f"start-loaded-as ENG {FILENAME} {RAW} 2") and self.scene == "setup":
            self.mode = "gameplay"
        else:
            raise AssertionError(payload)
        return {"submitted": True}


class NativeFrontendTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.userdir = self.root / "runs" / "private"
        self.saves = self.userdir / "save games"
        self.saves.mkdir(parents=True)
        (self.saves / FILENAME).write_text(f'HOI4txt\nplayer="ENG"\ndate="{DATE}"\n')
        self.game = Game(self.userdir)
        self.game.journal = self.root / "journal"
        self.api = NativeFrontend(self.game, self.userdir, self.game.creation_time, workspace=self.root)

    def load(self, filename=FILENAME, tag="ENG", date=DATE):
        return self.api.load_and_start(filename, tag, date, request_id="acceptance", timeout=0)

    def test_exact_save_goes_through_normal_menu_and_verified_gameplay(self):
        data = self.load()
        self.assertTrue(data["effect_verified"])
        self.assertEqual(data["loaded_setup"], EXPECTED)
        self.assertEqual([p for _, p in self.game.posts],
                         ["open-singleplayer", "open-load", f"load-local {FILENAME}",
                          f"start-loaded {FILENAME} {RAW} 2"])
        self.assertEqual(len({q for q, _ in self.game.posts}), 4)
        self.assertIn("acceptance.verify.country", self.game.reads)

    def test_binary_requires_native_player_identity_before_guarded_start(self):
        (self.saves / FILENAME).write_bytes(binary_header())
        result = self.api.load_and_start(FILENAME, "ENG", DATE, request_id="binary", timeout=0,
                                         save_format="binary")
        self.assertTrue(result["effect_verified"])
        self.assertEqual(self.game.posts[-1][1], f"start-loaded-as ENG {FILENAME} {RAW} 2")

    def test_binary_with_wrong_player_is_not_started(self):
        (self.saves / FILENAME).write_bytes(binary_header())
        self.game.loaded_tag = "GER"
        with self.assertRaisesRegex(RuntimeError, "binary save player or checkpoint"):
            self.api.load_and_start(FILENAME, "ENG", DATE, request_id="binary", timeout=0,
                                    save_format="binary")
        self.assertEqual(self.game.posts[-1][1], "load-local " + FILENAME)

    def test_binary_rejects_text_or_mislabeled_zip_without_opening_menu(self):
        for data in (b"HOI4txt\n", b"PK\x03\x04"):
            with self.subTest(data=data):
                (self.saves / FILENAME).write_bytes(data)
                with self.assertRaisesRegex(ValueError, "normal local HOI4 binary"):
                    self.api.load_and_start(FILENAME, "ENG", DATE, request_id="binary", timeout=0,
                                            save_format="binary")
        self.assertEqual((self.game.reads, self.game.posts), ([], []))

    def test_binary_file_wrong_date_player_or_truncation_cannot_open_menu(self):
        for data in (binary_header("GER"), binary_header(date=RAW+1), binary_header()[:-2]):
            with self.subTest(data=data):
                (self.saves / FILENAME).write_bytes(data)
                with self.assertRaises(ValueError):
                    self.api.load_and_start(FILENAME, "ENG", DATE, request_id="binary", timeout=0,
                                            save_format="binary")
        self.assertEqual((self.game.reads, self.game.posts), ([], []))

    def test_binary_save_and_exit_checks_written_checkpoint(self):
        self.game.mode, self.game.scene = "gameplay", "unavailable"
        self.game.save_binary = True
        reply = self.api.save_and_exit("ENG", DATE, request_id="return-bin", timeout=0, save_format="binary")
        self.assertTrue(reply["effect_verified"])
        self.assertEqual(reply["checkpoint"]["expected_binary"], {"tag": "ENG", "date_raw": RAW})
        self.assertEqual(self.game.posts, [("return-bin.leave", f"leave {RAW} 2")])

    def test_binary_save_and_exit_leaves_game_when_writer_is_text(self):
        self.game.mode, self.game.scene = "gameplay", "unavailable"
        with self.assertRaisesRegex(ValueError, "normal local HOI4 binary"):
            self.api.save_and_exit("ENG", DATE, request_id="return-bin", timeout=0, save_format="binary")
        self.assertEqual(len(self.game.callsave), 1)
        self.assertEqual(self.game.posts, [])

    def test_new_game_selects_bookmark_country_and_both_rules_before_start(self):
        reply = self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0,
                                       historical_ai=False, difficulty="veteran")
        self.assertEqual(reply["new_setup"], NEW)
        self.assertEqual(reply["rules"]["gameplay"], {"historical_ai": False, "difficulty": 3})
        self.assertEqual([p for _, p in self.game.posts][-3:], [
            f"set-setup-rule historical_ai 1 0 {RAW} 2",
            f"set-setup-rule difficulty 2 3 {RAW} 2",
            f"start-new {BOOKMARK} {RAW} 2",
        ])

    def test_continue_bookmark_does_not_reopen_or_reselect_it(self):
        self.game.scene, self.game.new = "country_picker", {**NEW, "country_index": 0}
        reply = self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0, from_picker=True)
        self.assertTrue(reply["bookmark"]["already_selected"])
        self.assertEqual([p for _, p in self.game.posts],
                         [f"select-country ENG {RAW}", f"start-new {BOOKMARK} {RAW} 2"])

    def test_select_exact_map_candidate_through_other_countries(self):
        reply = self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0, map_country=True)
        self.assertEqual(reply["new_setup"], NEW)
        self.assertTrue(reply["effect_verified"])
        self.assertEqual([p for _, p in self.game.posts][-3:], [
            f"open-country-map {RAW}", f"select-map-country ENG {RAW} 2 6103", f"start-new {BOOKMARK} {RAW} 2",
        ])

    def test_continue_from_unassigned_map_without_reopening(self):
        self.game.scene, self.game.new = "setup", {**NEW, "country_index": 0}
        self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0,
                               from_picker=True, map_country=True)
        self.assertEqual([p for _, p in self.game.posts],
                         [f"select-map-country ENG {RAW} 2 6103", f"start-new {BOOKMARK} {RAW} 2"])

    def test_wrong_map_candidate_cannot_open_or_start(self):
        self.game.scene, self.game.new = "country_picker", {**NEW, "country_index": 0}
        self.game.map_choice = {**self.game.map_choice, "tag": "NEP"}
        with self.assertRaisesRegex(RuntimeError, "exact country and land province"):
            self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0,
                                   from_picker=True, map_country=True)
        self.assertEqual(self.game.posts, [])

    def test_custom_rule_requires_exact_native_option_and_applies_to_gameplay(self):
        reply = self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0,
                                       custom_rules={CUSTOM_KEY: CUSTOM_TARGET})
        self.assertEqual(reply["custom_rules"][CUSTOM_KEY]["gameplay"], CUSTOM_TARGET)
        self.assertEqual([p for _, p in self.game.posts][-2:], [
            f"set-custom-rule {CUSTOM_KEY} {CUSTOM_FREE} {CUSTOM_TARGET} {RAW} 2",
            f"start-new {BOOKMARK} {RAW} 2",
        ])

    def test_unoffered_custom_option_does_not_start_game(self):
        with self.assertRaisesRegex(RuntimeError, "not offered"):
            self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0,
                                   custom_rules={CUSTOM_KEY: "UNKNOWN_OPTION"})
        self.assertEqual(self.game.posts[-1][1], f"select-country ENG {RAW}")

    def test_new_game_leaves_unspecified_rules_alone(self):
        reply = self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0)
        self.assertIsNone(reply["rules"])
        self.assertTrue(reply["effect_verified"])
        self.assertFalse(any(p.startswith("set-setup-rule") for _, p in self.game.posts))

    def test_applied_rules_must_match_actual_gameplay(self):
        self.game.applied_rules = self.game.rules.copy()
        with self.assertRaisesRegex(RuntimeError, "actual gameplay rules"):
            self.api.new_and_start(BOOKMARK, "ENG", DATE, request_id="fresh", timeout=0,
                                   historical_ai=False, difficulty="veteran")
        self.assertEqual(self.game.posts[-1][1], f"start-new {BOOKMARK} {RAW} 2")

    def test_wrong_lifetime_or_userdir_cannot_open_menu(self):
        with self.assertRaisesRegex(ValueError, "creation time"):
            NativeFrontend(self.game, self.userdir, 999, workspace=self.root)
        self.game.userdir = str(self.root)
        with self.assertRaisesRegex(RuntimeError, "active game userdir"):
            self.load()
        self.assertEqual(self.game.posts, [])

    def test_text_header_target_and_relative_escape_rejected_before_dispatch(self):
        for name, tag, date in [(FILENAME, "GER", DATE), (FILENAME, "ENG", "1939.12.21.4"),
                                ("../local.hoi4", "ENG", DATE)]:
            with self.subTest(name=name, tag=tag, date=date), self.assertRaises(ValueError):
                self.load(name, tag, date)
        self.assertEqual(self.game.posts, [])
        self.assertEqual(self.game.reads, [])

    def test_unlisted_native_candidate_is_not_submitted(self):
        self.game.rows = []
        with self.assertRaisesRegex(RuntimeError, "not present"):
            self.load()
        self.assertEqual([p for _, p in self.game.posts], ["open-singleplayer", "open-load"])

    def test_wrong_loaded_checkpoint_never_starts(self):
        self.game.loaded["date_raw"] += 1
        with self.assertRaisesRegex(RuntimeError, "no start submitted"):
            self.load()
        self.assertEqual(len(self.game.posts), 3)

    def test_pending_selection_preserves_request_and_is_not_reposted(self):
        self.game.fail_post = "load-local " + FILENAME
        with self.assertRaises(NativeRpcError) as err:
            self.load()
        self.assertEqual(err.exception.request_id, "acceptance.select")
        with self.assertRaisesRegex(RuntimeError, "inspect existing receipts"):
            self.load()
        self.assertEqual(len(self.game.posts), 3)

    def test_verified_private_save_precedes_exit_and_frontend_readback(self):
        self.game.mode, self.game.scene = "gameplay", "unavailable"
        reply = self.api.save_and_exit("ENG", DATE, request_id="return", timeout=0)
        self.assertTrue(reply["effect_verified"])
        self.assertEqual(reply["scene"], "main")
        self.assertEqual(Path(reply["checkpoint"]["path"]).parent, self.saves.resolve())
        self.assertEqual(self.game.posts, [("return.leave", f"leave {RAW} 2")])

    def test_transition_polls_again_only_after_cancelled_read(self):
        calls = []
        def observe(attempt):
            calls.append(attempt)
            if not attempt:
                raise RuntimeError('{"kind":"not_dispatched"}')
            return "main"
        self.assertEqual(self.api._wait(observe, lambda scene: scene == "main",
                                       timeout=1, error="no main menu"), "main")
        self.assertEqual(calls, [0, 1])
        with self.assertRaisesRegex(RuntimeError, "identity changed"):
            self.api._wait(lambda _: self.fail_read(), bool, timeout=1, error="no menu")

    def test_cancelled_poll_preserves_the_transition_timeout_reason(self):
        def cancelled(_attempt):
            raise RuntimeError('{"kind":"not_dispatched"}')
        with self.assertRaisesRegex(RuntimeError, "original start was not observed"):
            self.api._wait(cancelled, bool, timeout=0, error="original start was not observed")

    @staticmethod
    def fail_read():
        raise RuntimeError("identity changed")

    def test_exit_rejects_unavailable_game_and_does_not_save(self):
        self.game.mode, self.game.scene = "gameplay", "unavailable"
        self.game.exit_ready = False
        with self.assertRaisesRegex(RuntimeError, "not ready"):
            self.api.save_and_exit("ENG", DATE, request_id="return", timeout=0)
        self.assertEqual((self.game.callsave, self.game.posts), ([], []))

    def test_lost_exit_reply_keeps_original_request(self):
        self.game.mode, self.game.scene = "gameplay", "unavailable"
        self.game.fail_post = f"leave {RAW} 2"
        with self.assertRaises(NativeRpcError) as err:
            self.api.save_and_exit("ENG", DATE, request_id="return", timeout=0)
        self.assertEqual(err.exception.request_id, "return.leave")
        self.assertEqual(len(self.game.callsave), 1)
        self.assertEqual(len(self.game.posts), 1)

    def test_start_ack_is_not_paused_gameplay(self):
        self.game.actual["paused"] = False
        with self.assertRaisesRegex(RuntimeError, "actual gameplay"):
            self.load()
        self.assertEqual(len(self.game.posts), 4)


if __name__ == "__main__":
    unittest.main()
