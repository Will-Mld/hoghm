"""What is different on Linux and macOS. The parts for macOS are played on Linux as far as that goes: the real thing needs a Mac."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

import agent_flow as af
import claude_acp
import hoghm as ho
import hoghm_air as air
import hoghm_bus as bus
import hoghm_keeper as keeper


@unittest.skipIf(os.name == "nt", "for Linux and macOS")
class Systems(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()

    @unittest.skipUnless(os.path.exists("/bin/ps"), "no /bin/ps")
    def test_a_process_is_known_without_proc(self):
        real = os.path.isdir
        with mock.patch("os.path.isdir", lambda p: p != "/proc/self" and real(p)):
            p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
            try:
                ident = af.proc_identity(p.pid)
                self.assertRegex(ident, r"^\d{10}\|$")
                self.assertLess(abs(int(ident[:-1]) - time.time()), 30)
                self.assertTrue(af.same_process(p.pid, ident))
                self.assertFalse(af.same_process(p.pid, "1000000000|"))
            finally:
                p.kill()
            until = time.time() + 5  # it takes a moment to end
            while af.proc_identity(p.pid) and time.time() < until:
                time.sleep(0.02)
            self.assertIsNone(af.proc_identity(p.pid), "dead and not yet collected")
            p.wait()
            self.assertIsNone(af.proc_identity(p.pid))

    def test_the_door_for_claudes_questions_on_macos(self):
        with mock.patch.object(sys, "platform", "darwin"):
            with mock.patch("tempfile.gettempdir", return_value="/var/folders/ab/" + "x" * 30 + "/T"):
                path = claude_acp.door("0" * 36)
                self.assertTrue(path.startswith("/var/folders/") and len(path) < 104, path)
            with mock.patch("tempfile.gettempdir", return_value="/very" * 20):
                self.assertTrue(claude_acp.door("0" * 36).startswith("/tmp/"))

    def test_the_socket_of_a_run_fits_into_macos(self):
        long = self.d / ("y" * (100 - len(str(self.d))))
        long.mkdir()
        with mock.patch.object(sys, "platform", "darwin"), mock.patch("tempfile.gettempdir", return_value=str(long)):
            b = bus.Bus(lambda r: r, self.d / "run")
            try:
                self.assertLess(len(b.address), 104)
                self.assertTrue(b.address.startswith("/tmp/"))
            finally:
                b.close()

    def test_air_is_found_on_linux_and_macos(self):
        for system, place, name in (("linux", ".local/share/JetBrains/IntelliJIdea2026.3/air-plugin", "linux-x86_64"),
                                    ("darwin", "Library/Application Support/JetBrains/IntelliJIdea2026.3/plugins/air-plugin", "darwin-aarch64")):
            home = self.d / system
            exe = home / place / "air-session" / name / "air-ide"
            exe.parent.mkdir(parents=True)
            exe.write_text("#!/bin/sh\n")
            with mock.patch.object(sys, "platform", system), mock.patch.dict(os.environ, {"HOGHM_HOME": str(home / "h"), "HOME": str(home)}), \
                    mock.patch.object(shutil, "which", return_value=None):
                for x in ("HOGHM_AIR_IDE", "XDG_DATA_HOME"):
                    os.environ.pop(x, None)
                self.assertIsNone(air.program(), "it can't be started")
                exe.chmod(0o755)
                self.assertEqual([str(exe)], air.program())

    def test_agent_programs_of_air_on_macos(self):
        with mock.patch.object(sys, "platform", "darwin"), mock.patch.dict(os.environ, {"HOME": str(self.d)}):
            self.assertIn(self.d / "Library" / "Caches", bus.air_caches())
        self.assertNotIn(self.d / "Library" / "Caches", bus.air_caches())

    @unittest.skipUnless(shutil.which("node"), "no Node.js")
    def test_the_messages_program_finds_airs_agents(self):
        js = self.d / "JetBrains/IntelliJIdea2026.3/acp-agents/codex-acp/1.10.0/node_modules/@agentclientprotocol/codex-acp/dist/index.js"
        grok = self.d / "JetBrains/IntelliJIdea2026.3/acp-agents/grok-build/1.2.0/node_modules/@xai-official/grok/bin/grok"
        for x in (js, Path(str(js).replace("1.10.0", "1.9.0")), grok):
            x.parent.mkdir(parents=True)
            x.touch()
        relay = Path(af.__file__).parent / "agent-relay" / "agent-relay.mjs"
        ask = "import(%r).then(m => console.log(JSON.stringify([m.program('codex')?.name, m.program('grok')?.name, m.program('agy'), m.caches('darwin', '/mac')])))" % relay.as_uri()
        env = {k: v for k, v in os.environ.items() if not k.startswith("AGENT_RELAY")}
        r = subprocess.run(["node", "-e", ask, "x", "list"], capture_output=True, text=True, env=dict(env, XDG_CACHE_HOME=str(self.d), AGENT_RELAY_DATA=str(self.d / "data")), timeout=30)
        self.assertEqual([str(js), str(grok), None, [str(self.d), "/mac/Library/Caches"]], json.loads(r.stdout.splitlines()[-1]), r.stderr)

    def test_a_project_behind_a_link(self):
        real, link = self.d / "real", self.d / "link"
        (real / "sub").mkdir(parents=True)
        link.symlink_to(real)
        self.assertEqual(air.project_key(real), air.project_key(str(link) + "/"))
        for inside in (ho.inside, lambda p, b: af.permission_policy(b, b, lambda m: None)({"toolCall": {"kind": "edit", "locations": [{"path": str(p)}]}, "options": [{"kind": "allow_once", "optionId": "y"}]})["outcome"] == "selected"):
            self.assertTrue(inside(link / "sub" / "new.txt", real))
            self.assertFalse(inside(self.d / "other.txt", real))
            self.assertFalse(inside(link / ".." / ".." / "x", real))
        if shutil.which("node"):
            hub = Path(af.__file__).parent / "agent-relay" / "lib" / "hub.mjs"
            r = subprocess.run(["node", "-e", "import(%r).then(m => console.log(m.projectKey(%r)))" % (hub.as_uri(), str(link))], capture_output=True, text=True, timeout=30)
            self.assertEqual(air.project_key(real), r.stdout.strip(), r.stderr)

    @unittest.skipIf(os.name == "nt", "groups of processes")
    def test_an_old_agent_is_gone_with_its_children(self):
        p = subprocess.Popen(["/bin/sh", "-c", "sleep 0.8 & exit 0"], start_new_session=True)
        began = time.time()
        p.wait(5)
        af.wait_gone(p.pid, "x")
        self.assertGreater(time.time() - began, 0.6)
        af.wait_gone(p.pid, "x")
        self.assertLess(time.time() - began, 3)

    def test_the_end_of_a_program(self):
        """All is written and the threads that count are over, also where Python's own clean-up is left out."""
        code = "import sys, threading, time; sys.path.insert(0, %r); import agent_flow as af; %s; threading.Thread(target=lambda: (time.sleep(0.3), print('late'))).start(); print('text'); af.leave(3)"
        for old in ("pass", "af.sys = type('S', (), dict(version_info=(3, 10), stdout=sys.stdout, stderr=sys.stderr))"):
            r = subprocess.run([sys.executable, "-c", code % (str(Path(af.__file__).parent), old)], capture_output=True, text=True, timeout=30)
            self.assertEqual((r.returncode, r.stdout.split()), (3, ["text", "late"]), r.stderr)

    def test_a_command_to_paste(self):
        path = "/a/R&D's $x"
        self.assertEqual([path, "b"], subprocess.run(["/bin/sh", "-c", "printf '%s\\n' " + af.typed([path, "b"])], capture_output=True, text=True).stdout.splitlines())

    def test_the_command_goes_on_when_python_has_moved(self):
        """Homebrew and Linux updates can take away the Python that was there at the installation."""
        h = self.d / "my 'home'"
        python = self.d / "gone" / "python3.12"
        python.parent.mkdir()
        python.symlink_to(sys.executable)
        (h / "keeper").mkdir(parents=True)
        (h / "keeper" / "keeper.py").write_text("import os, sys; print(os.environ['HOGHM_HOME'], sys.argv[1:])")
        keeper.launchers(h, python)
        said = lambda: subprocess.run([str(h / "bin/hoghm"), "a b", "$c"], capture_output=True, text=True).stdout.strip()  # noqa: E731
        before = said()
        self.assertEqual("%s ['run', 'a b', '$c']" % h, before)
        python.unlink()
        self.assertEqual(before, said())


if __name__ == "__main__":
    unittest.main()
