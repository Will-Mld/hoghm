"""Makes the picture of the answer: calls text() and svg() of draw.py, prints the one and saves the other as ANSWER.svg."""
import sys
import xml.dom.minidom
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.stdout.reconfigure(encoding="utf-8")
import draw  # noqa: E402

picture = draw.svg()
if xml.dom.minidom.parseString(picture.encode("utf-8")).documentElement.tagName != "svg":
    sys.exit("svg() must return one svg element")
(HERE / "ANSWER.svg").write_text(picture, encoding="utf-8")
print(draw.text())
print("\nThe picture is in ANSWER.svg.")
