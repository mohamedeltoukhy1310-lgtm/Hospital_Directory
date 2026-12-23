"""Export the code cells of the cleaning and integration notebooks to runnable stage scripts in src/.

The pipeline runs the scripts (never the notebooks). After editing a notebook, run:  python tools/export_notebooks.py
"""
from pathlib import Path
import re
import nbformat

ROOT = Path(__file__).resolve().parent.parent

HEADER = '''# -*- coding: utf-8 -*-
"""{title}
AUTO-EXPORTED from notebooks/{nb} by tools/export_notebooks.py - edit the notebook, then re-export.
Run by pipeline.py (python src/{out}); the project root is the parent of src/.
"""
import warnings
warnings.filterwarnings("ignore")
import matplotlib
matplotlib.use("Agg")

def display(x):
    print(x.to_string() if hasattr(x, "to_string") else x)

'''

BASE_LINE = 'BASE = Path(__file__).resolve().parent.parent\n'

def export(nb_name, out_name, title):
    nb = nbformat.read(ROOT / "notebooks" / nb_name, as_version=4)
    code = "\n\n".join(c.source for c in nb.cells if c.cell_type == "code")
    # fix the project root
    code = re.sub(r'BASE = Path\.cwd\(\)\.parent if Path\.cwd\(\)\.name == "notebooks" else Path\.cwd\(\)\n', BASE_LINE, code)
    code = re.sub(r'# Find the project root automatically.*?print\("Project root:", BASE\)\n', BASE_LINE, code, flags=re.S)
    assert BASE_LINE in code, f"could not set BASE in {nb_name}"
    (ROOT / "src" / out_name).write_text(HEADER.format(title=title, nb=nb_name, out=out_name) + code + "\n", encoding="utf-8")
    print("exported", out_name)

if __name__ == "__main__":
    export("Cleaning_Deduplication.ipynb", "cleaning_stage.py", "Stage 3 - Cleaning & Deduplication")
    export("Integration.ipynb", "integration_stage.py", "Stage 4 - Integration & Transformation")
