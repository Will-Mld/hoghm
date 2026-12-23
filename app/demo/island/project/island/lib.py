"""The island: puzzle makers and solvers. Everything is a function of the seed, so every program of the island can say what is right.
The answers are never stored: a program that needs one calls day(seed, N)."""
import hashlib, json, os, random, re, sys
from pathlib import Path

DIRECTION = {1: "north", 2: "south", 3: "north", 4: "south"}
WEATHER = {1: "calm", 2: "storm", 3: "storm", 4: "calm"}
VOWELS = "aeiou"
WORDS = ("apple orange stone river eagle ocean tiger window anchor ember island lamp bridge candle forest "
         "umbrella harbor iron ivory table rope sail cloud olive moss hammer ladder arrow basket coin dune "
         "echo field gold hill inlet jar kettle lantern mist net oak pearl quill reef shell tide urn vine wave").split()
RULES = ["The well was moved: {a} {n}", "A toll was paid at the gate: {a} {n}", "The old map was off: {a} {n}", "A storm took some: {a} {n}",
         "The guide found more: {a} {n}", "A rope broke on the way: {a} {n}"]


def rng(seed, *parts):
    h = hashlib.sha256(("%s|%s" % (seed, "|".join(map(str, parts)))).encode()).digest()
    return random.Random(int.from_bytes(h[:8], "big"))


