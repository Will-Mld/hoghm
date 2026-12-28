"""Two steps, one file (D19, DS12). Every attempt of a step has a list of the project files that it changed: RUN/edits/STEP-ATTEMPT.jsonl.
When a step ends, look() asks for each change made while another step worked: is it still in the file? A change that both steps left in place is no problem.
What is known: edits that the agent reports (Codex: the changed lines with three lines around them; the file on the disk gives the rest), edits that it asks for
(Claude and others), files that a chat in Air names when it is done, and the commands it ran. What a script writes is not known; changed_files() only lists it.
A change counts as there when the file says the same, however a formatter has spaced it or broken it into lines; a statement that stands under another
condition or loop now does something else, and that counts as a change. A file with a new name is followed there.
Nothing here may stop an agent or a run: what can't be written down is left out."""
import datetime, functools, hashlib, json, os, re, subprocess, threading
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import unquote

import agent_flow as af

CHANGES = ("edit", "delete", "move")
GIT_SECONDS = 3  # a slower Git is not asked again in this run: the controller waits for it
MAX_TEXT, MAX_KEPT = 1_000_000, 50_000_000  # characters of one file; bytes that one attempt may keep
MAX_CODE = 250_000  # a bigger file is compared line by line: reading its statements would take too long at the end of a step
MOVES = re.compile(r"(?i)(?:^|[\s;&|(\"'])(?:git\s+mv|mv|ren|rename|move|move-item|rename-item)\s+([^;&|\n]+)")
# the texts of such files are not copied
SECRET = re.compile(r"(?i)^(\.env(\..+)?|\.netrc|id_(rsa|dsa|ecdsa|ed25519).*|credentials.*|.*\.(pem|key|pfx|p12|jks|kdbx))$")


def same(path):
    """One name for one file, however it is written."""
    return os.path.normcase(os.path.realpath(path))


def plain(path, windows=os.name == "nt"):
    """The path that an agent means. Some write file:///D:/x, or /D:/x on Windows; there that is no whole path, and joined to the project it would name a file that nobody has."""
    m = re.match(r"(?i)file://(localhost)?(?=/)", path)
    path = unquote(path[m.end():]) if m else path
    return path[1:] if windows and re.match(r"[/\\][A-Za-z]:([/\\]|$)", path) else path


def diffs(call):
    """[(path, old text, new text, deleted)] of a tool call."""
    out = []
    for c in call.get("content") or [] if isinstance(call.get("content"), list) else []:
        if isinstance(c, dict) and c.get("type") == "diff" and isinstance(c.get("path"), str):
            old, new = (x if isinstance(x, str) else None for x in (c.get("oldText"), c.get("newText")))
            out.append((c["path"], old, new, call.get("kind") == "delete" or (c.get("_meta") or {}).get("kind") == "delete"))
    return out


def spoken(u):
    """A command or another tool call in words: its title, and of what it was given only commands and names of files (the rest can be private)."""
    raw, out = u.get("rawInput"), [str(u.get("title") or "")]
    for k, v in raw.items() if isinstance(raw, dict) else []:
        if re.search(r"(?i)path|file|command|cmd|target|dest", str(k)):
            out += [x for x in (v if isinstance(v, list) else [v]) if isinstance(x, str) and x not in out[0]]
    return " ".join(out)[:4000]


def text_of(path):
    """The text of a file; None if there is none or it is too big."""
    try:
        return Path(path).read_bytes().decode("utf-8", "replace") if os.path.getsize(path) <= 4 * MAX_TEXT else None
    except OSError:
        return None


