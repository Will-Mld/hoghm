"""The program that is tested lies in app/. Start the tests in the folder above this one."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
