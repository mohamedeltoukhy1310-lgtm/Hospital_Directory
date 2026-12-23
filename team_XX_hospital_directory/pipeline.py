"""One-command entry point:  python pipeline.py

The real pipeline lives in src/pipeline.py (project skeleton); this file only forwards to it,
so both `python pipeline.py` and `python src/pipeline.py` work with the same options.
"""
import runpy
from pathlib import Path

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).resolve().parent / "src" / "pipeline.py"), run_name="__main__")
