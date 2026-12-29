"""Checks of the Library: what a change concerns. IDEA is played by a thread that answers from a small table; the debugger is real, if there is a Java."""
import json, os, shutil, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(ROOT))
import hoghm_library as library
import hoghm_make
import hoghm_places as places

# Finds the places like the plugin: each line 'name: calls' of code.txt is a method; its text is its code. Also a check of its own, as a user would write one.
FINDER = '''import json, os, sys
def rows(f): return dict(l.split(": ", 1) for l in open(f, encoding="utf-8").read().splitlines()) if os.path.exists(f) else {}
now, old = rows("code.txt"), rows(os.path.join(os.environ["HOGHM_BEFORE"], "code.txt"))
changed = [n for n in now if n in old and now[n] != old[n]] if json.loads(os.environ["HOGHM_CHANGED"]) else []
wanted = [n for n in changed + sys.argv[1:] if not n.startswith("t.")]
spot = lambda n: {"name": n, "file": "code.txt", "line": 1 + list(now).index(n), "code": now[n], "test": n.startswith("t."), "changed": n in changed}
users = lambda n: [k for k, v in now.items() if n in v.split()]
print(json.dumps({"members": [dict(spot(n), what="changed") for n in wanted],
                  "places": [dict(spot(p), of=[n for n in wanted if p in users(n)], usedBy=[spot(u) for u in users(p)]) for p in now if any(p in users(n) for n in wanted)]}))
'''
CARD = {"about": "Who uses it?", "when": "It changes.", "files": ["*.txt"], "question": "Does it still fit?", "finds": {"run": ["{python}", "-B", "{project}/find.py"]}}


