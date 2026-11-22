import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from record_session import record


class RecordingSessionTests(unittest.TestCase):
    def test_recording_wraps_turns_and_stops_on_campaign_failure(self):
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as folder:
                directory = Path(folder) / "runs/campaigns/match"
                directory.mkdir(parents=True)
                previous = {"active": False, "ended_at": "2026-11-09T11:51:58+08:00", "output_path": "first.mp4"}
                (directory / "recording.json").write_text(json.dumps(previous), encoding="utf-8")
                calls = []
                class Client:
                    def call(self, operation, data=None):
                        calls.append(operation)
                        if operation == "GetProfileList": return {"currentProfileName": "IRON_VERIFY"}
                        if operation == "GetSceneCollectionList": return {"currentSceneCollectionName": "IRON_VERIFY"}
                        if operation == "GetRecordStatus": return {"outputActive": "StartRecord" in calls}
                        if operation == "GetSceneList": return {"currentProgramSceneName": "GAME"}
                        if operation == "GetVideoSettings": return {"baseWidth": 1280, "baseHeight": 720, "outputWidth": 1280, "outputHeight": 720}
                        if operation == "StopRecord": return {"outputPath": "recorded.mkv"}
                        return {}
                    def close(self): pass
                def campaign(*args, **kwargs):
                    self.assertIn("StartRecord", calls)
                    kwargs["before_turn"](1)
                    if fail: raise RuntimeError("MODEL_FAILED")
                    return {"status": "completed"}
                with patch("record_session.ROOT", Path(folder)), patch("record_session.OBS", return_value=Client()), \
                        patch("record_session.preview_loop"), patch("record_session.run_campaign", side_effect=campaign):
                    if fail:
                        with self.assertRaisesRegex(RuntimeError, "MODEL_FAILED"):
                            record("match", "config", 1, Path(folder), "obs", through_turn=50,
                                   before_turn=lambda index: calls.append('MapShots'))
                    else:
                        record("match", "config", 1, Path(folder), "obs", through_turn=50,
                               before_turn=lambda index: calls.append('MapShots'),
                               after_campaign=lambda result: calls.append('FinalMapShots'))
                self.assertEqual(calls.count("StartRecord"), 1)
                self.assertEqual(calls.count("StopRecord"), 1)
                self.assertEqual(calls.count('MapShots'), 1)
                self.assertLess(calls.index('StartRecord'), calls.index('MapShots'))
                if not fail:
                    self.assertLess(calls.index('FinalMapShots'), calls.index('StopRecord'))
                saved = json.loads((Path(folder) / "runs/campaigns/match/recording.json").read_text(encoding="utf-8"))
                self.assertFalse(saved["active"])
                self.assertEqual(saved["output_path"], "recorded.mkv")
                self.assertEqual(saved.get("error"), "MODEL_FAILED" if fail else None)
                archive, = directory.glob("recording.segment.*.json")
                self.assertEqual(json.loads(archive.read_text(encoding="utf-8")), previous)

    def test_degraded_receipt_is_archived_instead_of_destroyed(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "runs/campaigns/match"
            directory.mkdir(parents=True)
            degraded = {"active": False, "ended_at": "2026-11-10T11:51:58+08:00"}
            (directory / "recording.json").write_text(json.dumps(degraded), encoding="utf-8")
            class Client:
                def call(self, operation, data=None):
                    if operation == "GetProfileList": return {"currentProfileName": "IRON_VERIFY"}
                    if operation == "GetSceneCollectionList": return {"currentSceneCollectionName": "IRON_VERIFY"}
                    if operation == "GetRecordStatus": return {"outputActive": False}
                    if operation == "GetSceneList": return {"currentProgramSceneName": "GAME"}
                    if operation == "GetVideoSettings": return {"baseWidth": 1280, "baseHeight": 720, "outputWidth": 1280, "outputHeight": 720}
                    if operation == "StopRecord": return {"outputPath": "recorded.mkv"}
                    return {}
                def close(self): pass
            with patch("record_session.ROOT", Path(folder)), patch("record_session.OBS", return_value=Client()),                     patch("record_session.preview_loop"), patch("record_session.run_campaign", return_value={"status": "completed"}):
                record("match", "config", 1, Path(folder), "obs")
            archive, = directory.glob("recording.segment.*.json")
            self.assertEqual(json.loads(archive.read_text(encoding="utf-8")), degraded)

    def test_failed_stop_is_read_back_and_preserved(self):
        for recheck_active in (False, True):
            with self.subTest(recheck_active=recheck_active), tempfile.TemporaryDirectory() as folder:
                directory = Path(folder) / "runs/campaigns/match"
                directory.mkdir(parents=True)
                statuses = [False, True, True, recheck_active]  # pre-check, require_recording, cleanup status, read-back
                class Client:
                    def call(self, operation, data=None):
                        if operation == "GetProfileList": return {"currentProfileName": "IRON_VERIFY"}
                        if operation == "GetSceneCollectionList": return {"currentSceneCollectionName": "IRON_VERIFY"}
                        if operation == "GetRecordStatus": return {"outputActive": statuses.pop(0)}
                        if operation == "GetSceneList": return {"currentProgramSceneName": "GAME"}
                        if operation == "GetVideoSettings": return {"baseWidth": 1280, "baseHeight": 720, "outputWidth": 1280, "outputHeight": 720}
                        if operation == "StopRecord": raise RuntimeError("OBS StopRecord: 501")
                        return {}
                    def close(self): pass
                def campaign(*args, **kwargs):
                    kwargs["before_turn"](1)
                    raise RuntimeError("MODEL_FAILED")
                with patch("record_session.ROOT", Path(folder)), patch("record_session.OBS", return_value=Client()),                         patch("record_session.preview_loop"), patch("record_session.run_campaign", side_effect=campaign):
                    with self.assertRaisesRegex(RuntimeError, "MODEL_FAILED"):
                        record("match", "config", 1, Path(folder), "obs")
                saved = json.loads((directory / "recording.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["active"], recheck_active)
                self.assertNotIn("output_path", saved)
                self.assertIn("501", saved["stop_error"])
                self.assertIn("still recording" if recheck_active else "already inactive", saved["stop_note"])

    def test_stale_active_receipt_is_preserved_as_a_stale_segment(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder) / "runs/campaigns/match"
            directory.mkdir(parents=True)
            stale = {"active": True, "started_at": "2026-11-10T11:00:00+08:00"}
            (directory / "recording.json").write_text(json.dumps(stale), encoding="utf-8")
            class Client:
                def call(self, operation, data=None):
                    if operation == "GetProfileList": return {"currentProfileName": "IRON_VERIFY"}
                    if operation == "GetSceneCollectionList": return {"currentSceneCollectionName": "IRON_VERIFY"}
                    if operation == "GetRecordStatus": return {"outputActive": False}
                    if operation == "GetSceneList": return {"currentProgramSceneName": "GAME"}
                    if operation == "GetVideoSettings": return {"baseWidth": 1280, "baseHeight": 720, "outputWidth": 1280, "outputHeight": 720}
                    if operation == "StopRecord": return {"outputPath": "recorded.mkv"}
                    return {}
                def close(self): pass
            with patch("record_session.ROOT", Path(folder)), patch("record_session.OBS", return_value=Client()),                     patch("record_session.preview_loop"), patch("record_session.run_campaign", return_value={"status": "completed"}):
                record("match", "config", 1, Path(folder), "obs")
            archive, = directory.glob("recording.segment.*.json")
            preserved = json.loads(archive.read_text(encoding="utf-8"))
            self.assertTrue(preserved["stale_receipt"])
            self.assertEqual(preserved["started_at"], stale["started_at"])

    def test_existing_recording_is_neither_started_nor_stopped(self):
        with tempfile.TemporaryDirectory() as folder:
            class Client:
                calls = []
                def call(self, operation, data=None):
                    self.calls.append(operation)
                    return {"GetProfileList": {"currentProfileName": "IRON_VERIFY"},
                            "GetSceneCollectionList": {"currentSceneCollectionName": "IRON_VERIFY"},
                            "GetRecordStatus": {"outputActive": True}}[operation]
                def close(self): pass
            client = Client()
            with patch("record_session.ROOT", Path(folder)), patch("record_session.OBS", return_value=client):
                with self.assertRaisesRegex(RuntimeError, "already recording"):
                    record("match", "config", 1, Path(folder), "obs")
            self.assertNotIn("StartRecord", client.calls)
            self.assertNotIn("StopRecord", client.calls)

    def test_obs_connect_failure_writes_start_error_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("record_session.ROOT", Path(folder)), patch("record_session.OBS", side_effect=RuntimeError("OBS websocket refused")):
                with self.assertRaisesRegex(RuntimeError, "websocket refused"):
                    record("match", "config", 1, Path(folder), "obs")
            receipt = json.loads((Path(folder) / "runs/campaigns/match/recording_start_error.json").read_text(encoding="utf-8"))
            self.assertFalse(receipt["active"])
            self.assertEqual(receipt["error"], "OBS websocket refused")
            self.assertIn("prepared_at", receipt)
            self.assertFalse((Path(folder) / "runs/campaigns/match/recording.json").exists())


if __name__ == "__main__":
    unittest.main()
