"""The program that is tested lies in app/. Start the tests in the folder above this one."""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
tempfile.tempdir = os.path.realpath(tempfile.gettempdir())  # on a Mac it is a link; tests/test_systems.py tests a linked project
