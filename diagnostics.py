"""Small rotating diagnostic log; never record prompts, search terms, results, or API keys."""
import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _create_handler():
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        primary = Path(local_app_data) / "chatTest" / "logs"
    else:
        primary = Path.home() / "AppData" / "Local" / "chatTest" / "logs"

    for directory in (primary, Path(__file__).resolve().parent / "logs"):
        try:
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / "chatTest.log"
            handler = RotatingFileHandler(
                path, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
            )
            handler.setFormatter(logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s %(message)s"
            ))
            return path, handler
        except OSError:
            continue
    return None, logging.NullHandler()


LOG_PATH, _handler = _create_handler()
logger = logging.getLogger("chatTest")
logger.setLevel(logging.INFO)
logger.propagate = False

if not logger.handlers:
    logger.addHandler(_handler)
