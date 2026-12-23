"""What a beginner has in the test beginner.sh: eyes and hands for the Hoghm panel, and nothing else. No help about Hoghm on purpose.
    python panel.py look                         what the Hoghm window, open dialogs and notices show now
    python panel.py icon                         click the Hoghm icon at the edge of IDEA's window (opens the Hoghm window)
    python panel.py press NAME [ROW]             press a button, link or tab (or a row of a list)
    python panel.py choose NAME ITEM             choose an item of a list
    python panel.py type NAME "TEXT"             write into a field
    python panel.py dialog press "BUTTON"        press a button of an open dialog;   dialog type "TEXT" [FIELD]
    python panel.py picture                      a picture of the window (prints its file)
    python panel.py wait SECONDS                 wait (at most 60), then look"""
import json, os, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SET = json.loads((HERE / "panel.json").read_text(encoding="utf-8"))
sys.path.insert(0, SET["tools"])
import outside  # noqa: E402

# these would change files of this PC's user outside the test
NOT_HERE = ("hoghm.check.repair", "hoghm.notice.add", "hoghm.notice.renew", "hoghm.settings", "hoghm.clean")


def look(d):
    p = d.call("GET", "panel")
    if not any(x.get("shown") for x in p.get("parts") or []):
        print("The Hoghm window is closed. IDEA shows its icon at the edge of the window.")
    else:
        print("PAGE: %s" % p.get("page"))
    for n in p.get("notices") or []:
        if n.get("shown"):
            print("NOTICE LINE: %s" % json.dumps(n, ensure_ascii=False))
    for x in p.get("parts") or []:
        if not x.get("shown"):
            continue
        rows = x.get("rows") or []
        words = (x.get("text") or "").strip()
        if words or rows or x.get("enabled") is not None:
            print("- %s%s: %s" % (x.get("ref") or x.get("name"), "" if x.get("enabled", True) else " (off)", words[:3000]))
            for r in rows[:60]:
                print("    | %s" % r)
    for w in d.call("GET", "dialogs").get("dialogs") or []:
        print("DIALOG \"%s\": %s\n  buttons: %s" % (w.get("title"), (w.get("text") or "")[:2000], ", ".join(b["text"] for b in w.get("buttons") or [])))
        for x in w.get("parts") or []:
            print("  - %s: %s %s" % (x.get("ref") or x.get("name"), x.get("text") or "", x.get("rows") or ""))
    for n in d.call("GET", "notices").get("notices") or []:
        if not n.get("expired"):
            print("BALLOON: %s %s %s" % (n.get("title") or "", n.get("text") or "", n.get("actions") or ""))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    a = sys.argv[1:] or ["help"]
    with open(HERE.parent / "steps.log", "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (time.strftime("%H:%M:%S"), json.dumps(a, ensure_ascii=False)))
    d = outside.Door(outside.find(Path(SET["home"])), SET["project"])
    try:
        if any(x.startswith(NOT_HERE) for x in a[1:2]):
            print("Not in this test: it would change this PC outside the test. Go on without it.")
            return 1
        if a[0] == "press":
            d.call("POST", "press", {"name": a[1], **({"row": a[2]} if len(a) > 2 else {})})
        elif a[0] == "icon":
            d.call("POST", "show", {})
        elif a[0] == "choose":
            d.call("POST", "choose", {"name": a[1], "item": a[2]})
        elif a[0] == "type":
            d.call("POST", "type", {"name": a[1], "text": a[2], "enter": False})
        elif a[:2] == ["dialog", "press"]:
            d.call("POST", "dialog", {"press": a[2]})
        elif a[:2] == ["dialog", "type"]:
            d.call("POST", "dialog", {"type": {"text": a[2], **({"name": a[3]} if len(a) > 3 else {})}})
        elif a[0] == "picture":
            f = HERE / ("picture-%s.png" % time.strftime("%H%M%S"))
            f.write_bytes(d.call("GET", "picture", query={"what": "ide"}, raw=True))
            print(f)
            return 0
        elif a[0] == "wait":
            time.sleep(min(60, float(a[1])))
        elif a[0] != "look":
            print(__doc__.split("\n", 1)[1])
            return 0
        if a[0] not in ("look", "wait"):
            time.sleep(1.5)
        look(d)
    except outside.Refused as e:
        print("It did not work: %s" % e.why)
        return 1
    except IndexError:
        print(__doc__.split("\n", 1)[1])
        return 1
    return 0


sys.exit(main())
