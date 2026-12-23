"""The agent "Hoghm" in Air's list of chats. Air starts HOME/bin/hoghm-air.py, and that starts this.

It stands between Air and the usual agent program for Codex (codex-acp) and passes everything on. It changes only where a chat belongs: Hoghm's chats lie in the Hoghm home,
but Air shows in a project only the chats of its folder. So each project sees the same chat as one of its own. Its id gets the mark of the project at the end,
because Air asks about chats by their id alone, also for several projects at once.

When the user begins a new chat with Hoghm in Air, it is the same chat again: it gets a new name ("door") in this project. Air keeps a row for each tab that the user has begun;
all of them lead into the one chat, and deleting one of them leaves the chat where it is. Deleting the last one takes the chat out of this project's list;
the chat itself goes only when no other project has it in its list.
Air refuses a new chat that comes with an id it knows already."""
import contextlib, json, os, re, subprocess, sys, threading, time
from pathlib import Path

import agent_flow as af
import hoghm_air as air
import hoghm_bus as bus
import hoghm_helpers as helpers
import hoghm_home
from hoghm_helpers import mark

MARKED = re.compile(r"(.+)-([0-9a-f]{8})(?:-[0-9]{1,6})?")
OPEN = ("session/new", "session/load", "session/resume", "session/fork")
ROWS = "_session/list/changes"
OLD_TITLE = "You are the helper 'hoghm'"  # up to 0.5.1 a chat that began in the panel had our first words to it as its title
ASKED, DO_LINES = "The user asks in the panel:\n", "\n\nIf the user wants something done, end your answer"  # what hoghm_helpers.words() puts around a question of the panel
HERE_NOW = re.compile(r"\(I am in the project [^\n]*\)\n")  # what prompt() puts before a question of Air when the user comes from another project
TALK = ("user_message_chunk", "agent_message_chunk", "agent_thought_chunk", "tool_call", "tool_call_update", "plan")


def name_in(project, chat):
    """The id of a chat as Air knows it in this project."""
    x = doors(helpers.shared(), mark(project), chat)
    return called(chat, mark(project), (x["open"] or [x["last"]])[-1])


def called(chat, tag, door):
    return "%s-%s%s" % (chat, tag, "-%d" % door if door > 1 else "")


def doors(d, tag, chat):
    """The names of a chat in a project: the last number that was given, and those that the user has not deleted. None left: it is not in this project's list."""
    x = d["doors"].get(tag) or {}
    return x if x.get("chat") == chat else {"chat": chat, "last": 1, "open": [1]}


def another(project, chat):
    """One more name for the chat in this project."""
    tag = mark(project)

    def add(d):
        x = doors(d, tag, chat)
        d["doors"][tag] = dict(x, last=x["last"] + 1, open=x["open"] + [x["last"] + 1])
    helpers.share(add)
    return name_in(project, chat)


def listed(project, chat):
    return bool(doors(helpers.shared(), mark(project), chat)["open"])


def titled(x):
    """A row or a piece of news about a chat, with "Hoghm" in the place of our own first words. A title of the user stays."""
    return dict(x, title="Hoghm") if str(x.get("title") or "").startswith(OLD_TITLE) else x


def own_words(update):
    """A message of the user, as Air shows it again when it opens the chat: only what the user said. What Hoghm's program told the agent around it stays out.
    None for a turn that Hoghm began itself (the hello). Air also takes the title of a chat from its first message of the user."""
    c = update.get("content")
    if not isinstance(c, dict) or c.get("type") != "text" or not isinstance(c.get("text"), str):
        return update
    t = c["text"]
    if ASKED in t:
        t = t.split(ASKED, 1)[1].split(DO_LINES, 1)[0].rstrip("\n")
    elif t.startswith(OLD_TITLE):
        t = ""
    if t.startswith("(I am in the project "):
        t = HERE_NOW.sub("", t, count=1)
    if not t.strip() or t.strip() == helpers.HELLO.strip():
        return None
    return dict(update, content=dict(c, text=t)) if t != c["text"] else update


def ours(project, chat):
    """Does this chat belong into the project's list? The one chat and the copies that the user has made of it, in every project; a chat of another helper
    that the user has asked, in its own project. Older chats in the same folder (of an earlier installation, or one that was the one chat before) stay out."""
    d = helpers.shared()
    return chat == d["chats"].get("hoghm", {}).get("id") or chat in d["copies"] or (d["apart"].get(chat) or None) == mark(project)


def real(chat):
    """(the id for Codex, the mark of the project or None). A Codex id has 12 signs after its last dash, so it never looks marked."""
    m = MARKED.fullmatch(chat)
    return (m[1], m[2]) if m else (chat, None)


