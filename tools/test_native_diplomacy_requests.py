import unittest

from native_diplomacy_requests import (OPERATION, OPERATION_V2, OPERATION_V3, OPERATION_V4, OPERATION_V5, country_identity, read_outgoing, inbox, post_access, post_reply,
                                       probe_access, probe_reply, read_access, status)


class FakeGame:
    def __init__(self):
        self.calls = []

    def call(self, operation, payload, *, request_id):
        self.calls.append((operation, payload, request_id))
        return {"ok": True, "ready": False, "abi_ready": True}


class NativeDiplomacyRequestClientTests(unittest.TestCase):
    def test_status_and_send_read_commands_use_the_new_explicit_operation(self):
        game = FakeGame()
        self.assertTrue(status(game, request_id="status-1")["ok"])
        probe_access(game, 60793795, "ITA", "GER", request_id="probe-1")
        post_access(game, 60793795, "ITA", "GER", request_id="send-1")
        inbox(game, 60793795, "GER", request_id="inbox-1")
        read_access(game, 60793795, "ITA", "GER", request_id="relation-1")
        self.assertEqual([call[0] for call in game.calls], [OPERATION] * 5)
        self.assertEqual(game.calls[1], (OPERATION, "probe_access 60793795 ITA GER", "probe-1"))
        self.assertEqual(game.calls[2], (OPERATION, "post_access 60793795 ITA GER", "send-1"))
        self.assertEqual(game.calls[3], (OPERATION, "inbox 60793795 GER", "inbox-1"))
        self.assertEqual(game.calls[4], (OPERATION, "read_access 60793795 ITA GER", "relation-1"))

        status(game, request_id="v2-status", operation=OPERATION_V2)
        self.assertEqual(game.calls[-1], (OPERATION_V2, "status", "v2-status"))

    def test_reply_binds_wrapper_and_action_instance(self):
        game = FakeGame()
        probe_reply(game, 60793795, "GER", "0x1000", 16, "0x2000", "accept", request_id="reply-probe")
        post_reply(game, 60793795, "GER", 0x1000, 16, 0x2000, "reject", request_id="reply-post")
        self.assertEqual(game.calls[0], (
            OPERATION,
            "probe_reply 60793795 GER 0x1000 16 0x2000 ask_military_access accept",
            "reply-probe",
        ))
        self.assertEqual(game.calls[1], (
            OPERATION,
            "post_reply 60793795 GER 0x1000 16 0x2000 ask_military_access reject",
            "reply-post",
        ))

    def test_v3_is_explicit_and_keeps_exact_request_identity(self):
        game = FakeGame()
        probe_reply(game, 60793796, "ITA", "0x1000", 20, "0x2000", "accept",
                    request_id="v3-probe", operation=OPERATION_V3)
        read_access(game, 60793796, "SWI", "ITA", request_id="v3-read", operation=OPERATION_V3)
        self.assertEqual(game.calls, [
            (OPERATION_V3, "probe_reply 60793796 ITA 0x1000 20 0x2000 ask_military_access accept", "v3-probe"),
            (OPERATION_V3, "read_access 60793796 SWI ITA", "v3-read"),
        ])

    def test_v4_sender_result_is_explicit_and_legacy_defaults_stay_unchanged(self):
        game = FakeGame()
        status(game, operation=OPERATION_V4, request_id="v4-status")
        read_outgoing(game, 60793796, "SWI", "ITA", request_id="v4-outgoing", operation=OPERATION_V4)
        self.assertEqual(game.calls, [
            (OPERATION_V4, "status", "v4-status"),
            (OPERATION_V4, "read_outgoing 60793796 SWI ITA", "v4-outgoing"),
        ])
        with self.assertRaises(ValueError):
            read_outgoing(game, 60793796, "SWI", "ITA", operation=OPERATION_V3)
        self.assertEqual(len(game.calls), 2)

    def test_v5_identity_and_sender_read_defaults_use_repaired_operation(self):
        game = FakeGame()
        country_identity(game, 60793797, "SWE", request_id="identity")
        read_outgoing(game, 60793797, "SWE", "ITA", request_id="sender")
        self.assertEqual(game.calls, [
            (OPERATION_V5, "country_identity 60793797 SWE", "identity"),
            (OPERATION_V5, "read_outgoing 60793797 SWE ITA", "sender"),
        ])

    def test_input_errors_stop_before_rpc(self):
        game = FakeGame()
        invalid = [
            lambda: post_access(game, True, "ITA", "GER", request_id="x"),
            lambda: post_access(game, 1 << 31, "ITA", "GER", request_id="x"),
            lambda: post_access(game, 60793795, "ita", "GER", request_id="x"),
            lambda: post_access(game, 60793795, "ITA", "GER", request_id=""),
            lambda: probe_reply(game, 60793795, "GER", 0, 16, 0x2000, "accept"),
            lambda: probe_reply(game, 60793795, "GER", 1 << 64, 16, 0x2000, "accept"),
            lambda: probe_reply(game, 60793795, "GER", 0x1000, True, 0x2000, "accept"),
            lambda: probe_reply(game, 60793795, "GER", 0x1000, 16, 0x2000, []),
            lambda: post_reply(game, 60793795, "GER", 0x1000, 16, 0x2000, "accept", request_id=""),
            lambda: status(game, operation=[]),
        ]
        for invoke in invalid:
            with self.subTest(invoke=invoke), self.assertRaises(ValueError):
                invoke()
        self.assertEqual(game.calls, [])


if __name__ == "__main__":
    unittest.main()
