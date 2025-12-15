import logging
from typing import Optional

def setup_logging(level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("AUTOQ")
    if not logger.handlers:
        logger.setLevel(getattr(logging, level.upper(), logging.INFO))
        ch = logging.StreamHandler()
        ch.setLevel(getattr(logging, level.upper(), logging.INFO))
        fmt = logging.Formatter('%(asctime)s %(levelname)s: %(message)s')
        ch.setFormatter(fmt)
        logger.addHandler(ch)
    return logger

def attach_ui_handler(logger: logging.Logger, handler: logging.Handler) -> None:
    logger.addHandler(handler)