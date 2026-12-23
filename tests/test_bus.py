import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_hoghm import Base, Build


@unittest.skipUnless(sys.platform == "linux", "Linux")
class LongTempPath(Base):
    def test_run_starts_an_agent_with_a_long_socket_path(self):
        plan = self.save(Build().agent("work"))
        with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
            # The default socket path fits in characters, but exceeds 107 bytes.
            long_tmp = Path(tmp) / ("é" * 40)
            long_tmp.mkdir()
            with mock.patch.dict(os.environ, TMPDIR=str(long_tmp)):
                result = self.cli("run", plan, "--project", self.project,
                                  "--run-dir", self.rd, "--test-agents", "--start-now", "--no-wait")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self.ev("process-started"))
        self.assertTrue(self.ev("run-done"))
