"""The Hoghm home: one folder on this PC for Hoghm itself, its helpers and the user's Library, shared by all projects. What belongs to a project (runs, plans, its memory) stays in PROJECT/.hoghm.

HOME/keeper          the keeper (hoghm_keeper.py): starts the version that counts, tries a new one, goes back by itself. A new version never replaces it
HOME/home.json       which version counts now (written only by the keeper)
HOME/settings.json   the user's: {"also": [further homes], "codexHome": where the helpers' chats lie}
HOME/app/BUILD       one folder for each version of Hoghm, never changed after it is there
HOME/python/BUILD    the small Python that came with it
HOME/bin             what others may name, because it never moves: hoghm(.cmd), codex-shared(.cmd), hoghm-air.py
HOME/library         the user's own agents, rules, skills, examples, tool servers
HOME/helpers         the helpers: questions, answers, their talk and their chats"""
import contextlib, json, os, subprocess, sys
from pathlib import Path

import agent_flow as af
import hoghm_keeper
from hoghm_keeper import Trouble, alone  # noqa: F401  (others use them from here)

HERE = Path(__file__).resolve().parent


def usual():
    return Path.home() / ".hoghm"


def home():
    """The home of this program: the one it was told (option --hoghm-home, HOGHM_HOME), else the one it stands in, else the usual one."""
    told = os.environ.get("HOGHM_HOME")
    if told:
        return Path(told).expanduser().absolute()
    return HERE.parent.parent if HERE.parent.name == "app" and (HERE.parent.parent / "home.json").is_file() else usual()


def read(name):
    with contextlib.suppress(OSError, ValueError):
        d = json.loads((home() / name).read_text(encoding="utf-8-sig"))
        return d if isinstance(d, dict) else {}
    return {}


def also():
    """Further homes: their Libraries and helpers can be used too. The nearest first; one that isn't there now is left out."""
    found = read("settings.json").get("also")
    return [p for p in (Path(x).expanduser() for x in found if isinstance(x, str) and x.strip()) if p.is_absolute() and p.is_dir()] if isinstance(found, list) else []


def plugged():
    """All homes, the main one first."""
    return list(dict.fromkeys([home(), *also()]))


def settle(told=None, run=None, new=False):
    """Which home does this call work in? What the user says counts; a run goes on in the home that it was started in."""
    if told:
        p = Path(told).expanduser().absolute()
        if not p.is_dir() and not new:
            raise Trouble("This Hoghm home is not there: %s" % p)
        os.environ["HOGHM_HOME"] = str(p)  # the programs that we start work in the same one
    elif run and not os.environ.get("HOGHM_HOME"):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            with open(Path(run) / "events.jsonl", encoding="utf-8") as f:
                p = Path(json.loads(f.readline())["home"])
            if p.is_dir() and p != home():
                os.environ["HOGHM_HOME"] = str(p)
    return home()


README = """# The Hoghm home

Hoghm is the workflow controller that belongs to the Hoghm panel in IntelliJ IDEA. This folder is shared by all your projects. What belongs to one project (its runs and plans) is in that project, in the folder `.hoghm`.

| Here | What it is | May I change it? |
|---|---|---|
| `library` | your own agents, rules, skills, examples and tool servers; they can be used in every project | yes, it is yours. It is not there until you make it |
| `settings.json` | your settings, such as further homes | yes |
| `helpers` | what you and Hoghm have said, and which chat belongs to it. Only data, no program | no. Deleting it makes Hoghm forget your talk |
| `app` | the program: one folder for each version. The examples and pages that come with Hoghm are inside, in `library` and `guide` | no |
| `python` | the small Python that came with the plugin | no |
| `bin` | the commands that Air and you can call, for example `hoghm` | no |
| `keeper` | starts the right version, and goes back to the one before when a new one doesn't work | no |
| `home.json` | which version is used now | no |
| `AGENTS.md` | what agents read when they work in this folder | no, Hoghm writes it |

Do you want to remove Hoghm? Remove the plugin in IDEA, close IDEA, then delete this folder. In Air's list of agents the entry "Hoghm" stays until you remove it there.
"""


# ---------------------------------------------------------------- versions
def install(source=HERE, python=None):
    """Put this version into the home. The keeper that is there already decides whether it counts: a new version doesn't judge itself. Returns what counts now."""
    h = home()
    try:
        program = hoghm_keeper.move_in(h, HERE / "hoghm_keeper.py")
    except OSError as e:
        raise Trouble("The Hoghm home can't be made: %s" % e)
    x = keeper("put", Path(source).resolve(), *(("--python", python) if python else ()), program=program)
    with contextlib.suppress(OSError):  # only a help for people: a home without it works
        if not (h / "README.md").is_file() or (h / "README.md").read_text(encoding="utf-8") != README:
            af.write_text(h / "README.md", README)
    return x


