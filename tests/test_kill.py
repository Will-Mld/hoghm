"""W36: an agent that Hoghm started must not outlive its controller. On Linux a watcher does it, on Windows a job object."""
import json, os, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import PY, ROOT, Build, af  # noqa: E402

DRIVER = '''import os, sys, time
sys.path.insert(0, %r)
import agent_flow as af
acp = af.Acp([sys.executable, "-B", %r], dict(os.environ), %r, lambda p: {"outcome": "cancelled"}, lambda m: None)
print(acp.p.pid, flush=True)
time.sleep(600)
'''


def alive(tag):
    """numbers of the living processes that carry this tag in their environment"""
    out = []
    if sys.platform == "darwin":
        for line in subprocess.run(["/bin/ps", "-Eaxww", "-o", "pid=,stat=,command="], capture_output=True, text=True, errors="replace").stdout.splitlines():
            pid, stat, words = (line.split(None, 2) + ["", ""])[:3]
            if "HKILL=%s" % tag in words.split() and not stat.startswith("Z"):
                out.append(int(pid))
        return out
    for q in Path("/proc").iterdir():
        if q.name.isdigit():
            try:
                if ("HKILL=%s\0" % tag).encode() in (q / "environ").read_bytes() and (q / "stat").read_text().rsplit(")", 1)[1].split()[0] != "Z":
                    out.append(int(q.name))
            except OSError:
                pass
    return out


def wait_gone(tag, seconds):
    end = time.time() + seconds
    while time.time() < end and alive(tag):
        time.sleep(0.1)
    return alive(tag)