class Notes:
    """What one attempt of a step does to the files. Used by its own thread and, at the end, by the controller."""

    def __init__(self, run_dir, project, step, attempt, at=None):
        self.dir, self.project, self.kept = Path(run_dir) / "edits", str(project), 0
        self.file, self.run = self.dir / ("%s-%d.jsonl" % (step, attempt)), same(run_dir)
        self.lock, self.calls = threading.RLock(), {}
        if at:
            self.write(started=at)

    def write(self, **kw):
        try:
            with self.lock:
                self.dir.mkdir(parents=True, exist_ok=True)
                with open(self.file, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"at": af.now(), **kw}, ensure_ascii=True) + "\n")
        except OSError:
            pass

    def keep(self, path, text):
        """Save a text of a file; the name of the copy, or None."""
        if text is None or len(text) > MAX_TEXT or self.kept > MAX_KEPT or SECRET.match(os.path.basename(path)):
            return None
        data = text.encode("utf-8", "replace")
        name = "%s-%s" % (hashlib.sha256(data).hexdigest()[:16], re.sub(r"[^\w.\-]+", "_", os.path.basename(path))[-60:])
        try:
            target = self.dir / "files" / name
            if not target.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_name("%s.%d-%d.part" % (name, os.getpid(), threading.get_ident()))
                part.write_bytes(data)
                af.replace_retry(part, target)
                self.kept += len(data)
            return name
        except OSError:
            return None

    def full(self, path):
        path = plain(path)
        return path if os.path.isabs(path) else os.path.join(self.project, path)

    # -- what the agent reports while it works
    def tool(self, u):
        """A tool call of the agent, or news about one. A change counts when the call is completed, or at the end of the turn if the agent never says so."""
        with self.lock:
            one, status = u.get("toolCallId") or "no-id-%d" % len(self.calls), u.get("status")
            call = self.calls.get(one) or self.begun()
            call["kind"] = u.get("kind") or call["kind"]
            self.shown(call, u)
            if u.get("sessionUpdate") == "tool_call" and call["kind"] not in CHANGES + ("read", "search", "think"):
                self.write(command=spoken(u))
            self.calls[one] = call
            if status in ("completed", "failed"):
                self.settle(one, status == "completed")

    def asked(self, call):
        """The agent asked for a change and may make it."""
        with self.lock:
            one = call.get("toolCallId") or "asked-%d" % len(self.calls)
            mine = self.calls.setdefault(one, self.begun(call.get("kind")))
            self.shown(mine, call)
            raw = call.get("rawInput") if isinstance(call.get("rawInput"), dict) else {}
            mine["places"] += [raw[k] for k in ("path", "file_path", "filePath", "file", "target_file") if isinstance(raw.get(k), str) and not mine["files"]]

    def begun(self, kind=None):
        return {"kind": kind, "files": {}, "places": [], "fresh": set(), "from": af.now()}

    def shown(self, call, u):
        """What a report shows of a change: for each file one part or several (Codex: the changed lines with three lines around them), and the names of the files."""
        parts = {}
        for path, old, new, deleted in diffs(dict(u, kind=call["kind"])):
            parts.setdefault(path, []).append((old, new, deleted))
            if path not in call["files"] and old and not deleted and not os.path.exists(self.full(path)):
                call["fresh"].add(path)  # a text is changed in a file that isn't there yet: it is renamed
        call["files"].update(parts)
        if call["kind"] in CHANGES:
            call["places"] += [x["path"] for x in u.get("locations") or [] if isinstance(x, dict) and isinstance(x.get("path"), str) and x["path"] not in call["places"]]

    def settle(self, one, done):
        call = self.calls.pop(one, None)
        if not call or not done:
            return
        if call["kind"] == "move" and not call["files"] and len(call["places"]) > 1:
            call["files"][call["places"][-1]] = [("", "", False)]
        told = {same(self.full(x)) for x in call["files"]}
        for path, after in zip(call["places"], call["places"][1:] + [None]):
            full, to = self.full(path), after and self.full(after)
            if same(full) in told:
                continue
            if to and not os.path.exists(full) and os.path.exists(to) and same(to) in told:  # the old name, and behind it the new one
                self.note(call, full, deleted=True, to=to)
            elif not call["files"]:  # no text is shown
                self.note(call, full, deleted=call["kind"] == "delete")
        for path, parts in call["files"].items():
            full, deleted = self.full(path), parts[-1][2]
            renamed = not deleted and (path in call["fresh"] or all(old is not None and old == new for old, new, _ in parts))
            for old, new in [parts[-1][:2]] if deleted else self.whole(full, [x[:2] for x in parts]):
                before, after = self.keep(full, old or ""), self.keep(full, new or "")
                self.note(call, full, deleted=deleted, **({"renamed": True} if renamed else {}), **({"old": before, "new": after} if before and after and (old is not None or new is not None) else {}))

    def note(self, call, full, **kw):
        if not same(full).startswith(self.run + os.sep):  # the files of the run belong to one step each
            self.write(path=full, how="edit", **{"from": call["from"]}, **kw)  # it happened between "from" and now: some agents never say that a call is over

    def whole(self, full, parts):
        """The parts as one change of the whole text, if the file on the disk is still as this change left it."""
        now = text_of(full)
        if now is None or len(now) > MAX_TEXT or self.kept > MAX_KEPT // 2 or any(None in x for x in parts):
            return parts
        before = "\n" + now.replace("\r\n", "\n")
        for old, new in reversed(parts):
            old, new = ("\n" + x.replace("\r\n", "\n") for x in (old, new))
            if new not in before or not new.strip() and old.strip():  # where a part was taken out, nobody can say
                return parts
            before = before.replace(new, old, 1)
        return [(before[1:], now)]

    def turn_over(self):
        """The agent is silent now: what it has begun is done."""
        with self.lock:
            for one in list(self.calls):
                self.settle(one, True)

    def said(self, path):
        """A chat in Air names a file that it has changed, or several."""
        names = [path] if os.path.exists(self.full(path.strip(" `'\""))) else path.split(",")
        for x in (x.strip(" `'\"") for x in names):
            if x and x.strip(".").lower() not in ("none", "nothing", "no files") and not same(self.full(x)).startswith(self.run + os.sep):
                self.write(path=self.full(x), how="said")

    def command(self, words):
        self.write(command=words[:4000])

    def end(self, at=None):
        self.turn_over()
        self.write(ended=at or af.now())

    def cut_off(self):
        """The controller was killed while this attempt worked. What its agent still did then, nobody has seen."""
        self.write(cut=True, ended=af.now())

    def checked(self):
        self.write(checked=True)


