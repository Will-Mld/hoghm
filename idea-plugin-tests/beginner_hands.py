"""What a beginner has in the test beginner.sh with AIR=on: eyes and hands for the whole IDEA window. No help about Hoghm on purpose.
    python idea.py screen                 everything the IDEA window shows now, as numbered items
    python idea.py click N [2]            click on item N (2 = double click), then the new screen
    python idea.py write N "TEXT"         write into the field N (replaces its text)
    python idea.py key N enter            press a key in item N: enter, escape, up, down
    python idea.py picture                a picture of the window (prints its file)
    python idea.py wait SECONDS           wait (at most 60), then the screen
    python idea.py restart                close IDEA and open it again (about a minute)"""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HANDS = HERE.parent.parent / "hands"


def do(cmd, words="", seconds=30):
    out, new = HANDS / "out.txt", HANDS / "in.tmp"
    out.unlink(missing_ok=True)
    new.write_text(cmd + "\n" + words, encoding="utf-8")
    os.replace(new, HANDS / "in.txt")
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if out.exists():
            try:
                return out.read_text(encoding="utf-8")
            except OSError:
                pass
        time.sleep(0.1)
    return "It did not work: IDEA doesn't answer (is it still starting?)."


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:] or ["help"]
    with open(HERE.parent / "steps.log", "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (time.strftime("%H:%M:%S"), json.dumps(a, ensure_ascii=False)))
    said = None
    try:
        if a[0] == "click":
            said = do("click %d %d" % (int(a[1]), int(a[2]) if len(a) > 2 else 1))
        elif a[0] == "write":
            said = do("type %d" % int(a[1]), a[2])
        elif a[0] == "key":
            said = do("key %d %s" % (int(a[1]), a[2]))
        elif a[0] == "picture":
            print(do("shot", str(HERE / ("picture-%s.png" % time.strftime("%H%M%S")))))
            return 0
        elif a[0] == "wait":
            time.sleep(min(60, float(a[1])))
        elif a[0] == "restart":
            (HANDS / "again").write_text("", encoding="utf-8")
            do("exit", seconds=5)
            time.sleep(20)
            end = time.monotonic() + 120
            while time.monotonic() < end and do("screen", seconds=5).startswith("It did not work"):
                time.sleep(2)
            time.sleep(10)
        elif a[0] != "screen":
            print(__doc__.split("\n", 1)[1])
            return 0
    except (IndexError, ValueError):
        print(__doc__.split("\n", 1)[1])
        return 1
    if said and said.startswith(("It did not work", "Unknown")):
        print(said)
        return 1
    if said:
        time.sleep(2)
    print(do("screen"))
    return 0


sys.exit(main())
