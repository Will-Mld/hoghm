"""Demo projects that Hoghm gets only when the user wants one: a ZIP at a fixed address with a known checksum. No model."""
import hashlib, io, json, os, shutil, tempfile, urllib.error, urllib.request, zipfile
from pathlib import Path

import hoghm_home

LIST = Path(__file__).resolve().parent / "library" / "projects.json"
MOST = 5_000_000  # bytes, packed and unpacked


class Trouble(Exception):
    pass


def known():
    """Those that can be got. HOGHM_PROJECTS names another list, for tests and for a project of your own that isn't public yet."""
    path = Path(os.environ.get("HOGHM_PROJECTS") or LIST)
    try:
        return [x for x in json.loads(path.read_text(encoding="utf-8")) if x.get("published")]
    except (OSError, ValueError, AttributeError):
        return []


def get(name):
    """The folder with this project; got from its address when it isn't there yet. A folder that is there stays as it is."""
    x = next((x for x in known() if x["name"] == name), None)
    if not x:
        raise Trouble("There is no demo project '%s' to get." % name)
    to = hoghm_home.home() / "demos" / ("%s-%s" % (name, x["sha256"][:8]))
    if to.is_dir():
        return to
    try:
        with urllib.request.urlopen(x["url"], timeout=30) as r:
            data = r.read(MOST + 1)
    except (OSError, ValueError) as e:
        raise Trouble("The demo can't be got from %s: %s" % (x["url"], getattr(e, "reason", e)))
    if hashlib.sha256(data).hexdigest() != x["sha256"]:
        raise Trouble("What came from %s is not the demo that this Hoghm knows, so it was not unpacked. A newer Hoghm may know it." % x["url"])
    to.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="new-", dir=to.parent) as t, zipfile.ZipFile(io.BytesIO(data)) as z:
        root = Path(t) / "demo"
        if sum(i.file_size for i in z.infolist()) > MOST or any(i.filename.startswith(("/", "\\")) or ".." in Path(i.filename.replace("\\", "/")).parts or ":" in i.filename for i in z.infolist()):
            raise Trouble("The demo's ZIP is not as it should be.")
        z.extractall(root)
        shutil.move(str(root), str(to))
    return to
