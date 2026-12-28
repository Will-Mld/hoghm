"""The keeper: which version runs, a new one on trial, the way back, the outer loop. No model:
    python3 -B -m unittest tests.test_keeper"""
import contextlib, hashlib, io, json, os, re, shutil, signal, subprocess, sys, tarfile, time, unittest, zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hoghm import ROOT, Base  # noqa: E402
import hoghm_home  # noqa: E402
import hoghm_keeper as keeper  # noqa: E402

LEFT_OUT = ("tests", "docs", "idea-plugin", "idea-plugin-tests", "tools", ".git", "__pycache__", "evidence", ".hoghm", ".release", ".idea")


class Kept(Base):
    def setUp(self):
        super().setUp()
        self.h = self.d / "my home"
        (self.d / "user").mkdir()
        p = mock.patch.dict(os.environ, {"HOGHM_HOME": str(self.h), "HOME": str(self.d / "user"), "USERPROFILE": str(self.d / "user")})
        p.start()
        self.addCleanup(p.stop)

    def packed(self, version, change=None):
        """A whole packed Hoghm. change: {file: f(text) -> text}"""
        d = self.d / ("zip-" + version)
        shutil.copytree(ROOT, d, ignore=lambda folder, names: [n for n in names if n in LEFT_OUT or n.endswith(".md") and Path(folder) == ROOT])
        for name, f in (change or {}).items():
            (d / name).write_text(f((d / name).read_text(encoding="utf-8")), encoding="utf-8")
        (d / "VERSION").write_text(version + "\n")
        (d / "BUILD").write_text("app-%s-x\n" % version)
        return d

    def me(self, *args, code=0):
        """The keeper of the home, as a program of its own."""
        r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(self.h / "keeper" / "keeper.py"), "--home", str(self.h), *map(str, args)], capture_output=True, text=True, encoding="utf-8", cwd=self.d)
        self.assertEqual(r.returncode, code, r.stdout + r.stderr)
        return r.stdout

    def put(self, folder, *more):
        keeper.move_in(self.h, ROOT / "hoghm_keeper.py")
        return json.loads(self.me("put", folder, "--json", *more))

    def counts(self):
        return keeper.load(self.h)["version"]

    def hoghm(self, *args):
        """What the user types."""
        env = {k: v for k, v in os.environ.items() if k != "HOGHM_HOME"}
        return subprocess.run([str(self.h / "bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm")), *map(str, args)], capture_output=True, text=True, encoding="utf-8", env=env, cwd=self.d)


