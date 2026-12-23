"""What the outer loop (hoghm_keeper.py) starts: the workflow that makes a new version, in the panel of an IDEA without a window, or without IDEA when .release/place.json names none.
    inner.py            start this round's workflow, or go on with it. Ends with 0: it is over; 3: it waits for the user; 1: it can't go on by itself
    inner.py answered   ends with 0 when the user has answered since
The version that counts runs it; a run goes on with the version that began it. The user answers with: HOME/bin/hoghm answer RUN GATE --action RESUME --words "..." --message-id terminal"""
import json, os, re, subprocess, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from release import ROOT, STATE, check_plan, clean, place, read, round_now, write  # noqa: E402

PLAN, OVER = ROOT / ".hoghm/plans/hoghm-release", ("DONE", "ENDED_BY_MAIN")


def hoghm(home, *args):
    r = subprocess.run([str(home / "bin" / ("hoghm.cmd" if os.name == "nt" else "hoghm")), *map(str, args)], cwd=ROOT, env=clean(), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout, r.stderr


def state(home, run):
    code, text, wrong = hoghm(home, "where", run, "--json")
    if code:
        raise SystemExit("The run can't be read: " + wrong[-600:])
    return json.loads(text)


def answered(run):
    """Answers lie in the inbox until a controller takes them."""
    return any((Path(run) / "inbox").glob("*.json"))


def in_idea(conf, home, **what):
    app = home / json.loads((home / "home.json").read_text(encoding="utf-8"))["app"]
    env = clean(HOGHM_IDE=conf["ide"], HOGHM_PROJECT=str(ROOT), HOGHM_FLOW=str(app), HOGHM_MINUTES="590", **what)
    panel = conf["panel"]  # the ZIP whose panel works; on a user's PC that is the installed plugin
    p = subprocess.Popen([str(x).replace("{zip}", panel) for x in conf["ideatest"]], cwd=ROOT / "idea-plugin-tests", env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for line in p.stdout:
        print(line, end="", flush=True)
    p.wait()


def main():
    r, conf = round_now(), place()
    home = Path(r["home"])
    mine = read(STATE / "inner.json") or {}
    if mine.get("round") != r["id"]:
        mine = {"round": r["id"], "run": None}
    if sys.argv[1:] == ["answered"]:
        if not mine["run"]:
            return 1
        if answered(mine["run"]):
            return 0
        s, asked = state(home, mine["run"]), read(STATE / "waits.json") or {}  # or the user went on in a panel, and the answer is taken already
        return 0 if s["status"] in OVER or s["forMain"] != asked.get("forMain") else 1
    (STATE / "waits.json").unlink(missing_ok=True)
    made = lambda: sorted((d for g in ("hoghm-release-*", "hoghm-check-*") for d in (ROOT / ".hoghm").glob(g) if (d / "events.jsonl").is_file() and d.stat().st_mtime >= mine["began"]), key=lambda d: d.stat().st_mtime)
    for attempt in range(4):
        while mine["run"] and state(home, mine["run"])["controller"] == "alive":  # somebody works on it in another panel: one controller is enough
            time.sleep(10)
        if not mine["run"] and mine.get("began") and made():  # started, and then everything was switched off
            mine["run"] = str(made()[-1])
            write(STATE / "inner.json", mine)
        if not mine["run"]:
            mine["began"] = time.time() - 1
            write(STATE / "inner.json", mine)
            PLAN.mkdir(parents=True, exist_ok=True)
            if r.get("check"):  # the work is made already: only the second half, see ABOUT.md
                check_plan(PLAN / "short.json")
            else:
                (PLAN / "short.json").write_text((ROOT / "tools/release/short.json").read_text(encoding="utf-8"), encoding="utf-8")
            code, text, wrong = hoghm(home, "make", PLAN / "short.json")
            if code:
                raise SystemExit("The plan can't be made: " + wrong[-1500:])
            if conf.get("panel"):
                in_idea(conf, home, HOGHM_PLAN=text.splitlines()[0])
            else:
                print(hoghm(home, "run", text.splitlines()[0], "--project", ROOT, "--no-wait")[1], flush=True)
            if not made():
                print("The workflow did not start.", flush=True)
                continue
            mine["run"] = str(made()[-1])
            write(STATE / "inner.json", mine)
        elif conf.get("panel"):
            in_idea(conf, home, HOGHM_RUN=mine["run"])
        else:
            print(hoghm(home, "resume", mine["run"], "--no-wait")[1], flush=True)
        s = state(home, mine["run"])
        print("The run %s: %s" % (Path(mine["run"]).name, s["status"]), flush=True)
        if s["status"] in OVER:
            return 0
        if any(x.get("plan") for x in s["forMain"]):  # the user has started the loop: its workflow needs no second OK (the version that counts here may be too old for --start-now)
            hoghm(home, "approve", mine["run"], "--words", "the release loop was started", "--message-id", "loop")
            continue
        if s["forMain"] and not answered(mine["run"]):
            write(STATE / "waits.json", {"run": mine["run"], "forMain": s["forMain"]})
            x = s["forMain"][0]
            print(" ".join(("%s: %s (run %s)" % ("The step '%s' has failed" % x["failed"] if x.get("failed") else "Question '%s'" % x.get("gate", "?"), x.get("error") or x.get("title") or x.get("text") or "", mine["run"])).split()), flush=True)
            return 3
        time.sleep(5)
    return 1


if __name__ == "__main__":
    sys.exit(main())
