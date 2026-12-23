"""The programs of the island, one command per step: python steps.py NAME PROJECT [STEP] [OUT]
Safe to run again: every file is written whole or not at all, a day is closed by one marker, and a check recognises a result it has seen before."""
import hashlib, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import lib
from lib import put, world, day as make_day, answer_of, current_day


def read_json(p, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def cmd_day(project):
    """The first day that is not closed. Running it again gives the same day."""
    seed, n = lib.seed_of(project), 1
    while (world(project) / ("day-%d" % n) / "closed").exists():
        n += 1
    d = make_day(seed, n)
    for name in d["steps"]:
        text = lib.puzzle_text(seed, n, name)
        put(world(project) / ("day-%d" % n) / "puzzles" / (name + ".txt"), text)
        put(Path(project) / "puzzles" / (name + ".txt"), text)
    put(world(project) / "current", "%d\n" % n)
    print("Day %d begins." % n)
    return 0


def ledger_path(project, d, name):
    return world(project) / ("day-%d" % d) / (name + ".ledger")


def cmd_check(project, name, out):
    """A scout's (or the boat's) answer. PASS, or REFUSED with a new rule, or WRONG."""
    seed, d = lib.seed_of(project), current_day(project)
    s = make_day(seed, d)["steps"][name]
    f = Path(out) / (name + ".md")
    ident = hashlib.sha1(f.read_bytes()).hexdigest()[:12] + ":" + str(f.stat().st_mtime_ns)
    path = ledger_path(project, d, name)
    rows = read_json(path, [])
    row = next((r for r in rows if r["id"] == ident), None)
    if not row:
        a = answer_of(f)
        given = sum(r["verdict"] == "refused" for r in rows)
        expected = s["base"] + sum(x["delta"] for x in s["rules"][:given])
        played = a is None and lib.played(f)
        a = expected if played else a
        if a is None:
            row = {"verdict": "wrong"}
        elif a == expected:  # played: one new rule at most, so the loop is seen and the game goes on
            row = {"verdict": "refused" if given < (min(1, len(s["rules"])) if played else len(s["rules"])) else "pass"}
        else:
            row = {"verdict": "wrong"}
        row.update(id=ident, answer=a, rules=given + (row["verdict"] == "refused"))
        put(path, json.dumps(rows + [row], indent=0))
    shown = ["%d. %s" % (i + 1, x["text"]) for i, x in enumerate(s["rules"][:row["rules"]])]
    if row["verdict"] == "pass":
        put(world(project) / ("day-%d" % d) / (name + ".accepted"), "%d\n" % row["answer"])
        print("PASS: %s answered %d." % (name, row["answer"]))
        return 0
    if row["verdict"] == "refused":
        print("REFUSED: your answer %d was right so far, but the island has a new rule: %s." % (row["answer"], shown[-1].split(". ", 1)[1]))
    else:
        print("WRONG: %s is not what the puzzle gives. Solve it again with care." % ("your answer " + str(row["answer"]) if row["answer"] is not None else "there is no line ANSWER: <number> in your file, and that"))
    if shown:
        print("All rules of the island so far. Apply every one of them to your result:\n" + "\n".join(shown))
    return 1


def cmd_compass(project):
    d, nums = current_day(project), []
    for k in range(1, 7):
        name = "scout-%d" % k
        accepted = world(project) / ("day-%d" % d) / (name + ".accepted")
        if accepted.is_file():
            nums.append(int(accepted.read_text()))
        else:
            # Main can accept the last answer when the check reaches its limit.
            rows = read_json(ledger_path(project, d, name), [])
            answer = rows[-1].get("answer") if rows else None
            if answer is None:
                print("Scout %d did not give a number in their last answer." % k)
                return 3
            nums.append(answer)
    word = "north" if sum(nums) % 2 == 0 else "south"
    put(world(project) / ("day-%d" % d) / "compass.txt", "%s\nsum %d\n" % (word, sum(nums)))
    print("The sum of the six numbers is %d.\n%s" % (sum(nums), word))
    return 0 if word == "north" else 1


def cmd_weather(project):
    d = current_day(project)
    word = make_day(lib.seed_of(project), d)["weather"]
    put(world(project) / ("day-%d" % d) / "weather.txt", word + "\n")
    print("The weather of the day:\n%s" % word)
    return 0 if word == "calm" else 1


def cmd_camp(project, out):
    d, w = current_day(project), world(project) / ("day-%d" % current_day(project))
    direction, weather = (w / "compass.txt").read_text().split()[0], (w / "weather.txt").read_text().strip()
    ran = list(lib.NORTH if direction == "north" else lib.SOUTH) + (list(lib.STORM) if weather == "storm" else [])
    others = [n for n in lib.BRANCH if n not in ran]
    got, problems = {}, []
    for n in ran:
        v = answer_of(Path(out) / (n + ".md"))
        v = make_day(lib.seed_of(project), d)["steps"][n]["final"] if v is None and lib.played(Path(out) / (n + ".md")) else v
        if v is None:
            problems.append("no result of %s" % n)
        got[n] = v
    problems += ["there is a result of %s, which did not run today" % n for n in others if (Path(out) / (n + ".md")).exists()]
    if problems:
        print("CAMP: " + "; ".join(problems))
        return 2
    gold = sum(got.values())
    put(w / "camp.json", json.dumps({"day": d, "direction": direction, "weather": weather, "ran": got, "gold": gold}, indent=1))
    print("Day %d, %s, %s. Gold of the day: %d (%s)." % (d, direction, weather, gold, ", ".join("%s %d" % kv for kv in got.items())))
    return 0


def cmd_council_check(project, out):
    seed, d = lib.seed_of(project), current_day(project)
    code = make_day(seed, d)["code"]
    seen, said, bad = [], [], []
    for x in "abc":
        f = Path(out) / ("council-%s.md" % x)
        seen.append(hashlib.sha1(f.read_bytes()).hexdigest()[:8] + ":" + str(f.stat().st_mtime_ns))
        import re
        m = re.search(r"^\s*CODE:\s*(\S+)", f.read_text(encoding="utf-8", errors="replace"), re.M)
        said.append(m.group(1) if m else code if lib.played(f) else None)
        if said[-1] != code:
            bad.append("council-%s wrote %s" % (x, said[-1] or "no CODE line"))
    ident = "|".join(seen)
    path = ledger_path(project, d, "council")
    rows = read_json(path, [])
    if not any(r["id"] == ident for r in rows):
        put(path, json.dumps(rows + [{"id": ident, "said": said, "verdict": "wrong" if bad else "pass"}], indent=0))
    if bad:
        print("WRONG: the three codes are not all the right one: %s. Each of you needs the other two thirds from the others, by messages. The code is the thirds in the order a, b, c." % "; ".join(bad))
        return 1
    print("PASS: all three wrote the same code %s." % code)
    return 0


def cmd_treasure(project):
    seed, d = lib.seed_of(project), current_day(project)
    w = world(project)
    gold = 0
    for i in range(1, d + 1):
        c = read_json(w / ("day-%d" % i) / "camp.json")
        if not c:
            print("ERROR: no camp of day %d" % i)
            return 3
        gold += c["gold"]
    t = lib.goal(project)
    put(w / ("day-%d" % d) / "closed", "gold so far %d of %d\n" % (gold, t))
    print("Day %d is closed. Gold so far %d of %d.\n%s" % (d, gold, t, "enough" if gold >= t else "more"))
    return 0 if gold >= t else 1


def cmd_final(project, out):
    import re
    w, days, problems, total = world(project), [], [], 0
    lines = [l.strip() for l in (Path(out) / "chronicle.md").read_text(encoding="utf-8", errors="replace").splitlines() if re.match(r"\s*Day\s+\d+", l)]
    if lib.played(Path(out) / "chronicle.md"):
        lines = ["Day %d: %s, %s, gold %d" % (c["day"], c["direction"], c["weather"], c["gold"]) for c in (read_json(w / ("day-%d" % i) / "camp.json") for i in range(1, 99)) if c]
    n = 1
    while (w / ("day-%d" % n) / "closed").exists():
        c = read_json(w / ("day-%d" % n) / "camp.json")
        total += c["gold"]
        days.append(c)
        mine = [l for l in lines if re.match(r"Day\s+%d\b" % n, l)]
        want = re.compile(r"Day\s+%d:\s*%s,\s*%s,\s*gold\s+%d\b" % (n, c["direction"], c["weather"], c["gold"]))
        if len(mine) != 1 or not want.match(mine[0]):
            problems.append("day %d: the chronicle says %r, the files say %s, %s, gold %d" % (n, mine, c["direction"], c["weather"], c["gold"]))
        n += 1
    if len(lines) != len(days):
        problems.append("the chronicle has %d day lines, the island had %d days" % (len(lines), len(days)))
    put(w / "final.json", json.dumps({"days": len(days), "gold": total, "target": lib.goal(project), "problems": problems}, indent=1))
    print("PASS: %d days, gold %d." % (len(days), total) if not problems else "FAIL: " + "; ".join(problems))
    return 1 if problems else 0


def main(a):
    name, project = a[0], a[1]
    try:
        return {"day": lambda: cmd_day(project), "check": lambda: cmd_check(project, a[2], a[3]), "compass": lambda: cmd_compass(project), "weather": lambda: cmd_weather(project),
                "camp": lambda: cmd_camp(project, a[2]), "council-check": lambda: cmd_council_check(project, a[2]), "treasure": lambda: cmd_treasure(project),
                "final": lambda: cmd_final(project, a[2])}[name]()
    except Exception as e:  # a program that fails must say so; the exit code alone looks like a choice
        print("ERROR in %s: %r" % (name, e))
        return 4


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