class Versions(Kept):
    def test_a_good_one_counts_and_the_one_before_stays(self):
        x = self.put(self.packed("0.4.1"))
        self.assertEqual((x["version"], x["note"], x["before"]), ("0.4.1", None, None))
        x = self.put(self.packed("0.4.2"))
        self.assertEqual((x["version"], x["note"], x["before"]), ("0.4.2", None, "0.4.1"))
        self.assertIn("version 0.4.2", self.hoghm("home").stdout)
        self.assertIn("app-0.4.2-x", (self.h / "AGENTS.md").read_text(encoding="utf-8"))
        # the user goes back; the plugin, which still has 0.4.2, doesn't bring it in again
        self.assertIn("0.4.1 counts now", self.hoghm("home", "use", "before").stdout)
        x = self.put(self.d / "zip-0.4.2")
        self.assertEqual(x["version"], "0.4.1")
        self.assertIn("you went to another version", x["note"])
        self.assertIn("0.4.2 counts now", self.hoghm("home", "use", "0.4.2").stdout)
        self.assertIsNone(self.put(self.d / "zip-0.4.2")["note"])

    def test_a_broken_one_never_counts(self):
        self.put(self.packed("0.4.1"))
        for version, change, word in (("0.4.2", {"hoghm.py": lambda s: "import nothing_like_this\n" + s}, "nothing_like_this"),
                                      ("0.4.3", {"hoghm_make.py": lambda s: s.replace("def make(", "def make_other(")}, "make"),
                                      ("0.4.4", {"hoghm.py": lambda s: s.replace('"event": "run-created"', '"event": "run-begun"').replace('== "run-created"', '== "run-begun"')}, "0.4.4")):
            with self.subTest(version):
                x = self.put(self.packed(version, change))
                self.assertEqual((x["version"], self.counts()), ("0.4.1", "0.4.1"))
                self.assertIn("did not pass its trial", x["note"])
                self.assertIn(word, x["note"])
                self.assertIn("not used", self.hoghm("home").stdout)
        began = time.time()
        self.assertIn("is not used", self.put(self.d / "zip-0.4.2")["note"])  # asked once, remembered
        self.assertLess(time.time() - began, 5)

    def test_it_never_replaces_the_keeper(self):
        self.put(self.packed("0.4.1"))
        f = self.h / "keeper" / "keeper.py"
        was, start = f.read_bytes(), (self.h / "bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm")).read_bytes()
        x = self.packed("0.4.2", {"hoghm_keeper.py": lambda s: s + "\nraise SystemExit(9)\n"})
        env = dict(os.environ)
        r = subprocess.run([sys.executable, "-B", str(x / "hoghm.py"), "home", "install", "--json"], capture_output=True, text=True, env=env)
        self.assertEqual(f.read_bytes(), was)
        self.assertEqual((self.h / "bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm")).read_bytes(), start)
        self.assertEqual(self.counts(), "0.4.1", r.stderr)  # it can't even be imported
        with self.assertRaisesRegex(keeper.Trouble, "fails its own test"):
            (x / "other.py").write_text((ROOT / "hoghm_keeper.py").read_text(encoding="utf-8").replace("def pick(h):", "def pick(h):\n    return {}\n\n\ndef pick_(h):"), encoding="utf-8")
            keeper.renew(self.h, x / "other.py")
        self.assertEqual(f.read_bytes(), was)
        keeper.renew(self.h, ROOT / "hoghm_keeper.py")
        self.assertTrue((self.h / "keeper" / "keeper.before.py").is_file())

    def test_on_trial(self):
        """Silence is a no; a version that breaks on trial goes, and the command is done by the one before."""
        self.put(self.packed("0.4.1"))
        new = self.packed("0.4.2")
        self.assertTrue(self.put(new, "--trial", "5")["onTrial"])
        self.me("healthy", "app-0.4.2-x")
        self.assertFalse(json.loads(self.me("state", "--json"))["onTrial"])
        self.put(self.packed("0.4.0"), "--again")
        self.put(new, "--again")
        self.me("back", "for the test")
        self.assertEqual(keeper.load(self.h)["version"], "0.4.0")
        self.assertIsNone(keeper.load(self.h)["before"])
        self.put(self.d / "zip-0.4.1", "--again")
        self.put(new, "--again")
        self.me("back", "for the test")
        self.assertEqual((self.counts(), keeper.load(self.h)["before"]["version"]), ("0.4.1", "0.4.0"))
        self.assertEqual(self.put(new, "--trial", "0.0001", "--again")["version"], "0.4.2")
        time.sleep(0.1)
        self.me("healthy", "app-0.4.2-x", code=1)  # too late
        self.assertIn("version 0.4.1", self.hoghm("home").stdout)
        self.assertIn("nobody said in time", keeper.load(self.h)["refused"]["app-0.4.2-x"]["why"])
        self.assertEqual(self.put(new, "--trial", "5", "--again")["version"], "0.4.2")
        (self.h / "app" / "app-0.4.2-x" / "hoghm.py").write_text("import nothing_like_this")
        r = self.hoghm("home")
        self.assertIn("version 0.4.1", r.stdout)
        self.assertIn("An older version does the work", r.stderr)
        self.assertEqual(self.counts(), "0.4.1")

    def test_whatever_is_lost_something_still_works(self):
        self.put(self.packed("0.4.1"))
        self.put(self.packed("0.4.2"))
        app = self.h / "app" / "app-0.4.2-x"
        keep = (app / "hoghm.py").read_text(encoding="utf-8")
        (app / "hoghm.py").write_text("import nothing_like_this")  # proven, and broken for a moment: not sent away
        self.assertEqual((self.hoghm("library").returncode, self.counts()), (0, "0.4.2"))
        (app / "hoghm.py").write_text(keep, encoding="utf-8")
        (self.h / "home.json").write_text('{"version": "0.4')
        self.assertIn("version 0.4.1", self.hoghm("home", "--json").stdout.replace('"version": "', "version "))
        for name in ("home.json", "home.json.before"):
            (self.h / name).unlink(missing_ok=True)
        self.assertEqual(self.hoghm("library").returncode, 0)  # nothing is written down any more: the newest that is whole
        self.put(self.d / "zip-0.4.2")
        shutil.rmtree(app)
        self.assertEqual(self.hoghm("library").returncode, 0)

    def test_a_run_goes_on_with_its_version(self):
        self.put(self.packed("0.4.1"))
        p = self.d / "shop"
        p.mkdir()
        (p / "short.json").write_text(json.dumps(keeper.SMALL))
        plan = self.hoghm("make", p / "short.json").stdout.splitlines()[0]
        run = p / ".hoghm" / "r"
        self.hoghm("run", plan, "--project", p, "--run-dir", run, "--start-now", "--no-wait")
        self.assertEqual(self.put(self.packed("0.4.2"), "--project", p)["version"], "0.4.2")
        self.hoghm("answer", run, "ok", "--action", "RESUME", "--words", "yes", "--message-id", "t")
        r = self.hoghm("resume", run, "--no-wait")
        self.assertIn("started by app-0.4.1-x and goes on with it", r.stderr, (r.returncode, r.stdout))
        self.assertIn("DONE", self.hoghm("runs", "--project", p).stdout)

    @unittest.skipUnless(subprocess.run(["git", "-C", str(ROOT), "rev-parse", "-q", "--verify", "hoghm-0.5.1^{commit}"], capture_output=True).returncode == 0, "this clone has no tag hoghm-0.5.1")
    def test_from_0_5_1(self):
        """The real 0.5.1, from its tag: a run that waits for its question, and the chat with Hoghm. Then this version comes in, as the plugin brings it.
        The run goes on with 0.5.1, the chat is the same one, and the user can go back to 0.5.1."""
        with tarfile.open(fileobj=io.BytesIO(subprocess.run(["git", "-C", ROOT.parent, "archive", "hoghm-0.5.1"], capture_output=True, check=True).stdout)) as t:
            t.extractall(self.d / "tag", filter="data")
        old = self.d / "zip-0.5.1"
        shutil.copytree(self.d / "tag", old, ignore=lambda folder, names: [n for n in names if n in LEFT_OUT or n.endswith(".md") and Path(folder) == self.d / "tag"])
        (old / "BUILD").write_text("app-0.5.1-x\n")
        env = {k: v for k, v in os.environ.items() if k != "HOGHM_NO_HELPERS"}  # the chat with Hoghm needs its program
        install = lambda app: json.loads(subprocess.run([sys.executable, "-X", "utf8", "-B", str(app / "hoghm.py"), "home", "install", "--json"], capture_output=True, text=True, check=True, env=env, cwd=self.d).stdout)  # noqa: E731
        hoghm = lambda *a: subprocess.run([str(self.h / "bin/hoghm"), *map(str, a)], capture_output=True, text=True, encoding="utf-8", env={k: v for k, v in env.items() if k != "HOGHM_HOME"}, cwd=self.d)  # noqa: E731
        self.assertEqual(install(old)["version"], "0.5.1")
        p = self.d / "shop"
        (p / ".hoghm/library/agents").mkdir(parents=True)
        (p / ".hoghm/library/agents/hoghm.json").write_text(json.dumps({"about": "Helps", "onCall": True, "agent": {"agent": "fake-keep"}}))
        self.assertEqual(hoghm("fix", "air-hoghm", "--project", p).returncode, 0)
        before = json.loads(hoghm("helpers", "chat", "--project", p, "--json").stdout)
        self.assertTrue(before["session"], before)
        (p / "short.json").write_text(json.dumps(keeper.SMALL))
        run = p / ".hoghm" / "r"
        hoghm("run", hoghm("make", p / "short.json").stdout.splitlines()[0], "--project", p, "--run-dir", run, "--no-wait")
        self.assertIn("ok", json.loads(hoghm("where", run, "--json").stdout)["now"])
        hoghm("helpers", "stop", "--project", p)
        now = (ROOT / "VERSION").read_text().strip()
        x = install(self.packed(now))
        self.assertEqual((x["version"], x["before"]), (now, "0.5.1"))
        self.assertEqual(json.loads(hoghm("helpers", "chat", "--project", p, "--json").stdout)["session"], before["session"])
        self.assertEqual(hoghm("answer", run, "ok", "--action", "RESUME", "--words", "yes", "--message-id", "t").returncode, 0)
        self.assertIn("started by app-0.5.1-x and goes on with it", hoghm("resume", run, "--no-wait").stderr)
        hoghm("helpers", "stop", "--project", p)
        self.assertIn("0.5.1 counts now", hoghm("home", "use", "before").stdout)
        self.assertRegex(hoghm("runs", "--project", p).stdout, r"(?m)^DONE .*%s$" % re.escape(str(run)))  # 0.5.1 shows the run, done
        self.assertIn("version 0.5.1", hoghm("home").stdout)