# ---------------------------------------------------------------- reading
class Attempt:
    """One list, as it stands on the disk."""

    def __init__(self, file):
        self.file, self.run = Path(file), Path(file).parent.parent
        self.step, _, number = self.file.stem.rpartition("-")
        self.attempt, self.started, self.ended, self.was_checked, self.cut, self.edits, self.commands, self.last = int(number), None, None, False, False, {}, [], None
        for line in self.file.read_bytes().decode("utf-8", "replace").splitlines():
            try:
                x = json.loads(line)
                self.last = max(self.last or "", x["at"])
            except (ValueError, KeyError, TypeError):
                continue  # the last line of a program that was killed
            self.started, self.ended = self.started or x.get("started"), x.get("ended") or self.ended
            self.was_checked = self.was_checked or bool(x.get("checked"))
            self.cut = self.cut or bool(x.get("cut"))
            if x.get("path"):
                self.edits.setdefault(same(x["path"]), []).append(x)
            elif x.get("command"):
                self.commands.append(x)
        self.started = self.started or self.last
        for x in (x for xs in self.edits.values() for x in xs):  # what a chat only named at its end can have happened at any time of its work
            x["from"] = x.get("from") or (self.started if x["how"] == "said" else x["at"])

    def text(self, name):
        return text_of(self.file.parent / "files" / name) if name else None

    def moved(self, path, project):
        """(new name, the command) if it ran a command that gave this file another name, for example git mv."""
        for x in reversed(self.commands):
            for m in MOVES.finditer(x["command"]):
                names = [w.strip("\"'") for w in re.findall(r"\"[^\"]*\"|'[^']*'|\S+", m.group(1)) if not w.startswith("-")]
                for base in [project] + [os.path.join(project, d.strip("\"'")) for d in re.findall(r"\bcd\s+(\"[^\"]+\"|'[^']+'|[^\s;&|]+)", x["command"])]:
                    *olds, new = [os.path.join(base, w) for w in names] or [""]
                    for old in olds:
                        rest = same(path)[len(same(old)):]
                        if same(path).startswith(same(old)) and rest[:1] in ("", os.sep):
                            places = [new + rest, os.path.join(new, os.path.basename(old)) + rest, os.path.join(os.path.dirname(old), os.path.basename(new)) + rest]
                            found = next((p for p in places if os.path.isfile(p) and same(p) != same(path)), None)
                            if found:
                                return found, x
        return None

    def names(self, path, since):
        """Did it run a command that names this file?"""
        name = re.compile(r"(?<![\w.\-])%s(?![\w\-])" % re.escape(os.path.basename(path)), re.I)
        return any(x["at"] >= since and name.search(x["command"]) for x in self.commands)

    def touched(self, key, path, since):
        """How we know that it changed this file after that moment: 'edit', 'said', 'command', or None."""
        for x in self.edits.get(key, []):
            if x["how"] == "said" or x["at"] >= since:
                return x["how"]
        return "command" if self.names(path, self.started) else None


