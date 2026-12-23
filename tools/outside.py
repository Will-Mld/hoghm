"""Use the Hoghm panel of a running IDEA from a program, as a person does (idea-plugin/OUTSIDE.md). Only on this PC. Prints JSON.
    python tools/outside.py [--hoghm-home DIR] [--ide FILE] COMMAND ...
    hello | panel | show [--page P] | press NAME [--row R] [--clicks N] [--right] [--column N] | type NAME TEXT [--enter] | choose NAME ITEM
    dialogs | dialog [--dialog D] [--press TEXT] [--field NAME] [--text T] | notices | notice ID ACTION | editor | picture FILE [--what W] [--name N]
    settings | wait NAME [--text T] [--gone] [--seconds S]          --project P: which open project (else the only one)
Exit code 0 = done, 1 = wait ran out of time, 2 = refused or not reachable (the reason on stderr)."""
import argparse, json, os, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path


def alive(pid):
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        h = k.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        try:
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False


def home(given=None):
    return Path(given or os.environ.get("HOGHM_HOME") or Path.home() / ".hoghm")


def find(folder):
    """The key of the newest IDEA whose process still lives."""
    keys = []
    for f in (folder / "outside").glob("ide-*.json"):
        try:
            k = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if alive(k.get("pid", -1)):
            keys.append(k)
    if not keys:
        raise SystemExit("No IDEA lets programs use its Hoghm panel now (nothing alive in %s). Turn it on in Settings | Tools | Hoghm." % (folder / "outside"))
    return max(keys, key=lambda k: k.get("started", ""))


class Door:
    def __init__(self, key, project=None):
        self.key, self.project = key, project

    def call(self, method, route, body=None, query=None, raw=False):
        q = dict(query or {})
        if method == "GET" and self.project and "project" not in q:
            q["project"] = self.project
        url = "http://127.0.0.1:%d/v1/%s%s" % (self.key["port"], route, "?" + urllib.parse.urlencode(q) if q else "")
        data = None
        if method == "POST":
            b = dict(body or {})
            if self.project and "project" not in b:
                b["project"] = self.project
            data = json.dumps(b, ensure_ascii=False).encode("utf-8")
        r = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "Bearer " + self.key["token"], "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=30) as x:
                out = x.read()
        except urllib.error.HTTPError as e:
            try:
                why = json.loads(e.read().decode("utf-8")).get("error")
            except ValueError:
                why = e.reason
            raise Refused(e.code, why) from None
        except OSError as e:
            raise Refused(0, "The IDEA can't be reached: %s" % e) from None
        return out if raw else json.loads(out.decode("utf-8"))

    def part(self, name):
        for p in self.call("GET", "panel").get("parts", []):
            if p.get("ref") == name or p.get("name") == name:
                return p
        return None

    def wait(self, name, text=None, gone=False, seconds=30):
        """Until the part is shown (with these words), or is gone."""
        end = time.monotonic() + seconds
        while True:
            p = self.part(name)
            here = p is not None and p.get("shown") and (text is None or text in (p.get("text") or "") or any(text in r for r in p.get("rows") or []))
            if here != gone:
                return p or {"name": name, "gone": True}
            if time.monotonic() >= end:
                return None
            time.sleep(0.3)


class Refused(Exception):
    def __init__(self, code, why):
        super().__init__("%s %s" % (code, why))
        self.code, self.why = code, why


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--hoghm-home")
    a.add_argument("--ide", help="the key file of one IDEA (HOME/outside/ide-PID.json)")
    a.add_argument("--project")
    s = a.add_subparsers(dest="cmd", required=True)
    for n in ("hello", "panel", "dialogs", "notices", "editor", "settings"):
        s.add_parser(n)
    x = s.add_parser("show"); x.add_argument("--page", choices=["hoghm", "workflows", "library"])
    x = s.add_parser("press"); x.add_argument("name"); x.add_argument("--row"); x.add_argument("--clicks", type=int); x.add_argument("--right", action="store_true"); x.add_argument("--column", type=int)
    x = s.add_parser("type"); x.add_argument("name"); x.add_argument("text"); x.add_argument("--enter", action="store_true")
    x = s.add_parser("choose"); x.add_argument("name"); x.add_argument("item")
    x = s.add_parser("dialog"); x.add_argument("--dialog"); x.add_argument("--press"); x.add_argument("--field"); x.add_argument("--text")
    x = s.add_parser("notice"); x.add_argument("id"); x.add_argument("action")
    x = s.add_parser("picture"); x.add_argument("file"); x.add_argument("--what", default="panel", choices=["panel", "dialog", "ide"]); x.add_argument("--name")
    x = s.add_parser("wait"); x.add_argument("name"); x.add_argument("--text"); x.add_argument("--gone", action="store_true"); x.add_argument("--seconds", type=float, default=30)
    o = a.parse_args(argv)
    for f in (sys.stdout, sys.stderr):
        if hasattr(f, "reconfigure"):
            f.reconfigure(encoding="utf-8")
    try:
        key = json.loads(Path(o.ide).read_text(encoding="utf-8")) if o.ide else find(home(o.hoghm_home))
        d = Door(key, o.project)
        c = o.cmd
        if c in ("hello", "panel", "dialogs", "notices", "editor"):
            out = d.call("GET", c)
        elif c == "settings":
            out = d.call("POST", "settings")
        elif c == "show":
            out = d.call("POST", "show", {"page": o.page} if o.page else {})
        elif c == "press":
            body = {"name": o.name, **({"row": o.row} if o.row is not None else {}), **({"clicks": o.clicks} if o.clicks else {}), **({"right": True} if o.right else {}), **({"column": o.column} if o.column is not None else {})}
            out = d.call("POST", "press", body)
        elif c == "type":
            out = d.call("POST", "type", {"name": o.name, "text": o.text, "enter": o.enter})
        elif c == "choose":
            out = d.call("POST", "choose", {"name": o.name, "item": o.item})
        elif c == "dialog":
            body = {k: v for k, v in (("dialog", o.dialog), ("press", o.press)) if v is not None}
            if o.text is not None:
                body["type"] = {"name": o.field, "text": o.text} if o.field else {"text": o.text}
            out = d.call("POST", "dialog", body)
        elif c == "notice":
            out = d.call("POST", "notice", {"id": o.id, "action": o.action})
        elif c == "picture":
            png = d.call("GET", "picture", query={"what": o.what, **({"name": o.name} if o.name else {})}, raw=True)
            Path(o.file).write_bytes(png)
            out = {"picture": str(Path(o.file).resolve()), "bytes": len(png)}
        else:
            out = d.wait(o.name, o.text, o.gone, o.seconds)
            if out is None:
                print(json.dumps({"name": o.name, "waited": o.seconds}, ensure_ascii=False))
                return 1
    except Refused as e:
        print(e.why if e.code == 0 else "Refused (%s): %s" % (e.code, e.why), file=sys.stderr)
        return 2
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code, file=sys.stderr)
            return 2
        raise
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
