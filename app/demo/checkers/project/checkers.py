"""Checkers on a small board of 6 x 6: the board and the rules. It chooses no move; the players do that.
    python checkers.py start PROJECT                 a new game
    python checkers.py move PROJECT White|Black FILE  the move that a player wrote into FILE
    python checkers.py final PROJECT FILE             does the arbiter's report name the right winner?
The game is in game/state.json, and as a picture in game/BOARD.md. Running a command again changes nothing."""
import json, re, sys
from pathlib import Path

N, LIMIT = 6, 12  # the board; after so many moves of each side the pieces are counted
OTHER = {"White": "Black", "Black": "White"}


def name(x, y):
    return "abcdef"[x] + str(y + 1)


def start():
    b = {name(x, y): "w" if y < 2 else "b" for y in (0, 1, 4, 5) for x in range(N) if (x + y) % 2 == 0}
    return {"board": b, "turn": "White", "moves": [], "over": None}


def steps(b, at, jump, done=()):
    """The ways of the piece on this square: with jump only those that capture, each to its very end."""
    p, x, y = b[at], ord(at[0]) - 97, int(at[1]) - 1
    out = []
    for dx in (-1, 1):
        for dy in (-1, 1) if jump or p.isupper() else (1,) if p == "w" else (-1,):
            x1, y1, x2, y2 = x + dx, y + dy, x + 2 * dx, y + 2 * dy
            if not jump:
                if 0 <= x1 < N and 0 <= y1 < N and name(x1, y1) not in b:
                    out.append([at, name(x1, y1)])
            elif 0 <= x2 < N and 0 <= y2 < N and name(x2, y2) not in b and b.get(name(x1, y1), p).lower() != p.lower():
                after = {k: v for k, v in b.items() if k not in (at, name(x1, y1))}
                after[name(x2, y2)] = p
                out += [[at] + way for way in steps(after, name(x2, y2), True) or [[name(x2, y2)]]]
    return out


def allowed(b, side):
    mine = [k for k in sorted(b) if b[k].lower() == side[0].lower()]
    return [w for k in mine for w in steps(b, k, True)] or [w for k in mine for w in steps(b, k, False)]


def play(s, way):
    b, side = s["board"], s["turn"]
    p = b.pop(way[0])
    for a, z in zip(way, way[1:]):
        if abs(ord(a[0]) - ord(z[0])) == 2:
            b.pop(chr((ord(a[0]) + ord(z[0])) // 2) + str((int(a[1]) + int(z[1])) // 2))
    b[way[-1]] = p.upper() if way[-1][1] == (str(N) if p == "w" else "1") else p
    s["moves"].append("-".join(way))
    s["turn"] = OTHER[side]
    if not allowed(b, s["turn"]):
        s["over"] = "%s wins: %s can't move any more." % (side, OTHER[side])
    elif len(s["moves"]) >= 2 * LIMIT:
        w, k = (sum(2 if v.isupper() else 1 for v in b.values() if v.lower() == c) for c in "wb")
        s["over"] = "%s after %d moves each: White has %d points, Black %d (a king counts 2)." % ("White wins" if w > k else "Black wins" if k > w else "Nobody wins", LIMIT, w, k)


def picture(s):
    b = s["board"]
    rows = ["    a b c d e f"] + ["  %d %s %d" % (y + 1, " ".join(b.get(name(x, y), "." if (x + y) % 2 == 0 else " ") for x in range(N)), y + 1) for y in reversed(range(N))] + ["    a b c d e f"]
    moves = ["%2d. White %-12s Black %s" % (i // 2 + 1, s["moves"][i], s["moves"][i + 1] if i + 1 < len(s["moves"]) else "") for i in range(0, len(s["moves"]), 2)]
    return "\n".join(["# Checkers", "", "```", *rows, "```", "w, b = a man of White or Black; W, B = a king", "", "The game is over. " + s["over"] if s["over"] else "Next: " + s["turn"], "", "## Moves", "```", *(moves or ["none yet"]), "```"]) + "\n"


def save(folder, s):
    folder.mkdir(exist_ok=True)
    (folder / "BOARD.md").write_text(picture(s), encoding="utf-8")
    (folder / "state.json").write_text(json.dumps(s, indent=1), encoding="utf-8")


def main(a):
    folder = Path(a[1]) / "game"
    if a[0] == "start":
        s = start()
        save(folder, s)
        print(picture(s))
        return 0
    s = json.loads((folder / "state.json").read_text(encoding="utf-8"))
    said = Path(a[-1]).read_text(encoding="utf-8", errors="replace")
    if a[0] == "final":
        won = re.search(r"WINNER:\W*(White|Black|Nobody)", said, re.I)
        if not s["over"] or not won or won[1].lower() != s["over"].split()[0].lower():
            print("The report must say WINNER: %s" % s["over"].split()[0] if s["over"] else "The game isn't over yet. Next: " + s["turn"])
            return 1
        print(picture(s))
        return 0
    side = a[2]
    if s["over"] or s["turn"] != side:  # this move is on the board already
        print(picture(s))
        return 0
    ways, m = allowed(s["board"], side), re.search(r"MOVE:\W*([a-f][1-6](?:\s*[-:x]\s*[a-f][1-6])+)", said, re.I)
    way = re.findall(r"[a-f][1-6]", m[1].lower()) if m else None
    if way not in ways:
        why = "there is no line like MOVE: a2-b3" if not way else "you have no piece on " + way[0] if s["board"].get(way[0], " ").lower() != side[0].lower() else \
            "who can capture must capture, to the end" if abs(ord(ways[0][0][0]) - ord(ways[0][1][0])) == 2 else "this piece can't go there"
        print("REFUSED: %s, %s.\nAllowed now: %s" % (m[1] if m else "no move", why, ", ".join("-".join(w) for w in ways)))
        return 1
    play(s, way)
    save(folder, s)
    print("%s moves %s.\n\n%s" % (side, "-".join(way), picture(s)))
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:]))