def attempts(run_dir, project, since):
    """The lists of this run, and of other runs in the same project that were written after that moment."""
    out, mine = [], Path(run_dir).resolve()
    homes = [mine] + [d for d in sorted((Path(project) / ".hoghm").glob("*")) if d.is_dir() and d.resolve() != mine]
    moment = datetime.datetime.fromisoformat(since.replace("Z", "+00:00")).timestamp()
    for home in homes:
        for f in sorted((home / "edits").glob("*.jsonl")):
            try:
                if home == mine or f.stat().st_mtime >= moment:
                    a = Attempt(f)
                    if a.started:
                        a.mine = home == mine
                        a.ended = a.ended or (None if a.mine else a.last)  # another run may have been killed
                        out.append(a)
            except (OSError, ValueError):
                continue
    return out


# ---------------------------------------------------------------- what a text says
PROSE = (".md", ".txt", ".rst", ".adoc")
INDENTED = (".py", ".pyi", ".sh", ".bash", ".rb", ".yml", ".yaml", ".toml", ".lua")  # the indent shows what belongs to a condition; elsewhere the braces do
HASHES = INDENTED[:-1] + (".pl", ".r", ".ps1", ".tf", "")
STRING = r"""\"{3}[\s\S]*?\"{3}|'{3}[\s\S]*?'{3}|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'"""
TOKEN = {hashes: re.compile(r"(%s|%s|[()\[\]{}]|\n)" % (STRING, more)) for hashes, more in ((True, r"#[^\n]*"), (False, r"`(?:\\.|[^`\\])*`|/\*[\s\S]*?\*/|//[^\n]*"))}
HEAD = re.compile(r"(?i)[}\s]*(?:(else(?!\s*if)|default|case _)|(else\s*if|elif|elsif|elseif|if|unless|when|case)|((?:async )?for|foreach|while|until)|(except|catch|rescue))\b")
SINGLE = re.compile(r"[}\s]*(?:(?:else\s+if|if|for|foreach|while)\b.*\)|else)\s*$", re.S)  # no brace behind it: it counts for the next statement alone
LABEL = re.compile(r"\s*(case\b.*|default\s*):\s*$", re.S)


def tidy(x):
    """A statement without what a formatter adds or leaves out: the last comma, a semicolon, brackets around all that is assigned."""
    x = re.sub(r",(?=[)\]}])", "", x).lstrip("}").rstrip("{;,:")
    m, depth = re.match(r"(return|[^=()]*=)\((.*)\)$", x, re.S), 0
    for c in m.group(2) if m else "":
        depth += (c == "(") - (c == ")")
        if depth < 0:
            return x
    return m.group(1) + m.group(2) if m else x


def condition(code):
    m = HEAD.match(code)
    return ((m.lastindex, tidy("".join(code.split()))),) if m else ()


def read(text, ext):
    """([[line, what it says, its statement, the number of the statement]], {statement: [the conditions and loops around it, for each time that it stands there]}).
    None if it is no code that this can read: brackets that are not closed."""
    raw, curly = text.split("\n"), ext not in INDENTED and "{" in text
    part = next((x for x in raw if x.strip()), "")[:1].isspace()  # not the whole file: nobody knows what stands above it
    rows, around, at, line = [], defaultdict(list), 0, ""
    stack, above, held = [], [], ()  # the open brackets (a block is a list: its conditions, its label); the statements above with their indent; a condition without a brace
    said, code, first, over, width = "", "", 0, (), 0  # the statement without and with its spaces, its first row, the conditions around it, its indent

    def line_is_over():
        nonlocal at, line, first
        if raw[at].strip():
            rows.append([raw[at].strip(), line.rstrip(",;") or line, "", 0])
        at, line, first = at + 1, "", first if said.strip() else len(rows)

    for i, x in enumerate([*TOKEN[ext in HASHES].split(text), "\n"]):
        if len(stack) > 40 or len(rows) - first > 400:
            return None
        word, string = i % 2 == 0, i % 2 and x[0] in "\"'`"
        if i % 2 and x[:1] in ("#", "/"):  # a comment
            for k, y in enumerate(x.split("\n")):
                if k:
                    line_is_over()
                line += "".join(y.split())
            continue
        if x != "\n" and x.strip():
            if not said.strip("}"):
                width = len(raw[at].expandtabs(4)) - len(raw[at].lstrip().expandtabs(4))
                over = sum((sum(b, ()) for b in stack if isinstance(b, list)), ()) + held
            if word:
                y = "".join(x.split())
            elif string:
                y = '"%s"' % x[1:-1] if x[0] == "'" and x[:3] != "'''" and '"' not in x else x
            else:
                y = x
            for k, z in enumerate(y.split("\n")):
                if k:
                    line_is_over()
                line += z
            said, before, code = said + y, code, code + (x if word else y)
            if x in ("(", "["):
                stack.append(x)
            elif x == "{" and curly:
                stack.append([held + condition(before), ()])
                held, code = (), ""
            elif x == "{" and ext not in (".sh", ".bash", ".rb", ".lua"):
                stack.append(x)
            elif x in (")", "]", "}"):
                opener = next((k for k in range(len(stack) - 1, -1, -1) if (isinstance(stack[k], list) if x == "}" and curly else stack[k] == {")": "(", "]": "[", "}": "{"}[x]) or x != "}" and isinstance(stack[k], list)), None)
                if opener is not None and (x == "}" or stack[opener] in ("(", "[")):
                    del stack[opener:]
            continue
        code += " "
        if x != "\n":
            continue
        line_is_over()
        if stack and isinstance(stack[-1], str) and at < len(raw):
            continue  # the statement goes on
        key = tidy(said)
        if key:
            if curly:
                held = held + condition(code) if SINGLE.match(code) else ()
                if LABEL.match(code) and stack:
                    stack[-1][1] = condition(code)
            else:
                while above and above[-1][0] >= width:
                    above.pop()
                over = sum((c for _, c in above), ())
                above.append((width, condition(code)))
            around[key].append(None if part else over)
            for row in rows[first:]:
                row[2:] = key, len(rows)
        said, code, first = "", "", len(rows)
    return rows, around


