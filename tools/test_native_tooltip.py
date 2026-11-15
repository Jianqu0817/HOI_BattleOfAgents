import contextlib
import io
from pathlib import Path
import unittest
from unittest.mock import patch

import native_tooltip


class TooltipCliTests(unittest.TestCase):
    def run_command(self, command, reply, version=None):
        with patch.object(native_tooltip, "NativeGame") as factory:
            factory.return_value.call.return_value = reply
            with contextlib.redirect_stdout(io.StringIO()):
                code = native_tooltip.main([
                    "--pid", "123", "--journal", "journal.jsonl",
                    "--request-id", "tooltip-check", *(["--version", version] if version else []), *command,
                ])
            factory.assert_called_once_with(123, Path("journal.jsonl"))
            factory.return_value.call.assert_called_once_with(
                f"native_tooltip_{version or 'v1'}", " ".join(command), request_id="tooltip-check")
            return code

    def test_status(self):
        self.assertEqual(self.run_command(["status"], {"ok": True}), 0)

    def test_disable_and_restore(self):
        for command in (["set", "1", "0"], ["set", "0", "1"]):
            self.assertEqual(self.run_command(command, {"ok": True}), 0)

    def test_explicit_v2(self):
        self.assertEqual(self.run_command(["set", "1", "0"], {"ok": True}, "v2"), 0)

    def test_failure_exit(self):
        self.assertEqual(self.run_command(["set", "1", "0"], {"ok": False}), 1)

    def test_bad_state_rejected_before_connection(self):
        with patch.object(native_tooltip, "NativeGame") as factory:
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                native_tooltip.main(["--pid", "123", "--journal", "journal.jsonl",
                                     "--request-id", "bad", "set", "1", "2"])
            factory.assert_not_called()


if __name__ == "__main__":
    unittest.main()
