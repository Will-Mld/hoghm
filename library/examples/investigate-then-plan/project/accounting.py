"""What the bookkeeper uses: the report of one month, as it goes into the books."""
import sys
from report import report

if __name__ == "__main__":
    month = sys.argv[1] if len(sys.argv) > 1 else "2026-11"
    for d, s in report().items():
        if d.startswith(month):
            print("%s;%.2f" % (d, s))
