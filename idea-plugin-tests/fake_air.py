"""Plays Air's command air-ide with sessions and groups. The program that plays Air reads and writes the files in AIR_PLAY."""
import json, os, re, sys, time, uuid
from pathlib import Path
d = Path(os.environ["AIR_PLAY"]); as_json = "--json" in sys.argv; a = [x for x in sys.argv[1:] if x != "--json"]
sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
with open(d / "calls.log", "a", encoding="utf-8") as f: f.write(json.dumps(a, ensure_ascii=False)[:400] + "\n")
def read(name, default): return json.loads((d / name).read_text(encoding="utf-8")) if (d / name).exists() else default
def no(code, hint="", request=None): sys.stderr.write("error: %s\nhint: %s\n" % (code, hint) + ("request: %s\n" % request if request else "")); sys.exit(3)
if (d / "CLOSED").exists(): sys.stderr.write("error: NO_IDE\n"); sys.exit(4)
if a == ["whoami"]: print("product: IU\nbuild: 0\nsession: local:main\nagent: acp.dynamic.6163702e636f6465782d6d65737361676573\nproject: %s\nshared: true\nfiles: %s" % (os.getcwd().replace("\\", "/"), d))
elif a[:2] == ["session", "list"]:
    rows = read("sessions.json", [])
    if as_json: print(json.dumps({"items": rows}))
    else: print("\n".join("\t".join(["", r["resource"], "codex", "READY", "1m", "-", r["title"]]) for r in rows))
elif a[:2] == ["session", "open"]: print("The IDE opened the session.")
elif a[:2] == ["session", "start"]:
    n = uuid.uuid4().hex; (d / (n + ".tmp")).write_text(json.dumps(a[2:]), encoding="utf-8"); os.replace(d / (n + ".tmp"), d / (n + ".ask"))
    for _ in range(400):
        if (d / (n + ".answer")).exists(): print((d / (n + ".answer")).read_text(encoding="utf-8")); sys.exit(0)
        time.sleep(0.15)
    no("LAUNCH_FAILED")
elif a[:2] == ["group", "create"]:
    if not (d / "group.json").exists(): (d / "group.json").write_text(json.dumps({"id": "g-1", "name": a[2], "asked": time.time(), "sessions": []}), encoding="utf-8")
    no("CONFIRMATION_PENDING", "The IDE asks the user.", "r1")
elif a[:2] == ["group", "list"]:
    g = read("group.json", None); ok = g and time.time() - g["asked"] > 4
    if as_json: print(json.dumps({"groups": [g] if ok else []}))
    elif ok: print("\t".join([g["id"], "ACTIVE", str(len(g["sessions"])), g["name"]]))
elif a[:2] == ["group", "move"]:
    g = read("group.json", None)
    if not g or "--to" not in a or a[a.index("--to") + 1] != g["id"]: no("GROUP_REFUSED", "folder_not_found")
    g["sessions"].append(a[2]); (d / "group.json").write_text(json.dumps(g), encoding="utf-8"); print("{}")
else: sys.stderr.write("error: unknown command\n"); sys.exit(2)