def put(path, text):
    """Write a file so that it is whole or not there. The temporary name is always the same: nothing is left over."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def goal(project):
    """How much gold is enough: "target" in config.json (a shorter island), else what the seed gives."""
    import json
    from pathlib import Path
    c = json.loads((Path(project) / "island" / "config.json").read_text(encoding="utf-8"))
    return int(c["target"]) if "target" in c else target(int(c["seed"]))


def seed_of(project):
    return json.loads((Path(project) / "island" / "config.json").read_text())["seed"]


# ---- puzzle makers: (text, answer)
def p_words(r, day):
    n = r.randrange(28, 37)
    ws = [r.choice(WORDS) for _ in range(n)]
    rows = [" ".join(ws[i:i + 8]) for i in range(0, n, 8)]
    return ("Count the words that begin with a vowel (a, e, i, o or u). Count every word of the text, also a word that comes again.\nText:\n" + "\n".join(rows),
            sum(w[0] in VOWELS for w in ws))


def p_grid(r, day):
    while True:
        rows = [["."] * 6 for _ in range(6)]
        for _ in range(6):
            rows[r.randrange(6)][r.randrange(6)] = "#"
        sr, sc = r.randrange(6), r.randrange(6)
        if rows[sr][sc] == ".":
            break
    moves = [r.choice("NESW") for _ in range(12)]
    y, x = sr, sc
    for m in moves:
        dy, dx = {"N": (-1, 0), "S": (1, 0), "E": (0, 1), "W": (0, -1)}[m]
        if 0 <= y + dy < 6 and 0 <= x + dx < 6 and rows[y + dy][x + dx] != "#":
            y, x = y + dy, x + dx
    return ("Walk on the grid (row 1 is the top row, column 1 is the left column; # is a wall, . is free).\n" + "\n".join("".join(a) for a in rows)
            + "\nStart: row %d, column %d.\nMoves in order: %s\nN is up, S is down, E is right, W is left. A move into a wall or off the grid is not made: you stay where you are.\n"
            "Answer = 10 times your final row plus your final column." % (sr + 1, sc + 1, " ".join(moves)), 10 * (y + 1) + x + 1)


def p_bus(r, day):
    a0, ap = 8 * 60 + r.randrange(0, 21), r.randrange(13, 30)
    b0, bp = 8 * 60 + r.randrange(5, 31), r.randrange(13, 30)
    arr = 8 * 60 + r.randrange(40, 100)
    nxt = lambda f, p: f + max(0, -(-(arr - f) // p)) * p
    ans = min(nxt(a0, ap), nxt(b0, bp)) - arr
    t = lambda m: "%02d:%02d" % (m // 60, m % 60)
    return ("Bus A leaves the harbor at %s, and then every %d minutes. Bus B leaves at %s, and then every %d minutes. Both run all morning.\n"
            "You come to the stop at %s. How many minutes do you wait for the next bus of either line? (0 if one leaves exactly then.)" % (t(a0), ap, t(b0), bp, t(arr)), ans)


def p_ledger(r, day):
    while True:
        coins = start = r.randrange(30, 91)
        lines = []
        for i in range(7):
            k = r.choice("+-+-x")
            if k == "x":
                lines.append("x2 a lucky find doubles everything you have")
                coins *= 2
            elif k == "+":
                v = r.randrange(3, 25)
                lines.append("+ %d sold %s" % (v, r.choice(["goats", "rope", "fish", "lamps"])))
                coins += v
            else:
                v = r.randrange(3, 25)
                lines.append("- %d paid for %s" % (v, r.choice(["the ferry", "food", "repairs", "a guide"])))
                coins -= v
        if coins > 0:
            return "A trader starts with %d coins. These things happen in order:\n%s\nHow many coins does the trader have at the end?" % (start, "\n".join(lines)), coins


def p_rank(r, day):
    ns = r.sample(range(10, 100), 9)
    s = sorted(ns)
    return "Numbers: %s\nAdd the 3rd smallest number and the 2nd largest number of this list." % ", ".join(map(str, ns)), s[2] + s[-2]


def p_seq(r, day):
    a, m, c, n = r.randrange(2, 10), r.randrange(2, 5), r.randrange(1, 7), r.randrange(5, 8)
    t = a
    for _ in range(n - 1):
        t = t * m - c
    return "The first term of a sequence is %d. Each next term is the term before it times %d, minus %d. What is term number %d?" % (a, m, c, n), t


def p_bridge(r, day):
    p, k, g = r.randrange(8, 15), r.randrange(2, 6), r.randrange(3, 10)
    return "The bridge has %d planks. Under every plank lies %d gold coins, but %d of the planks are rotten and have nothing under them. How many gold coins lie under the bridge?" % (p, g, k), (p - k) * g


def p_tower(r, day):
    f, a, d = r.randrange(4, 8), r.randrange(5, 13), r.randrange(2, 6)
    return "The tower has %d floors. The first floor holds %d gold coins, and each floor above holds %d coins more than the floor below it. How many gold coins does the tower hold in all?" % (f, a, d), f * a + d * f * (f - 1) // 2


def p_mine(r, day):
    c, t, s = r.randrange(6, 13), r.randrange(5, 11), r.randrange(2, 6)
    return "A mine cart carries %d gold coins per trip. It makes %d trips. On every 3rd trip (the 3rd, the 6th, and so on) it spills %d coins on the way. How many coins arrive?" % (c, t, s), t * c - (t // 3) * s


def p_boat(r, day):
    x, y, z = r.randrange(5, 10), r.randrange(4, 9), r.randrange(3, 9)
    return "The boat carries %d gold coins on each of its %d crossings. The ferryman keeps %d coins in all as his fee. How many coins arrive on the island?" % (x, y, z), x * y - z


def p_dive(r, day):
    p, d, q, v = r.randrange(2, 6), r.randrange(3, 8), r.randrange(1, 4), r.randrange(2, 6)
    return "A diver brings up %d pearls on each of %d dives and keeps %d pearls for herself. Every other pearl sells for %d gold coins. How many gold coins do the sold pearls bring?" % (p, d, q, v), (p * d - q) * v


def p_shelter(r, day):
    h, e, b, w = r.randrange(3, 9), r.randrange(2, 5), r.randrange(1, 5), r.randrange(2, 5)
    return "In the shelter live %d hens, and each hen lays %d eggs during the storm. %d eggs break. Every egg that is left is worth %d gold coins. How many gold coins are the eggs worth?" % (h, e, b, w), (h * e - b) * w


SCOUT_KINDS = [("words", p_words), ("grid", p_grid), ("bus", p_bus), ("ledger", p_ledger), ("rank", p_rank), ("seq", p_seq)]
BRANCH = {"bridge": p_bridge, "tower": p_tower, "mine": p_mine, "boat": p_boat, "dive": p_dive, "shelter": p_shelter}
NORTH, SOUTH, STORM = ("bridge", "tower", "mine"), ("boat", "dive"), ("shelter",)


# ---- the planned refusals
def refusal_plan(seed):
    """{(day, step): number of refusals}. Day 1: two scouts once. Day 3: two other scouts once. Day 2: one scout four times. The boat once on each south day."""
    order = rng(seed, "refusals").sample(range(1, 7), 6)
    plan = {(1, "scout-%d" % order[0]): 1, (1, "scout-%d" % order[1]): 1, (3, "scout-%d" % order[2]): 1, (3, "scout-%d" % order[3]): 1, (2, "scout-%d" % order[4]): 4,
            (2, "boat"): 1, (4, "boat"): 1}
    return plan


def rules_for(seed, day, step, count):
    r = rng(seed, "rules", day, step)
    out = []
    for _ in range(count):
        n, a = r.randrange(2, 10), r.choice(["add", "subtract"])
        out.append({"text": r.choice(RULES).format(a=a, n=n), "delta": n if a == "add" else -n})
    return out


def day(seed, d):
    """Everything about day d: puzzles, the right answers, rules, the council's code, the direction, the weather, the gold."""
    dirn, weather = DIRECTION[(d - 1) % 4 + 1], WEATHER[(d - 1) % 4 + 1]
    plan = refusal_plan(seed) if d <= 4 else {}
    out = {"day": d, "direction": dirn, "weather": weather, "steps": {}}
    for tries in range(1000):  # the parity of the six final answers decides the direction
        total, steps = 0, {}
        for k, (kind, make) in enumerate(SCOUT_KINDS, 1):
            name = "scout-%d" % k
            text, base = make(rng(seed, "scout", d, k, tries), d)
            rules = rules_for(seed, d, name, plan.get((d, name), 0))
            final = base + sum(x["delta"] for x in rules)
            steps[name] = {"kind": kind, "text": text, "base": base, "rules": rules, "final": final}
            total += final
        if (total % 2 == 0) == (dirn == "north"):
            break
    out["steps"].update(steps)
    for name, make in BRANCH.items():
        text, gold = make(rng(seed, name, d), d)
        rules = rules_for(seed, d, name, plan.get((d, name), 0)) if name == "boat" else []
        out["steps"][name] = {"kind": name, "text": text, "base": gold, "rules": rules, "final": gold + sum(x["delta"] for x in rules)}
    chars = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    r = rng(seed, "council", d)
    parts = ["".join(r.choice(chars) for _ in range(3)) for _ in range(3)]
    for name, part in zip(("council-a", "council-b", "council-c"), parts):
        out["steps"][name] = {"kind": "council", "part": part, "text": "Your third of today's code is: %s\nThe whole code is the three thirds one after the other, in the order a, b, c, with nothing between them." % part}
    out["code"] = "".join(parts)
    out["ran"] = sorted(list(NORTH if dirn == "north" else SOUTH) + (list(STORM) if weather == "storm" else []))
    out["gold"] = sum(out["steps"][s]["final"] for s in out["ran"])
    return out


