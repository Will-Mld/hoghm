"""Packs a demo project for the Library: the same files give the same ZIP, on every computer. A published ZIP never changes: older Hoghms know its checksum.
    python tools/release/demos.py structure 1      writes demo-projects/packed/structure-1.zip and prints its checksum for app/library/projects.json"""
import hashlib, io, sys, zipfile
from pathlib import Path

DEMOS = Path(__file__).resolve().parent.parent.parent / "demo-projects"


def pack(name):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_STORED) as z:
        top = DEMOS / name
        for f in sorted((f for f in top.rglob("*") if f.is_file()), key=lambda f: f.relative_to(top).as_posix()):
            i = zipfile.ZipInfo(f.relative_to(top).as_posix(), (2026, 1, 1, 0, 0, 0))
            i.create_system, i.external_attr = 3, 0o644 << 16
            z.writestr(i, f.read_bytes().replace(b"\r\n", b"\n"))
    return b.getvalue()


if __name__ == "__main__":
    name, number = sys.argv[1:]
    data, to = pack(name), DEMOS / "packed" / ("%s-%s.zip" % (name, number))
    if to.exists() and to.read_bytes() != data:
        sys.exit("%s is there and different. Take the next number." % to.name)
    to.parent.mkdir(exist_ok=True)
    to.write_bytes(data)
    print(to.name, len(data), "bytes", hashlib.sha256(data).hexdigest())
