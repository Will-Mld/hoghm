"""The tour of the Hoghm panel: in a throwaway IDEA with a window (tour.sh starts it, with -Dhoghm.outside=on), every button, link, tab and menu entry
is pressed at least once, taken from what the panel lists, and what it did is checked. Played agents only: no model, no real Air.
Usage (Windows Python): tour.py ENV EVIDENCE [--mcp-port N]. Writes EVIDENCE/tour-result.md and a picture after each press.
Exit 3: a window that asks for a licence, an agreement, a sign-in or a consent is open (it is not answered); 4: the panel never opened."""
import argparse, json, os, re, shutil, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent; SRC = HERE.parent
sys.path.insert(0, str(SRC / "tools"))
import outside  # noqa: E402

PATIENCE = int(os.environ.get("HOGHM_PATIENCE") or 1)  # how many times longer a busy PC may take; what has to happen stays the same

PRESSABLE = {"button", "link", "tab", "menu-item", "check"}
ASKING = re.compile(r"licen|agreement|eula|consent|sign in|log in|trial|activat|enable mcp|privacy|data sharing", re.I)
NEVER = {"hoghm.check.copy": "it would put text into the clipboard of this PC, which the user shares",
         "hoghm.session.copy": "it would put text into the clipboard of this PC, which the user shares"}
WHY = {"hoghm.part.question": "only in a narrow panel (the parts of a run become tabs); this panel was wide. ", "hoghm.part.picture": "only in a narrow panel; this panel was wide. ",
       "hoghm.part.messages": "only in a narrow panel; this panel was wide. ",
       "hoghm.session.note": "a line that only says something (never on). ", "hoghm.settings.outside": "set and locked: this IDEA was started with -Dhoghm.outside=on. ",
       "hoghm.clean.oldfiles.delete": "only when files of Hoghm 0.3 are on the PC; the tour's own user folder has none. ",
       "hoghm.review.task": "only when the task of a workspace is longer than 600 letters; the examples have shorter ones. ",
       "hoghm.status.close": "the status line shows only when a plan can't start; nothing in the tour failed that way. "}
REAL = {"hoghm.turn.plan.ok", "hoghm.run.continue", "hoghm.gate.continue", "hoghm.gate.again", "hoghm.retry", "hoghm.failed.again", "hoghm.choice.send.0", "hoghm.send"}
LAST = re.compile(r"delete|\.stop$|gate\.stop|plan\.no|hidebutton|run\.hide|step\.end|close$|\.back$")


def base(ref):
    return ref.split("#")[0] if ref else ref


def gone(folder):
    """Deletes a made-up run. Hoghm may be reading it at that moment, and then Windows says no for a while."""
    for _ in range(20):
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            return
        time.sleep(0.25)
    shutil.rmtree(folder)


