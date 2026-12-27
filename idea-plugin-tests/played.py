"""Stands in for Hoghm in the panel test, for what a test PC can't have. Everything else goes to the real Hoghm unchanged.
The test copies it as hoghm.py into a folder of its own, with real.json: {"hoghm": the real hoghm.py}. In that folder:
calls.log  one line for each call;
runs/      made-up runs (a folder with view.json and played.json), which the list shows before the real ones; commands on them are only written down
           (played.json: "after" = the view after a command, "fail" = what a command says when it goes wrong);
main.json  the answer of "main", as on a PC with Codex in Air;
old        then it is Hoghm 0.5.1, which has neither first words nor workspaces;
slow.json  {"workspace": 4}: these commands answer 4 seconds later."""
import json, os, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REAL = json.loads((HERE / "real.json").read_text(encoding="utf-8"))
OLD = (HERE / "old").exists()
for s in (sys.stdout, sys.stderr):
    s.reconfigure(encoding="utf-8")


def log(args, words=None):
    turn, end = HERE / "calls.turn", time.monotonic() + 5  # one after the other: on Windows two programs that append at once write over each other
    while True:
        try:
            turn.mkdir()
            break
        except OSError:  # there, or just being removed
            if time.monotonic() > end:
                break  # a program that was ended has left it
            time.sleep(.02)
    try:
        with open(HERE / "calls.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({"args": args, "words": words, "at": time.time()}, ensure_ascii=False) + "\n")
    finally:
        try:
            turn.rmdir()
        except OSError:
            pass


def show(x):
    print(json.dumps(x, ensure_ascii=False))
    sys.exit(0)


def played(path):
    """A made-up run, or None."""
    p = Path(path) if path else None
    return p if p and (p / "played.json").is_file() else None


def runs(args):
    """The real list, and the made-up runs before it; with --json hidden ones too (marked), as the real one does."""
    r = subprocess.run([sys.executable, "-X", "utf8", "-B", REAL["hoghm"], *args], capture_output=True, text=True, encoding="utf-8")
    if r.returncode or "--json" not in args:
        sys.stderr.write(r.stderr)
        sys.stdout.write(r.stdout)
        sys.exit(r.returncode)
    mine = []
    for d in sorted((HERE / "runs").glob("*/played.json"), reverse=True):
        p, v = json.loads(d.read_text(encoding="utf-8")), json.loads((d.parent / "view.json").read_text(encoding="utf-8"))
        mine.append({"run": d.parent.name, "runDir": str(d.parent), "title": v.get("title"), "status": v.get("status"), "statusWord": v.get("statusWord"), "controller": p.get("controller", "alive"),
                     "created": p.get("created"), "updated": p.get("created"), "forMain": len(v.get("forMain") or []), "problem": None, "needsAir": False, "hidden": bool(p.get("hidden")), "end": v.get("end")})
    show(mine + json.loads(r.stdout or "[]"))


def mark(run, command, yes):
    """hide, unhide or delete a made-up run."""
    if command == "delete":
        if yes:
            shutil.rmtree(run)
        return
    f = run / "played.json"
    p = json.loads(f.read_text(encoding="utf-8"))
    p["hidden"] = command == "hide"
    f.write_text(json.dumps(p, ensure_ascii=False), encoding="utf-8")


def on_played(run, args):
    """Every command on a made-up run is only written down. Some change what it shows, as the real one would."""
    p = json.loads((run / "played.json").read_text(encoding="utf-8"))
    command = args[0]
    if command == "session":
        show((p.get("sessions") or {}).get(args[2], {"agent": "test agent", "id": None, "file": None, "air": None, "note": "Test agents have no session: they only play the work."}))
    if command == "main":
        show(p.get("main") or {"session": None, "agent": None, "listed": True, "said": None})
    fail = (p.get("fail") or {}).get(command)
    if fail:  # what a command says that went wrong, such as the private check of save
        print(fail, file=sys.stderr)
        sys.exit(1)
    after = (p.get("after") or {}).get(command)
    if after:  # the view that the run shows after this command
        (run / "view.json").write_text(json.dumps(after, ensure_ascii=False), encoding="utf-8")
    print("Done.")
    sys.exit(0)


def main():
    args = sys.argv[1:]
    words = sys.stdin.read() if "-" in args or "--stdin-json" in args else None
    log(args, words)
    command = args[0] if args else ""
    slow = HERE / "slow.json"  # {"workspace": 4}: such commands take 4 seconds longer, for a test of what is pressed meanwhile
    if slow.is_file(): time.sleep(json.loads(slow.read_text(encoding="utf-8")).get(command, 0))
    if OLD and (args[:2] == ["helpers", "hello"] or command == "ask" and "--stdin-json" in args or args[:2] == ["demo", "--list"] or command in ("workspace", "main", "session")):
        print("hoghm: error: argument: invalid choice or unknown arguments: %s" % " ".join(args[:3]), file=sys.stderr)
        sys.exit(2)
    if command in ("hide", "unhide", "delete") and any(played(x) for x in args[1:]):
        for x in [x for x in args[1:] if played(x)]:
            mark(Path(x), command, "--yes" in args)
        args = [x for x in args if not played(x)]
        if not [x for x in args[1:] if not x.startswith("--")]:
            print("Done.")
            sys.exit(0)
    elif command != "runs" and any(played(x) for x in args[1:3]):  # "workspace save RUN" names it second
        on_played(Path(next(x for x in args[1:3] if played(x))), args)
    if command == "runs":
        runs(args)
    if args[:2] in (["main", "air"], ["fix", "air-chat"]) and (HERE / "air.json").is_file():  # what Air starts for "Codex + messages"
        show(json.loads((HERE / "air.json").read_text(encoding="utf-8"))) if command == "main" else print("Renewed.")
        sys.exit(0)
    if command == "main" and "--show" not in args and (HERE / "main.json").is_file():  # a test PC has no Codex to make Main's chat
        time.sleep(2)  # Main reads the workspace
        show(json.loads((HERE / "main.json").read_text(encoding="utf-8")))
    real = [sys.executable, "-X", "utf8", "-B", REAL["hoghm"], *args]
    if words is not None:  # what was read goes on to the real one
        sys.exit(subprocess.run(real, input=words, text=True, encoding="utf-8").returncode)
    if os.name != "nt":
        os.execv(sys.executable, real)
    sys.exit(subprocess.call(real))


main()
