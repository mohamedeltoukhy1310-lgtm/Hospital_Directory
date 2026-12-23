"""One logging setup for the whole pipeline: file + console, timestamps in UTC."""
import logging
import time
from pathlib import Path


class UTCFormatter(logging.Formatter):
    converter = time.gmtime


def setup_logging(log_path, level=logging.INFO):
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    fmt = UTCFormatter("%(asctime)s UTC | %(levelname)s | %(name)s | %(message)s")
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(fmt)
    console = logging.StreamHandler()
    console.setFormatter(fmt)
    logging.basicConfig(level=level, handlers=[file_handler, console], force=True)
