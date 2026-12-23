"""The step that commits, in the plan that makes a new version: what it refuses, and what stays out of main. A small repository, no agent, no build:
    python3 -B -m unittest tests.test_release"""
import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY = "sk-" + "a1b2c3" * 6


class Release(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name) / "repo"
        shutil.copytree(ROOT / "tools/release", self.d / "tools/release", ignore=shutil.ignore_patterns("__pycache__"))
        for f, words in (("app/VERSION", "0.5.0\n"), (".gitignore", ".release/\n__pycache__/\n"), ("hoghm.py", "one\n"), ("tests/test_old.py", "pass\n"),
                         (".release/private-words.txt", "zorvak\n"), (".release/place.json", '{"author": ["Ani", "ani@example.com"]}'), (".release/words/notes.md", "- It counts better now.\n")):
            (self.d / f).parent.mkdir(parents=True, exist_ok=True)
            (self.d / f).write_text(words)
        self.git("init", "-q", "-b", "main")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "first")
        self.round = {"id": "abc", "round": 1, "base": self.git("rev-parse", "HEAD").strip(), "counts": {"version": "0.5.0"}, "home": str(self.d), "at": "2026-12-20T10:00:00", "new": None, "why": None}
        self.write("round.json", self.round)
        self.assertEqual(self.step("begin")[0], 0)
        (self.d / "hoghm.py").write_text("two\n")

    def git(self, *a):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "core.autocrlf=false", *a], cwd=self.d, env=env, check=True, capture_output=True, text=True, encoding="utf-8").stdout

    def write(self, name, data):
        (self.d / ".release" / name).write_text(json.dumps(data))

    def step(self, *a):
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", "tools/release/release.py", *a], cwd=self.d, capture_output=True, text=True, encoding="utf-8")
        return r.returncode, r.stdout + r.stderr

    def refused(self, *words):
        before = self.git("rev-parse", "HEAD")
        code, said = self.step("commit", ".release/words")
        self.assertEqual((code, said.strip().splitlines()[-1]), (1, "red"), said)
        for w in words:
            self.assertIn(w, said)
        self.assertEqual(self.git("rev-parse", "HEAD"), before)
        self.assertIn(words[0], self.step("tested")[1])  # whoever reviews and repairs learns it
        return said

    def test_good(self):
        (self.d / "tests/test_new.py").write_text("pass\n")
        code, said = self.step("commit", ".release/words")
        self.assertEqual(code, 0, said)
        self.assertEqual(self.git("log", "-1", "--format=%s|%b|%an").strip(), "Hoghm 0.5.1, round 1: what Main has chosen|- It counts better now.\n|Ani")
        self.assertEqual(self.git("branch", "--show-current").strip(), "round-abc")
        self.assertIn("Nothing private found.", said)
        self.assertIn("Nothing new to save", self.step("commit", ".release/words")[1])  # twice does no harm

    def test_who_judges_is_left_alone(self):
        (self.d / "tests/test_old.py").write_text("changed\n")
        self.refused("must stay as they are: tests/test_old.py")

    def test_no_module_beside_the_judges(self):
        """Python would take it for its own one, and the check for private things would be the agent's."""
        (self.d / "tools/release/zipfile.py").write_text("pass\n")
        self.refused("must stay as they are: tools/release/zipfile.py")
        self.git("reset", "-q")
        with open(self.d / ".gitignore", "a") as f:
            f.write("zipfile.py\n")
        self.refused("Git ignores these files, but they would be used: tools/release/zipfile.py")
        (self.d / "tools/release/zipfile.py").unlink()
        self.refused("must stay as they are: .gitignore")

    def test_an_address_that_can_not_stand_in_git(self):
        """It would make every commit of the round red, and no agent could repair that."""
        self.write("place.json", {"author": ["Ani", "ani@" + "post.am"]})
        code, said = self.step("begin")
        self.assertIn("can't stand in Git", said)
        self.assertNotIn("post.am", said)

    def test_no_build_says_why(self):
        self.assertEqual(self.step("commit", ".release/words")[0], 0)
        self.write("place.json", {"author": ["Ani", "ani@example.com"], "embed": "nowhere.zip"})
        self.assertEqual(self.step("build")[1].strip().splitlines()[-1], "red")  # this small repository has no plugin
        self.assertIn("There is no ZIP: the build failed while packing", self.step("tested")[1])

    def test_private_things(self):
        (self.d / "hoghm.py").write_text("key " + KEY)
        self.assertNotIn(KEY, self.refused("hoghm.py:1: a key or token"))
        (self.d / "hoghm.py").write_text("two\n")
        (self.d / ".release/words/notes.md").write_text("Made for Zorvak.")
        self.refused("one of the user's own words")

    def test_committed_past_the_plan(self):
        (self.d / "hoghm.py").write_text("key " + KEY)
        self.git("commit", "-qam", "by an agent itself")
        self.refused("hoghm.py:1: a key or token")
        (self.d / "hoghm.py").write_text("two\n")
        self.git("commit", "-qam", "a later one takes it out")
        self.refused("is in Git already", "hoghm.py:1: a key or token (in commit ")  # it is still in the history

    def rows(self, *how):
        (self.d / "docs").mkdir(exist_ok=True)
        (self.d / "docs/ACCEPTANCE-0.6.0.md").write_text("| No. | Requirement | Shown by |\n|---|---|---|\n" + "".join("| %d | It can %d | %s |\n" % (i, i, h) for i, h in enumerate(how, 1)))

    def built(self):
        """A commit with the list, and a ZIP of it (that is no ZIP). The number of the ZIP."""
        import hashlib
        (self.d / "app/VERSION").write_text("0.6.0\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "work")
        z = self.d / ".release/x.zip"
        z.write_text("zip")
        n = hashlib.sha256(b"zip").hexdigest()
        self.write("build.json", {"zip": str(z), "sha256": n, "number": n[:12], "version": "0.6.0", "commit": self.git("rev-parse", "HEAD").strip()})
        (self.d / ".release/results" / n[:12]).mkdir(parents=True)
        (self.d / ".release/logs").mkdir()
        return n[:12]

    def test_every_new_requirement(self):
        """A line that nothing shows is red, and so is one whose test is red or skips itself."""
        (self.d / "tests/test_new.py").write_text("import unittest\nclass T(unittest.TestCase):\n    def test_a(self): pass\n    def test_b(self): self.fail('x')\n    @unittest.skip('y')\n    def test_c(self): pass\n")
        rows = self.rows
        rows("`test_new.T.test_a`, `panel: the list`, `user: Air itself`", "`real: main`")
        n = self.built()
        (self.d / ".release/logs/ideatest.txt").write_text("PASS the list is there\n")
        self.assertIn("1 FAILED   It can 1 -- not shown: panel: the list", self.step("accept")[1])  # that panel test was not green as a whole, or belongs to another ZIP
        self.write("results/%s/ideatest.json" % n, {"good": True})
        code, said = self.step("accept")
        self.assertEqual(code, 1)
        self.assertIn("1 passed   It can 1 -- only the user can see: Air itself", said)
        self.assertIn("2 FAILED   It can 2 -- not shown: real: main", said)
        self.write("results/%s/real-main.json" % n, {"good": True})
        self.assertEqual(self.step("accept")[0], 0)
        for how in ("", "`test_new.T.test_b`", "`test_new.T.test_c`", "`test_new.T.test_d`"):
            rows(how)
            self.assertEqual(self.step("accept")[1].strip().splitlines()[-1], "red", how)

    def test_the_real_checks_run_for_this_zip(self):
        """accept starts real.py for what has no real result of this ZIP yet; a played result doesn't count, and a good one is not paid for twice. step: another step of the plan for this ZIP."""
        self.rows("`real: main`, `step: market`")
        n = self.built()
        res = self.d / ".release/results" / n / "real-main.json"
        code, said = self.step("accept")
        self.assertEqual(code, 1)
        self.assertIn("1 FAILED   It can 1 -- not shown: real: main (the ZIP can't be opened: ", said)  # real.py has tried it, and says why not
        self.assertIn(", step: market", said)
        self.assertFalse(json.loads(res.read_text())["good"])
        res.write_text(json.dumps({"good": True, "played": True, "why": "test agents"}))
        self.write("results/%s/market.json" % n, {"good": True})
        self.assertEqual(self.step("accept")[0], 1)
        self.assertFalse(json.loads(res.read_text())["played"])  # tried again for real
        res.write_text(json.dumps({"good": True, "why": "seen"}))
        self.assertEqual(self.step("accept")[0], 0)
        self.assertEqual(json.loads(res.read_text()), {"good": True, "why": "seen"})


    def test_the_plan_for_work_that_is_made_already(self):
        f = self.d / ".release/short.json"
        self.assertEqual(self.step("check-plan", str(f))[0], 0)
        d = json.loads(f.read_text())
        names = [s["step"] for s in d["steps"]]
        self.assertEqual((names[0], names[1:4], "change" in names), ("begin", ["risk", "notes", "commit"], False))
        self.assertLess(names.index("talk"), names.index("accept"))
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "app/hoghm.py"), "make", str(f)], capture_output=True, text=True, encoding="utf-8")
        self.assertTrue(r.returncode == 0 or "supervisor" in r.stderr, r.stderr)  # the listening agent comes from a Library

    def test_what_came_after_the_tests_is_not_in_main(self):
        self.assertEqual(self.step("commit", ".release/words")[0], 0)
        tested = self.git("rev-parse", "HEAD").strip()
        self.write("build.json", {"commit": tested})
        self.write("result.json", dict(self.round, new="0.5.1", counts="0.5.1"))
        (self.d / "hoghm.py").write_text("late\n")
        self.git("commit", "-qam", "somebody goes on")
        (self.d / "hoghm.py").write_text("later\n")
        code, said = self.step("assess", "x")
        self.assertEqual(code, 0, said)
        self.assertEqual((self.git("branch", "--show-current").strip(), self.git("show", "HEAD:hoghm.py"), self.git("rev-parse", "hoghm-0.5.1").strip()), ("main", "two\n", tested))
        self.assertIn("later", (self.d / ".release/left/round-abc.patch").read_text())
        self.assertIn("came after the tests are not in main", next((self.d / "docs/rounds").glob("*.md")).read_text())
        self.assertTrue((self.d / ".release/main.bundle").is_file())
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_ignored_notes_stay_out_of_git(self):
        with open(self.d / ".git/info/exclude", "a") as f:
            f.write("/docs/\n")
        self.assertEqual(self.step("commit", ".release/words")[0], 0)
        self.write("build.json", {"commit": self.git("rev-parse", "HEAD").strip()})
        self.write("result.json", dict(self.round, new="0.5.1", counts="0.5.1"))
        code, said = self.step("assess", "x")
        self.assertEqual(code, 0, said)
        self.assertEqual(len(list((self.d / "docs/rounds").glob("*.md"))), 1)
        self.assertEqual((self.git("ls-files", "docs"), self.git("status", "--porcelain")), ("", ""))