class Outer(Kept):
    """The outer loop with a played workflow: inner.py makes a ZIP of the next version and waits for the user once."""
    INNER = r'''
import hashlib, json, subprocess, sys, time, zipfile
from pathlib import Path
p, home = Path.cwd(), Path.cwd() / ".release"
r = json.loads((home / "round.json").read_text())
git = lambda *a: subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=p, check=True, capture_output=True, text=True).stdout.strip()
said = home / ("said-%d" % r["round"])
if sys.argv[1:] == ["answered"]:
    sys.exit(not said.exists())
open(home / "calls.txt", "a").write("inner\n")
time.sleep(float((home / "slow").read_text()) if (home / "slow").exists() else 0)
if not said.exists():
    sys.exit(3)
how = said.read_text()
if how == "no":
    sys.exit(0)
(p / "VERSION").write_text("0.5.%d\n" % r["round"])
if how == "bends":
    (p / "tests/t.py").write_text("pass")
if how in ("adds", "adds-test"):
    (p / "tests" / ("zipfile.py" if how == "adds" else "test_new.py")).write_text("pass")
git("add", "-A", "VERSION", "tests"); git("commit", "--allow-empty", "-qm", "new")
z = home / ("%d.zip" % r["round"])
with zipfile.ZipFile(z, "w") as f:
    for n in git("ls-files").splitlines():
        if not n.startswith("tests"):
            f.write(p / n, "hoghm-idea/app/" + n)
    f.writestr("hoghm-idea/app/BUILD", "app-0.5.%d-x" % r["round"])
    if how == "other":
        f.writestr("hoghm-idea/app/more.py", "x")
json.dump({"round": r["id"], "zip": str(z), "sha256": hashlib.sha256(z.read_bytes()).hexdigest(), "version": "0.5.%d" % r["round"], "commit": git("rev-parse", "HEAD"), "words": "" if how == "silent" else "yes"}, open(home / "offer.json", "w"))
'''

    def setUp(self):
        super().setUp()
        self.p = self.packed("0.5.0")
        (self.p / "BUILD").unlink()
        (self.p / "tests").mkdir()
        (self.p / "tests/t.py").write_text("assert 1")
        (self.p / ".release").mkdir()
        (self.p / ".release/inner.py").write_text(self.INNER)
        (self.p / ".gitignore").write_text(".release/\n__pycache__/\n")
        for a in (["init", "-q"], ["config", "core.autocrlf", "false"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "first"]):
            subprocess.run(["git", *a], cwd=self.p, check=True, capture_output=True)
        self.put(self.packed("0.4.9"))
        self.l = self.h / "keeper/loops/own"
        self.l.mkdir(parents=True)

    def conf(self, healthy="pass", **more):
        (self.l / "loop.json").write_text(json.dumps({"project": str(self.p), "inner": [sys.executable, "-B", ".release/inner.py"], "innerMinutes": 2, "offer": ".release/offer.json", "look": 0.2, "rounds": 1,
                                                      "healthy": [{"name": "It lives", "command": [sys.executable, "-c", healthy], "minutes": 1}], "protected": ["tests"], "mayAdd": r"tests/test_\w+\.py", **more}))

    def say(self, word, n=1):
        (self.p / ".release" / ("said-%d" % n)).write_text(word)

    def start(self):
        p = subprocess.Popen([sys.executable, "-X", "utf8", "-B", str(self.h / "keeper/keeper.py"), "--home", str(self.h), "loop", "start", "own"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", cwd=self.d)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.stdout.close(), p.wait()))
        return p

    def whole(self):
        p = self.start()
        out = p.communicate(timeout=120)[0]
        self.assertEqual(p.returncode, 0, out)
        return out

    def until(self, what, f, seconds=40):
        end = time.time() + seconds
        while not f():
            self.assertLess(time.time(), end, what)
            time.sleep(0.05)

    def log(self):
        return (self.l / "log.jsonl").read_text(encoding="utf-8") if (self.l / "log.jsonl").exists() else ""

    def test_a_round(self):
        self.conf(assess=[sys.executable, "-c", "import json,sys; d=json.load(open('.release/result.json')); open('.release/seen','w').write('%s %s' % (d['new'], d['counts']))"])
        p = self.start()
        self.until("it waits for the user", lambda: "waits for the user" in self.log())
        self.assertIn("waits for your answer", self.me("loop", "where", "own"))
        self.assertEqual(self.counts(), "0.4.9")
        self.me("loop", "start", "own", code=2)  # only one
        self.say("yes")
        out = p.communicate(timeout=300)[0]  # two minutes with half a processor
        self.assertIn("Hoghm 0.5.1 counts now", out)
        self.assertEqual((self.counts(), keeper.load(self.h)["trial"], keeper.load(self.h)["before"]["version"]), ("0.5.1", None, "0.4.9"))
        self.assertEqual((self.p / ".release/seen").read_text(), "0.5.1 0.5.1")

    def test_back_by_itself(self):
        """It passes the keeper's questions, but the panel (here a command) says no."""
        self.conf("raise SystemExit(1)")
        self.say("yes")
        self.assertIn("Hoghm 0.4.9 still counts: It lives: no", self.whole())
        self.assertEqual(self.counts(), "0.4.9")
        self.assertIn("0.5.1", str(keeper.load(self.h)["refused"]))
        self.assertIn("version 0.4.9", self.hoghm("home").stdout)

    def test_what_is_not_taken(self):
        for n, (word, why) in enumerate((("bends", "files that judge the work were changed: tests/t.py"), ("adds", "files that judge the work were changed: tests/zipfile.py"), ("other", "the ZIP has another more.py than Git"), ("silent", "the user's OK is missing"), ("no", "without a new version")), 1):
            with self.subTest(word):
                shutil.rmtree(self.l)
                self.l.mkdir()
                self.conf()
                subprocess.run(["git", "checkout", "-q", "."], cwd=self.p, check=True)
                subprocess.run(["git", "clean", "-fdq"], cwd=self.p, check=True)
                (self.p / ".release/offer.json").unlink(missing_ok=True)
                self.say(word)
                (self.p / "VERSION").write_text("0.5.0%d\n" % n)
                self.assertIn(why, self.whole())
                self.assertEqual(self.counts(), "0.4.9")

    def test_no_loop_without_naming_the_judges(self):
        self.conf(protected=[])
        self.assertIn("doesn't name the files that judge the work", self.start().communicate(timeout=60)[0])

    @unittest.skipIf(os.name == "nt", "signals")
    def test_killed_again_and_again(self):
        """The outer loop dies at any moment, with its job or without: nothing is done twice that was finished, and the end is the same."""
        self.conf("import time; time.sleep(0.6)")
        self.say("yes")
        (self.p / ".release/slow").write_text("0.5")
        kills = 0
        for wait in (0.15, 0.3, 0.5, 0.9, 1.4, 2, 2.6, 3.2):
            p = self.start()
            try:
                p.wait(wait)
                break
            except subprocess.TimeoutExpired:
                p.send_signal(signal.SIGKILL)
                p.wait()
                kills += 1
        self.assertGreater(kills, 3)
        out = self.whole()
        self.assertEqual(self.counts(), "0.5.1", out + self.log())
        self.assertEqual((self.p / ".release/calls.txt").read_text().count("inner"), 1)  # the job outlived the loop

    @unittest.skipIf(os.name == "nt", "signals")
    def test_the_machine_was_off(self):
        """Loop and job are gone: the job starts again."""
        self.conf()
        self.say("yes")
        (self.p / ".release/slow").write_text("30")
        p = self.start()
        self.until("the workflow runs", lambda: (self.p / ".release/calls.txt").exists())
        p.kill()
        if sys.platform == "darwin":
            for line in subprocess.run(["/bin/ps", "-axww", "-o", "pid=,command="], capture_output=True, text=True, errors="replace").stdout.splitlines():
                if str(self.d) in line or ".release/inner.py" in line:
                    with contextlib.suppress(OSError):
                        os.kill(int(line.split()[0]), signal.SIGKILL)
        for x in [x for x in os.listdir("/proc") if x.isdigit()] if os.path.isdir("/proc") else []:
            try:
                words = Path("/proc/%s/cmdline" % x).read_bytes()
                if str(self.d).encode() in words or b".release/inner.py" in words and os.readlink("/proc/%s/cwd" % x) == str(self.p):
                    os.kill(int(x), signal.SIGKILL)
            except OSError:
                pass
        (self.p / ".release/slow").unlink()
        self.whole()
        self.assertEqual(self.counts(), "0.5.1")
        self.assertIn("job lost", self.log())

    def test_stop(self):
        self.conf()
        p = self.start()
        self.until("it waits", lambda: "waits for the user" in self.log())
        self.me("loop", "stop", "own")
        self.assertIn("Stopped", p.communicate(timeout=30)[0])
        self.say("yes")
        self.assertIn("Hoghm 0.5.1 counts now", self.whole())


if __name__ == "__main__":
    unittest.main()