class Meant:
    """What a text says, statement by statement. Spaces, quotes and line breaks inside a statement don't count. The conditions and loops around a statement do."""

    def __init__(self, text, ext):
        self.flow, self.lines, self.shows = "", Counter(), {}
        rows, self.around = (None, None) if ext in PROSE or len(text) > MAX_CODE else read(text.replace("\r\n", "\n"), ext) or (None, None)
        if rows is None:  # line by line
            rows, self.around = [[x.strip(), " ".join(x.split()), "", 0] for x in text.splitlines() if x.strip()], {}
            self.flow = " %s " % " ".join(text.split())
        size = Counter(x[3] for x in rows if x[2])
        for line, says, statement, number in rows:
            if not statement or size[number] > 12:  # a long statement, such as a table: line by line
                self.lines[says] += 1
                self.shows.setdefault(says, line)
            elif statement not in self.shows or self.shows[statement][1] != number:
                self.lines[statement] += 1
                self.shows[statement] = (line, number)
        self.shows = {x: y if isinstance(y, str) else y[0] for x, y in self.shows.items()}
        self.statements = Counter({x: len(c) for x, c in self.around.items()})
        self.places = Counter((x, kinds(c)) for x, cs in self.around.items() for c in cs if c is not None)

    def flows(self, x):
        """Is it there, in a text whose lines were broken again?"""
        return bool(self.flow) and " %s " % x in self.flow

    def but(self, other):
        """Its lines without those that the other text has, broken in another way."""
        return Counter({x: n for x, n in self.lines.items() if x in other.lines or not other.flows(x)})


def meant(text, ext, kept={}, lock=threading.Lock()):
    """Meant(text, ext). The last ones are kept, up to 4 million characters together: a text of 1 MB takes about 16 MB here."""
    with lock:
        m = kept.pop((text, ext), None)
        while m is None and kept and sum(len(t) for t, _ in kept) + len(text) > 4_000_000:
            del kept[next(iter(kept))]
    m = m or Meant(text, ext)
    with lock:
        kept[text, ext] = m
    return m


def kinds(around):
    return tuple(kind for kind, _ in around)


def alike(a, b, ext):
    """Were both made from one text?"""
    a, b = (x.statements or x.lines for x in (meant(a, ext), meant(b, ext)))
    return 2 * sum((a & b).values()) >= max(sum(a.values()), sum(b.values()), 1)


def net(plus, minus, old, new):
    """Add one more change to the sums. What a step puts in and takes out again later cancels out."""
    for one, other, more in ((plus, minus, new - old), (minus, plus, old - new)):
        for x, n in more.items():
            again = min(n, other[x])
            other[x] -= again
            one[x] += n - again


@functools.lru_cache(16)
def summed(texts, ext):
    """What these changes did together. A step that has written the whole file anew starts again there."""
    texts = texts[max([i for i, (old, _) in enumerate(texts) if i and not old.strip()], default=0):]
    added, removed, own, dropped, put, taken, shows, base = *(Counter() for _ in range(6)), {}, {}
    for old, new in texts:
        old, new = meant(old, ext), meant(new, ext)
        shows.update(old.shows)
        shows.update(new.shows)
        net(added, removed, old.but(new), new.but(old))
        base.update({x: old.places[x] for x in new.places - old.places if put[x] <= 0})  # how often it stood there before this step put it in
        base.update({x: old.statements[x] for x in new.statements - old.statements if own[x] <= 0})
        net(own, dropped, old.statements, new.statements)
        net(put, taken, old.places, new.places)
    return meant(texts[0][0], ext), meant(texts[-1][1], ext), +added, +removed, own, put, shows, base


