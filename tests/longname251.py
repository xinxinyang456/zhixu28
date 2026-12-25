"""Synthetic administrator with a four-character nickname. No real source."""
from pathlib import Path
import sys
assert sys.flags.isolated and not sys.flags.optimize and len(sys.argv)==2
sys.path.insert(0,str(Path(__file__).resolve().parent))
from images251 import run_visual
run_visual('星月助教')
