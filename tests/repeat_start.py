"""Not a test of the suite: something again and again, to find what fails only now and then. Needs Python 3.11 or newer.
python tests/repeat_start.py SECONDS                      one small run with one command
python tests/repeat_start.py SECONDS tests.test_x.Y.z     this test; when it fails, the events of its run and the logs of its steps are printed"""
import json, os, subprocess, sys, tempfile, time, unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app" / "hoghm.py"
SMALL = {"name": "one-command", "title": "One command", "agents": {}, "steps": [{"step": "hello", "title": "Say hello", "run": ["{python}", "-c", "print(1)"]}]}


def main(seconds):
    until, n, bad = time.time() + seconds, 0, 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        p = Path(os.path.realpath(d)) / "shop"
        p.mkdir()
        env = dict(os.environ, HOGHM_HOME=str(p.parent / "home"))

        def call(*a):
            return subprocess.run([sys.executable, "-B", str(APP), *map(str, a)], capture_output=True, text=True, env=env, stdin=subprocess.DEVNULL, timeout=120)
        (p / "short.json").write_text(json.dumps(SMALL))
        made = call("make", p / "short.json")
        plan = made.stdout.splitlines()[0]
        while time.time() < until:
            n += 1
            run = p / ".hoghm" / ("r%d" % n)
            first = call("run", plan, "--project", p, "--run-dir", run, "--no-wait")
            second = call("approve", run, "--words", "yes")
            third = call("resume", run, "--stop-with", os.getpid())
            text = (run / "events.jsonl").read_text() if (run / "events.jsonl").exists() else ""
            if '"run-done"' not in text:
                bad += 1
                print("RUN", n, "is not done", [(x.returncode, x.stdout[-500:], x.stderr[-900:]) for x in (first, second, third)], *text.splitlines()[-8:], sep="\n", flush=True)
                if bad == 3:
                    break
    print("%d runs, %d not done" % (n, bad))
    return bad > 0


class Record(unittest.TestResult):
    """It is told of a failure before the test cleans up."""

    def show(self, test, err):
        test = getattr(test, "test_case", test)
        print("FAILED", test.id(), self._exc_info_to_string(err, test)[-1500:])
        rd = getattr(test, "rd", None)
        for f in [rd / "events.jsonl", *sorted((rd / "logs").glob("*"))] if rd and rd.is_dir() else []:
            if f.is_file():
                print("-----", f.name, f.read_text(errors="replace")[-6000:], sep="\n", flush=True)

    def addFailure(self, test, err):
        self.show(test, err)
        super().addFailure(test, err)

    def addError(self, test, err):
        self.show(test, err)
        super().addError(test, err)

    def addSubTest(self, test, subtest, err):
        if err:
            self.show(test, err)
        super().addSubTest(test, subtest, err)


def again(seconds, name):
    sys.path.insert(0, str(APP.parent.parent))
    until, n = time.time() + seconds, 0
    while time.time() < until:
        n += 1
        r = Record()
        unittest.defaultTestLoader.loadTestsFromName(name).run(r)
        if not r.wasSuccessful():
            print("%s: 1 not done, round %d" % (name, n))
            return 1
    print("%s: %d rounds, 0 not done" % (name, n))
    return 0


def crashes():
    """What macOS wrote down about programs that crashed: which one, why, and where."""
    for f in sorted((Path.home() / "Library/Logs/DiagnosticReports").glob("*.ips"))[:4]:
        d = json.loads(f.read_text().split("\n", 1)[1])
        images = [i.get("name", "?") for i in d.get("usedImages", [])]
        print("=====", f.name, d.get("exception"), d.get("termination"), d.get("asi"), d.get("parentProc"), sep="\n")
        for t in d.get("threads", []):
            if t.get("triggered"):
                print(*("  %s  %s + %s" % (images[x["imageIndex"]], x.get("symbol"), x.get("symbolLocation")) for x in t["frames"][:45]), sep="\n")


if __name__ == "__main__":
    if sys.argv[1] == "crashes":
        sys.exit(crashes())
    sys.exit(again(float(sys.argv[1]), sys.argv[2]) if len(sys.argv) > 2 else main(float(sys.argv[1])))