def judge(texts, now, ext):
    """What became of these changes, [(text before, text after)], in the text of now: (word, lines), or (None, []) when they are there.
    'lost', 'back' (what they took out is there again), 'moved' (under another condition or loop than before)."""
    now, (first, last, added, removed, own, put, shows, base) = meant(now, ext), summed(tuple(map(tuple, texts)), ext)
    lost = [x for x, n in added.items() if now.lines[x] < n and not now.flows(x) and re.search(r"\w", x)]
    if not lost and (removed and not added or now.flow and added and all(first.lines[x] for x in added)) and all(now.lines[x] <= first.lines[x] for x in added) and all(now.lines[x] >= first.lines[x] for x in removed):  # an older text was written back
        if not added:
            return "back", [shows[x] for x in removed]
        lost = list(added)
    moved = []
    for (x, around), n in (+put).items():
        here, mine, before = (y.around.get(x, []) for y in (now, last, first))
        if not re.search(r"\w", x) or not mine or None in here + mine + before:
            continue
        there = [c for c in here if kinds(c) == around]
        if own[x] > 0 and len(here) < base.get(x, 0) + own[x] and len(there) < base.get((x, around), 0) + n:
            lost.append(x)  # a line that is there more than once: one of them is gone
        if lost or len(here) < len(mine):
            continue
        if own[x] > 0:  # a new line of this step. From one condition to another one is a move too, but not new words of the same condition
            gone = len(there) < n or len(here) == len(mine) == 1 and any(a != b and now.statements[a] >= last.statements[a] > 0 for (_, a), (_, b) in zip(mine[0], there[0]))
        else:  # a line that was there before and got another condition: is it still under the new one, and out of the old one?
            a, b, c = ({h for _, h in y[0]} for y in (before or [()], mine, here))
            gone = len(here) == len(mine) == len(before) == 1 and (any(now.statements[h] and h not in c for h in b - a) or any(last.statements[h] and h in c for h in a - b))
        if gone:
            moved.append(shows[x])
    return ("lost", list(dict.fromkeys(shows[x] for x in lost))) if lost else ("moved", moved) if moved else (None, [])


# ---------------------------------------------------------------- what became of a change
def follow(everyone, project):
    """Which files have another name now? A command names both names; Codex' patch tool shows only the new one (before version 2.16 of codex-acp).
    The step that did it gets an entry for the old name, as if it had deleted the file there. to: the new name."""
    tracked = functools.lru_cache(None)(lambda path: bool(git(project, "ls-files", "--", path)))
    for key, path in {key: xs[-1]["path"] for a in everyone for key, xs in a.edits.items()}.items():
        if any(x.get("to") for a in everyone for x in a.edits.get(key, [])):
            continue
        now, ext = text_of(path), os.path.splitext(path)[1].lower()
        found = [(a, *m) for a in everyone for m in [a.moved(path, project)] if m]
        anew = now is None or any(y["how"] == "said" or not r.text(y.get("old")) for r in everyone for y in r.edits.get(key, []))
        if not found and anew:  # a file with nearly the same text, changed by another step or by the same one
            texts = [now] if now is not None else versions(everyone, key)
            near = [(a, x["path"], x) for a in everyone for k, xs in a.edits.items() if k != key for x in xs[:1] if x["how"] == "edit" and not x.get("deleted")
                    and (now is None or x.get("renamed") or a.text(x.get("old"))) and any(alike(t, text_of(x["path"]) or "", ext) for t in texts)]
            near.sort(key=lambda f: (not f[2].get("renamed"), f[2]["at"]))
            found = [f for f in near[:1] if now is None or f[2].get("renamed") or tracked(path) and not tracked(f[1])]
        for a, to, x in found:
            begun = x.get("from") or x["at"]
            # The old name is there: somebody else must have written it after the rename. Else it is another file, or it was moved back.
            if now is None or any(y["how"] == "said" or y["at"] >= begun and (not r.text(y.get("old")) or y["from"] <= x["at"]) for r in everyone if r is not a for y in r.edits.get(key, [])):
                a.edits.setdefault(key, []).append({"path": path, "how": "edit", "deleted": True, "to": to, "at": x["at"], "from": begun})
                a.edits[key].sort(key=lambda y: y["at"])