class Tour:
    def __init__(s, env, evid, mcp_port):
        s.env, s.evid, s.mcp_port = Path(env), Path(evid), mcp_port
        s.stand, s.air, s.proj = s.env / "stand-in", s.env / "air", s.env / "proj" / "game"
        s.samples = SRC / "idea-plugin" / "samples"
        s.rows, s.seen, s.pressed, s.problems, s.n = [], {}, set(), [], 0
        s.evid.mkdir(parents=True, exist_ok=True)
        s.door = None

    # ---- talking to the panel
    def connect(s, seconds=420):
        end = time.monotonic() + seconds
        home = s.env / "home" / ".hoghm"
        while time.monotonic() < end:
            asking = s.asking()
            if asking:
                return asking
            try:
                s.door = outside.Door(outside.find(home), "game")
                hello = s.door.call("GET", "hello")
                if any(p["name"] == "game" for p in hello["projects"]):
                    return None
            except (SystemExit, outside.Refused):
                pass
            time.sleep(2)
        raise SystemExit(4)

    def asking(s):
        """A window that asks for a licence or a consent, seen in the IDEA's log or in its windows."""
        if s.door:
            try:
                for d in s.door.call("GET", "dialogs")["dialogs"]:
                    if ASKING.search((d.get("title") or "") + " " + (d.get("text") or "")[:400]):
                        return "%s: %s" % (d.get("title"), (d.get("text") or "")[:200])
            except outside.Refused:
                pass
        return None

    def get(s, route, **q):
        return s.door.call("GET", route, query=q or None)

    def post(s, route, **body):
        return s.door.call("POST", route, body)

    def panel(s):
        return s.get("panel")

    def dialogs(s):
        return s.get("dialogs")["dialogs"]

    def lines(s, f):
        """The whole lines (a program may be writing the last one now)."""
        return f.read_text(encoding="utf-8", errors="replace").split("\n")[:-1] if f.exists() else []

    def logged(s, f):
        out = []
        for x in s.lines(f):
            try: out.append(json.loads(x))
            except ValueError: out.append(None)  # keeps the count of lines
        return out

    def calls(s):
        return [x["args"] if x else [] for x in s.logged(s.stand / "calls.log")]

    def airs(s):
        return [x or [] for x in s.logged(s.air / "calls.log")]

    def look(s):
        p, d = s.panel(), s.dialogs()
        try:
            e = s.get("editor")
        except outside.Refused:
            e = {}
        shown = {x["ref"]: x for x in p["parts"] if x.get("shown")}
        notice = " | ".join("%s: %s" % (n["kind"], n["text"]) for n in p.get("notices", []) if n.get("shown") and n.get("text"))
        inside = {"%s/%s" % (i["id"], x["ref"]): x for i in d for x in i["parts"] if x.get("shown")}
        return {"page": p.get("page"), "shown": shown, "inside": inside, "menu": [r for r, x in shown.items() if x.get("menu")], "notice": notice,
                "dialogs": {x["id"]: x for x in d}, "editor": e.get("chosen"), "open": e.get("open", []), "talk": (p.get("talk") or "")}

    def text(s, o, name):
        """The words of the part, in the panel or in an open window."""
        parts = [x for r, x in o["shown"].items() if base(r) == name] + [x for r, x in o.get("inside", {}).items() if base(r.split("/", 1)[1]) == name]
        return " ".join((x.get("text") or "") + " " + " ".join(x.get("rows") or []) for x in parts)

    # ---- one press and its check
    def holds(s, w, b, o, calls, airs):
        if "|" in w: return any(s.holds(x, b, o, calls, airs) for x in w.split("|"))
        kind, _, arg = w.partition(":")
        new = [d for i, d in o["dialogs"].items() if i not in b["dialogs"]]
        if kind == "page": return o["page"] == arg
        if kind == "dialog": return any(arg.lower() in (d.get("title") or "").lower() for d in new)
        if kind == "nodialog": return not new and len(o["dialogs"]) < len(b["dialogs"]) if arg else not new
        if kind == "call": return any(" ".join(c).startswith(arg) for c in calls)
        if kind == "air": return any(" ".join(c).startswith(arg) for c in airs)
        if kind == "menu": return bool(o["menu"]) and (not arg or any(base(m) == arg for m in o["menu"]))
        if kind == "editor": return bool(o["editor"]) and (o["editor"] != b["editor"] or len(o["open"]) > len(b["open"])) and o["editor"].replace("\\", "/").endswith(arg)
        if kind == "notice": return o["notice"] != b["notice"] and arg.lower() in o["notice"].lower()
        if kind == "shown": return any(base(r) == arg for r in o["shown"])
        if kind == "gone": return not any(base(r) == arg for r in o["shown"])
        if kind == "text": n, _, words = arg.partition("="); return words.lower() in s.text(o, n).lower()
        if kind == "changed": return s.did(b, o, calls, airs) != "nothing seen"
        raise ValueError(w)

    def did(s, b, o, calls, airs):
        out = []
        if o["page"] != b["page"]: out.append("page %s" % o["page"])
        out += ["window “%s”" % d.get("title") for i, d in o["dialogs"].items() if i not in b["dialogs"]]
        out += ["window “%s” closed" % d.get("title") for i, d in b["dialogs"].items() if i not in o["dialogs"]]
        if o["menu"] and o["menu"] != b["menu"]: out.append("menu: " + ", ".join(sorted({base(m) for m in o["menu"]}))[:160])
        out += ["sent: " + " ".join(re.sub(r".*[\\/]", "", a) for a in c[:4]) for c in calls][:3]
        out += ["Air: " + " ".join(c[:3]) for c in airs][:2]
        if o["editor"] != b["editor"] and o["editor"]: out.append("editor: " + re.sub(r".*[\\/]", "", o["editor"]))
        if o["notice"] != b["notice"] and o["notice"]: out.append("notice: " + o["notice"][:120])
        came = sorted({base(r) for r in o["shown"]} - {base(r) for r in b["shown"]} - {base(m) for m in o["menu"]})
        went = sorted({base(r) for r in b["shown"]} - {base(r) for r in o["shown"]} - {base(m) for m in b["menu"]})
        turned = [base(r) for r, x in o["shown"].items() if r in b["shown"] and x.get("open") != b["shown"][r].get("open")]
        if turned: out.append("opened or closed: " + ", ".join(turned)[:120])
        if came: out.append("+" + ", ".join(x for x in came if x)[:120])
        if went: out.append("-" + ", ".join(x for x in went if x)[:120])
        return "; ".join(out) or "nothing seen"

    def before(s, kind, name, words, dialog):
        """What a person does before the press: types, chooses, ticks a row of a window's table, chooses in a window's list."""
        if kind == "tick":  # ticked afterwards, whatever it was before
            end = time.monotonic() + PATIENCE * 20  # until the row is listed
            while True:
                rows = next((x.get("rows") or [] for d in s.dialogs() if d["id"] == dialog for x in d["parts"] if x["ref"] == name), [])
                if any(words in r for r in rows) or time.monotonic() > end: break
                time.sleep(1)
            if not any(words in r and r.startswith("[x]") for r in rows): s.post("dialog", dialog=dialog, press={"name": name, "row": words, "column": 0}); time.sleep(0.5)
        elif kind == "pick":  # the list may still be filled
            for n in range(20):
                try:
                    s.post("dialog", dialog=dialog, choose={"name": name, "item": words}); return
                except outside.Refused as x:
                    if x.code != 404 or n == 19: raise
                    time.sleep(1)
        elif kind == "type": s.post("type", name=name, text=words)
        else: s.post("choose", name=name, item=words)

    def press(s, state, ref, e, row=None, right=False, dialog=None):
        """Presses one part (in the panel, or in the window `dialog`), waits for what is expected, keeps a picture."""
        for kind, name, words in e.get("before", []):
            try:
                for n in range(20):
                    try: s.before(kind, name, words, dialog); break
                    except outside.Refused as x:
                        if n == 19 or not x.why.startswith("No row"): raise
                        time.sleep(1)  # the list is still being read
            except outside.Refused as x:
                s.problem("Before %s (%s): %s %s" % (ref, state, kind, x.why))
        end = time.monotonic() + PATIENCE * 20  # a window that is still busy with the press before
        while dialog and time.monotonic() < end and not any(x["ref"] == ref and x.get("enabled") for d in s.dialogs() if d["id"] == dialog for x in d["parts"]): time.sleep(0.5)
        b, c0, a0 = s.look(), len(s.calls()), len(s.airs())
        how = {"name": ref, **({"row": row} if row is not None else {}), **({"right": True} if right else {})}
        try:
            if dialog: s.post("dialog", dialog=dialog, press=ref)
            else: s.post("press", **how)
            refused = None
        except outside.Refused as x:
            refused = "%s %s" % (x.code, x.why)
        want = e.get("want", ["changed"])
        end, ok, o = time.monotonic() + PATIENCE * e.get("wait", 10), False, b
        while not refused:
            time.sleep(0.4)
            o = s.look(); calls, airs = s.calls()[c0:], s.airs()[a0:]
            ok = all(s.holds(w, b, o, calls, airs) for w in want)
            if ok or time.monotonic() > end: break
            if want == ["menu"] and not o["menu"] and time.monotonic() > end - 5 and not e.get("again"):  # see gear() in windows
                e = {**e, "again": True}; s.post("press", **how)
        what = refused and "refused: " + refused or s.did(b, o, s.calls()[c0:], s.airs()[a0:])
        s.n += 1
        pic = "%03d-%s.png" % (s.n, re.sub(r"[^\w.-]+", "_", ref + ("-" + str(row) if row else "")))
        s.picture(pic, o, b, dialog)
        label = ref + (" (row “%s”%s)" % (row, ", right click" if right else "") if row is not None else "")
        s.rows.append((label, state, what, e.get("say") or " and ".join(want), "PASS" if ok else "FAIL", pic))
        s.pressed.add(base(ref))
        print("%s %s [%s] %s" % ("PASS" if ok else "FAIL", label, state, what), flush=True)
        s.answer(b, e.get("answer"))
        if e.get("then") and ok:  # what the answer of the window leads to
            end = time.monotonic() + PATIENCE * e.get("wait", 10)
            while not (ok := all(s.holds(w, b, s.look(), s.calls()[c0:], s.airs()[a0:]) for w in e["then"])) and time.monotonic() < end: time.sleep(0.5)
            r = s.rows[-1]
            s.rows[-1] = (r[0], r[1], r[2] + "; then: " + s.did(b, s.look(), s.calls()[c0:], s.airs()[a0:]), r[3] + " and then " + " and ".join(e["then"]), "PASS" if ok else "FAIL", r[5])
        return ok

    def picture(s, name, o=None, b=None, dialog=None):
        try:
            o = o or s.look()
            new = [i for i in o["dialogs"] if b and i not in b["dialogs"]]
            top = new or ([dialog] if dialog in o["dialogs"] else []) or [i for i in o["dialogs"] if o["dialogs"][i].get("modal")]
            png = s.door.call("GET", "picture", query={"what": "dialog", "name": top[-1]} if top else {"what": "panel"}, raw=True)
            (s.evid / name).write_bytes(png)
        except outside.Refused as x:
            s.problems.append("No picture %s: %s" % (name, x.why))

    def answer(s, before, how=None):
        """Answers the windows that the press opened: as `how` says ({type, press} or the words of a button), else with Cancel, No or Close."""
        for _ in range(6):
            time.sleep(0.5)
            new = [d for d in s.dialogs() if d["id"] not in before["dialogs"]]
            if not new: return
            d = new[-1]
            body = {"dialog": d["id"]}
            path = None
            if how == "save":  # the folder of the project into the path field (the file name is filled in), then OK
                path = next((x["ref"] for x in d["parts"] if x.get("kind") == "field" and x.get("shown") and ".hoghm" not in (x.get("text") or "")), None)
                if path: s.post("dialog", dialog=d["id"], type={"name": path, "text": str(s.proj)}); time.sleep(2)
                how = "OK"
            if isinstance(how, dict):
                body.update(how); how = None
            elif isinstance(how, str):
                body["press"] = how; how = None
            else:
                words = [x["text"] for x in d.get("buttons", [])]
                w = next((w for w in ("Cancel", "No", "Close", "Don't Save") if w in words), None)
                body.update({"press": w} if w else {"close": True})
            for wait in range(12):
                try:
                    s.post("dialog", **body); break
                except outside.Refused as x:
                    if "not enabled" in x.why and wait < 11:
                        if path and wait in (4, 8): s.post("dialog", dialog=d["id"], type={"name": path, "text": str(s.proj) + ("\\" if wait == 4 else "")})  # changed words: the tree may not have followed them yet
                        time.sleep(1); continue
                    s.problems.append("The window “%s” could not be answered (%s): %s" % (d.get("title"), body, x.why))
                    return
            return  # one window; what it opens next is looked at by the caller

    # ---- sweeping a state
    def note(s, state, parts, where="panel"):
        for p in parts:
            if p.get("kind") in PRESSABLE:
                if not p.get("name"):
                    if p.get("shown") and where == "panel": s.problem("A part without a name in %s: %s “%s”" % (state, p["kind"], (p.get("text") or "")[:60]))
                    continue
                k = base(p["ref"])
                why = "shown, on" if p.get("shown") and p.get("enabled") else "shown, off" if p.get("shown") else "listed, not shown"
                s.seen.setdefault(k, {})[state] = why

    def problem(s, text):
        if text not in s.problems: s.problems.append(text)

    def sweep(s, state, setup, skip=(), over=None, rounds=40):
        """Presses each part of this state that wasn't pressed before; after each press the state is made again."""
        over = over or {}
        for _ in range(rounds):
            parts = s.panel()["parts"]; s.note(state, parts)
            todo = [p for p in parts if p.get("kind") in PRESSABLE and p.get("name") and p.get("shown") and p.get("enabled") and not p.get("menu")
                    and base(p["ref"]) not in s.pressed and base(p["ref"]) not in skip and base(p["ref"]) not in NEVER]
            if not todo: return
            todo.sort(key=lambda p: (p["name"].endswith("close"), bool(LAST.search(p["name"]))))  # closing comes last of all
            p = todo[0]; e = s.merged(p["name"], over)
            if p["name"] in REAL and not s.text(s.look(), "hoghm.run.title").startswith("Tour:"):
                skip = set(skip) | {p["name"]}; continue  # only on a made-up run: here it could start real agents
            s.press(state, p["ref"], e)
            if e.get("menu"): s.items(state, p["ref"], setup, over)
            s.settle(); setup()

    def picture_ref(s):
        """The picture of the steps that is shown (the panel keeps another one for a narrow layout)."""
        return next((x["ref"] for x in s.panel()["parts"] if x.get("name") == "hoghm.picture" and x.get("shown")), "hoghm.picture")

    def items(s, state, opener, setup, over=None, row=None, right=False):
        """Each entry of the menu that `opener` (a ref, or a function that finds it) opens."""
        for _ in range(20):
            o = s.look()
            if not o["menu"]:
                s.post("press", name=opener() if callable(opener) else opener, **({"row": row} if row is not None else {}), **({"right": True} if right else {})); time.sleep(1); o = s.look()
            s.note(state, [o["shown"][m] for m in o["menu"]])
            todo = [m for m in o["menu"] if o["shown"][m].get("enabled") and base(m) not in s.pressed and base(m) not in NEVER]
            if not todo:
                s.settle(); return
            m = todo[0]; e = s.merged(base(m), over or {})
            s.press(state, m, e)
            s.settle(); setup()

    def settle(s):
        """No window, no menu open."""
        for _ in range(4):
            ds = s.dialogs()
            if not ds: break
            s.answer({"dialogs": {}})
        if s.look()["menu"]:
            try: s.post("show", page=s.panel().get("page") or "hoghm")
            except outside.Refused: pass
        end = time.monotonic() + PATIENCE * 90  # an example on its way into the project and into Main's chat: one at a time
        while time.monotonic() < end and re.match(r"works: (Copying|Main reads|Looking)", s.look()["notice"]): time.sleep(1)

    def dialog_sweep(s, state, opener_press, title, skip=(), over=None, closers=("Cancel", "Close", "OK"), ready=None):
        """Opens the window, presses each hoghm part and each button of it once; the window is opened again when a press closes it."""
        over = over or {}
        for _ in range(30):
            d = s.window(title)
            if not d:
                opener_press(); d = s.window(title, wait=15)
                if not d:
                    s.problem("The window “%s” did not open for %s" % (title, state)); return
                end = time.monotonic() + PATIENCE * 40
                while ready and time.monotonic() < end and not any(base(p["ref"]) == ready for p in d["parts"]):
                    time.sleep(1); d = s.window(title) or d
            s.note(state, d["parts"], "dialog")
            todo = [p for p in d["parts"] if p.get("kind") in PRESSABLE and (p.get("name") or "").startswith("hoghm.") and p.get("shown")
                    and (p.get("enabled") or over.get(p["name"], {}).get("before"))  # off until a row is ticked first
                    and base(p["ref"]) not in s.pressed and base(p["ref"]) not in skip and base(p["ref"]) not in NEVER]
            todo.sort(key=lambda p: (p["name"].endswith("close"), bool(LAST.search(p["name"]))))
            if todo:
                p = todo[0]; e = s.merged(p["name"], over)
                s.press(state, p["ref"], e, dialog=d["id"]); continue
            words = [b["text"] for b in d.get("buttons", []) if b.get("enabled") and "%s: %s" % (title, b["text"]) not in s.pressed
                     and not (b.get("name") or "").startswith("hoghm.")]  # named ones are pressed by their name above
            words.sort(key=lambda w: w in closers)
            if not words:
                s.settle(); return
            w = words[0]; e = over.get(w, {"want": ["changed"]})
            s.press(state, w, e, dialog=d["id"])
            s.pressed.add("%s: %s" % (title, w)); s.rows[-1] = (title + ": " + w,) + s.rows[-1][1:]
            s.settle()

    def window(s, title, wait=0):
        end = time.monotonic() + PATIENCE * wait
        while True:
            d = [x for x in s.dialogs() if title.lower() in (x.get("title") or "").lower()]
            if d or time.monotonic() >= end: return d[-1] if d else None
            time.sleep(0.5)

    # ---- what each part should do
    def merged(s, name, over):
        e, o = s.expect(name), over.get(name, {})
        if "want" in o and "say" not in o: e.pop("say", None)
        return {**e, **o}

    def expect(s, name):
        for pattern, e in EXPECT:
            m = re.fullmatch(pattern, name)
            if m: return e(m) if callable(e) else dict(e)
        return {"want": ["changed"], "say": "something visible (no expectation written)"}

    # ---- states made with made-up runs of the stand-in
    def made(s, name, sample, title, edit=None, extra=None):
        v = json.loads((s.samples / sample).read_text(encoding="utf-8")); v = v.get("view", v)
        run = s.stand / "runs" / name
        files = run / "files"; files.mkdir(parents=True, exist_ok=True)

        def fix(x):
            if isinstance(x, dict):
                for k, y in x.items():
                    if k in ("path", "file") and isinstance(y, str) and y:
                        f = files / re.sub(r".*[\\/]", "", y); f.write_text("Made for the tour: %s\n" % f.name, encoding="utf-8"); x[k] = str(f)
                    else: fix(y)
            elif isinstance(x, list):
                for y in x: fix(y)
        fix(v)
        v.update(run=name, title=title)
        if edit: edit(v)
        (run / "view.json").write_text(json.dumps(v, ensure_ascii=False), encoding="utf-8")
        (run / "played.json").write_text(json.dumps({"created": "2026-12-21T%02d:00:00Z" % (len(name) % 24), **(extra or {})}, ensure_ascii=False), encoding="utf-8")
        return run

    def pick(s, title, wait=25):
        """Chooses the run with this title in the list of Workflows."""
        s.post("show", page="workflows")
        end = time.monotonic() + PATIENCE * wait
        while time.monotonic() < end:
            try:
                p = s.panel(); runs = [x for x in p["parts"] if x["ref"] == "hoghm.runs"]
                if runs and any(title in r for r in runs[0].get("rows") or []):
                    if s.text(s.look(), "hoghm.run.title").strip() != title:
                        s.post("choose", name="hoghm.runs", item=title)
                    time.sleep(1.2)
                    if title in s.text(s.look(), "hoghm.run.title"): return True
                elif runs: s.post("press", name="hoghm.back") if any(x["ref"] == "hoghm.back" and x.get("shown") for x in p["parts"]) else None
            except outside.Refused:
                pass
            time.sleep(1)
        s.problem("The run “%s” could not be chosen" % title)
        return False

    def fresh(s, name, sample, title, edit=None, extra=None):
        """A new made-up run each time (the panel remembers what was answered in a run); the one before goes."""
        n = s.count = getattr(s, "count", 0) + 1
        for old in (s.stand / "runs").glob(name + "--*"): gone(old)
        s.cur = "%s (%d)" % (title, n)
        s.made("%s--%d" % (name, n), sample, s.cur, edit, extra)
        s.pick(s.cur)

    def run_state(s, state, name, sample, title, edit=None, extra=None, skip=(), over=None):
        def setup():
            s.settle(); s.fresh(name, sample, title, edit, extra)
        setup()
        s.picture("%s.png" % re.sub(r"\W+", "-", state))
        s.sweep(state, setup, skip, over)
        return setup

    # ---- the whole tour
    PARTS = ("first_start", "library", "workspace", "states", "workflows", "windows", "talk", "notices", "demo", "mcp")

    def tour(s, only=None):
        s.post("show", page="hoghm")
        time.sleep(3)
        for part in only or s.PARTS:
            getattr(s, part)()

    def hold(s):
        """For trying things by hand: a made-up run is chosen, then the IDEA stays until ENV/stop exists (at most 15 minutes)."""
        s.fresh("tour-steps", "view-running.json", "Tour: the steps")
        end = time.monotonic() + PATIENCE * 900
        while time.monotonic() < end and not (s.env / "stop").exists(): time.sleep(2)

    def first_start(s):
        st = "first start"
        end = time.monotonic() + PATIENCE * 60
        while time.monotonic() < end and not s.text(s.look(), "hoghm.hello"): time.sleep(1)
        if "Hello" not in s.text(s.look(), "hoghm.hello"): s.problem("The first words of Hoghm did not come within a minute: " + s.text(s.look(), "hoghm.console")[:200])
        s.picture("first-start.png")
        back = lambda: (s.settle(), s.post("show", page="hoghm"), time.sleep(1))
        s.sweep(st, back, skip={"hoghm.tab.library", "hoghm.tab.workflows", "hoghm.console.yes", "hoghm.console.no"})
        s.items(st, "hoghm.gear", back, over={"hoghm.settings": {"want": ["dialog:Settings"], "answer": "Cancel", "wait": 20}})

    def talk(s):
        """Hoghm asks before it repairs something: No once, then Yes once."""
        st = "talk with Hoghm"
        s.post("show", page="hoghm"); time.sleep(1)
        for word in ("hoghm.console.no", "hoghm.console.yes"):  # a repair waits for the user's yes; this one finds nothing to delete here
            end = time.monotonic() + PATIENCE * 60  # the question before is still there, greyed out, until Hoghm has taken the answer
            while time.monotonic() < end and any(base(r).startswith("hoghm.console.") and base(r)[14:] in ("yes", "no") for r in s.look()["shown"]): time.sleep(1)
            s.post("type", name="hoghm.console.input", text="Delete the old program files.\nFAKE: answer I can delete them.|DO: fix old-files")
            s.post("press", name="hoghm.console.ask")
            end = time.monotonic() + PATIENCE * 60
            while time.monotonic() < end and not any(base(r) == word for r in s.look()["shown"]): time.sleep(1)
            if any(base(r) == word for r in s.look()["shown"]): s.press(st, word, s.expect(word))
            else: s.problem("Hoghm did not ask before it deletes (no Yes, do it / No): " + s.text(s.look(), "hoghm.console")[-300:])

    def started(s):
        """A plan that the last entry has started brings its own page when it is there, as after a press on Start: wait for that before the next entry."""
        end = time.monotonic() + PATIENCE * 40
        while time.monotonic() < end and any("Starting the workflow" in (n.get("text") or "") for n in s.panel().get("notices") or [] if n.get("shown")): time.sleep(1)
        time.sleep(2)

    def library_rows(s):
        """The Library with its list, which can need some seconds the first time."""
        s.post("show", page="library"); end = time.monotonic() + PATIENCE * 30
        while True:
            time.sleep(1)
            rows = next((x.get("rows") or [] for x in s.panel()["parts"] if x["ref"] == "hoghm.library.list"), [])
            if rows or time.monotonic() > end: return rows

    def library(s):
        st = "Library"
        rows = s.library_rows()
        if not rows: s.problem("The Library lists nothing")
        heads = {"Demos", "Examples", "Agents", "Rules", "Servers", "Skills"}
        for r in rows:
            if r.split(" · ")[0].strip() in heads or r.strip().isupper(): continue  # the heads of the groups
            s.started(); s.post("show", page="library")
            try: s.post("choose", name="hoghm.library.list", item=r)
            except outside.Refused as x: s.problem("Library row “%s” can't be chosen: %s" % (r, x.why)); continue
            time.sleep(1)
            key = r.split(" · ")[0].strip()
            end = time.monotonic() + PATIENCE * 5
            while True:
                details = s.text(s.look(), "hoghm.library.details")
                if key[:12].lower() in details.lower() or time.monotonic() > end: break
                time.sleep(0.3)
            s.rows.append(("hoghm.library.list (chose “%s”)" % key[:40], st, "details: " + details[:90].replace("|", "/"), "its details are shown",
                           "PASS" if key[:12].lower() in details.lower() else "FAIL", ""))
            def back(r=r):
                s.settle()
                for n in range(6):  # a run that has just started brings its own page a moment later
                    s.post("show", page="library"); time.sleep(0.5)
                    try: s.post("choose", name="hoghm.library.list", item=r); break
                    except outside.Refused as x:
                        if n == 5 or x.code != 409: raise
                        time.sleep(1)
                time.sleep(1)
            s.sweep(st + " “%s”" % key[:30], back, skip={"hoghm.tab.hoghm", "hoghm.tab.workflows", "hoghm.library.play"})
        demo = next((r for r in rows if "puzzle" in r.lower()), None)
        if demo:
            s.post("choose", name="hoghm.library.list", item=demo); time.sleep(1)
            s.press(st + " (demo)", "hoghm.library.list", {"want": ["changed"], "say": "a double click does what its first button does"}, row=demo)
            s.settle()

    def workspace(s):
        st = "workspace with its Main chat"
        s.post("show", page="workflows"); time.sleep(2)
        back = lambda: (s.settle(), s.post("show", page="workflows"), time.sleep(1))
        s.sweep(st, back, skip={"hoghm.tab.hoghm", "hoghm.tab.library"})
        # Hide was the last press: once the list knows it (the panel reads it again every few seconds), nothing is left and the empty list offers its two ways
        end = time.monotonic() + PATIENCE * 30
        while time.monotonic() < end and not any(base(r) == "hoghm.empty.demo" for r in s.look()["shown"]): time.sleep(1)
        for name in ("hoghm.empty.plan", "hoghm.empty.demo"):
            if name in s.pressed: continue
            s.post("show", page="workflows"); time.sleep(1)
            if any(base(r) == name for r in s.look()["shown"]): s.press(st + " (hidden)", name, s.expect(name))
            else: s.problem("After Hide the list was not empty: %s is not shown" % name)

    def states(s):
        first = lambda v: v["forMain"].__setitem__(slice(None), v["forMain"][:1])
        s.run_state("review", "tour-review", "view-review.json", "Tour: the plan to look at")
        s.run_state("review (talk)", "tour-review-talk", "view-review-talk.json", "Tour: a plan from Main")
        s.run_state("running", "tour-running", "view-running.json", "Tour: it works", extra={"after": {"pause": None}})
        s.run_state("question with context", "tour-question", "view-question-why.json", "Tour: a question")
        s.run_state("question (plain)", "tour-question-2", "view-question.json", "Tour: a plain question")
        s.run_state("choice with ticks", "tour-ticks", "view-gate-items.json", "Tour: choose the findings",
                    over={"hoghm.gate.continue": {"want": ["shown:hoghm.error"], "say": "nothing ticked yet: it says to tick first, or All or None"}})
        s.ticks()
        s.run_state("gate", "tour-gate", "view-gate.json", "Tour: may it go on")
        s.run_state("several asks", "tour-asks", "view-asks.json", "Tour: three things for you")
        for i, st in ((1, "a question with its reason"), (2, "a step that failed twice")):
            s.run_state(st, "tour-asks-%d" % i, "view-asks.json", "Tour: one thing for you", edit=lambda v, i=i: v.update(forMain=[v["forMain"][i]]))
        s.run_state("failed step", "tour-failed", "view-failed-and-proposal.json", "Tour: a step failed")
        main = {"main": {"session": "local:main", "agent": "codex", "listed": True, "said": None}}
        s.run_state("stopped", "tour-stopped", "view-running.json", "Tour: stopped", edit=lambda v: v.update(status="STOPPED", statusWord="Stopped"),
                    extra={"controller": "dead", **main})
        s.run_state("done", "tour-done", "view-done.json", "Tour: it is over",
                    extra={**main, "fail": {"workspace": "The package was not written. The check found 1 thing that may be private (it looks for patterns, not for meaning):\n  C:\\Users\\somebody\\game"}},
                    over={"hoghm.run.save": {"want": ["dialog:"], "answer": "save", "say": "a window to choose the file; then Hoghm finds a private text", "wait": 15}})
        s.private()
        s.steps()

    def ticks(s):
        """1 and 3, then all, then none, then send: what reaches Hoghm."""
        st = "choice with ticks"
        s.settle(); s.fresh("tour-ticks", "view-gate-items.json", "Tour: choose the findings")
        s.press(st + " (1 and 3)", "hoghm.findings.none", {"want": ["changed"]})
        for n in (1, 3):
            s.press(st + " (1 and 3)", "hoghm.finding.%d" % n, {"want": ["changed"]})
        c0 = len(s.calls())
        send = next((x["ref"] for x in s.panel()["parts"] if (x.get("name") or "").startswith("hoghm.choice.send") or x.get("name") == "hoghm.gate.continue"), None)
        if send:
            s.press(st + " (send 1 and 3)", send, {"want": ["call:answer"]})
            words = " ".join(" ".join(c) for c in s.calls()[c0:])
            sent = json.loads(next((l for l in s.lines(s.stand / "calls.log")[c0:] if '"answer"' in l), "{}") or "{}").get("words") or ""
            words = sent or words
            ok = bool(sent) and all(str(n) in sent for n in (1, 3)) and "2." not in sent
            s.rows.append(("(what was sent)", st, words[-160:].replace("|", "/"), "the findings 1 and 3", "PASS" if ok else "FAIL", ""))

    def private(s):
        st = "private-folder dialog"
        d = s.window("Before It Is Saved", wait=3)
        if not d:
            s.settle(); s.fresh("tour-done", "view-done.json", "Tour: it is over", extra={"fail": {"workspace": "The check found 1 thing that may be private:\n  C:\\Users\\somebody"}})
            b = s.look(); s.post("press", name="hoghm.run.save"); time.sleep(2); s.answer(b, "save")
            d = s.window("Before It Is Saved", wait=20)
        if not d: s.problem("The window “Before It Is Saved” did not come after Save as a file, although Hoghm said a text may be private"); return
        s.note(st, d["parts"], "dialog")
        s.post("dialog", dialog=d["id"], type={"name": "hoghm.private.hide", "text": "someone"})
        c0 = len(s.calls())
        s.press(st, "Save", {"want": ["call:workspace save"], "say": "Hoghm is asked again, with --hide someone"}, dialog=d["id"])
        sent = " ".join(" ".join(c) for c in s.calls()[c0:])
        s.rows.append(("(what was sent)", st, sent[-120:], "--hide someone", "PASS" if "--hide someone" in sent else "FAIL", ""))
        s.pressed.update({"hoghm.private.hide", "hoghm.private.allow"})
        s.settle()

    def steps(s):
        """The menu of a step in the picture, of a working one and of one that is done."""
        def session(n):  # a session that Air knows: Open its chat is on (Air is off in this IDEA: it says so)
            f = s.stand / "runs" / ("session-%s.jsonl" % n); f.write_text("{}\n", encoding="utf-8")
            return {"agent": "codex", "id": "s-%s" % n, "file": str(f), "air": {"session": "local:%s" % n, "agent": "codex"}, "note": "Made up for the tour."}
        sessions = {n: session(n) for n in ("write", "judge", "codex-review", "gemini-review")}
        for st, name, sample, title in (("step menu (working step)", "tour-steps", "view-running.json", "Tour: the steps"),
                                        ("step menu (done step)", "tour-steps-2", "view-sessions.json", "Tour: steps with sessions")):
            def setup(name=name, sample=sample, title=title):
                s.settle(); s.fresh(name, sample, title, extra={"sessions": sessions})
            setup()
            view = json.loads((s.samples / sample).read_text(encoding="utf-8")); view = view.get("view", view)
            agents = [x.get("title") or x["step"] for x in view["steps"] if x.get("kind") == "agent"][:2]  # the others have no menu
            for step in agents:
                ref = s.picture_ref()
                s.press(st, ref, {"want": ["menu"], "say": "its menu opens"}, row=step)
                s.items(st, s.picture_ref, setup, row=step)
                setup()
            if agents:
                s.press(st + " (double click)", s.picture_ref(), {"want": ["changed"], "say": "a double click opens the step's chat in Air (Air is off: it says so)", "wait": 15}, row=agents[0])
                s.rows[-1] = s.rows[-1]; s.settle()

    def workflows(s):
        st = "Workflows page"
        dead = {"controller": "dead"}  # a run that works can't be hidden or deleted
        def two():  # new folders each time, with the same titles: a hidden or deleted one doesn't come back
            n = s.count = getattr(s, "count", 0) + 1
            for name, title in (("tour-z1", "Tour: one to hide"), ("tour-z2", "Tour: one to delete")):
                for old in (s.stand / "runs").glob(name + "--*"): gone(old)
                s.made("%s--%d" % (name, n), "view-done.json", title, extra=dead)
        def setup():
            s.settle(); two()
            s.post("show", page="workflows"); time.sleep(1)
            if any(base(r) == "hoghm.back" for r in s.look()["shown"]): s.post("press", name="hoghm.back"); time.sleep(1.5)
            rows = lambda: [r for x in s.panel()["parts"] if x["ref"] == "hoghm.runs" for r in x.get("rows") or []]
            end = time.monotonic() + PATIENCE * 25  # until each is listed once: for a moment the list still has the one before, with the same title
            while time.monotonic() < end and any(sum(t in r for r in rows()) != 1 for t in ("Tour: one to hide", "Tour: one to delete")): time.sleep(0.5)
        two()
        setup(); s.picture("workflows.png")
        s.sweep(st, setup, skip={"hoghm.tab.hoghm", "hoghm.tab.library"})
        for title in ("Tour: one to hide", "Tour: one to delete"):
            s.post("show", page="workflows"); time.sleep(2)
            s.press(st + " (row menu)", "hoghm.runs", {"want": ["menu"], "say": "the menu of the run"}, row=title, right=True)
            s.items(st + " (row menu)", "hoghm.runs", setup, row=title, right=True,
                    over={"hoghm.run.delete": {"want": ["dialog:"], "answer": "Delete for good", "say": "it asks first; then delete"}})
        def chosen():  # a new one: the panel doesn't show a run again at the place of one it has deleted
            s.settle(); s.fresh("tour-chosen", "view-done.json", "Tour: a chosen one", extra=dead)
        chosen()
        s.sweep(st + " (a run chosen)", chosen, skip={"hoghm.tab.hoghm", "hoghm.tab.library"})
        s.items(st + " (a run chosen)", "hoghm.run.more", chosen)

    def windows(s):
        """Clean up, Check this PC, the start of a plan file, Settings."""
        def gear(name):
            def go():
                for n in range(4):  # an open menu closes when another program's window comes to the front: opened again
                    s.settle(); s.post("show", page="hoghm"); s.post("press", name="hoghm.gear"); time.sleep(1)
                    try: s.post("press", name=name); return
                    except outside.Refused as x:
                        if n == 3 or x.code != 404: raise
            return go
        s.made("tour-old", "view-done.json", "Tour: an old one", extra={"created": "2026-10-01T10:00:00Z", "controller": "dead"})  # a run that works can't be ticked
        old = [("tick", "hoghm.clean.table", "Tour: an old one")]
        s.dialog_sweep("Clean up", gear("hoghm.clean"), "Clean Up", ready="hoghm.clean.table", over={
            "hoghm.clean.hide": {"before": old, "want": ["call:hide"], "say": "the ticked run is hidden"},
            "hoghm.clean.show": {"before": old, "want": ["call:unhide"], "say": "the ticked run is shown again"},
            "hoghm.clean.delete": {"before": old, "want": ["dialog:"], "say": "it asks first (answered with Cancel, No or Escape)"},
            "hoghm.clean.oldfiles.delete": {"want": ["dialog:"], "say": "it asks first (answered with Cancel, No or Escape)"}})
        s.dialog_sweep("Check this PC", gear("hoghm.check"), "Check Hoghm", ready="hoghm.check.repair.1", over={
            "hoghm.check.repair.1": {"want": ["dialog:"], "answer": "Yes", "then": ["call:fix"], "say": "it asks first; Yes: the repair is done (in this IDEA's own user folder)", "wait": 30}})
        plan = s.env / "proj" / "plan" / "test.scenario.json"
        s.dialog_sweep("Start a plan file", gear("hoghm.start"), "Start Hoghm", over={
            "Start": {"before": [], "want": ["call:run"], "say": "the plan starts with test agents", "wait": 20}})
        s.dialog_sweep("Settings", gear("hoghm.settings"), "Settings", closers=("Cancel", "OK", "Apply"), ready="hoghm.settings.check", over={
            "hoghm.settings.check": {"want": ["text:hoghm.settings.result=Home"], "wait": 60},
            "hoghm.settings.also.add": {"want": ["dialog:"], "answer": "save", "then": ["call:home add"], "say": "a window to choose a folder; the project's folder is added", "wait": 30},
            "hoghm.settings.also.drop": {"before": [("pick", "hoghm.settings.also", "game")], "want": ["call:home drop"], "wait": 30}})

    def notices(s):
        """Use this example: Air has no Main chat here, so the notice offers Add it…, Look at the plan here, Try again."""
        st = "notice choices"
        # one at a time: a second example while the first is on its way is not dropped without a word
        s.settle(); s.post("show", page="library")
        end, two = time.monotonic() + 30, []
        while time.monotonic() < end and len(two) < 2:  # the Library is read the first time it is shown
            time.sleep(1)
            two = [r for x in s.panel()["parts"] if x["ref"] == "hoghm.library.list" for r in x.get("rows") or [] if any(k in r for k in ("Design, OK, build", "Two solutions"))][:2]
        if len(two) < 2: s.problem("The Library has not the two examples for the check “one at a time”")
        else:
            slow = s.stand / "slow.json"; slow.write_text('{"workspace": 6}', encoding="utf-8")  # the first one is still on its way at the second press
            try:
                s.post("choose", name="hoghm.library.list", item=two[0]); time.sleep(1); s.post("press", name="hoghm.library.use")
                end = time.monotonic() + PATIENCE * 20  # first it looks at Air; its own next words would take the place of the answer
                while time.monotonic() < end and not s.look()["notice"].startswith("works: Copying"): time.sleep(0.1)
                s.post("choose", name="hoghm.library.list", item=two[1]); time.sleep(0.5)
                s.press(st + " (a second one at once)", "hoghm.library.use", {"want": ["notice:still being opened"], "say": "it says to wait for the first one", "wait": 5})
            finally:
                slow.unlink(missing_ok=True)
            end = time.monotonic() + PATIENCE * 60
            while time.monotonic() < end and not any(base(r) in ("hoghm.notice.add", "hoghm.notice.retry") for r in s.look()["shown"]): time.sleep(1)
        for name in ("hoghm.notice.add", "hoghm.notice.retry", "hoghm.notice.here"):
            if name in s.pressed: continue
            s.settle(); s.post("show", page="library"); time.sleep(1)
            lib = [x for x in s.panel()["parts"] if x["ref"] == "hoghm.library.list"]
            ex = next((r for r in (lib[0].get("rows") or []) if "review-and-repair" in r), None) if lib else None
            if not ex: break
            s.post("choose", name="hoghm.library.list", item=ex); time.sleep(1)
            s.post("press", name="hoghm.library.use")
            end = time.monotonic() + PATIENCE * 40
            while time.monotonic() < end and not any(base(r) == name for r in s.look()["shown"]):
                time.sleep(1)
                if name == "hoghm.notice.retry" and any(base(r) == "hoghm.notice.add" for r in s.look()["shown"]):
                    s.press(st, "hoghm.notice.add", s.expect("hoghm.notice.add"))
            if any(base(r) == name for r in s.look()["shown"]): s.press(st, name, s.expect(name))
            else: s.problem("The notice choice %s never came: %s" % (name, s.look()["notice"][:200]))

    def notice_button(s, st):
        """IDEA's notice of a run that waits (“Answer”): the door does what a click does. The notice closes and the panel shows the run."""
        found = [n for n in s.get("notices")["notices"] if not n["expired"] and ({"Answer", "Open"} & set(n["actions"]))]
        if not found:
            s.problem("While the demo waited, IDEA showed no notice of Hoghm with a button"); return
        n = found[-1]; act = "Answer" if "Answer" in n["actions"] else "Open"
        s.post("show", page="library"); time.sleep(1)
        s.post("notice", id=n["id"], action=act)
        end, closed = time.monotonic() + 20, False
        while time.monotonic() < end and not (closed and s.look()["page"] == "workflows"):
            time.sleep(1)
            closed = any(x["id"] == n["id"] and x["expired"] for x in s.get("notices")["notices"])
        ok = closed and s.look()["page"] == "workflows"
        s.rows.append(("(IDEA's notice: %s)" % act, st, "closed: %s, page: %s" % (closed, s.look()["page"]), "the notice closes, the panel shows the run", "PASS" if ok else "FAIL", ""))

    def demo(s):
        """The demo, played: the plan, a question, the choice of findings, the end."""
        st = "demo played"
        s.settle(); s.started()
        demo = next((r for r in s.library_rows() if "puzzle" in r.lower()), None)
        if not demo: s.problem("No demo in the Library"); return
        s.post("choose", name="hoghm.library.list", item=demo); time.sleep(1)
        if not s.press(st, "hoghm.library.play", {"want": ["call:demo", "page:workflows"], "wait": 40}): return
        for name, want, wait, before in (("hoghm.turn.plan.ok", ["call:approve"], 60, []), ("hoghm.choice.send.1", ["call:reply"], 120, []),
                                         ("hoghm.finding.1", ["changed"], 120, []), ("hoghm.gate.continue", ["call:answer"], 30, [])):
            end = time.monotonic() + PATIENCE * wait
            while time.monotonic() < end and not any(base(r) == name and x.get("enabled") for r, x in s.look()["shown"].items()): time.sleep(1.5)
            if not any(base(r) == name for r in s.look()["shown"]):
                s.problem("In the played demo %s did not come: %s" % (name, s.text(s.look(), "hoghm.turn")[:200])); return
            if name == "hoghm.choice.send.1":
                s.notice_button(st)
            s.press(st, name, {"want": want, "wait": 20, "before": before})
        end = time.monotonic() + PATIENCE * 180
        while time.monotonic() < end and not any(base(r) == "hoghm.run.results" for r in s.look()["shown"]): time.sleep(2)
        done = any(base(r) == "hoghm.run.results" for r in s.look()["shown"])
        s.rows.append(("(the played demo)", st, s.text(s.look(), "hoghm.run.state")[:80], "it ends as done", "PASS" if done else "FAIL", ""))
        if done:
            s.press(st, "hoghm.run.results", {"want": ["menu"]})
            o = s.look()
            if o["menu"]: s.press(st, o["menu"][0], {"want": ["editor:.out.txt"], "say": "what the last step made comes first: the picture"})
            s.settle()

    def shot(s, name, what="ide"):
        """A picture for the plugin's page: the whole IDEA window (or the panel), painted by IDEA itself; no screen capture."""
        png = s.door.call("GET", "picture", query={"what": what}, raw=True)
        (s.evid / name).write_bytes(png)
        w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        s.rows.append(("(picture %s)" % name, what, "%d x %d" % (w, h), "at least 1200 x 760", "PASS" if w >= 1200 and h >= 760 else "FAIL", name))

    def pictures(s):
        """Only with ONLY=pictures: the pictures for the Marketplace page, along the played demo."""
        end = time.monotonic() + PATIENCE * 60
        while time.monotonic() < end and not s.text(s.look(), "hoghm.hello"): time.sleep(1)
        time.sleep(150)  # IDEA indexes the project first ("Analyzing…" in the pictures)
        s.settle(); time.sleep(2); s.shot("page-1-hoghm.png"); s.shot("panel-1-hoghm.png", "panel")
        s.post("show", page="library"); time.sleep(2)
        end, demo = time.monotonic() + 60, None
        while time.monotonic() < end and not demo:
            lib = [x for x in s.panel()["parts"] if x["ref"] == "hoghm.library.list"]
            demo = next((r for r in (lib[0].get("rows") or []) if "puzzle" in r.lower()), None) if lib else None
            time.sleep(1)
        if not demo: s.problem("No demo in the Library"); return
        s.post("choose", name="hoghm.library.list", item=demo); time.sleep(2)
        s.shot("page-2-library.png"); s.shot("panel-2-library.png", "panel")
        s.post("press", name="hoghm.library.play")
        for n, (name, pic) in enumerate((("hoghm.turn.plan.ok", "plan"), ("hoghm.choice.send.1", "question"), ("hoghm.finding.1", "findings"), ("hoghm.gate.continue", "gate")), 3):
            end = time.monotonic() + PATIENCE * 120
            while time.monotonic() < end and not any(base(r) == name and x.get("enabled") for r, x in s.look()["shown"].items()): time.sleep(1.5)
            if not any(base(r) == name for r in s.look()["shown"]):
                s.problem("In the played demo %s did not come" % name); return
            time.sleep(2); s.shot("page-%d-%s.png" % (n, pic)); s.shot("panel-%d-%s.png" % (n, pic), "panel")
            s.post("press", name=name); time.sleep(2)
        end = time.monotonic() + PATIENCE * 180
        while time.monotonic() < end and not any(base(r) == "hoghm.run.results" for r in s.look()["shown"]): time.sleep(2)
        time.sleep(2); s.shot("page-7-done.png"); s.shot("panel-7-done.png", "panel")
        s.post("press", name="hoghm.run.results"); time.sleep(2)
        o = s.look()
        if o["menu"]: s.post("press", name=o["menu"][0]); time.sleep(4)
        s.settle(); time.sleep(1); s.shot("page-8-results.png")

    def mcp(s):
        """IDEA's own MCP server as a second witness, with read tools only."""
        if not s.mcp_port:
            s.mcp_said = "not started (no port)"; return
        url = "http://127.0.0.1:%d/stream" % s.mcp_port
        def rpc(method, params, sid=None, n=1):
            r = urllib.request.Request(url, json.dumps({"jsonrpc": "2.0", "id": n, "method": method, "params": params}).encode(), method="POST",
                                       headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream", **({"Mcp-Session-Id": sid} if sid else {})})
            with urllib.request.urlopen(r, timeout=30) as x:
                body = x.read().decode("utf-8", "replace"); sid = x.headers.get("Mcp-Session-Id") or sid
            data = [l[5:].strip() for l in body.splitlines() if l.startswith("data:")] or [body]
            return json.loads(data[-1]), sid
        try:
            init, sid = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "hoghm-tour", "version": "1"}})
            tools, sid = rpc("tools/list", {}, sid, 2)
            names = [t["name"] for t in tools.get("result", {}).get("tools", [])]
            read = next((t for t in ("get_all_open_file_paths", "get_open_in_editor_file_path") if t in names), None)
            said = "tools: %d" % len(names)
            if read:
                got, sid = rpc("tools/call", {"name": read, "arguments": {"projectPath": str(s.proj)}}, sid, 3)
                text = json.dumps(got.get("result", got), ensure_ascii=False)[:300]
                said += "; %s: %s" % (read, text)
                e = s.get("editor"); mine = re.sub(r".*[\\/]", "", e.get("chosen") or "")
                same = bool(mine) and mine in text
                s.rows.append(("(MCP: %s)" % read, "second witness", text[:120].replace("|", "/"), "the file the door says is chosen in the editor", "PASS" if same else "FAIL", ""))
            s.mcp_said = said
        except Exception as x:  # noqa: BLE001 the witness is optional
            s.mcp_said = "did not work: %s" % x

    # ---- the report
    def report(s, extra=""):
        names = set(re.findall(r'"(hoghm\.[a-z0-9.]+)"', " ".join(f.read_text(encoding="utf-8") for f in (SRC / "idea-plugin" / "src" / "main" / "java" / "dev" / "hoghm" / "idea").glob("Hoghm*.java"))))
        pressable_src = {n for n in names if re.search(r"\.(tab\.|offer\.|run\.|step\.|session\.|notice\.|gate\.|failed\.|finding|choice|turn\.(more|file|plan)|background|review\.(step|task)|library\.(play|real|use|open|rules|ask)|clean\.(hide|show|delete|oldfiles\.delete|close)|check\.(copy|repair|close)|settings\.(also\.add|also\.drop|check|outside)|empty\.|dashboard\.open|console\.(ask|yes|no)|private\.)", n)
                         or n in {"hoghm.gear", "hoghm.check", "hoghm.air", "hoghm.start", "hoghm.open", "hoghm.clean", "hoghm.refresh", "hoghm.settings", "hoghm.ask", "hoghm.back", "hoghm.mainchat", "hoghm.result", "hoghm.retry", "hoghm.send", "hoghm.test"}}
        pressable_src -= {"hoghm.run.title", "hoghm.run.state", "hoghm.run.note", "hoghm.session.note", "hoghm.notice.text", "hoghm.findings.count"}
        passed = sum(1 for r in s.rows if r[4] == "PASS"); failed = sum(1 for r in s.rows if r[4] == "FAIL")
        out = ["# The tour of the Hoghm panel", "", "Presses: %d, PASS %d, FAIL %d. Pictures: one after each press, beside this file (the number is in the last column)." % (len(s.rows), passed, failed), "",
               "| button name | page/state | what the press did | expected | PASS/FAIL | picture |", "|---|---|---|---|---|---|"]
        out += ["| %s |" % " | ".join(str(x).replace("|", "/").replace("\n", " ") for x in r) for r in s.rows]
        never = []
        for k in sorted(set(s.seen) | pressable_src):
            if k in s.pressed or any(p.startswith(k) for p in s.pressed if k.endswith(".")): continue
            if k.endswith(".") and not any(x.startswith(k) for x in s.seen): never.append("- `%sN`: never listed in a state the tour reached" % k); continue
            if k.endswith("."): continue
            why = NEVER.get(k) or WHY.get(k, "") + ("; ".join("%s: %s" % (st, w) for st, w in s.seen[k].items()) if k in s.seen else "never listed in a state the tour reached")
            never.append("- `%s`: %s" % (k, why))
        out += ["", "## Never pressed (%d)" % len(never), ""] + (never or ["(none)"])
        out += ["", "## Problems (%d)" % len(s.problems), ""] + ["- " + p for p in s.problems] + (["", extra] if extra else [])
        out += ["", "## IDEA's MCP server", "", getattr(s, "mcp_said", "not tried")]
        (s.evid / "tour-result.md").write_text("\n".join(out) + "\n", encoding="utf-8")
        print("TOUR presses=%d pass=%d fail=%d never=%d problems=%d" % (len(s.rows), passed, failed, len(never), len(s.problems)))


