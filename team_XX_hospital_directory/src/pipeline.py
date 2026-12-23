"""One command runs the whole project from the saved raw files (no internet):

    python pipeline.py          (root wrapper)  ==  python src/pipeline.py

Stages: 1 ingestion (verify raw hashes, read raw) -> 2 wikipedia + Arabic names -> 3 cleaning & dedup -> 4 integration
        -> 5 validation -> figures -> publish (data/final, data dictionary, README numbers).

Options:
    --fetch-wikipedia   download a fresh Wikipedia snapshot (needs internet + real contact_email in config.yaml)
    --online            re-download OpenStreetMap + GeoNames (new dated raw snapshots; needs internet + contact_email)
    --online --fetch-wikipedia  refresh all three sources in one run
    --only STAGE        run one stage from saved data (ingestion, wikipedia, cleaning, integration, validation, figures, publish)
    --from-stage STAGE  run STAGE and every stage after it
"""
import argparse
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent   # project root = parent of src/
sys.path.insert(0, str(ROOT))

from src.logging_utc import setup_logging  # noqa: E402

STAGES = ["ingestion", "wikipedia", "cleaning", "integration", "validation", "figures", "publish"]
log = logging.getLogger("pipeline")


def run_script(name):
    """Run a stage script in its own process and copy its output into the pipeline log."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", MPLBACKEND="Agg")
    proc = subprocess.Popen([sys.executable, str(ROOT / "src" / name)], cwd=ROOT, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    for line in proc.stdout:
        if line.strip():
            log.info("[%s] %s", name, line.rstrip())
    if proc.wait() != 0:
        raise RuntimeError(f"{name} failed (exit code {proc.returncode}); see logs/pipeline.log")


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default=str(ROOT / "config.yaml"))
    ap.add_argument("--fetch-wikipedia", action="store_true")
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--only", choices=STAGES)
    ap.add_argument("--from-stage", choices=STAGES)
    args = ap.parse_args()

    cfg = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    setup_logging(ROOT / cfg["paths"]["logs"] / "pipeline.log")
    for key in ("interim", "rejected", "final", "reports", "figures"):
        (ROOT / cfg["paths"][key]).mkdir(parents=True, exist_ok=True)
    todo = [args.only] if args.only else STAGES[STAGES.index(args.from_stage):] if args.from_stage else STAGES
    log.info("=== Pipeline start | stages: %s | mode: %s ===", ", ".join(todo), "ONLINE" if args.online else "offline (saved raw data)")
    t0 = time.time()
    fig_notes = None
    try:
        if "ingestion" in todo:
            from src.ingestion import run_pipeline
            run_pipeline(args.config, offline=not args.online)
        if "wikipedia" in todo:
            from src import wikipedia_stage
            res = wikipedia_stage.run(ROOT, cfg, fetch=args.fetch_wikipedia)
            log.info("Wikipedia stage: %s", res)
        if "cleaning" in todo:
            ref = ROOT / "data" / "reference" / "specialty_vocabulary.csv"
            shutil.copyfile(ref, ROOT / cfg["paths"]["interim"] / "specialty_vocabulary.csv")
            run_script("cleaning_stage.py")
        if "integration" in todo:
            run_script("integration_stage.py")
        if "validation" in todo:
            from src import validation_stage
            res = validation_stage.run(ROOT, cfg)
            passed = int(res.passed.sum())
            log.info("Validation: %d of %d checks passed", passed, len(res))
            if not bool(res.passed.all()):
                failed = res.loc[~res.passed, ["check", "failing_rows"]].to_dict("records")
                raise RuntimeError(
                    "Validation failed; publishing is blocked. Fix the failed checks and rerun. "
                    f"Failures: {failed}"
                )
        if "figures" in todo or "publish" in todo:
            from src import figures_stage
            fig_notes = figures_stage.run(ROOT, cfg)
        if "publish" in todo:
            from src import publish_stage
            res = publish_stage.run(ROOT, cfg, fig_notes)
            log.info("Published: %s", res)
            print(f"\nFINAL: {res['facilities']} facilities x {res['columns']} columns -> data/final/facilities.csv")
    except Exception:
        log.exception("Pipeline FAILED")
        sys.exit(1)
    log.info("=== Pipeline finished OK in %.1f s ===", time.time() - t0)


if __name__ == "__main__":
    main()