class Real(unittest.TestCase):
    """tools/release/real.py, with test agents or with none: an honest no, and a yes only for what was seen."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        (self.d / "home").mkdir()
        (self.d / "tmp").mkdir()

    def real(self, app, *names, played=True, records=None, code=0):
        """{name: its result}. No agent program can be found: an empty home, PATH and cache."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("HOGHM_", "AIR_", "CODEX_", "XDG_", "LOCALAPPDATA"))}
        env.update(HOME=str(self.d / "home"), PATH=str(self.d / "home"), TMPDIR=str(self.d / "tmp"))
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "tools/release/real.py"), app, self.d / "work", self.d / "out", *names, *(["--played"] if played else []), *(["--records", records, "--lab", self.d] if records else [])],
                           env=env, capture_output=True, text=True, encoding="utf-8", timeout=600)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return {n: json.loads((self.d / "out" / ("real-%s.json" % n)).read_text(encoding="utf-8")) for n in names}

    def packed(self):
        from tests.test_keeper import LEFT_OUT
        shutil.copytree(ROOT / "app", self.d / "app", ignore=lambda folder, names: [n for n in names if n in LEFT_OUT or n.endswith(".md") and Path(folder) == ROOT])
        (self.d / "app/BUILD").write_text("app-0.6.0-test\n")
        return self.d / "app"

    def test_without_an_agent_program_it_says_why(self):
        got = self.real(ROOT / "app", "review", "ask", "ticks", "open", "main", "demos", "examples", "nothing", played=False)
        self.assertEqual({n: x["good"] for n, x in got.items()}, dict.fromkeys(got, False))
        for n in ("review", "ask", "ticks", "open", "main", "demos"):
            self.assertIn("no agent program for", got[n]["why"])
        self.assertIn("need a real run, but this PC has no agent program", got["examples"]["why"])
        self.assertIn("There is no check 'nothing'", got["nothing"]["why"])
        (self.d / "x.zip").write_text("no zip")
        self.assertIn("the ZIP can't be opened", self.real(self.d / "x.zip", "hello", played=False, code=1)["hello"]["why"])

    def test_played_through(self):
        got = self.real(self.packed(), "review", "ask", "bounce", "ticks", "hello", "pages", "open")
        self.assertEqual({n: (x["good"], x["played"]) for n, x in got.items()}, {**dict.fromkeys(got, (True, True)), "open": (False, True)}, json.dumps(got, indent=1))
        self.assertIn("Before Start: nothing had worked", got["review"]["why"])
        self.assertIn("who: Pick the price, step 1 of 1; why: prices.txt has two prices", got["ask"]["why"])
        self.assertIn("questions that reached Main: 1", got["bounce"]["why"])
        self.assertIn("3 findings could be ticked; '1, 3' was taken; DONE", got["ticks"]["why"])
        self.assertIn("with no question to a model", got["hello"]["why"])
        self.assertEqual(got["review"]["models"], ["codex gpt-6.1-terra low"])
        self.assertEqual(got["hello"]["models"], ["codex gpt-6.2-sol low (the helper hoghm)"])

    def test_examples_by_their_recorded_runs(self):
        """A recorded run counts when its round is this version and the example's files are the same (its page ABOUT.md aside); the Ignite example's in any case."""
        import importlib.util
        spec = importlib.util.spec_from_file_location("real", ROOT / "tools/release/real.py")
        real = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(real)
        app, runs = self.d / "app", []
        (app / "library/examples").mkdir(parents=True)
        (app / "VERSION").write_text("0.6.0\n")
        for n in ("build-and-prove", "compare-two", "ignite-race", "investigate-then-plan", "review-and-repair"):
            x = app / "library/examples" / n
            (x / "plan").mkdir(parents=True)
            (x / "workspace.json").write_text("{}")
            (x / "plan/short.json").write_text('{"name": "%s"}' % n)
            (x / "ABOUT.md").write_text("About it.")
            run = self.d / "runs" / n
            run.mkdir(parents=True)
            (run / "events.jsonl").write_text('{"event": "run-started"}\n{"event": "run-done"}\n')
            (run / "state.json").write_text('{"over": "DONE"}')
            runs.append({"example": n, "round": "0.6.0", "digest": "any" if n == "ignite-race" else real.digest(x), "at": "2026-12-20T20:52:22Z", "end": "DONE", "seconds": 100, "who": ["claude opus low"], "run": "runs/" + n})
        rec = self.d / "records.json"
        rec.write_text(json.dumps({"runs": runs}))
        x = self.real(app, "examples", records=rec)["examples"]
        self.assertTrue(x["good"], x)
        self.assertIn("5 examples. build-and-prove: recorded run of 2026-12-20 20:52, DONE in 100 s (claude opus low)", x["why"])
        (app / "library/examples/review-and-repair/ABOUT.md").write_text("About it, with the numbers of a run.")
        (app / "library/examples/ignite-race/plan/short.json").write_text("{}")
        self.assertTrue(self.real(app, "examples", records=rec)["examples"]["good"])
        (app / "library/examples/review-and-repair/plan/short.json").write_text("{}")
        self.assertEqual(self.real(app, "examples", records=rec)["examples"]["why"], "review-and-repair would need a real run, which can't be played")
        (app / "library/examples/review-and-repair/plan/short.json").write_text('{"name": "review-and-repair"}')
        (self.d / "runs/compare-two/state.json").write_text('{"over": "FAILED"}')
        self.assertIn("compare-two would need a real run", self.real(app, "examples", records=rec)["examples"]["why"])
        rec.write_text(json.dumps({"runs": [dict(r, round="0.5.1") for r in runs]}))
        self.assertIn("build-and-prove, compare-two, investigate-then-plan, review-and-repair would need", self.real(app, "examples", records=rec)["examples"]["why"])

if __name__ == "__main__":
    unittest.main()