T = lambda *want, **k: {"want": list(want), **k}
EXPECT = [
    (r"hoghm\.tab\.(\w+)", lambda m: T("page:" + m[1])),
    (r"hoghm\.gear", T("menu", menu=True)),
    (r"hoghm\.check", T("dialog:Check Hoghm", wait=20)),
    (r"hoghm\.start", T("dialog:Start Hoghm")),
    (r"hoghm\.(empty|offer)\.plan", T("notice:Write below", say="the talk with Hoghm, and what to write there", wait=20)),
    (r"hoghm\.open", T("dialog:", say="a window to choose a file (answered with Cancel)")),
    (r"hoghm\.clean", T("dialog:Clean Up")),
    (r"hoghm\.refresh", T("call:runs")),
    (r"hoghm\.settings", T("dialog:Settings", wait=20)),
    (r"hoghm\.(offer\.demo|empty\.demo)", T("page:library", "shown:hoghm.library.play")),
    (r"hoghm\.offer\.library", T("page:library")),
    (r"hoghm\.(air|offer\.air|ask|library\.real|mainchat|session\.open)", T("changed", say="a notice or a chat in Air (Air is off in this IDEA: it says so)", wait=20)),
    (r"hoghm\.console\.ask", T("call:ask", "text:hoghm.console=the tour asked", before=[("type", "hoghm.console.input", "What can you do?\nFAKE: answer The tour asked, Այո.")], wait=60)),
    (r"hoghm\.console\.yes", T("call:yes", wait=20)),
    (r"hoghm\.console\.no", T("call:no", wait=20)),
    (r"hoghm\.library\.play", T("call:demo", "page:workflows", wait=40)),
    (r"hoghm\.library\.use", T("call:workspace open|call:main", say="it is copied into the project, then Main's chat", wait=30)),
    (r"hoghm\.library\.(open|rules)", T("editor:", say="its file opens in the editor")),
    (r"hoghm\.library\.ask", T("call:helpers chat|notice:not in Air's list", say="the talk with Hoghm, which is a chat in Air (Hoghm isn't in Air's list here: the notice offers Add it…)", wait=20)),
    (r"hoghm\.run\.(hide|hidebutton)", T("call:hide")),
    (r"hoghm\.run\.delete", T("dialog:", say="it asks first (answered with Cancel, No or Escape)")),
    (r"hoghm\.back", T("shown:hoghm.dashboard", say="all runs at a glance")),
    (r"hoghm\.run\.more", T("menu", menu=True)),
    (r"hoghm\.run\.save(\.more)?", T("dialog:", say="a window to choose the file (answered with Cancel)")),
    (r"hoghm\.run\.continue", T("call:resume", wait=15)),
    (r"hoghm\.run\.pause", T("call:pause")),
    (r"hoghm\.run\.stop", T("call:stop")),
    (r"hoghm\.run\.results", T("menu|notice:no result", menu=True, say="the menu of its results, or a notice that it has none")),
    (r"hoghm\.result", T("editor:", say="the result opens in the editor")),
    (r"hoghm\.part\.\w+", T("changed")),
    (r"hoghm\.step\.file", T("editor:", say="the file opens in the editor")),
    (r"hoghm\.step\.write", T("dialog:", answer={"type": {"text": "Please look at the prices too."}, "press": "OK"}, then=["call:tell"], say="a window for the words; then tell")),
    (r"hoghm\.step\.end", T("dialog:", answer={"type": {"text": "Too slow."}, "press": "OK"}, then=["call:end"], say="a window for the reason; then end")),
    (r"hoghm\.step\.byhand", T("dialog:", answer={"type": {"text": "I wrote it myself."}, "press": "OK"}, then=["call:by-hand"], say="a window for what was done; then by-hand")),
    (r"hoghm\.dashboard\.open", T("shown:hoghm.run.title", say="that run is chosen")),
    (r"hoghm\.turn\.plan\.ok", T("call:approve", say="Start: approve reaches Hoghm")),
    (r"hoghm\.turn\.plan\.no", T("call:decline", say="Don't start: decline reaches Hoghm")),
    (r"hoghm\.turn\.plan\.change", T("changed", say="the chat with Main (Air is off: it says so)", wait=20)),
    (r"hoghm\.gate\.continue", T("call:answer")),
    (r"hoghm\.gate\.again", T("call:answer", before=[("type", "hoghm.answer", "Once more, and shorter.")])),
    (r"hoghm\.gate\.stop", T("dialog:", say="it asks first (answered with Cancel, No or Escape)")),
    (r"hoghm\.retry", T("call:retry")),
    (r"hoghm\.failed\.again", T("call:again", before=[("type", "hoghm.answer", "Once more, and write the file.")])),
    (r"hoghm\.failed\.byhand", T("dialog:", say="a window for what was done by hand (answered with Cancel)")),
    (r"hoghm\.send", T("call:reply", before=[("type", "hoghm.answer", "Yes, from 50. Այո.")])),
    (r"hoghm\.choice\.send\.\d+", T("call:reply")),
    (r"hoghm\.choice\.\d+", T("changed")),
    (r"hoghm\.finding\.\d+", T("changed", say="its tick changes")),
    (r"hoghm\.findings\.(all|none)", T("changed", say="all ticks change")),
    (r"hoghm\.turn\.more|hoghm\.background\.\d+|hoghm\.review\.(step\.\d+|task)", T("changed", say="more text is shown")),
    (r"hoghm\.(background\.open|turn\.file)", T("editor:", say="the file opens in the editor")),
    (r"hoghm\.notice\.close", T("changed", say="the notice goes")),
    (r"hoghm\.notice\.add", T("dialog:", answer="Yes", say="it asks first; then Air's list gets the agent", wait=20)),
    (r"hoghm\.notice\.retry", T("changed", wait=20)),
    (r"hoghm\.notice\.here", T("call:run", say="the plan starts here, shown first", wait=30)),
    (r"hoghm\.check\.repair\.\d+", T("dialog:", say="it asks first (answered with Cancel, No or Escape)")),
    (r"hoghm\.check\.close", T("nodialog")),
    (r"hoghm\.clean\.(hide|show)", lambda m: T("call:" + {"hide": "hide", "show": "unhide"}[m[1]])),
    (r"hoghm\.clean\.close", T("nodialog")),
    (r"hoghm\.settings\.also\.drop", T("call:home drop")),
    (r"hoghm\.test", T("changed")),
]