def versions(everyone, key):
    return [t for a in everyone for x in a.edits.get(key, []) for t in [a.text(x.get("new"))] if t]


def heirs(everyone, key, seen=()):
    """The files that this one has become."""
    for to in {x["to"] for a in everyone for x in a.edits.get(key, []) if x.get("to")}:
        if os.path.isfile(to):
            yield to
        elif same(to) not in seen:
            yield from heirs(everyone, same(to), (*seen, key))


def fate(owner, edits, path, names=()):
    """What became of these changes: (word, lines, the file now). None = they are there. Besides the words of judge(): 'gone' (no file), 'renamed' (the old name is there again), 'unknown'."""
    there, ext, names = os.path.isfile(path), os.path.splitext(path)[1].lower(), list(names)
    if edits[-1].get("deleted"):
        new = edits[-1].get("to") and text_of(edits[-1]["to"])
        if there:
            return ("back" if new is None else "renamed" if alike(text_of(path) or "", new, ext) else None), [], path
        edits = [x for x in edits if not x.get("deleted")]  # what it had changed before stands under the new name now
        if not edits or not names:
            return None, [], path
    if not there and not names:
        return (None if edits[-1].get("moved") else "gone"), [], path
    now = text_of(path) if there else "\n".join(filter(None, map(text_of, names)))
    edits += [] if there else sorted((x for name in names for x in owner.edits.get(same(name), []) if x["at"] > edits[-1]["at"]), key=lambda x: x["at"])  # what it did there afterwards
    texts = [(owner.text(x.get("old")), owner.text(x.get("new"))) for x in edits]
    if now is None or any(None in x for x in texts):
        return ("unknown" if there else None), [], path
    return (*judge(texts, now, ext), path if there else names[0])