def target(seed):
    """The gold at which the island is rich enough: more than after day 3, and not more than after day 4."""
    g = [day(seed, i)["gold"] for i in range(1, 5)]
    r = rng(seed, "target")
    return sum(g[:3]) + 1 + r.randrange(0, max(1, min(g[3], 12)))


def puzzle_text(seed, d, name):
    s = day(seed, d)["steps"][name]
    head = "Day %d. Puzzle for the step %s.\n" % (d, name)
    if s["kind"] == "council":
        return head + s["text"] + "\n"
    return head + s["text"] + "\nAnswer with one whole number.\n"


PLAYED = "Made by the test agent instead of"  # a played run (hoghm --test-agents): its agents solve nothing, so the island takes their answers as right


def played(path):
    try:
        return PLAYED in Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False


def answer_of(path):
    """The number after 'ANSWER:' in a result file, or None."""
    try:
        m = re.search(r"^\s*ANSWER:\s*(-?\d+)", Path(path).read_text(encoding="utf-8", errors="replace"), re.M)
    except OSError:
        return None
    return int(m.group(1)) if m else None


def world(project):
    return Path(project) / "world"


def current_day(project):
    try:
        return int((world(project) / "current").read_text())
    except (OSError, ValueError):
        raise SystemExit("no current day: the step 'day' has not run")