def main():
    a = argparse.ArgumentParser(); a.add_argument("env"); a.add_argument("evidence"); a.add_argument("--mcp-port", type=int); a.add_argument("--only", help="some parts, with commas: " + ",".join(Tour.PARTS))
    o = a.parse_args()
    for f in (sys.stdout, sys.stderr): f.reconfigure(encoding="utf-8")
    t = Tour(o.env, o.evidence, o.mcp_port)
    asking = t.connect()
    if asking:
        t.problems.append("A window asks the user (not answered): " + asking); t.report(); return 3
    try:
        t.tour(o.only.split(",") if o.only else None)
    except Exception as x:  # noqa: BLE001 the report is written anyway
        import traceback
        t.problems.append("The tour broke off: %s\n```\n%s```" % (x, traceback.format_exc()[-1500:]))
    asking = t.asking()
    t.report(peak())
    return 3 if asking else 0


def peak():
    """The most memory the Windows job of the tour has used (the IDEA and everything it started)."""
    try:
        import ctypes
        class IO(ctypes.Structure): _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]
        class BASIC(ctypes.Structure): _fields_ = [("a", ctypes.c_longlong), ("b", ctypes.c_longlong), ("flags", ctypes.c_ulong), ("mn", ctypes.c_size_t), ("mx", ctypes.c_size_t),
                                                   ("procs", ctypes.c_ulong), ("aff", ctypes.c_size_t), ("prio", ctypes.c_ulong), ("cls", ctypes.c_ulong)]
        class EXT(ctypes.Structure): _fields_ = [("basic", BASIC), ("io", IO), ("pm", ctypes.c_size_t), ("jm", ctypes.c_size_t), ("ppeak", ctypes.c_size_t), ("jpeak", ctypes.c_size_t)]
        e = EXT()
        if ctypes.windll.kernel32.QueryInformationJobObject(None, 9, ctypes.byref(e), ctypes.sizeof(e), None):
            return "The most memory of the job (IDEA, the tour and all they started): %d MB of %d MB." % (e.jpeak // 2**20, e.jm // 2**20)
    except Exception as x:  # noqa: BLE001
        return "The memory of the job could not be read: %s" % x
    return "The memory of the job could not be read."


if __name__ == "__main__":
    sys.exit(main())
