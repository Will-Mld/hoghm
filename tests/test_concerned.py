"""Who is concerned by a change. IDEA is played by a thread that answers from a small table."""
import json, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(ROOT))
import hoghm_concerned as con


class Ide(threading.Thread):
    """Answers like the plugin: each line 'name: calls' of the file code.txt is a method; its text is its code."""

    def __init__(self, run, project):
        super().__init__(daemon=True)
        self.run_dir, self.project, self.stop, self.why = run, project, False, None

    def run(self):
        while not self.stop:
            for ask in (self.run_dir / "ide").glob("ask-*.json"):
                answer = ask.with_name(ask.name.replace("ask-", "answer-"))
                if not answer.exists():
                    answer.with_suffix(".tmp").write_text(json.dumps({"ok": False, "why": self.why} if self.why else self.answer(json.loads(ask.read_text())["name"])))
                    answer.with_suffix(".tmp").rename(answer)
            time.sleep(0.02)

    def answer(self, name):
        rows = dict(l.split(": ", 1) for l in (self.project / "code.txt").read_text().splitlines())
        spot = lambda n: {"name": n, "file": "code.txt", "line": 1 + list(rows).index(n), "code": rows[n], "test": n.startswith("t.")}
        users = lambda n: [k for k, v in rows.items() if n in v.split()]
        return {"ok": True, "ide": "Played IDEA", "target": spot(name), "callers": [dict(spot(c), usedBy=[dict(spot(u)) for u in users(c)]) for c in users(name)]}


class Concerned(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.project = Path(t.name).resolve() / "project"
        self.run_dir = self.project / ".hoghm" / "r"
        (self.run_dir / "out").mkdir(parents=True)
        self.code(price="1", total="a.price", text="a.total", refund="a.price")
        self.ide = Ide(self.run_dir, self.project)
        self.ide.start()
        self.addCleanup(lambda: setattr(self.ide, "stop", True))

    def code(self, **rows):
        (self.project / "code.txt").write_text("\n".join("a.%s: %s" % x for x in rows.items()) + "\nt.check: a.price\n")

    def call(self, *args):
        p = subprocess.run([sys.executable, "-B", str(ROOT / "hoghm_concerned.py"), *args, *([] if "--" in args else ["--out", str(self.run_dir / "out")])],
                           cwd=self.project, capture_output=True, text=True, encoding="utf-8")
        return p.returncode, p.stdout + p.stderr

    def state(self):
        x = json.loads((self.run_dir / "concerned.json").read_text(encoding="utf-8"))
        return x, {c["name"]: c["state"] for c in x["callers"]}

    def test_a_caller_that_nobody_has_looked_at(self):
        code, said = self.call("begin", "a.price")
        self.assertEqual(code, 0, said)
        self.assertIn("called at 2 places outside the tests", said)
        self.code(price="100", total="a.price", text="a.total cents", refund="a.price")
        code, said = self.call("check")
        self.assertEqual(code, 1, said)
        x, state = self.state()
        self.assertEqual((state["a.total"], state["a.refund"], x["changedFiles"]), ("changed", "open", ["code.txt"]))  # total: what shows its result has changed
        self.assertIn("Nobody has looked at a.refund yet", said)
        self.code(price="100", total="a.price", text="a.total cents", refund="a.price cents")
        code, said = self.call("check")
        self.assertEqual((code, self.state()[1]["a.refund"]), (0, "changed"), said)

    def test_fine_counts_until_the_code_changes(self):
        self.call("begin", "a.price")
        self.code(price="100", total="a.price x", text="a.total", refund="a.price")
        self.assertEqual(self.call("check")[0], 1)
        cli = lambda who, words: subprocess.run([sys.executable, "-B", str(ROOT / "hoghm.py"), "concerned", str(self.run_dir), "--fine", who, "--words", "-"], input=words, capture_output=True, text=True, encoding="utf-8")
        self.assertIn("not on the list", cli("a.nobody", "x").stderr)
        self.assertIn("Say why", cli("a.refund", " ").stderr)
        p = cli("a.refund", "only a percentage\n")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.state()[1]["a.refund"], "fine")
        code, said = self.call("check")
        self.assertEqual(code, 0, said)
        self.assertIn("fine: only a percentage", said)

    def test_nothing_changed(self):
        self.call("begin", "a.price")
        code, said = self.call("check")
        self.assertEqual(code, 0, said)
        self.assertIn("Nothing to look at", said)

    def test_tries_keep_their_files(self):
        q = self.project / "q.json"
        q.write_text(json.dumps({"text": "Which one?", "why": "They contradict each other.", "ways": ["A", "B"]}))
        self.call("begin", "a.price", "--question", str(q))
        out = ["--out", str(self.run_dir / "out"), "--", sys.executable, "-c"]
        self.code(price="2", total="a.price", text="a.total", refund="a.price")
        self.assertEqual(self.call("try", *out, "print('FAILED one'); raise SystemExit(1)")[0], 1)
        self.code(price="3", total="a.price", text="a.total", refund="a.price")
        code, said = self.call("try", *out, "print('FAILED two'); raise SystemExit(1)")
        self.assertIn("They contradict each other.", said)
        x = self.state()[0]
        self.assertEqual([(t["number"], t["failed"], t["files"]) for t in x["tries"]], [(1, ["FAILED one"], ["code.txt"]), (2, ["FAILED two"], ["code.txt"])])
        self.assertIn("a.price: 2", (self.run_dir / "concerned/try-1/code.txt").read_text())
        self.assertEqual(self.call("try", *out, "print('ok')")[0], 0)

    def test_idea_says_no_or_nothing(self):
        self.ide.why = "There is no method a.price."
        code, said = self.call("begin", "a.price")
        self.assertEqual(code, 2)
        self.assertIn("IDEA says: There is no method a.price.", said)
        self.ide.stop = True
        self.ide.join()
        with self.assertRaisesRegex(con.Trouble, "Open this project in IDEA"):
            con.ask_ide(self.run_dir, "a.price", wait=0.3)
        self.assertEqual(list((self.run_dir / "ide").glob("ask-*")), [])


if __name__ == "__main__":
    unittest.main()
