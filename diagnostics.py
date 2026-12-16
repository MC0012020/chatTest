"""Small rotating diagnostic log; never record prompts, search terms, results, or API keys."""
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _log_path():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        primary = Path(local_app_data) / "chatTest" / "logs"
    else:
        primary = Path.home() / "AppData" / "Local" / "chatTest" / "logs"

    for directory in (primary, Path(__file__).resolve().parent / "logs"):
        try:
            directory.mkdir(parents=True, exist_ok=True)
            return directory / "chatTest.log"
        except OSError:
            continue
    return None


LOG_PATH = _log_path()
logger = logging.getLogger("chatTest")
logger.setLevel(logging.INFO)
logger.propagate = False

if not logger.handlers:
    if LOG_PATH is not None:
        try:
            handler = RotatingFileHandler(
                LOG_PATH, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s"
            ))
            logger.addHandler(handler)
        except OSError:
            logger.addHandler(logging.NullHandler())
    else:
        logger.addHandler(logging.NullHandler())
