"""Prepare the two folders that go into the plugin's ZIP beside its code: Hoghm itself, and the small Python from python.org.
    python3 pack.py TARGET [--python python-3.14.7-embed-amd64.zip]      makes TARGET/app and TARGET/python, each with a file BUILD"""
import hashlib, re, shutil, subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
sys.path.insert(0, str(ROOT / "tools" / "release"))
import private  # noqa: E402

WANTED = re.compile(r"[^/]+\.py|HoghmWatch\.java|VERSION|air/(START-LINE\.txt|GUIDE\.md)|(guide|library|agent-relay)/.*|demo/[^/]+/.*")
EMBED = {"python-3.14.7-embed-amd64.zip": "d297e5ff019966817ad8502465176139f2d3d840fa4ed84b13bed399a6ab1f15"}  # from https://www.python.org/downloads/release/python-3147/


def app(target):
    dirty = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=no"], capture_output=True, text=True, check=True).stdout.strip()
    if dirty:
        raise SystemExit("There are changes that are not saved in Git:\n" + dirty)
    names = [n for n in subprocess.run(["git", "-C", APP, "ls-files", "-z"], capture_output=True, check=True).stdout.decode("utf-8").split("\0") if WANTED.fullmatch(n)]
    digest, bad, fine = hashlib.sha256(), [], private.right()
    for n in sorted(names):
        data = (APP / n).read_bytes()
        bad += private.look("app/" + n, data, private.KINDS, fine)
        digest.update(n.encode("utf-8") + b"\0" + hashlib.sha256(data).digest())
        f = target / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    if bad:
        raise SystemExit("Nothing was packed. This is private, or looks so:\n" + "\n".join(bad[:20]))
    build = "app-%s-%s" % ((APP / "VERSION").read_text().strip(), digest.hexdigest()[:8])
    (target / "BUILD").write_text(build + "\n")
    print(build, len(names), "files", sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) // 1024, "KB")


def python(target, source):
    if hashlib.sha256(source.read_bytes()).hexdigest() != EMBED.get(source.name):
        raise SystemExit("This is not the file that python.org has published: %s" % source.name)
    with zipfile.ZipFile(source) as z:
        z.extractall(target)
    for f in target.glob("python*._pth"):
        f.unlink()  # with it Python would not look into the folder of the program that it starts
    build = re.match(r"python-[\d.]+\d", source.name)[0]
    (target / "BUILD").write_text(build + "\n")
    print(build, sum(f.stat().st_size for f in target.rglob("*") if f.is_file()) // 1024, "KB")


def main():
    target = Path(sys.argv[1]).resolve()
    for n in ("app", "python"):
        if (target / n).exists():
            shutil.rmtree(target / n)
    (target / "app").mkdir(parents=True)
    app(target / "app")
    if "--python" in sys.argv:
        (target / "python").mkdir()
        python(target / "python", Path(sys.argv[sys.argv.index("--python") + 1]).resolve())


if __name__ == "__main__":
    main()