@unittest.skipIf(os.name == "nt", "Linux")
class Outlive(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hoghm-kill-")
        self.tag = "K%d" % os.getpid() + Path(self.tmp).name[-6:]
        self.env = dict(os.environ, HKILL=self.tag, TMPDIR=self.tmp)

    def tearDown(self):
        for p in alive(self.tag):  # only what carries our own tag
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass

    def start_driver(self):
        d = subprocess.Popen([PY, "-B", "-c", DRIVER % (str(ROOT), str(ROOT.parent / "tests" / "stubborn_agent.py"), self.tmp)], env=self.env, stdout=subprocess.PIPE, text=True, start_new_session=True)
        pid = int(d.stdout.readline())
        time.sleep(0.6)  # the agent has started its own child
        return d, pid

    def test_agent_and_its_child_end_when_the_controller_is_killed(self):
        d, pid = self.start_driver()
        self.assertGreaterEqual(len(alive(self.tag)), 3)  # the controller, the watcher or agent, the agent's child
        os.kill(d.pid, signal.SIGKILL)
        d.wait()
        self.assertEqual(wait_gone(self.tag, 5), [])

    def test_the_agent_is_not_ended_while_the_controller_lives_and_kill_ends_all(self):
        code = DRIVER.replace("time.sleep(600)", "time.sleep(1.5); print(acp.p.poll(), flush=True); acp.kill(); print(acp.p.poll(), flush=True)")
        d = subprocess.Popen([PY, "-B", "-c", code % (str(ROOT), str(ROOT.parent / "tests" / "stubborn_agent.py"), self.tmp)], env=self.env, stdout=subprocess.PIPE, text=True, start_new_session=True)
        out = d.communicate(timeout=30)[0].split()
        self.assertEqual(out[1], "None")  # still running after 1.5 s
        self.assertNotEqual(out[2], "None")  # ended by kill()
        self.assertEqual(wait_gone(self.tag, 3), [])

    def test_a_program_that_does_not_exist_is_an_error_not_a_hang(self):
        acp = af.Acp(["/nonexistent/agent-program"], dict(os.environ), self.tmp, lambda p: {"outcome": "cancelled"}, lambda m: None)
        try:
            self.assertEqual(acp.p.wait(10), 127)
            self.assertIn("cannot start", "".join(acp.err) or (acp.readers[1].join(2) or "".join(acp.err)))
        finally:
            acp.kill()

    def test_exit_code_of_the_agent_is_passed_on(self):
        acp = af.Acp([PY, "-c", "import sys; sys.exit(7)"], dict(os.environ), self.tmp, lambda p: {"outcome": "cancelled"}, lambda m: None)
        try:
            self.assertEqual(acp.p.wait(10), 7)
        finally:
            acp.kill()

    def test_same_process_ignores_the_program_name(self):
        me = af.proc_identity(os.getpid())
        self.assertTrue(af.same_process(os.getpid(), me))
        self.assertTrue(af.same_process(os.getpid(), me.partition("|")[0] + "|sh"))  # a starter that ran exec
        self.assertFalse(af.same_process(os.getpid(), "1|" + me.partition("|")[2]))
        self.assertFalse(af.same_process(os.getpid(), None))
        self.assertFalse(af.same_process(2 ** 22 + 12345, me))


@unittest.skipIf(os.name == "nt", "Linux")
class Controller(unittest.TestCase):
    """The whole Hoghm: a kill before process-started was written, and a starter that changes its name. Resume must leave nothing."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="hoghm-kill-")
        self.tag = "K%d" % os.getpid() + Path(self.tmp).name[-6:]
        self.proj = Path(self.tmp) / "p"
        self.proj.mkdir()
        self.rd = self.proj / "run"
        b = Build().agent("work").node("end", "terminal", ["work"])
        self.plan = Path(self.tmp) / "plan.json"
        self.plan.write_text(json.dumps(b.sd))
        for f, t in b.prompts.items():
            (self.plan.parent / f).parent.mkdir(parents=True, exist_ok=True)
            (self.plan.parent / f).write_text(t)

    def tearDown(self):
        for p in alive(self.tag):
            try:
                os.kill(p, signal.SIGKILL)
            except OSError:
                pass

    def go(self, *a, **env):
        return subprocess.Popen([PY, "-B", str(ROOT.parent / "tests" / "stubborn_controller.py"), *a], env=dict(os.environ, HKILL=self.tag, TMPDIR=self.tmp, **env), stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, start_new_session=True)

    def events(self):
        try:
            return [json.loads(l) for l in open(self.rd / "events.jsonl") if l.strip().endswith("}")]
        except OSError:
            return []

    def run_and_kill_hard(self, **env):
        p = self.go("run", str(self.plan), "--project", str(self.proj), "--run-dir", str(self.rd), "--test-agents", "--start-now", "--no-wait", **env)
        end = time.time() + 30
        while p.poll() is None and time.time() < end and not any(e["event"] == "session" for e in self.events()):
            time.sleep(0.02)
        if p.poll() is None:
            time.sleep(0.5)  # a starter that runs exec has done it by now
            os.kill(p.pid, signal.SIGKILL)
        p.wait(30)

    def test_kill_before_process_started_leaves_nothing(self):
        p = self.go("run", str(self.plan), "--project", str(self.proj), "--run-dir", str(self.rd), "--test-agents", "--start-now", "--no-wait", STUB_DIE="process-started")
        p.wait(30)
        self.assertFalse([e for e in self.events() if e["event"] == "process-started"])  # nobody knows the number
        self.assertEqual(wait_gone(self.tag, 5), [])

    def test_kill_after_process_started_leaves_nothing(self):
        self.run_and_kill_hard()
        self.assertTrue([e for e in self.events() if e["event"] == "process-started"])
        self.assertEqual(wait_gone(self.tag, 5), [])

    def test_a_starter_that_changes_its_name_is_still_known_after_resume(self):
        """The watcher is not what is tested here: the old process is put back (a process of the old run that still lives) and resume must end it."""
        self.run_and_kill_hard(STUB_SH="1")
        old = [e for e in self.events() if e["event"] == "process-started"][0]
        ghost = subprocess.Popen([PY, "-c", "import time; time.sleep(60)"], env=dict(os.environ, HKILL=self.tag), start_new_session=True)
        # the event says: this number, started like this, under another name (as the starter had before its exec)
        ident = af.proc_identity(ghost.pid).partition("|")[0] + "|sh"
        lines = [json.loads(l) for l in open(self.rd / "events.jsonl")]
        for e in lines:
            if e["event"] == "process-started" and e["seq"] == old["seq"]:
                e["pid"], e["ident"] = ghost.pid, ident
        (self.rd / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in lines))
        # the state file would still say the old numbers: resume reads the events
        (self.rd / "state.json").unlink(missing_ok=True)
        q = self.go("resume", str(self.rd), "--no-wait")
        try:
            end = time.time() + 15
            while ghost.poll() is None and time.time() < end:
                time.sleep(0.1)
            self.assertIsNotNone(ghost.poll(), "the old process was not ended")
            while not [e for e in self.events() if e["event"] == "old-process-ended"] and time.time() < end:  # it is written after the end
                time.sleep(0.1)
            self.assertTrue([e for e in self.events() if e["event"] == "old-process-ended"])
        finally:
            q.kill()
            q.wait()


@unittest.skipIf(os.name != "nt", "Windows")
class OutliveWindows(unittest.TestCase):
    def test_agent_and_its_child_end_when_the_controller_is_killed(self):
        """Killed without its children (TerminateProcess), so only the job can end them. The agent doesn't read its input and has a child of its own."""
        with tempfile.TemporaryDirectory(prefix="hoghm-kill-") as tmp:
            agent = Path(tmp) / "agent.py"
            agent.write_text("import os, subprocess, sys, time\nc = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'], creationflags=0x08000000)\n"
                             "open(os.path.join(%r, 'child'), 'w').write(str(c.pid))\ntime.sleep(120)\n" % tmp)
            d = subprocess.Popen([PY, "-B", "-c", DRIVER % (str(ROOT), str(agent), tmp)], stdout=subprocess.PIPE, text=True, creationflags=0x08000000)
            pid, child = int(d.stdout.readline()), Path(tmp) / "child"
            end = time.time() + 20
            while time.time() < end and not (child.is_file() and child.read_text()):
                time.sleep(0.1)
            both = [pid, int(child.read_text())]
            self.assertTrue(all(af.pid_alive(p) for p in both))
            d.kill()
            d.communicate()
            end = time.time() + 10
            while time.time() < end and any(af.pid_alive(p) for p in both):
                time.sleep(0.1)
            left = [p for p in both if af.pid_alive(p)]
            for p in left:
                af.kill_tree_pid(p)
            self.assertEqual(left, [])


if __name__ == "__main__":
    unittest.main()
