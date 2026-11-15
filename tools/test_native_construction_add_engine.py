"""Exercise the real construction-add sidecar against a fake Win64 game image."""
import os
from pathlib import Path
import subprocess
import unittest


HOST = Path(os.environ.get(
    "IRON_CONSTRUCTION_ADD_ENGINE_TEST_HOST",
    Path(__file__).resolve().parents[1]
    / "runs/full_api_20261112/construction/sol/build_v3b/construction_add_engine_test.exe",
))


class NativeConstructionAddEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not HOST.is_file():
            if "IRON_CONSTRUCTION_ADD_ENGINE_TEST_HOST" in os.environ:
                raise AssertionError(f"Explicit IRON_CONSTRUCTION_ADD_ENGINE_TEST_HOST does not exist: {HOST}")
            raise unittest.SkipTest("Construction-add fake-memory host not built; run build-construction-add-exp.ps1")

    def test_actual_sidecar_reads_builds_checks_and_posts(self):
        result = subprocess.run([str(HOST)], text=True, capture_output=True, check=True)
        self.assertIn("construction add sidecar fake-memory engine host passed", result.stdout)


if __name__ == "__main__":
    unittest.main()