class Base(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.project = Path(t.name).resolve() / "project"
        (self.project / ".hoghm/library/checks").mkdir(parents=True)
        (self.project / "find.py").write_text(FINDER)
        self.card()
        self.code(price="1", total="a.price", text="a.total", refund="a.price")

    def card(self, **more):
        (self.project / ".hoghm/library/checks/users.json").write_text(json.dumps(dict(CARD, **more)))

    def code(self, **rows):
        (self.project / "code.txt").write_text("\n".join("a.%s: %s" % x for x in rows.items()) + "\nt.check: a.price\n")

    def plan(self, played, **step):
        d = self.project / ".hoghm/work/p/plan"
        (d / "played").mkdir(parents=True, exist_ok=True)
        for n, t in played.items():
            (d / "played" / n).write_text(t)
        (d / "short.json").write_text(json.dumps({"name": "p", "title": "P", "agents": {"w": {"agent": "codex", "where": "direct"}}, "steps": [
            {"step": "change", "title": "Change", "task": "Change it."}, dict({"step": "places", "title": "Places", "after": ["change"], "check": "users", "of": ["change"]}, **step)]}))
        return d

    def cli(self, *args, words=None):
        return subprocess.run([sys.executable, "-B", str(ROOT / "hoghm.py"), *map(str, args)], input=words, capture_output=True, text=True, encoding="utf-8", timeout=100)


class Judging(Base):
    def begin(self):
        self.run_dir = self.project / ".hoghm/r"
        self.run_dir.mkdir()
        places.before(self.run_dir, self.project, "places", CARD)

    def look(self):
        x = places.refresh(self.run_dir, "places")
        return x, {c["name"]: c["state"] for c in x["places"] if not c["test"]}

    def test_a_place_that_was_left_out(self):
        self.begin()
        self.assertEqual(self.look()[1], {})
        self.code(price="100", total="a.price", text="a.total cents", refund="a.price")
        x, state = self.look()
        self.assertEqual(state, {"a.total": "changed", "a.refund": "open", "a.text": "changed"} if "a.text" in state else {"a.total": "changed", "a.refund": "open"})
        shown = json.loads((self.run_dir / "show/places.json").read_text())
        self.assertTrue(shown["waits"])
        self.assertIn("a.refund uses", shown["title"])
        row = next(b["row"] for b in shown["blocks"] if b.get("row", {}).get("say"))
        self.assertEqual((row["say"]["id"], row["mood"], row["file"]), ("a.refund", "bad", "code.txt"))
        self.code(price="100", total="a.price", text="a.total cents", refund="a.price cents")
        self.assertEqual(self.look()[1]["a.refund"], "changed")
        self.assertFalse(json.loads((self.run_dir / "show/places.json").read_text())["waits"])

    def test_a_reason_counts_until_the_code_changes(self):
        self.begin()
        self.code(price="100", total="a.price", text="a.total", refund="a.price")
        self.look()
        self.assertRaisesRegex(places.Trouble, "not on the list", places.say, self.run_dir, "places", "a.nobody", "x")
        self.assertRaisesRegex(places.Trouble, "Say why", places.say, self.run_dir, "places", "a.refund", " ")
        x = places.say(self.run_dir, "places", "a.refund", "only a\npercentage", "change")
        self.assertEqual([c["name"] for c in places.left(x)], ["a.total"])
        self.assertIn("fine, says the agent of 'change': only a percentage", places.listing(self.look()[0]))
        self.code(price="100", total="a.price", text="a.total", refund="a.price 2")
        self.assertEqual(self.look()[1]["a.refund"], "changed")
        x = places.say(self.run_dir, "places", "a.price", "only written in another way", "change")  # about the changed method itself: all its places
        self.assertEqual(places.left(x), [])
        self.code(price="101", total="a.price", text="a.total", refund="a.price 2")
        self.assertEqual(self.look()[1]["a.total"], "open")

    def test_simple_programs_need_only_a_line(self):
        (self.project / "find.py").write_text('import json\nprint(json.dumps({"members": [{"name": "col"}], "places": [{"name": "q1", "file": "code.txt", "line": 1}, {"name": "q2", "file": "code.txt", "line": 2}]}))')
        self.begin()
        self.code(price="100", total="a.price", text="a.total", refund="a.price")
        self.assertEqual(self.look()[1], {"q1": "changed", "q2": "open"})
        (self.project / "find.py").write_text("print('no')")
        self.assertRaisesRegex(places.Trouble, "not given a proper answer", self.look)

    def test_idea_is_asked_through_files(self):
        self.begin()
        x = places.saved(self.run_dir, "places")
        places.save(self.run_dir, "places", dict(x, finds={"ide": "callers"}))
        self.code(price="100", total="a.price", text="a.total", refund="a.price")
        asked, stop = [], threading.Event()

        def ide():
            while not stop.is_set():
                for f in (self.run_dir / "ide").glob("ask-*.json"):
                    a = f.with_name(f.name.replace("ask-", "answer-"))
                    if not a.exists():
                        asked.append(json.loads(f.read_text()))
                        spot = {"file": "code.txt", "line": 1, "code": "c", "test": False}
                        a.with_suffix(".tmp").write_text(json.dumps({"ok": True, "ide": "Played IDEA", "members": [dict(spot, name="a.price")], "changedNames": ["a.price"], "places": [dict(spot, name="a.refund", of=["a.price"], usedBy=[])]}))
                        a.with_suffix(".tmp").rename(a)
                time.sleep(0.02)
        t = threading.Thread(target=ide, daemon=True)
        t.start()
        self.assertEqual(self.look()[1], {"a.refund": "open"})
        stop.set()
        t.join()
        self.assertEqual((asked[0]["ask"], asked[0]["files"]), ("concerned", ["code.txt"]))
        with self.assertRaisesRegex(places.Trouble, "open it in IDEA with the Hoghm plugin"):
            places.refresh(self.run_dir, "places", 0.3)

    def test_tries(self):
        q = self.project / "q.json"
        q.write_text(json.dumps({"text": "Which one?", "why": "They contradict each other.", "ways": ["A", "B"]}))
        self.begin()
        x = places.saved(self.run_dir, "places")
        places.save(self.run_dir, "places", dict(x, question=json.loads(q.read_text())))
        t = lambda c: subprocess.run([sys.executable, "-B", str(ROOT / "hoghm_places.py"), "try", "--step", "places", "--out", str(self.run_dir / "out"), "--", sys.executable, "-c", c], cwd=self.project, capture_output=True, text=True)
        for n in ("2", "3"):
            self.code(price=n, total="a.price", text="a.total", refund="a.price")
            p = t("print('FAILED %s'); raise SystemExit(1)" % n)
            self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
            if n == "2":
                self.assertIn('"title": "Try 1 has failed"', (self.run_dir / "show/places.json").read_text())
        self.assertIn("They contradict each other.", p.stdout)
        shown = json.loads((self.run_dir / "show/places.json").read_text())
        self.assertEqual((shown["title"], shown["blocks"][1]), ("Which one?", {"choices": ["A", "B"]}))
        self.assertIn("a.price: 2", (self.run_dir / "places/places/try-1/code.txt").read_text())
        self.assertEqual(t("print('ok')").returncode, 0)
        self.assertIn("It works now, after 2 failed tries", (self.run_dir / "show/places.json").read_text())


class InAPlan(Base):
    def run_it(self, played, **step):
        d = self.plan(played, **step)
        p = self.cli("make", d / "short.json")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        p = subprocess.Popen([sys.executable, "-B", str(ROOT / "hoghm.py"), "run", str(d / "plan.scenario.json"), "--project", str(self.project), "--test-agents", "--start-now"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(p.wait, 20)
        until, view = time.time() + 40, {}
        while time.time() < until and p.poll() is None and view.get("status") != "WAITING_FOR_MAIN":
            time.sleep(0.2)
            for f in (self.project / ".hoghm").glob("p-*/view.json"):
                try:
                    view, run = json.loads(f.read_text()), f.parent
                except ValueError:
                    pass
        if p.poll() is None:
            self.addCleanup(self.cli, "stop", run)
        return run, json.loads((run / "view.json").read_text())

    def test_the_agent_gets_the_list_and_answers(self):
        """The first 'done' is answered with the open places. Then it corrects one, and says why the other can stay."""
        new = "a.price: 100 | a.total: a.price | a.text: a.total | a.refund: a.price | t.check: a.price"
        run, view = self.run_it({"change.md": "\n".join("FAKE: " + x for x in (
            'lines "{project}/code.txt" ' + new, 'write "{out}/change.md" done', "notes %s" % (self.project / "notes.txt"), 'tool flow_done {"status": "done"}',
            'lines "{project}/code.txt" ' + new.replace("a.refund: a.price", "a.refund: a.price cents"),
            'tool flow_places {"fine": [{"name": "a.total", "because": "it only passes the number on"}]}', 'tool flow_done {"status": "done"}')) + "\n"})
        notes = (self.project / "notes.txt").read_text()
        self.assertIn("The step is not done yet. These places use what you have changed", notes)
        self.assertIn("Nothing is open.", notes)
        self.assertEqual(view["status"], "DONE", view)
        self.assertIn("After you comes the check 'Places'", (run / "logs/change-1.prompt.md").read_text())
        x = places.saved(run, "places")
        self.assertEqual({c["name"]: (c["state"], c["by"]) for c in places.own(x)}, {"a.total": ("fine", "change"), "a.refund": ("changed", None)})

    def test_what_is_left_comes_to_the_user(self):
        run, view = self.run_it({"change.md": 'FAKE: lines "{project}/code.txt" a.price: 100 | a.total: a.price | a.refund: a.price\nFAKE: write "{out}/change.md" done\n'})
        self.assertNotEqual(view["status"], "DONE")
        self.assertEqual(len(places.left(places.saved(run, "places"))), 2)
        for name in ("a.total", "a.refund"):
            p = self.cli("places", run, "places", "--fine", name, "--words", "-", words="looked at it\n")
            self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(places.left(places.saved(run, "places")), [])
        self.assertIn("not on the list", self.cli("places", run, "places", "--fine", "a.x", "--words", "y").stderr)

    def test_plans(self):
        d = self.plan({})
        make = lambda: self.cli("make", d / "short.json")
        short = json.loads((d / "short.json").read_text())
        for change, words in (({"check": "none"}, "has no check 'none'"), ({"of": ["nobody"]}, "'of' must name the tasks"), ({"run": ["x"]}, "exactly one of"), ({"watch": "x"}, "'watch' must be")):
            y = json.loads(json.dumps(short))
            y["steps"][1].update(change)
            (d / "short.json").write_text(json.dumps(y))
            p = make()
            self.assertIn(words, p.stdout + p.stderr)
        del short["steps"][1]
        (d / "short.json").write_text(json.dumps(short))
        p = make()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("The Library has the check 'users', and this plan doesn't use it.", p.stdout + p.stderr)
        self.assertNotIn("concerned-places", p.stdout + p.stderr)  # there is no Java here
        self.card(always=True)
        p = make()
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("This project always wants the check 'users'", p.stdout + p.stderr)

    def test_the_library_shows_it(self):
        found = {x["name"]: x["about"] for x in library.contents(self.project)["checks"]}
        self.assertEqual(found["users"], "Who uses it?")
        self.assertIn("concerned-places", found)
        self.assertIsNone(places.bad_card(library.card("checks", "concerned-places")))
        for bad in ({}, dict(CARD, finds={"ide": "x"}), dict(CARD, more=1), dict(CARD, files="x")):
            self.assertTrue(places.bad_card(bad))


JAVA = shutil.which("javac") and Path(os.path.realpath(shutil.which("javac"))).parents[1]


@unittest.skipUnless(JAVA, "there is no Java compiler")
class Debugger(Base):
    def test_what_the_places_return_in_the_tests(self):
        """Two programs start one after the other, as with a build tool: the compiler and the tests."""
        (self.project / "Shop.java").write_text('package a;\nclass Shop {\n static long amount() { return 589; }\n static String letter() { return "You get " + amount() + " euros"; }\n static long never() { return 1; }\n static class In { static int x() { return 7; } }\n}\n')
        (self.project / "ShopTest.java").write_text("package a;\npublic class ShopTest { public static void main(String[] x) { Shop.letter(); Shop.In.x(); System.exit(1); } }\n")
        (self.project / "t.py").write_text('import subprocess, sys\nsubprocess.run([sys.argv[1] + "/bin/javac", "-d", "o", "Shop.java", "ShopTest.java"], check=True)\nsys.exit(subprocess.run([sys.argv[1] + "/bin/java", "-cp", "o", "a.ShopTest"]).returncode)\n')
        run = self.project / ".hoghm/r"
        run.mkdir()
        x = places.before(run, self.project, "places", CARD)
        spot = lambda n, **k: dict({"name": n, "file": "Shop.java", "line": 3, "code": "c", "test": False, "of": [], "usedBy": [], "state": "open", "why": None, "by": None}, **k)
        places.save(run, "places", dict(x, java=str(JAVA), changed=["Shop.java"], places=[spot("a.Shop.amount", usedBy=[spot("a.Shop.letter")]), spot("a.Shop.never"), spot("a.Shop.In.x")]))
        self.assertIsNone(places.watch(run, "places", [sys.executable, "-B", "t.py", str(JAVA)]))
        x = places.saved(run, "places")
        self.assertEqual(places.ran(x, x["places"][0]), ["Shop.amount returned 589 in ShopTest.main", 'Shop.letter returned "You get 589 euros" in ShopTest.main'])
        self.assertEqual(places.ran(x, x["places"][1]), ["Shop.never: no test runs it"])
        self.assertEqual(places.ran(x, x["places"][2]), ["In.x returned 7 in ShopTest.main"])

    def test_no_values_are_not_the_same_as_no_test(self):
        run = self.project / ".hoghm/r"
        run.mkdir()
        x = places.before(run, self.project, "places", CARD)
        c = {"name": "a.Shop.x", "file": "f", "line": 1, "code": "c", "test": False, "of": [], "usedBy": [], "state": "open", "why": None, "by": None}
        places.save(run, "places", dict(x, java=str(JAVA), changed=["f"], places=[c]))
        self.assertIn("They ended with 3: broken", places.watch(run, "places", [sys.executable, "-c", "print('broken'); raise SystemExit(3)"]))
        self.assertIn("No Java program of the tests", places.watch(run, "places", [sys.executable, "-c", ""]))
        self.assertNotIn("ran", places.saved(run, "places"))

    def test_the_debugger_gets_the_program_that_uses_the_class(self):
        """The compiler starts first and is let go; the second program waits for the debugger, here jdb, and stops at the line."""
        (self.project / "Shop.java").write_text("package a;\nclass Shop {\n static class In { static int x(int n) {\n  int m = n * 2;\n  return m; } }\n}\n")
        (self.project / "Go.java").write_text("package a;\npublic class Go { public static void main(String[] x) { System.out.println(Shop.In.x(21)); } }\n")
        (self.project / "t.py").write_text('import subprocess, sys\nb = sys.argv[1] + "/bin/"\nsubprocess.run([b + "javac", "-g", "-d", "o", "Shop.java", "Go.java"], check=True)\nsys.exit(subprocess.run([b + "java", "-cp", "o", "a.Go"]).returncode)\n')
        run = self.project / ".hoghm/r"
        run.mkdir()
        x = places.before(run, self.project, "places", CARD)
        places.save(run, "places", dict(x, watch=[sys.executable, "-B", "t.py", str(JAVA)]))
        port = places.stop_at(run, "places", "a.Shop.In.x")
        jdb = subprocess.Popen([str(JAVA / "bin/jdb"), "-connect", "com.sun.jdi.SocketAttach:hostname=127.0.0.1,port=%d" % port], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(jdb.kill)
        said, got = [], threading.Event()

        def read():
            for part in iter(lambda: jdb.stdout.read(1), ""):
                said.append(part)
                got.set()
        threading.Thread(target=read, daemon=True).start()

        def until(words):
            end = time.time() + 20
            while words not in "".join(said):
                self.assertLess(time.time(), end, "".join(said))
                time.sleep(0.05)
        until("main[1]")
        for line, words in (("stop at a.Shop$In:5", "breakpoint a.Shop$In:5"), ("cont", "Breakpoint hit"), ("print m", "m = 42"), ("cont", "exited")):
            jdb.stdin.write(line + "\n")
            jdb.stdin.flush()
            until(words)
        with self.assertRaisesRegex(places.Trouble, "No test uses Shop.other"):
            places.stop_at(run, "places", "b.Shop.other")


if __name__ == "__main__":
    unittest.main()
