"""Not a test of the suite: one small run with one command, again and again, to find what fails only now and then. python tests/repeat_start.py SECONDS"""
import json, os, subprocess, sys, tempfile, time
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
            third = call("resume", run, "--no-wait")
            text = (run / "events.jsonl").read_text() if (run / "events.jsonl").exists() else ""
            if '"run-done"' not in text:
                bad += 1
                print("RUN", n, "is not done", [(x.returncode, x.stdout[-500:], x.stderr[-900:]) for x in (first, second, third)], *text.splitlines()[-8:], sep="\n", flush=True)
                if bad == 3:
                    break
    print("%d runs, %d not done" % (n, bad))
    return bad > 0


if __name__ == "__main__":
    sys.exit(main(float(sys.argv[1])))
