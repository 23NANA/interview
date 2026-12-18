import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(level):
  logger = logging.getLogger("qa.http")
  logger.setLevel(level)
  directory = Path(__file__).resolve().parents[1] / "logs"
  directory.mkdir(exist_ok=True)
  handler = RotatingFileHandler(directory / "requests.log", maxBytes=5 * 1024 * 1024,
                                backupCount=3, encoding="utf-8")
  handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
  logger.addHandler(handler)
  return logger, handler
