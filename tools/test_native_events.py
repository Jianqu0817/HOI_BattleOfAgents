import unittest
from unittest.mock import patch

from native_capture import BUILD, GAME_SHA256
from native_events import (close_resolved_choice, inspect_no_window_choices,
                           inspect_registered_choices, no_window_choice_contract,
                           no_window_choice_status, probe_no_window_choice,
                           probe_registered_choice, read_pending, read_pending_with_record_scope,
                           registered_choice_contract, registered_choice_status, select_choice,
                           select_no_window_choice, select_registered_choice, unavailable)
from test_native_capture import Memory


class NativeEventsTests(unittest.TestCase):
    def test_unknown_provider_does_not_claim_empty_queue(self):
        result = unavailable()
        self.assertIsNone(result["pending"])
        self.assertFalse(result["capture_complete"])
        with self.assertRaises(NotImplementedError):
            select_choice("decision", 0)

    def test_registered_event_has_country_options_and_explicit_coverage(self):
        class Game:
            pid, creation_time = 123, 7
        memory = Memory()
        base, state, idler, manager = 0x10000000, 0x20000000, 0x21000000, 0x22000000
        array, window, event, options, option = 0x23000000, 0x24000000, 0x25000000, 0x26000000, 0x27000000
        memory.put(base + 0x33DD6B0, "Q", state)
        memory.put(base + 0x33DDB10, "Q", idler)
        memory.put(state + 0x468, "i", 60764595)
        memory.put(idler + 0x6C1, "B", 1)
        memory.put(idler + 0x4F8, "Q", manager)
        memory.put(manager, "Q", base + 0x29C7580)
        memory.put(manager + 0xD48, "Qii", array, 1, 1)
        memory.put(array, "Q", window + 0x28)
        memory.put(window, "Q", base + 0x2A20830)
        memory.put(window + 0x28, "Q", base + 0x2A20858)
        memory.put(window + 0x60, "i", 430)
        memory.put(window + 0x70, "i", 7)
        memory.put(window + 0x78, "Qi", base + 0x2852168, 11)
        memory.put(window + 0x68, "Q", event)
        memory.put(event, "QQ", base + 0x2A16008, 12345)
        records = 0x28000000
        memory.put(state + 0x560, "Qii", records, 1, 1)
        memory.put(records, "i", 430)
        memory.put(records + 8, "Q", event)
        memory.put(records + 0x18, "i", 7)
        memory.put(records + 0x28, "i", 60764601)
        memory.put(window + 0x13E0, "Qi", base + 0x27963D0, 60764601)
        for address, value in ((event + 0x20, b"test.1"), (event + 0x40, b"aux"), (option + 0x178, b"test.1.a")):
            memory.put(address, "16sQQ", value, len(value), 15)
        memory.put(event + 0x368, "Qii", options, 1, 1)
        memory.put(options, "Q", option)
        memory.put(option, "Q", base + 0x2A15F68)
        memory.put(option + 0x1F0, "i", 0)
        main = {"synthetic": False, "build": BUILD, "sha256": GAME_SHA256, "image_base": hex(base)}
        controls = {"AUS": {"paused": True, "date_raw": 60764595, "country_index": 11}}
        with patch("native_events.process_creation_time", return_value=7):
            result = read_pending(Game(), main, controls, reader_factory=lambda _: memory)
        self.assertFalse(result["capture_complete"])
        self.assertEqual(result["availability"], "partial")
        self.assertEqual(result["pending"][0]["country"], "AUS")
        self.assertEqual(result["pending"][0]["country_index"], 11)
        self.assertEqual(result["pending"][0]["pending_instance_id"], 430)
        self.assertEqual(result["pending"][0]["origin_country_index"], 7)
        self.assertEqual(result["pending"][0]["options"][0]["native_key"], "test.1.a")
        self.assertFalse(result["pending"][0]["options"][0]["actionable"])
        self.assertEqual(result["choice_api"]["availability"], "unavailable")
        self.assertIsNone(result["pending"][0]["title"])
        # Independently materialized CContainerWindow maps and CInstantTextBox
        # values are used only in a private query for the actual current owner.
        root, top, middle, title, description = (0x28100000, 0x28200000, 0x28300000,
                                                   0x28400000, 0x28500000)

        def put_child(container, offset, slots, name, child, child_type):
            memory.put(container, "Q", base + 0x2BBAE40)
            memory.put(container + offset + 0x20, "Q", slots)
            memory.put(container + offset + 0x2C, "iB", 31, 0)
            hashed = 0x811C9DC5
            for character in name.lower():
                hashed = ((hashed ^ character) * 0x1000193) & 0xFFFFFFFF
            entry = slots + (hashed & 31) * 0x30
            memory.put(entry + 4, "B", 1)
            memory.put(entry + 8, "16sQQQ", name, len(name), 15, child)
            memory.put(child, "Q", base + child_type)

        put_child(root, 0x1508, 0x28600000, b"top_Window", top, 0x2BBAE40)
        put_child(root, 0x1508, 0x28600000, b"midsection", middle, 0x2BBAE40)
        put_child(top, 0x1380, 0x28700000, b"Title", title, 0x2BBC3C8)
        put_child(middle, 0x1380, 0x28800000, b"Description", description, 0x2BBC3C8)
        description_text = "真实本国窗口正文已经由引擎展开"
        description_bytes = description_text.encode()
        memory.put(title + 0x110, "16sQQ", "本国新闻".encode(), 12, 15)
        memory.put(description + 0x110, "QQQQ", 0x28900000, 0, len(description_bytes), 63)
        memory.put(0x28900000, f"{len(description_bytes)}s", description_bytes)
        memory.put(window + 0x50, "Q", root)
        memory.put(window + 0x338, "B", 1)
        grid, entries, entry, option_row, button, caption = (0x29000000, 0x29100000, 0x29200000,
                                                              0x29300000, 0x29400000, 0x29500000)
        memory.put(window + 0x1400, "Q", grid)
        memory.put(grid, "Q", base + 0x2BBBD58)
        memory.put(grid + 0x1A0, "Qii", entries, 8, 1)
        memory.put(entries, "Q", entry)
        memory.put(entry, "Q", base + 0x2BBBA20)
        memory.put(entry + 0x10, "Q", option_row)
        memory.put(option_row + 0x1258, "Qii", 0x29600000, 8, 1)
        memory.put(0x29600000, "Q", button)
        memory.put(button, "QQ", base + 0x2BC1FE8, option)
        put_child(option_row, 0x1380, 0x29700000, b"Name", caption, 0x2BBC3C8)
        memory.put(caption + 0x110, "16sQQ", "同意".encode(), 6, 15)
        with patch("native_events.process_creation_time", return_value=7):
            memory.put(state + 0x520, "i", 11)
            own_display = read_pending(Game(), main, controls, reader_factory=lambda _: memory,
                                       include_display_text=True)["pending"][0]
            memory.put(state + 0x520, "i", 7)
            foreign_display = read_pending(Game(), main, controls, reader_factory=lambda _: memory,
                                           include_display_text=True)["pending"][0]
        self.assertEqual(own_display["title"], "本国新闻")
        self.assertEqual(own_display["description"], description_text)
        self.assertEqual(own_display["localization_source"], "native_visible_event_window")
        self.assertEqual(own_display["options"][0]["display_text"], "同意")
        self.assertIsNone(foreign_display["title"])
        self.assertIsNone(foreign_display["description"])
        self.assertNotIn("display_text", foreign_display["options"][0])
        with patch("native_events.process_creation_time", return_value=7):
            memory.put(state + 0x520, "i", 11)
            memory.put(button + 8, "Q", option + 0x10)
            wrong_option = read_pending(Game(), main, controls, reader_factory=lambda _: memory,
                                        include_display_text=True)["pending"][0]
        self.assertNotIn("display_text", wrong_option["options"][0])
        self.assertEqual(result["pending"][0]["deadline"],
                         {"kind": "stock_window_auto_selection_cutoff", "date_raw": 60764601,
                          "hours_remaining": 6, "reached": False, "witness": "pending_record_and_window"})
        with patch("native_events.process_creation_time", return_value=7):
            for now in (60764601, 60764602):
                with self.subTest(now=now):
                    memory.put(state + 0x468, "i", now)
                    controls["AUS"]["date_raw"] = now
                    pending = read_pending(Game(), main, controls, reader_factory=lambda _: memory)["pending"][0]
                    self.assertTrue(pending["decision_required"])
                    self.assertTrue(pending["deadline"]["reached"])
                    self.assertEqual(pending["deadline"]["hours_remaining"], 0)
                    with self.assertRaisesRegex(ValueError, "cutoff reached"):
                        select_registered_choice(Game(), pending, pending["options"][0], date_raw=now,
                                                 played_index=11, post=True, request_id="test")
            memory.put(window + 0x13E8, "i", 60764603)
            unpaired = read_pending(Game(), main, controls, reader_factory=lambda _: memory)
            self.assertEqual(unpaired["pending"][0]["deadline"], "unknown")
        # Native selection can resolve the record before the window closes.
        memory.put(state + 0x56C, "i", 0)
        with patch("native_events.process_creation_time", return_value=7):
            resolved = read_pending(Game(), main, controls, reader_factory=lambda _: memory)
        self.assertEqual(resolved["pending"], [])
        self.assertEqual(resolved["native_pending_record_count"], 0)
        self.assertEqual(len(resolved["resolved_windows"]), 1)
        self.assertFalse(resolved["resolved_windows"][0]["decision_required"])
        # Conversely a hidden window cannot make a still pending record disappear.
        memory.put(state + 0x56C, "i", 1)
        memory.put(manager + 0xD54, "i", 0)
        with patch("native_events.process_creation_time", return_value=7):
            hidden = read_pending(Game(), main, controls, reader_factory=lambda _: memory)
        self.assertEqual(hidden["native_pending_record_count"], 1)
        self.assertEqual(hidden["pending"][0]["status"], "pending_record_without_registered_window")
        self.assertTrue(hidden["pending"][0]["decision_required"])

    def test_generic_choice_api_binds_event_pending_instance_and_option_key(self):
        class Game:
            def __init__(self): self.calls = []
            def call(self, operation, payload, *, request_id, allow_pending_replay=True):
                self.calls.append((operation, payload, request_id))
                return {"ok": True}

        game = Game()
        event = {"native_key": "standard.42", "event_handle": "0x1ae4c8200000032",
                 "window_handle": "0x15276605ba0", "pending_instance_id": 430,
                 "country_index": 11, "options": [
                     {"index": 2, "native_key": "standard.42.c"},
                     {"index": 4, "native_key": "standard.42.d"}]}
        option = event["options"][0]
        probe_registered_choice(game, event, option, date_raw=60764811, played_index=11)
        operation, payload, probe_id = game.calls[-1]
        words = payload.split()
        self.assertEqual(operation, "native_events_v4")
        self.assertEqual(words[:6], ["probe", "60764811", "11", "15276605ba0",
                                     "1ae4c8200000032", "430"])
        self.assertEqual(words[6:], ["2", b"standard.42".hex(), b"standard.42.c".hex()])
        self.assertTrue(probe_id.startswith("event-choice-probe-"))

        select_registered_choice(game, event, option, date_raw=60764811, played_index=11,
                                 post=True, request_id="choice-once-1")
        self.assertEqual(game.calls[-1][1], payload.replace("probe ", "select ", 1))
        self.assertEqual(game.calls[-1][2], "choice-once-1")

        with self.assertRaises(ValueError):
            probe_registered_choice(game, event, {"index": 2, "native_key": "stale.key"},
                                    date_raw=60764811, played_index=11)
        with self.assertRaises(ValueError):
            select_registered_choice(game, event, option, date_raw=60764811,
                                     played_index=11, post=True)
        with self.assertRaises(ValueError):
            probe_registered_choice(game, event, option, date_raw=60764811, played_index=7)

    def test_explicit_v5_backend_keeps_registered_event_and_option_binding(self):
        class Game:
            def __init__(self): self.calls = []
            def call(self, operation, payload, *, request_id, allow_pending_replay=True):
                self.calls.append((operation,payload,request_id)); return {"ok":True}
        game=Game()
        event={"native_key":"news.12","event_handle":"0x1ae4c4c00000032",
               "window_handle":"0x14903b87ad0","pending_instance_id":111,"country_index":16,
               "options":[{"index":0,"native_key":"news.12.a"}]}
        kwargs=dict(date_raw=60793943,played_index=16,operation="native_events_v5")
        registered_choice_status(game,operation="native_events_v5",request_id="v5-status")
        inspect_registered_choices(game,event,request_id="v5-inspect",**kwargs)
        probe_registered_choice(game,event,event['options'][0],request_id="v5-probe",**kwargs)
        select_registered_choice(game,event,event['options'][0],post=True,request_id="v5-select",**kwargs)
        resolved=dict(event,pending_record_present=False,decision_required=False)
        close_resolved_choice(game,resolved,post=True,request_id="v5-close",**kwargs)
        self.assertTrue(all(op=="native_events_v5"for op,_,_ in game.calls))
        self.assertEqual(game.calls[3][1],game.calls[2][1].replace("probe ","select ",1))
        before=len(game.calls)
        with self.assertRaises(ValueError):
            inspect_registered_choices(game,event,date_raw=60793943,played_index=16,operation="arbitrary")
        self.assertEqual(len(game.calls),before)

    def test_generic_choice_status_and_no_window_rejection_are_explicit(self):
        contract = registered_choice_contract()
        self.assertEqual(contract["status"], "registered_window_choices")
        self.assertEqual(contract["availability"], "experimental")
        self.assertFalse(contract["ready"])
        self.assertFalse(contract["abi_ready"])
        self.assertFalse(contract["queueCompleteness"]["all_country_queues"])
        self.assertFalse(contract["queueCompleteness"]["no_window_choices"])

        class StatusGame:
            def __init__(self): self.calls = []
            def call(self, operation, payload, *, request_id, allow_pending_replay=True):
                self.calls.append((operation, payload, request_id))
                return {"ok": True, "abi_ready": True, "ready": False}
        status_game = StatusGame()
        status = registered_choice_status(status_game, request_id="status-actual-module")
        self.assertTrue(status["abi_ready"])
        self.assertFalse(status["ready"])
        self.assertEqual(status_game.calls[0][:2], ("native_events_v4", "status"))
        self.assertEqual(status_game.calls[0][2], "status-actual-module")

        class Game:
            def call(self, *args, **kwargs): raise AssertionError("must reject before RPC")
        event = {"native_key": "standard.42", "event_handle": "0x12",
                 "window_handle": None, "pending_instance_id": 430, "country_index": 11,
                 "options": [{"index": 0, "native_key": "standard.42.a"}]}
        with self.assertRaisesRegex(NotImplementedError, "no-window"):
            inspect_registered_choices(Game(), event, date_raw=60764811, played_index=11)
        event["window_handle"] = "0x22"
        with self.assertRaisesRegex(ValueError, "fresh resolved-window"):
            close_resolved_choice(Game(), event, date_raw=60764811, played_index=11,
                                  post=True, request_id="unsafe-close")

    def test_no_window_scope_is_opt_in_and_v5_payload_binds_record_and_option(self):
        class Game:
            pid, creation_time = 123, 7
            def __init__(self): self.calls = []
            def call(self, operation, payload, *, request_id, allow_pending_replay=True):
                self.calls.append((operation, payload, request_id))
                return {"ok": True}

        base, state, idler, manager = 0x10000000, 0x20000000, 0x21000000, 0x22000000
        records, event, scope = 0x23000000, 0x24000000, 0x25000000
        options, option = 0x26000000, 0x27000000
        country_table, country = 0x28000000, 0x29000000
        date = 60764811
        memory = Memory()
        memory.put(base + 0x33DD6B0, "Q", state)
        memory.put(base + 0x33DDB10, "Q", idler)
        memory.put(state + 0x468, "i", date)
        memory.put(state + 0x520, "i", 11)
        memory.put(state + 0x310, "Q", country_table)
        memory.put(state + 0x31C, "i", 12)
        memory.put(country_table + 11 * 8, "Q", country)
        memory.put(country, "QQ", base + 0x2864730, 11)
        memory.put(idler + 0x6C1, "B", 1)
        memory.put(idler + 0x4F8, "Q", manager)
        memory.put(manager, "Q", base + 0x29C7580)
        memory.put(manager + 0xD48, "Qii", 0, 0, 0)
        memory.put(state + 0x560, "Qii", records, 1, 1)
        memory.put(records, "i", 430)
        memory.put(records + 8, "Q", event)
        memory.put(records + 0x10, "Q", scope)
        memory.put(records + 0x18, "i", 7)
        memory.put(records + 0x28, "i", date)
        memory.put(scope, "Qi", base + 0x2852168, 11)
        memory.put(event, "QQ", base + 0x2A16008, 0x1AE4C8200000032)
        for address, value in ((event + 0x20, b"standard.42"),
                               (event + 0x40, b"aux"),
                               (option + 0x178, b"standard.42.a")):
            memory.put(address, "16sQQ", value, len(value), 15)
        memory.put(event + 0x368, "Qii", options, 1, 1)
        memory.put(options, "Q", option)
        memory.put(option, "Q", base + 0x2A15F68)
        memory.put(option + 0x1F0, "i", 0)

        main = {"synthetic": False, "build": BUILD, "sha256": GAME_SHA256,
                "image_base": hex(base)}
        controls = {"AUS": {"paused": True, "date_raw": date, "country_index": 11}}
        game = Game()
        with patch("native_events.process_creation_time", return_value=7):
            legacy = read_pending(game, main, controls, reader_factory=lambda _: memory)
        row = legacy["pending"][0]
        self.assertEqual(row["status"], "pending_record_without_registered_window")
        self.assertNotIn("scope_handle", row)
        self.assertNotIn("scope_type", row)
        self.assertNotIn("no_window_scope_capture", legacy)

        with patch("native_events.process_creation_time", return_value=7):
            captured = read_pending_with_record_scope(
                game, main, controls, reader_factory=lambda _: memory)
        row = captured["pending"][0]
        self.assertEqual(row["scope_type"], "country")
        self.assertEqual(row["scope_country_index"], 11)
        self.assertEqual(row["scope_handle"], hex(scope))
        self.assertTrue(row["scope_choice_available"])
        self.assertEqual(row["options"][0]["native_key"], "standard.42.a")
        self.assertFalse(row["options"][0]["mode_gate_present"])
        self.assertFalse(captured["no_window_scope_capture"]["all_country_queues"])
        self.assertFalse(captured["no_window_scope_capture"]["ready"])
        self.assertEqual(captured["no_window_scope_capture"]["audience"], "admin_native_debug")
        self.assertEqual(captured["no_window_scope_capture"]["record_date_semantics"],
                         "stock_window_auto_selection_cutoff")
        self.assertEqual(row["deadline"], {"kind": "stock_window_auto_selection_cutoff", "date_raw": date,
                         "hours_remaining": 0, "reached": True, "witness": "pending_record_only"})

        inspect_no_window_choices(game, row, date_raw=date, played_index=11,
                                  request_id="inspect-v5")
        operation, payload, request_id = game.calls[-1]
        self.assertEqual(operation, "native_events_v5")
        words = payload.split()
        self.assertEqual(words, ["inspect_record", str(date), "11", "1ae4c8200000032",
                                 "430", "25000000", "7", str(date),
                                 b"standard.42".hex()])
        self.assertEqual(request_id, "inspect-v5")

        option_row = row["options"][0]
        probe_no_window_choice(game, row, option_row, date_raw=date, played_index=11)
        operation, payload, request_id = game.calls[-1]
        self.assertEqual(operation, "native_events_v5")
        self.assertEqual(payload.split(), ["probe_record", str(date), "11", "1ae4c8200000032",
                                           "430", "25000000", "7", str(date), "0",
                                           b"standard.42".hex(), b"standard.42.a".hex()])
        self.assertTrue(request_id.startswith("event-record-probe-"))
        with self.assertRaises(ValueError):
            select_no_window_choice(game, row, option_row, date_raw=date,
                                    played_index=11, post=True)
        prior_calls = len(game.calls)
        with self.assertRaisesRegex(TypeError, "post must be a boolean"):
            select_no_window_choice(game, row, option_row, date_raw=date,
                                    played_index=11, post="false")
        self.assertEqual(len(game.calls), prior_calls)
        select_no_window_choice(game, row, option_row, date_raw=date, played_index=11,
                                post=True, request_id="record-choice-once")
        self.assertEqual(game.calls[-1][1], payload.replace("probe_record", "select_record", 1))
        self.assertEqual(game.calls[-1][2], "record-choice-once")

        contract = no_window_choice_contract()
        self.assertEqual(contract["operation"], "native_events_v5")
        self.assertEqual(contract["availability"], "experimental")
        self.assertFalse(contract["ready"])
        self.assertFalse(contract["abi_ready"])
        self.assertEqual(contract["record_date_semantics"], "unknown")
        self.assertFalse(contract["queueCompleteness"]["all_country_queues"])
        self.assertFalse(contract["queueCompleteness"]["no_window"])
        class StatusGame:
            def __init__(self): self.calls = []
            def call(self, operation, payload, *, request_id, allow_pending_replay=True):
                self.calls.append((operation, payload, request_id))
                return {"ok": True, "abi_ready": True, "ready": False}
        status_game = StatusGame()
        status = no_window_choice_status(status_game, request_id="v5-runtime-status")
        self.assertTrue(status["abi_ready"])
        self.assertFalse(status["ready"])
        self.assertEqual(status_game.calls[0], ("native_events_v5", "status", "v5-runtime-status"))

    def test_no_window_reader_hides_unqualified_scope_and_wrapper_rejects_unsafe_rows(self):
        class Game:
            pid, creation_time = 123, 7
            def __init__(self): self.calls = []
            def call(self, *args, **kwargs): self.calls.append((args, kwargs)); return {"ok": True}

        base, state, idler, manager = 0x10000000, 0x20000000, 0x21000000, 0x22000000
        records, event, scope = 0x23000000, 0x24000000, 0x25000000
        memory = Memory()
        memory.put(base + 0x33DD6B0, "Q", state)
        memory.put(base + 0x33DDB10, "Q", idler)
        memory.put(state + 0x468, "i", 60764811)
        memory.put(state + 0x520, "i", 11)
        memory.put(idler + 0x6C1, "B", 1)
        memory.put(idler + 0x4F8, "Q", manager)
        memory.put(manager, "Q", base + 0x29C7580)
        memory.put(manager + 0xD48, "Qii", 0, 0, 0)
        memory.put(state + 0x560, "Qii", records, 1, 1)
        memory.put(records, "i", 430)
        memory.put(records + 8, "Q", event)
        memory.put(records + 0x10, "Q", scope)
        memory.put(records + 0x18, "i", 7)
        memory.put(records + 0x28, "i", 60764811)
        memory.put(scope, "Qi", base + 0x2852168, 7)  # valid CEventScope, not the played country
        memory.put(event, "QQ", base + 0x2A16008, 0x1AE4C8200000032)
        for address, value in ((event + 0x20, b"standard.42"), (event + 0x40, b"aux")):
            memory.put(address, "16sQQ", value, len(value), 15)
        main = {"synthetic": False, "build": BUILD, "sha256": GAME_SHA256,
                "image_base": hex(base)}
        controls = {"AUS": {"paused": True, "date_raw": 60764811, "country_index": 11}}
        game = Game()
        with patch("native_events.process_creation_time", return_value=7):
            row = read_pending_with_record_scope(game, main, controls,
                reader_factory=lambda _: memory)["pending"][0]
        self.assertEqual(row["scope_type"], "unavailable")
        self.assertIsNone(row["scope_handle"])
        self.assertIsNone(row["options"])
        self.assertFalse(row["scope_choice_available"])
        with self.assertRaisesRegex(NotImplementedError, "only CEventScope country"):
            inspect_no_window_choices(game, row, date_raw=60764811, played_index=11)
        self.assertEqual(game.calls, [])

        class FaultingReader:
            def __init__(self, _pid, failed_address): self.failed_address = failed_address
            def read(self, address, size):
                if address == self.failed_address:
                    raise OSError("synthetic ReadProcessMemory failure")
                return memory.read(address, size)
            def __enter__(self): return self
            def __exit__(self, *_): pass

        for failed_address, reason in ((scope, "scope pointer is unreadable"),
                                       (scope + 8, "country scope index is unreadable")):
            with patch("native_events.process_creation_time", return_value=7):
                unreadable = read_pending_with_record_scope(game, main, controls,
                    reader_factory=lambda pid, address=failed_address: FaultingReader(pid, address))[
                        "pending"][0]
            self.assertEqual(unreadable["scope_type"], "unavailable")
            self.assertEqual(unreadable["scope_reason"], reason)
            self.assertIsNone(unreadable["scope_handle"])
            self.assertIsNone(unreadable["options"])

        row.update({"scope_type": "country", "scope_choice_available": True,
                    "scope_country_index": 11, "scope_handle": "0x25000000",
                    "record_date_raw": 60764811,
                    "native_key": "standard.42", "options": [
                        {"index": 0, "native_key": "standard.42.a", "mode_gate_present": True}]})
        with self.assertRaisesRegex(NotImplementedError, "mode byte absent"):
            probe_no_window_choice(game, row,
                                   dict(row["options"][0], mode_gate_present=False),
                                   date_raw=60764811, played_index=11)
        self.assertEqual(game.calls, [])



if __name__ == "__main__":
    unittest.main()