def keeper(*words, program=None):
    """Ask the keeper of this home. `hoghm_keeper.py` beside this file is only its first copy; HOME/keeper/keeper.py is the one that works."""
    h, program = home(), program or home() / "keeper" / "keeper.py"
    if not program.is_file():
        raise Trouble("This Hoghm is not installed in its home %s yet." % h)
    known = []
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        known = json.loads((h / "helpers" / "chats.json").read_text(encoding="utf-8"))["projects"][:3]
    r = subprocess.run([sys.executable, "-X", "utf8", "-B", str(program), "--home", str(h), *map(str, words), *(y for x in known for y in ("--project", str(x))), "--json"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, **hoghm_keeper.QUIET)
    if r.returncode:
        raise Trouble((r.stderr or r.stdout).strip()[-600:] or "The keeper ended with exit code %d." % r.returncode)
    return json.loads(r.stdout)


def program_of(run):
    """A run goes on with the version that started it, as long as that version is there and was not sent away. None: this one is right."""
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        with open(Path(run) / "events.jsonl", encoding="utf-8") as f:
            name = json.loads(f.readline())["app"]
        app = home() / "app" / name
        if name != HERE.name and (app / "hoghm.py").is_file() and name not in (read("home.json").get("refused") or {}):
            return app / "hoghm.py"
    return None


# ---------------------------------------------------------------- the command
def change(f):
    """Change the user's settings file, and nothing else in it."""
    with alone(home()):
        d = read("settings.json")
        if (home() / "settings.json").exists() and not d and (home() / "settings.json").read_text(encoding="utf-8-sig").strip() not in ("", "{}"):
            raise Trouble("The settings can't be read: %s" % (home() / "settings.json"))
        f(d)
        af.write_json(home() / "settings.json", d)


def show():
    """`also`: all further homes of the settings; `missing`: those of them whose folder is not there now."""
    h, now = home(), read("home.json")
    named = read("settings.json").get("also")
    named = [str(x) for x in named] if isinstance(named, list) else []
    return {"home": str(h), "version": now.get("version"), "app": str(h / now["app"]) if now.get("app") else str(HERE), "python": str(h / now["python"]) if now.get("python") else sys.executable,
            "before": (now.get("before") or {}).get("version"), "refused": {k: v.get("why") for k, v in (now.get("refused") or {}).items()}, "also": named, "missing": [x for x in named if not Path(x).expanduser().is_dir()], "helpers": str(h / "helpers"), "library": str(h / "library")}


def command(a):
    import hoghm
    try:
        if a.what == "install":
            x = install(a.path or HERE, a.python)
            print(json.dumps(x, ensure_ascii=False) if a.json else "Hoghm %s in %s%s" % (x["version"], x["home"], "\n" + x["note"] if x["note"] else ""))
            return 0
        if a.what == "use":
            if not a.path:
                raise Trouble("Which version? 'before', or one of: %s" % ", ".join(sorted(d.name for d in (home() / "app").glob("[!.]*"))))
            x = keeper("use", a.path)
            print(json.dumps(x, ensure_ascii=False) if a.json else "Hoghm %s counts now in %s%s" % (x["version"], x["home"], "\n" + x["note"] if x["note"] else ""))
            return 0
        if a.what in ("add", "drop"):
            if not a.path:
                raise Trouble("Which home? Give its folder.")
            p = Path(a.path).expanduser().absolute()
            if a.what == "add" and (not p.is_dir() or p == home()):
                raise Trouble("%s: %s" % ("This is the main home already" if p == home() else "This folder is not there", p))
            home().mkdir(parents=True, exist_ok=True)
            change(lambda d: d.update(also=[x for x in d.get("also") or [] if Path(str(x)).expanduser() != p] + [str(p)] * (a.what == "add")))
        x = show()
        print(json.dumps(x, ensure_ascii=False) if a.json else "\n".join(["Hoghm home: %s (version %s)" % (x["home"], x["version"] or "not installed here; the program is %s" % HERE), "  Library:  %s" % x["library"], "  helpers:  %s" % x["helpers"]]
              + ["  before:   %s (go back: hoghm home use before)" % x["before"]] * bool(x["before"]) + ["  not used: %s, because %s" % kv for kv in x["refused"].items()] + ["  also:     %s" % p for p in x["also"] if p not in x["missing"]] + ["  NOT THERE: %s" % p for p in x["missing"]]))
    except Trouble as e:
        raise hoghm.Problem(str(e))
    return 0
