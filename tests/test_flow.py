"""Tests with the fake agent. Run: python3 -m unittest discover -s tests -v   (from the agent-flow folder)"""
import json, os, shutil, signal, subprocess, sys, tempfile, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(ROOT))
import agent_flow as af  # noqa: E402

os.environ["HOGHM_NO_HELPERS"] = "1"  # no test leaves a program behind
TMP = os.environ.get("FLOW_TEST_TMP") or tempfile.gettempdir()


def step(sid, *lines, outputs=("out.txt",), **kw):
    s = {"id": sid, "agent": {"kind": "fake"}, "prompt": "\n".join(["Do the work."] + ["FAKE: " + l for l in lines]),
         "write_dir": "work/" + sid, "outputs": list(outputs)}
    s.update(kw)
    return s


def W(sid, text="ok"):
    return "write {self.dir}/out.txt " + text


def plan_of(phases, **kw):
    return dict({"name": "t", "phases": phases}, **kw)


class Base(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="flow-", dir=TMP))
        self.run_dir = self.d / "run"
        self.procs = []

    def tearDown(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
        shutil.rmtree(self.d, ignore_errors=True)

    def write_plan(self, plan):
        (self.d / "plan.json").write_text(json.dumps(plan))
        return self.d / "plan.json"

    def cli(self, *args, bg=False):
        cmd = [sys.executable, str(ROOT / "agent_flow.py"), *map(str, args)]
        if bg:
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            self.procs.append(p)
            return p
        return subprocess.run(cmd, capture_output=True, text=True, timeout=120)

    def run_plan(self, plan, *extra):
        return self.cli("run", self.write_plan(plan), "--run-dir", self.run_dir, *extra)

    def state(self):
        for _ in range(40):
            try:
                return json.loads((self.run_dir / "state.json").read_text())
            except PermissionError:  # Windows: the controller is replacing the file right now
                time.sleep(0.05)
        return json.loads((self.run_dir / "state.json").read_text())

    def wait_for(self, fn, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if fn():
                return True
            time.sleep(0.1)
        return False


class Validator(Base):
    def errs(self, plan):
        return af.validate_plan(plan, self.d)

    def has(self, plan, text):
        e = self.errs(plan)
        self.assertTrue(any(text in x for x in e), (text, e))

    def test_good_plan(self):
        self.assertEqual(self.errs(plan_of([{"id": "p", "steps": [step("a", W("a"))]}])), [])

    def test_unknown_kind(self):
        s = step("a", W("a"))
        s["agent"]["kind"] = "gpt-x"
        self.has(plan_of([{"id": "p", "steps": [s]}]), "unknown agent kind 'gpt-x'")

    def test_no_outputs(self):
        s = step("a", W("a"))
        del s["outputs"]
        self.has(plan_of([{"id": "p", "steps": [s]}]), "no expected output files")

    def test_overlap(self):
        a, b = step("a", W("a")), step("b", W("b"))
        b["write_dir"] = "work/a/sub"
        self.has(plan_of([{"id": "p", "steps": [a, b]}]), "write folders overlap")

    def test_overlap_in_different_phases_is_fine(self):
        a, b = step("a", W("a")), step("b", W("b"))
        b["write_dir"] = "work/a/sub"
        self.assertEqual(self.errs(plan_of([{"id": "p", "steps": [a]}, {"id": "q", "steps": [b]}])), [])

    def test_unknown_references(self):
        a = step("a", W("a"), inputs=["@zzz"])
        self.has(plan_of([{"id": "p", "steps": [a]}]), "there is no step 'zzz'")
        a = step("a", W("a"))
        a["prompt"] += " {answers.nogate.choice}"
        self.has(plan_of([{"id": "p", "steps": [a]}]), "there is no gate 'nogate'")
        a = step("a", W("a"))
        a["prompt"] += " {answer.g.choice}"
        self.has(plan_of([{"id": "p", "steps": [a]}]), "which I do not know")
        a = step("a", W("a"), inputs=["missing-file.txt"])
        self.has(plan_of([{"id": "p", "steps": [a]}]), "does not exist")

    def test_cycle(self):
        a = step("a", W("a"), inputs=["@b"])
        b = step("b", W("b"))
        self.has(plan_of([{"id": "p", "steps": [a]}, {"id": "q", "steps": [b]}]), "There is a cycle")

    def test_same_phase_reference(self):
        a = step("a", W("a"), inputs=["@b"])
        self.has(plan_of([{"id": "p", "steps": [a, step("b", W("b"))]}]), "run in parallel")

    def test_human_gate_needs_question_and_choices(self):
        ph = [{"id": "p", "steps": [step("a", W("a"))], "gates": [{"id": "g", "type": "human"}]}]
        self.has(plan_of(ph), "has no question")
        self.has(plan_of(ph), "needs 'choices'")

    def test_unknown_field_and_gate_type(self):
        s = step("a", W("a"))
        s["colour"] = 1
        self.has(plan_of([{"id": "p", "steps": [s]}]), "Unknown field 'colour'")
        self.has(plan_of([{"id": "p", "steps": [step("a", W("a"))], "gates": [{"id": "g", "type": "magic"}]}]), "must be 'human' or 'check'")

    def test_cli_refuses(self):
        a, b = step("a", W("a")), step("b", W("b"))
        b["write_dir"] = "work/a"
        r = self.run_plan(plan_of([{"id": "p", "steps": [a, b]}]))
        self.assertEqual(r.returncode, 1)
        self.assertIn("overlap", r.stdout)
        self.assertFalse(self.run_dir.exists())


def pids_of(f):
    return [int(x) for x in Path(f).read_text().split()]


class Running(Base):
    def wait_dead(self, pids, secs=10):
        return self.wait_for(lambda: not any(af.pid_alive(p) for p in pids), secs)

    def test_timeout_ends_whole_tree(self):
        pf = self.d / "pids"
        self.run_plan(plan_of([{"id": "p", "steps": [step("a", "spawn %s" % pf, "hang", timeout_s=2)]}]))
        self.assertIn("timeout", self.state()["steps"]["a"]["error"])
        pids = pids_of(pf)
        self.assertEqual(len(pids), 2)
        self.assertTrue(self.wait_dead(pids), "agent or its child still runs: %s" % pids)

    def test_stop_ends_whole_tree(self):
        pf = self.d / "pids"
        ph = [{"id": "p", "steps": [step("a", "spawn %s" % pf, "sleep 60", W("a"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        self.assertTrue(self.wait_for(lambda: pf.exists() and pf.read_text().count(" ") == 1))
        pids = pids_of(pf)
        self.cli("stop", self.run_dir)
        p.wait(timeout=30)
        self.assertEqual(self.state()["status"], "STOPPED")
        self.assertTrue(self.wait_dead(pids), "still running: %s" % pids)

    def test_orphan_not_ended_when_pid_is_not_ours(self):
        flag = self.d / "flag"
        started = self.d / "work" / "b" / "started"
        ph = [{"id": "p", "steps": [step("b", "write %s x" % started, "sleep_if_no %s 60" % flag, W("b"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        (started.parent).mkdir(parents=True, exist_ok=True); self.assertTrue(self.wait_for(started.exists))  # the agent is inside its turn now
        pid = self.state()["steps"]["b"]["agent_pid"]
        p.kill()
        p.wait()
        ghost = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)  # the agent itself ends with the controller now
        s = self.state()
        s["steps"]["b"]["agent_pid"], s["steps"]["b"]["agent_ident"] = ghost.pid, "0|other.exe"  # as if the PID now belonged to another program
        af.write_json(self.run_dir / "state.json", s)
        flag.write_text("go")
        pid = ghost.pid
        try:
            r = self.cli("resume", self.run_dir)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertTrue(af.pid_alive(pid), "a foreign process must not be ended")
            self.assertIn("orphan-not-ours", (self.run_dir / "events.jsonl").read_text())
        finally:
            af.kill_tree_pid(pid)

    def test_orphan_is_ended_when_only_its_program_name_changed(self):
        flag = self.d / "flag"
        started = self.d / "work" / "b" / "started"
        ph = [{"id": "p", "steps": [step("b", "write %s x" % started, "sleep_if_no %s 60" % flag, W("b"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        (started.parent).mkdir(parents=True, exist_ok=True); self.assertTrue(self.wait_for(started.exists))  # the agent is inside its turn now
        pid = self.state()["steps"]["b"]["agent_pid"]
        p.kill()
        p.wait()
        ghost = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True)  # the agent itself ends with the controller now
        s = self.state()
        s["steps"]["b"]["agent_pid"], s["steps"]["b"]["agent_ident"] = ghost.pid, af.proc_identity(ghost.pid).partition("|")[0] + "|sh"  # same process, noted under the name of its starter
        af.write_json(self.run_dir / "state.json", s)
        flag.write_text("go")
        pid = ghost.pid
        try:
            r = self.cli("resume", self.run_dir)
            self.assertEqual(r.returncode, 0, r.stdout)
            self.assertTrue(self.wait_for(lambda: not af.pid_alive(pid) or ghost.poll() is not None), "the old process must be ended")
            self.assertIn("orphan-killed", (self.run_dir / "events.jsonl").read_text())
        finally:
            af.kill_tree_pid(pid)

    def test_outside_change_single(self):
        stray = self.d / "stray.txt"
        self.run_plan(plan_of([{"id": "p", "steps": [step("a", "write %s oops" % stray, W("a"))]}]))
        st = self.state()["steps"]["a"]
        self.assertEqual(st["state"], "FAILED")
        self.assertIn("wrote outside its own folder: stray.txt", st["error"])

    def test_outside_change_parallel_says_one_of_them(self):
        stray = self.d / "stray.txt"
        ph = [{"id": "p", "steps": [step("a", "sleep 0.5", "write %s oops" % stray, W("a")), step("b", "sleep 1.2", W("b"))]}]
        self.run_plan(plan_of(ph))
        st = self.state()["steps"]
        for x in "ab":
            self.assertEqual(st[x]["state"], "FAILED")
            self.assertIn("stray.txt", st[x]["error"])
            self.assertIn("cannot tell which", st[x]["error"])

    def test_no_false_alarm_for_neighbour_and_git(self):
        (self.d / ".git").mkdir()
        ph = [{"id": "p", "steps": [step("a", "sleep 0.5", W("a"), "write %s/.git/x y" % self.d), step("b", "sleep 0.5", W("b"))]}]
        self.run_plan(plan_of(ph))
        self.assertEqual(self.state()["status"], "DONE")

    def test_draw(self):
        ph = [{"id": "p1", "title": "One", "steps": [step("a", W("a"), inputs=["plan.json"])]},
              {"id": "p2", "title": "Two", "steps": [step("b", W("b"), inputs=["@a"])],
               "gates": [{"id": "g", "type": "human", "question": "Is it fine?", "choices": ["yes", "redo a"], "rework_on": {"redo a": ["a"]}}]}]
        self.write_plan(plan_of(ph))
        out = self.d / "pic.html"
        r = self.cli("draw", self.d / "plan.json", "--out", out)
        self.assertEqual(r.returncode, 0, r.stdout)
        h = out.read_text()
        for needle in ("PLANNED", "Is it fine?", "yes, redo a", "uses output of: <b>a</b>", "output used by: <b>b</b>", "no gate", "work/a/", "Plan only"):
            self.assertIn(needle, h)
        self.assertNotIn("refresh", h)
        self.assertFalse((self.d / "work").exists())  # drawing runs nothing

    def test_draw_refuses_bad_plan(self):
        s = step("a", W("a"))
        s["agent"]["kind"] = "nope"
        self.write_plan(plan_of([{"id": "p", "steps": [s]}]))
        self.assertEqual(self.cli("draw", self.d / "plan.json", "--out", self.d / "x.html").returncode, 1)
        self.assertFalse((self.d / "x.html").exists())

    def _rework_plan(self, **gate):
        g = {"id": "g", "type": "human", "question": "Fine?", "choices": ["ok", "redo a"], "allow_text": True, "rework_on": {"redo a": ["a"]}}
        g.update(gate)
        return plan_of([{"id": "p1", "steps": [step("a", W("a", "first")), step("c", W("c"))]},
                        {"id": "p2", "steps": [step("b", W("b"), inputs=["@a"]), step("d", W("d"))], "gates": [g]}],
                       max_parallel=3)

    def test_rework_reruns_only_named_and_users(self):
        self.run_plan(self._rework_plan(), "--no-wait")
        self.assertEqual(self.state()["gates"]["g"]["state"], "WAITING")
        note = "FAKE: write %s redone-by-note" % (self.d / "work/a/out.txt")
        self.cli("answer", self.run_dir, "g", "--choice", "redo a", "--text", note)
        r = self.cli("resume", self.run_dir, "--no-wait")
        st = self.state()
        self.assertEqual(st["status"], "WAITING", r.stdout)
        self.assertEqual({k: v["attempts"] for k, v in st["steps"].items()}, {"a": 2, "b": 2, "c": 1, "d": 1})
        self.assertEqual((self.d / "work/a/out.txt").read_text(), "redone-by-note")  # the user's text reached the prompt of a only
        self.assertEqual((self.d / "work/b/out.txt").read_text(), "ok")
        g = st["gates"]["g"]
        self.assertEqual((g["rounds"], g["history"][0]["choice"], g["history"][0]["redone"]), (1, "redo a", ["a", "b"]))
        self.cli("answer", self.run_dir, "g", "--choice", "ok", "--by", "test")
        self.assertEqual(self.cli("resume", self.run_dir).returncode, 0)
        self.assertEqual(self.state()["status"], "DONE")

    def test_rework_limit(self):
        self.run_plan(self._rework_plan(max_rounds=1), "--no-wait")
        for i in range(2):
            self.cli("answer", self.run_dir, "g", "--choice", "redo a")
            self.cli("resume", self.run_dir, "--no-wait")
        st = self.state()
        self.assertEqual((st["status"], st["steps"]["a"]["attempts"]), ("WAITING", 2))  # the second redo was refused
        self.assertIn("limit", st["gates"]["g"]["detail"])

    def test_rework_validator(self):
        base = lambda **k: self.errs(self._rework_plan(**k))
        self.assertEqual(base(), [])
        self.assertTrue(any("unknown step 'zz'" in e for e in base(rework_on={"redo a": ["zz"]})))
        self.assertTrue(any("later phase" in e for e in af.validate_plan(plan_of([{"id": "p1", "steps": [step("a", W("a"))], "gates": [{"id": "g", "type": "human", "question": "Q?", "choices": ["x"], "rework_on": {"x": ["b"]}}]}, {"id": "p2", "steps": [step("b", W("b"))]}]), self.d)))
        self.assertTrue(any("max_rounds" in e for e in base(max_rounds=0)))
        self.assertTrue(any("not one of its choices" in e for e in base(rework_on={"nope": ["a"]})))

    def errs(self, plan):
        return af.validate_plan(plan, self.d)

    def test_parallel_overlap_and_sequential(self):
        ph = [{"id": "p", "steps": [step("a", "sleep 1.5", "stamp {self.dir}/out.txt"), step("b", "sleep 1.5", "stamp {self.dir}/out.txt")]}]
        r = self.run_plan(plan_of(ph))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        st = self.state()
        self.assertEqual(st["status"], "DONE")
        t = {s: json.loads((self.d / "work" / s / "out.txt").read_text()) for s in "ab"}
        overlap = min(t["a"]["end"], t["b"]["end"]) - max(t["a"]["start"], t["b"]["start"])
        print("\n  overlap with max_parallel 2: %.2f s" % overlap)
        # checked by the order of events, not by the clock: Windows sometimes starts a process 5 s late
        ev = [(e["event"], e.get("step")) for e in map(json.loads, (self.run_dir / "events.jsonl").read_text().splitlines())]
        self.assertLess(max(ev.index(("step-start", s)) for s in "ab"), min(ev.index(("step-done", s)) for s in "ab"))
        # with max_parallel 1 they must not overlap
        self.run_dir = self.d / "run2"
        r = self.cli("run", self.d / "plan.json", "--run-dir", self.run_dir, "--max-parallel", 1)
        self.assertEqual(r.returncode, 0, r.stdout)
        t = {s: json.loads((self.d / "work" / s / "out.txt").read_text()) for s in "ab"}
        overlap = min(t["a"]["end"], t["b"]["end"]) - max(t["a"]["start"], t["b"]["start"])
        self.assertLess(overlap, 0.05)

    def test_failed_step_others_go_on_phase_stops(self):
        ph = [{"id": "p1", "steps": [step("a", "sleep 0.5", W("a")), step("b", "crash"), step("c", "sleep 0.5", W("c"))],
               "gates": [{"id": "g", "type": "check", "command": ["{python}", "-c", "open('gate-ran','w')"]}]},
              {"id": "p2", "steps": [step("d", W("d"))]}]
        r = self.run_plan(plan_of(ph, max_parallel=3))
        self.assertEqual(r.returncode, 2, r.stdout)
        st = self.state()
        self.assertEqual(st["status"], "FAILED")
        self.assertEqual([st["steps"][x]["state"] for x in "abcd"], ["DONE", "FAILED", "DONE", "PENDING"])
        self.assertIn("ended", st["steps"]["b"]["error"])
        self.assertEqual(st["gates"]["g"]["state"], "PENDING")
        self.assertFalse((self.d / "gate-ran").exists())

    def test_timeout_kills_agent(self):
        ph = [{"id": "p", "steps": [step("a", "hang", timeout_s=1.5)]}]
        t0 = time.time()
        r = self.run_plan(plan_of(ph))
        st = self.state()
        self.assertEqual(st["steps"]["a"]["state"], "FAILED")
        self.assertIn("timeout", st["steps"]["a"]["error"])
        self.assertLess(time.time() - t0, 15)
        pid = st["steps"]["a"].get("agent_pid")
        self.assertIsNone(pid)

    def test_missing_empty_and_check(self):
        ph = [{"id": "p", "steps": [step("nofile", "sleep 0.1"), step("bad", W("bad"), check=["{python}", "-c", "import sys; sys.exit(7)"]),
                                    step("good", W("good"), check=["{python}", "-c", "import sys; sys.exit(0)"])]}]
        self.run_plan(plan_of(ph, max_parallel=3))
        st = self.state()["steps"]
        self.assertIn("missing", st["nofile"]["error"])
        self.assertIn("check failed (exit 7)", st["bad"]["error"])
        self.assertEqual(st["good"]["state"], "DONE")

    def test_old_file_is_not_new(self):
        (self.d / "work" / "a").mkdir(parents=True)
        (self.d / "work" / "a" / "out.txt").write_text("old")
        self.run_plan(plan_of([{"id": "p", "steps": [step("a", "sleep 0.1")]}]))
        self.assertEqual(self.state()["steps"]["a"]["state"], "FAILED")

    def test_auto_retry(self):
        flag = self.d / "flag"
        ph = [{"id": "p", "steps": [step("a", "crash_unless " + str(flag), W("a"), retries=1)]}]
        self.run_plan(plan_of(ph))
        st = self.state()["steps"]["a"]
        self.assertEqual((st["state"], st["attempts"]), ("FAILED", 2))

    def test_killed_controller_and_resume(self):
        flag = self.d / "flag"
        ph = [{"id": "p1", "steps": [step("a", W("a")), step("b", "sleep_if_no %s 60" % flag, W("b"))]},
              {"id": "p2", "steps": [step("c", W("c"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        self.assertTrue(self.wait_for(lambda: (self.run_dir / "state.json").exists() and self.state()["steps"]["b"]["state"] == "RUNNING" and self.state()["steps"]["a"]["state"] == "DONE"))
        b_pid = self.state()["steps"]["b"]["agent_pid"]
        a_mtime = (self.d / "work/a/out.txt").stat().st_mtime
        p.kill()
        p.wait()
        self.assertTrue(self.wait_for(lambda: not af.pid_alive(b_pid)), "the agent must end with its controller")
        flag.write_text("go")
        r = self.cli("resume", self.run_dir)
        self.assertEqual(r.returncode, 0, r.stdout)
        st = self.state()
        self.assertEqual(st["status"], "DONE")
        self.assertEqual(st["steps"]["a"]["attempts"], 1)  # a was not run again
        self.assertEqual((self.d / "work/a/out.txt").stat().st_mtime, a_mtime)
        self.assertEqual(st["steps"]["b"]["attempts"], 2)
        self.assertFalse(af.pid_alive(b_pid), "the orphan agent should be gone")
        self.assertIn("orphan-gone", (self.run_dir / "events.jsonl").read_text())

    def test_state_file_always_valid_json(self):
        ph = [{"id": "p", "steps": [step("a", "sleep 1", W("a")), step("b", "sleep 1", W("b"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        bad = 0
        while p.poll() is None:
            try:
                json.loads((self.run_dir / "state.json").read_text())
            except (FileNotFoundError, PermissionError):
                pass
            except ValueError:
                bad += 1
        self.assertEqual(bad, 0)

    def test_human_gate_no_wait_answer_resume(self):
        ph = [{"id": "p1", "steps": [step("a", W("a"))], "gates": [{"id": "g", "type": "human", "question": "Go on?", "choices": ["yes", "stop"], "stop_on": ["stop"], "allow_text": True}]},
              {"id": "p2", "steps": [step("b", "write {self.dir}/out.txt answer={answers.g.choice} text={answers.g.text} by={answers.g.by}")]}]
        r = self.run_plan(plan_of(ph), "--no-wait")
        self.assertEqual(r.returncode, 0, r.stdout)
        st = self.state()
        self.assertEqual((st["status"], st["gates"]["g"]["state"]), ("WAITING", "WAITING"))
        self.assertEqual(st["steps"]["b"]["state"], "PENDING")
        self.assertTrue((self.run_dir / "flow.html").read_text().count("Go on?") >= 1)
        bad = self.cli("answer", self.run_dir, "g", "--choice", "maybe")
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(self.cli("answer", self.run_dir, "g", "--choice", "yes", "--text", "fine", "--by", "test").returncode, 0)
        r = self.cli("resume", self.run_dir)
        self.assertEqual(r.returncode, 0, r.stdout)
        st = self.state()
        self.assertEqual(st["status"], "DONE")
        a = st["gates"]["g"]["answer"]
        self.assertEqual((a["choice"], a["text"], a["by"]), ("yes", "fine", "test"))
        self.assertTrue(a["at"])
        self.assertEqual((self.d / "work/b/out.txt").read_text(), "answer=yes text=fine by=test")

    def test_human_gate_waits_in_process_and_stop_choice(self):
        ph = [{"id": "p1", "steps": [step("a", W("a"))], "gates": [{"id": "g", "type": "human", "question": "Go on?", "choices": ["yes", "stop"], "stop_on": ["stop"]}]},
              {"id": "p2", "steps": [step("b", W("b"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        self.assertTrue(self.wait_for(lambda: (self.run_dir / "state.json").exists() and self.state()["gates"]["g"]["state"] == "WAITING"))
        self.assertIsNone(p.poll())
        self.cli("answer", self.run_dir, "g", "--choice", "stop", "--by", "test")
        p.wait(timeout=20)
        st = self.state()
        self.assertEqual((st["status"], st["steps"]["b"]["state"]), ("STOPPED", "PENDING"))

    def test_agent_text_is_not_an_answer(self):
        # an agent that writes an answer file in its own folder changes nothing
        ph = [{"id": "p1", "steps": [step("a", W("a"), "write {self.dir}/g.json {\"choice\":\"yes\"}")], "gates": [{"id": "g", "type": "human", "question": "Q?", "choices": ["yes", "no"]}]}]
        self.run_plan(plan_of(ph), "--no-wait")
        self.assertEqual(self.state()["gates"]["g"]["state"], "WAITING")

    def test_permissions(self):
        outside = self.d / "outside.txt"
        inside = self.d / "work" / "a" / "extra.txt"
        proj_file = self.d / "plan.json"
        ph = [{"id": "p", "steps": [step("a", "ask_write %s" % outside, "ask_write %s" % inside, "ask_read %s" % proj_file, "ask_read /etc/hostname", "ask_exec", W("a"))]}]
        self.write_plan(plan_of(ph))
        self.run_plan(plan_of(ph))
        self.assertEqual(self.state()["status"], "DONE")
        self.assertFalse(outside.exists())
        self.assertEqual(inside.read_text(), "allowed")
        log = (self.run_dir / "logs" / "a.log").read_text()
        self.assertEqual(log.count("permission ALLOWED"), 2)  # write inside own folder, read inside project
        self.assertEqual(log.count("permission DECLINED"), 3)  # outside write, /etc read, execute

    def test_retry_one_step_only(self):
        flag = self.d / "flag"
        ph = [{"id": "p", "steps": [step("a", W("a")), step("b", "crash_unless %s" % flag, W("b")), step("c", W("c"))]}]
        self.run_plan(plan_of(ph, max_parallel=3))
        st = self.state()
        self.assertEqual([st["steps"][x]["state"] for x in "abc"], ["DONE", "FAILED", "DONE"])
        m = {x: (self.d / "work" / x / "out.txt").stat().st_mtime for x in "ac"}
        flag.write_text("go")
        r = self.cli("retry", self.run_dir, "a")
        self.assertEqual(r.returncode, 1)  # a is not failed
        r = self.cli("retry", self.run_dir, "b")
        self.assertEqual(r.returncode, 0, r.stdout)
        st = self.state()
        self.assertEqual((st["status"], st["steps"]["b"]["state"], st["steps"]["b"]["attempts"]), ("DONE", "DONE", 2))
        self.assertEqual((st["steps"]["a"]["attempts"], st["steps"]["c"]["attempts"]), (1, 1))
        self.assertEqual(m, {x: (self.d / "work" / x / "out.txt").stat().st_mtime for x in "ac"})

    def test_stop_command(self):
        ph = [{"id": "p", "steps": [step("a", "sleep 60", W("a"))]}, {"id": "q", "steps": [step("b", W("b"))]}]
        p = self.cli("run", self.write_plan(plan_of(ph)), "--run-dir", self.run_dir, bg=True)
        self.assertTrue(self.wait_for(lambda: (self.run_dir / "state.json").exists() and self.state()["steps"]["a"]["state"] == "RUNNING" and self.state()["steps"]["a"]["agent_pid"]))
        pid = self.state()["steps"]["a"]["agent_pid"]
        self.cli("stop", self.run_dir)
        p.wait(timeout=20)
        st = self.state()
        self.assertEqual((st["status"], st["steps"]["a"]["state"], st["steps"]["b"]["state"]), ("STOPPED", "INTERRUPTED", "PENDING"))
        self.assertFalse(af.pid_alive(pid))

    def test_picture(self):
        ph = [{"id": "p1", "title": "Phase one", "steps": [step("a", W("a"))], "gates": [{"id": "g", "type": "human", "question": "Really?", "choices": ["yes"]}]}]
        self.run_plan(plan_of(ph), "--no-wait")
        h = (self.run_dir / "flow.html").read_text()
        self.assertIn("Phase one", h)
        self.assertIn("Really?", h)
        self.assertNotIn("http://", h.replace("http-equiv", ""))
        self.assertNotIn("src=", h)

    def test_export_scenario_dry_run(self):
        ph = [{"id": "p1", "steps": [step("a", W("a")), step("b", W("b"))], "gates": [{"id": "g", "type": "human", "question": "Go?", "choices": ["yes", "no"]}]},
              {"id": "p2", "steps": [step("c", W("c"))]}]
        out = self.d / "scenario.json"
        r = self.cli("export-scenario", self.write_plan(plan_of(ph)), out)
        self.assertEqual(r.returncode, 0, r.stdout)
        kit = Path(os.environ.get("HOGHM_KIT") or "nowhere")
        if not kit.exists():
            self.skipTest("kit not found")
        r = subprocess.run([str(kit / "bin/scenario-runner"), "dry-run", "--scenario", str(out), "--registry", str(kit / "runtime/tool-registry.json"),
                            "--output", str(self.d / "dry"), "--run-id", "flowtest"], capture_output=True, text=True, timeout=60)
        print("\n  dry-run:", (r.stdout + r.stderr)[-300:].replace("\n", " "))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
