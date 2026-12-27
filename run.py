#!/usr/bin/env python3
"""Clone-and-run, one command: python3 run.py [collect|run|brief|stats|...]
Python stdlib only (extraction adapters optionally use pdftotext/tesseract
binaries; absence = declared gap). No pip install, no API key."""
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))
from bayyina.cli import main
if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:] or ["run"]))
