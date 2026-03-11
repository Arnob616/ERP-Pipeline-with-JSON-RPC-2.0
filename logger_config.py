"""
logger_config.py
----------------
Configures structured logging for the ERP pipeline.
Writes to both console (coloured) and a rotating daily log file.
"""

import logging
import logging.handlers
import os
import sys
from datetime import datetime
from pathlib import Path

LOG_DIR = Path(__file__).parent / "logs"
LOG_DIR.mkdir(exist_ok=True)


class _ColourFormatter(logging.Formatter):
    GREY    = "\x1b[38;5;240m"
    CYAN    = "\x1b[36m"
    YELLOW  = "\x1b[33m"
    RED     = "\x1b[31m"
    BOLD_RED= "\x1b[31;1m"
    RESET   = "\x1b[0m"
    GREEN   = "\x1b[32m"

    LEVEL_COLOURS = {
        logging.DEBUG:    GREY,
        logging.INFO:     CYAN,
        logging.WARNING:  YELLOW,
        logging.ERROR:    RED,
        logging.CRITICAL: BOLD_RED,
    }

    def format(self, record):
        colour = self.LEVEL_COLOURS.get(record.levelno, self.RESET)
        record.levelname = f"{colour}{record.levelname:<8}{self.RESET}"
        record.name      = f"{self.GREEN}{record.name}{self.RESET}"
        return super().format(record)


def setup_logging(level: str = "INFO") -> logging.Logger:
    """Configure root logger with console + rotating file handlers."""
    numeric = getattr(logging, level.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(numeric)

    # Remove any pre-existing handlers
    root.handlers.clear()

    # ── Console handler (coloured) ──
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(numeric)
    console.setFormatter(_ColourFormatter(
        fmt="%(asctime)s  %(levelname)s  %(name)s  %(message)s",
        datefmt="%H:%M:%S",
    ))
    root.addHandler(console)

    # ── Rotating file handler (plain text, daily) ──
    log_file = LOG_DIR / f"erp_pipeline_{datetime.utcnow():%Y-%m-%d}.log"
    file_handler = logging.handlers.TimedRotatingFileHandler(
        filename=str(log_file),
        when="midnight",
        interval=1,
        backupCount=30,
        utc=True,
    )
    file_handler.setLevel(logging.DEBUG)   # capture everything in file
    file_handler.setFormatter(logging.Formatter(
        fmt="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%SZ",
    ))
    root.addHandler(file_handler)

    return logging.getLogger("erp_pipeline")