def moved(x, old, new):
    """The same, with another folder wherever a "cwd" names the old one. The tool servers stay as they are."""
    if isinstance(x, dict):
        return {k: new if k == "cwd" and v == old else v if k == "mcpServers" else moved(v, old, new) for k, v in x.items()}
    return [moved(v, old, new) for v in x] if isinstance(x, list) else x


class Between:
    def __init__(self, to_agent, to_air):
        self.to_agent, self.to_air, self.home = to_agent, to_air, str(hoghm_home.home())
        self.lock = threading.RLock()
        self.asked, self.lists, self.projects = {}, {}, {}
        self.opened, self.loading, self.asking = {}, {}, {}  # chat -> its names in Air's open tabs; the one that is being opened; the one in which the user asked
        self.fresh, self.later, self.instead, self.titles = {}, {}, set(), {}
        self.held, self.turns, self.talking, self.mine = {}, set(), False, 0
        for p in helpers.shared()["projects"]:
            self.projects[mark(p)] = p

    # -- Air says something
    def from_air(self, m):
        method, p = m.get("method"), m.get("params")
        if not method or not isinstance(p, dict):
            return self.to_agent(m)
        name = p["sessionId"] if isinstance(p.get("sessionId"), str) else None
        chat, tag = real(name) if name else (None, None)
        project = p["cwd"] if isinstance(p.get("cwd"), str) and method.lstrip("_").startswith("session/") else self.projects.get(tag)
        if isinstance(p.get("cwd"), str) and project:
            self.projects[mark(project)] = project
            p = moved(p, project, self.home)
            if method in OPEN and project != self.home:
                p["additionalDirectories"] = [project, *(x for x in p.get("additionalDirectories") or [] if x != project)]
        ids = p.get("sessionIds") if isinstance(p.get("sessionIds"), list) else None
        if chat:
            p = dict(p, sessionId=chat)
        if ids is not None:
            p = dict(p, sessionIds=list(dict.fromkeys(real(x)[0] for x in ids)))
        with self.lock:
            if "id" in m:
                self.asked[json.dumps(m["id"])] = (method, project, chat, ids, name)
            if method in ("session/load", "session/resume") and project:
                self.opened.setdefault(chat, []).append(name) if name not in self.opened.get(chat, []) else None
                self.loading[chat] = name
            elif method == "session/close":
                self.opened[chat] = [x for x in self.opened.get(chat, []) if x != name]
            elif method == "session/prompt":
                self.asking[chat] = name
        m = dict(m, params=p)
        one_tab = method == "session/close" and self.opened[chat]  # the chat is still open in another tab, and for the agent program it is one
        if method.lstrip("_") in ("session/delete", "session/archive") and tag and "id" in m:
            one_tab = self.only_the_door(name, chat, tag)
        if one_tab and "id" in m:
            with self.lock:
                self.asked.pop(json.dumps(m["id"]), None)
                self.opened[chat] = [x for x in self.opened.get(chat, []) if x != name]
            return self.to_air({"jsonrpc": "2.0", "id": m["id"], "result": {}})
        if method == "session/prompt":
            return self.prompt(m, chat, project)
        if method == "session/new" and project:
            m = self.same(m, project)
        if method == "session/cancel" and chat in self.held:
            return self.held[chat].set()
        self.to_agent(m)

    def same(self, m, project):
        """A new chat with Hoghm is a new door to the one chat, if there is one."""
        one = helpers.shared()["chats"].get("hoghm", {}).get("id")
        if not one or "id" not in m:
            return m
        with self.lock:
            self.fresh[json.dumps(m["id"])], self.later[one] = m, []
            self.asked[json.dumps(m["id"])] = ("session/new", project, one, None, None)
        return dict(m, method="session/load", params=dict(m["params"], sessionId=one))

    def new_door(self, project, chat):
        """(the name of the chat for the new tab, the name that it had in this project until now)"""
        before = name_in(project, chat)
        return another(project, chat), before

    def only_the_door(self, name, chat, tag):
        """The user deletes or archives a tab of the one chat. While this project or another one still has the chat in its list, only this name goes."""
        gone = []

        def drop(d):
            x = doors(d, tag, chat)
            left = [n for n in x["open"] if called(chat, tag, n) != name]
            others = d["chats"].get("hoghm", {}).get("id") == chat and any(doors(d, t, chat)["open"] for t in map(mark, d["projects"]) if t != tag)
            if left or others:
                d["doors"][tag] = dict(x, open=left)
                gone.append(name)
        helpers.share(drop)
        return bool(gone)

    def prompt(self, m, chat, project):
        """The user asks. When Hoghm is just answering in the same chat for somebody else (in the panel), the question waits."""
        d = helpers.shared()
        new = d["chats"].get("hoghm", {}).get("id") != chat and chat not in d["apart"]
        if new or d["chats"].get("hoghm", {}).get("id") == chat:
            before = d["chats"].get("hoghm")
            if project and (new or before.get("in") != project):
                m["params"] = dict(m["params"], prompt=[{"type": "text", "text": "(I am in the project %s now: %s)\n" % (Path(project.replace("\\", "/")).name, project)}, *(m["params"].get("prompt") or [])])
            now = {"id": chat, "in": project or (before or {}).get("in"), **({"name": False} if new and (not before or chat in self.instead) else {})}
            if now != before:
                helpers.share(lambda d: d["chats"].update(hoghm=now))
            stop = threading.Event()
            with self.lock:
                self.held[chat] = stop
            threading.Thread(target=self.hold, args=(m, chat, stop), daemon=True).start()
        else:
            self.to_agent(m)

    def hold(self, m, chat, stop):
        """Wait until the chat is free, then ask. A second question of the same Air tab belongs to the same talk."""
        while True:
            with self.lock:
                if not self.talking:
                    with contextlib.suppress(helpers.Busy):
                        helpers.begin_talk("hoghm")
                        self.talking = True
                if self.talking:
                    self.turns.add(json.dumps(m.get("id")))
                    self.held.pop(chat, None)
                    return self.to_agent(m)
            if stop.wait(0.3):
                with self.lock:
                    self.held.pop(chat, None)
                    self.asked.pop(json.dumps(m.get("id")), None)
                return self.to_air({"jsonrpc": "2.0", "id": m.get("id"), "result": {"stopReason": "cancelled"}})

    # -- the agent program says something
    def from_agent(self, m):
        if "method" in m:
            return self.news(m)
        with self.lock:
            method, project, chat, ids, name = self.asked.pop(json.dumps(m.get("id")), (None,) * 5)
            fresh = self.fresh.pop(json.dumps(m.get("id")), None)
            later = self.later.pop(chat, []) if fresh else []
        r = m.get("result")
        if fresh and "error" in m:  # the one chat can't be opened any more, so there will be a really new one
            with self.lock:
                self.asked[json.dumps(m["id"])] = ("session/new", project, None, None, "instead")
            return self.to_agent(fresh)
        if fresh and isinstance(r, dict):
            return self.door_open(m, project, chat, later)
        if str(m.get("id")).startswith("hoghm-"):  # the answer to a question of ours
            return
        if method == "session/prompt":
            self.turn_over(json.dumps(m.get("id")), chat)
        if method in ("session/load", "session/resume"):
            with self.lock:
                self.loading.pop(chat, None)
                if "error" in m:
                    self.opened[chat] = [x for x in self.opened.get(chat, []) if x != name]
        if isinstance(r, dict):
            if method == "session/list" and project:
                r = dict(r, sessions=self.rows(r.get("sessions") or [], project))
            elif method == "_session/batch_get":
                found, rows = {x.get("sessionId"): x for x in r.get("sessions") or []}, []
                for x in ids or []:
                    chat, tag = real(x)
                    if chat in found:
                        rows += [y for y in self.rows([found[chat]], self.projects[tag]) if y["sessionId"] == x] if tag in self.projects else [found[chat]]
                r = dict(r, sessions=rows)
            elif method == "_session/list/subscribe" and project:
                self.lists[r.get("subscriptionId")] = project
            elif method in OPEN and project and isinstance(r.get("sessionId"), str):
                there = name if method in ("session/load", "session/resume") else name_in(project, r["sessionId"])
                with self.lock:
                    self.opened.setdefault(r["sessionId"], []).append(there) if method in ("session/new", "session/fork") else None
                    self.instead.add(r["sessionId"]) if name == "instead" else None
                if method == "session/fork":
                    helpers.share(lambda d: d.update(copies=[*(x for x in d["copies"] if x != r["sessionId"]), r["sessionId"]][-50:]))
                r = dict(r, sessionId=there)
            elif method == "initialize" and isinstance(r.get("agentInfo"), dict):
                r = dict(r, agentInfo=dict(r["agentInfo"], title="Hoghm"))
            m = dict(m, result=r)
        self.to_air(m)
        if method in ("session/load", "session/resume") and isinstance(r, dict) and project and self.named_by_us(chat):
            self.title(name)

    def door_open(self, m, project, chat, later):
        """Air gets its new chat: the one chat under a new name. The tab starts without the old talk; that is there when the chat is opened again."""
        name, before = self.new_door(project, chat)
        with self.lock:
            self.opened.setdefault(chat, []).append(name)
            lists = [x for x, p in self.lists.items() if mark(p) == mark(project)]
        self.to_air(dict(m, result=dict(m["result"], sessionId=name)))
        for x in later:
            self.to_air(dict(x, params=dict(x["params"], sessionId=name)))
        for x in lists:
            self.to_air({"jsonrpc": "2.0", "method": ROWS, "params": {"subscriptionId": x, "sessions": [], "removed": [before]}})
        if self.named_by_us(chat):
            self.title(name)

    def title(self, name):
        self.to_air({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": name, "update": {"sessionUpdate": "session_info_update", "title": "Hoghm"}}})

    def news(self, m):
        p = m.get("params")
        if not isinstance(p, dict):
            return self.to_air(m)
        if m["method"] == ROWS:
            project = self.lists.get(p.get("subscriptionId"))
            if project:
                p = dict(p, sessions=self.rows(p.get("sessions") or [], project), removed=[name_in(project, x) for x in p.get("removed") or []])
            return self.to_air(dict(m, params=p))
        chat = p.get("sessionId")
        if isinstance(p.get("update"), dict) and p["update"].get("sessionUpdate") == "session_info_update":
            p = dict(p, update=titled(p["update"]))
            m = dict(m, params=p)
        if isinstance(p.get("update"), dict) and p["update"].get("sessionUpdate") == "user_message_chunk":
            said = own_words(p["update"])
            if said is None:
                return
            p = dict(p, update=said)
            m = dict(m, params=p)
        with self.lock:
            if chat in self.later and "id" not in m:  # Air doesn't know the new tab yet
                if (p.get("update") or {}).get("sessionUpdate") not in TALK:
                    self.later[chat].append(m)
                return
            places = [self.loading[chat]] if chat in self.loading else list(self.opened.get(chat, []))
            if "id" in m:  # a question goes to one place only: where the user has asked
                places = [x for x in places if x == self.asking.get(chat)] or places[-1:]
        if not places:
            return self.to_air(m)
        for name in places:
            self.to_air(dict(m, params=dict(p, sessionId=name)))

    def named_by_us(self, chat):
        """Air names a chat that it takes over by its first words, and here these were Hoghm's. The one chat is "Hoghm", unless the user has given it a name."""
        title = self.titles.get(chat)
        return chat == helpers.shared()["chats"].get("hoghm", {}).get("id") and (not title or title == "Hoghm" or str(title).startswith(OLD_TITLE))

    def rows(self, found, project):
        """The chats that belong into this project's list: the talk of the user with Hoghm. What the helpers talk about with agents stays away."""
        for x in found:
            self.titles[x.get("sessionId")] = x.get("title")
        return [dict(titled(x), sessionId=name_in(project, x["sessionId"]), cwd=project) for x in found if ours(project, x.get("sessionId")) and listed(project, x["sessionId"])]

    def turn_over(self, rid, chat):
        with self.lock:
            if rid not in self.turns:
                return
            self.turns.discard(rid)
            if not self.turns:
                self.end()
        if helpers.shared()["chats"].get("hoghm", {}).get("name") is False:  # the one chat gets its name; a copy that the user has made of it keeps its own
            helpers.share(lambda d: d["chats"]["hoghm"].pop("name"))
            self.mine += 1
            self.to_agent({"jsonrpc": "2.0", "id": "hoghm-%d" % self.mine, "method": "session/set_title", "params": {"sessionId": chat, "title": "Hoghm"}})

    def end(self):
        if self.talking:
            self.talking = False
            helpers.end_talk("hoghm")


def main():
    command = bus.agent_command("codex")
    if not command:
        sys.stderr.write("The agent program for Codex was not found. Start a Codex chat in Air once; Air then brings it along.\n")
        return 1
    kw = {"creationflags": air.NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
    p = af.start_process(command, tie=True, env=helpers.chat_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, **kw)
    locks = {id(f): threading.Lock() for f in (p.stdin, sys.stdout.buffer)}

    def to(f):
        def say(m):
            with locks[id(f)], contextlib.suppress(OSError, ValueError):
                f.write(json.dumps(m, ensure_ascii=False).encode("utf-8") + b"\n")
                f.flush()
        return say
    between = Between(to(p.stdin), to(sys.stdout.buffer))

    def lines(source, take, other):
        for line in source:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            try:
                take(m)
            except Exception as e:  # noqa: one strange message must not end the chat
                sys.stderr.write("hoghm: %s: %r\n" % (str(m.get("method"))[:60] if isinstance(m, dict) else "?", e))
                other(m)

    def from_air():
        lines(sys.stdin.buffer, between.from_air, between.to_agent)
        with contextlib.suppress(OSError):
            p.stdin.close()
        time.sleep(5)
        p.kill()
    threading.Thread(target=from_air, daemon=True).start()
    try:
        lines(p.stdout, between.from_agent, between.to_air)
        code = p.wait()
    finally:
        between.end()
        af.kill_tree_pid(p.pid) if os.name != "nt" else None
    sys.stdout.flush()
    os._exit(code if code >= 0 else 1)  # the reading thread may still wait for Air