def a_moment_before(at, seconds=1):
    return (datetime.datetime.fromisoformat(at.replace("Z", "+00:00")) - datetime.timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


def explained(everyone, owner, rival, key, path, what, gone):
    """Did a step that began after the owner had ended change this on purpose? It has seen the owner's work."""
    for a in everyone:
        if a is owner or a is rival or not owner.ended or a.started < owner.ended or not a.touched(key, path, owner.ended):
            continue
        taken = set()
        for x in a.edits.get(key, []):
            old, new = a.text(x.get("old")), a.text(x.get("new"))
            if old is None or new is None or x.get("deleted"):
                return True  # it changed the file, and we can't see what
            taken |= {x.strip() for x in old.splitlines()} - {x.strip() for x in new.splitlines()}
        if not a.edits.get(key) or what != "lost" or taken.issuperset(gone):
            return True
    return False


def blame(a, owner, edits, keys, path, ext):
    """Had this step to do with the loss? 'did': the change was there before one of its edits, and not behind it. 'no': it was there when the step had written the file for the last time.
    'later': it was gone already. 'own': the lines are this step's own: it had taken them out before and the other one had put them in again, or the other way round. None: nobody can see it."""
    texts = [(owner.text(x.get("old")), owner.text(x.get("new"))) for x in edits if not x.get("deleted")]
    every = sorted((x for k in keys for x in a.edits.get(k, [])), key=lambda x: x["at"])
    mine, word, taken, given = [x for x in every if x["at"] >= edits[0]["from"]], None, set(), set()
    if not mine or not texts or any(None in x for x in texts):
        return None
    for x in every:
        old, new = a.text(x.get("old")), a.text(x.get("new"))
        if old is None or new is None or x.get("deleted"):
            return None
        if x["at"] >= edits[0]["from"]:
            then = [t for t, y in zip(texts, edits) if y["from"] <= x["from"]] or texts[:1]  # some agents tell only at the end of their turn
            what, gone = judge(then, new, ext)
            word = "no" if not what else "own" if (given if what == "back" else taken).issuperset(gone) else "later" if judge(then, old, ext)[0] and old.strip() else "did"
            if word == "did":
                return word
        old, new = ({y.strip() for y in t.splitlines()} for t in (old, new))
        taken, given = taken | old - new, given | new - old
    return None if a.names(path, mine[-1]["at"]) else word


def look(run_dir, project, step, attempt, known=()):
    """After a step has ended: (clashes, notes). A clash: a change of one step is not there any more, and another step that worked at the same time had to do with the file.
    known: keys of clashes that Main was already asked about."""
    run_dir = Path(run_dir).resolve()
    me = Attempt(run_dir / "edits" / ("%s-%d.jsonl" % (step, attempt)))
    everyone = [a for a in attempts(run_dir, project, me.started)]
    me = next(a for a in everyone if a.mine and (a.step, a.attempt) == (step, attempt))
    follow(everyone, str(project))
    clashes, notes, fates, blames = {}, [], {}, {}
    for owner in everyone:
        for rival in everyone:
            if me not in (owner, rival) or (owner.run, owner.step) == (rival.run, rival.step):
                continue
            for key, all_edits in owner.edits.items():
                end = rival.ended or af.now()
                during = [i for i, x in enumerate(all_edits) if rival.started <= x["at"] and a_moment_before(x["from"]) <= end]
                if not during:
                    continue
                edits = all_edits[during[0]:]
                since, one = edits[0]["from"], (owner.file, key, during[0])
                if one not in fates:
                    fates[one] = what, gone, path = fate(owner, edits, all_edits[-1]["path"], heirs(everyone, key))
                    kept = sorted([x for x in edits if not x.get("deleted")] + [x for x in owner.edits.get(same(path), []) if same(path) != key], key=lambda x: x["at"])
                    blames[one] = {a: blame(a, owner, kept, {key, same(path)}, path, os.path.splitext(path)[1].lower()) for a in everyone if a is not owner} if what in ("lost", "back", "moved") else {}
                what, gone, path = fates[one]
                how = rival.touched(same(path), path, since) or rival.touched(key, all_edits[-1]["path"], since)
                if not how and what in ("lost", "back", "moved") and any(a_moment_before(since) <= x["at"] for k in {key, same(path)} for x in rival.edits.get(k, [])):
                    how = "moment"  # two reports of the same moment can come in the wrong order
                if how != "moment" and since > end:
                    continue  # the rival had ended before
                name = "|".join((owner.run.name, owner.step, str(owner.attempt), key, rival.run.name, rival.step, str(rival.attempt), str(what),
                                 hashlib.sha256("\n".join(sorted(gone)).encode("utf-8", "replace")).hexdigest()[:12]))
                if not what or name in known or what == "unknown" and how not in ("edit", "said") or explained(everyone, owner, rival, same(path), path, what, gone):
                    continue
                told = blames[one].get(rival)
                others = "did" in blames[one].values() or owner.names(path, since) or any(w is None and a.touched(same(path), path, since) for a, w in blames[one].items() if a is not rival)
                if told in ("no", "own") or told != "did" and "did" in blames[one].values() or told == "later" and others or not how and (
                        what != "gone" and not rival.cut or owner.names(path, since) or all(x["how"] == "said" for x in edits)):  # nobody else is known to have done it: the step may have done it itself
                    notes.append({"path": path, "why": "a change of step '%s' is not there any more" % owner.step})
                    continue
                c = clashes.setdefault((owner.file, key), {"path": path, "what": what, "lines": gone, "owner": owner, "rivals": [], "keys": [], "at": edits[-1]["at"], "to": edits[-1].get("to"),
                                                           "copy": edits[-1].get("new") and str(owner.file.parent / "files" / edits[-1]["new"])})
                c["rivals"].append((rival, how))
                c["keys"].append(name)
    return list(clashes.values()), notes


# ---------------------------------------------------------------- what nobody reported
def git(project, *args):
    """The output of a git command, or None. It doesn't write in the repository."""
    try:
        p = af.start_process(["git", "--no-optional-locks", "-C", str(project), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             **({"creationflags": 0x08000000} if os.name == "nt" else {}))
    except OSError:
        return None
    try:
        out = p.communicate(timeout=GIT_SECONDS)[0]
    except subprocess.TimeoutExpired:
        p.kill()
        p.communicate()
        return None
    return out.decode("utf-8", "replace") if p.returncode == 0 else None


def changed_files(project):
    """{path: (size, time)} of the files that differ from the last commit; None if the project has no Git or Git is too slow here."""
    top = git(project, "rev-parse", "--show-toplevel")
    out = top and git(project, "status", "--porcelain", "-z", "-uall", "--no-renames", "--", ".")
    if out is None or not top:
        return None
    found = {}
    for x in out.split("\0"):
        path = os.path.join(top.strip(), x[3:]) if len(x) > 3 else ""
        if path and ".hoghm" not in Path(x[3:]).parts:
            try:
                s = os.stat(path)
                found[os.path.normpath(path)] = (s.st_size, s.st_mtime_ns)
            except OSError:
                found[os.path.normpath(path)] = None
    return found
