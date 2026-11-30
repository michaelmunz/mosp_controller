"""Small helper functions (timestamps, loggers)."""

import logging
from time import time
from typing import Union


def get_current_timestamp() -> int:
    """Get the current timestamp in milliseconds since the epoch."""
    # return int(datetime.datetime.now().microsecond / 1000)
    milliseconds = int(time() * 1000)
    return milliseconds


def get_logger(obj, id: Union[str, None] = None) -> logging.Logger:
    """Logger named after the class of obj, with an optional id, e.g. SerialInterface<1>."""
    name = obj.__class__.__name__ + (f"<{id}>" if id else "")
    logger = logging.getLogger(name)
    return logger
