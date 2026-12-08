import logging
import sys
from contextlib import contextmanager
from logging.handlers import QueueHandler, QueueListener
from pathlib import Path

LOGGER_NAME = "methodica"
FORMAT = "%(asctime)s %(levelname)-8s %(name)-33s %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
SILENT = logging.CRITICAL + 1


@contextmanager
def log_to(level, path=None):
    """Send methodica logs at level to stdout and, when path is given, to that file for the duration of the block; level None silences them."""
    logger = logging.getLogger(LOGGER_NAME)
    previous = logger.level, logger.propagate
    handlers = []
    if level is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
        if path is not None:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            handlers.append(logging.FileHandler(path))
    formatter = logging.Formatter(FORMAT, DATE_FORMAT)
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    logger.setLevel(SILENT if level is None else level)
    logger.propagate = False
    try:
        yield
    finally:
        for handler in handlers:
            logger.removeHandler(handler)
            handler.close()
        logger.level, logger.propagate = previous


@contextmanager
def receive_logs(context):
    logger = logging.getLogger(LOGGER_NAME)
    queue = context.Queue()
    listener = QueueListener(queue, *logger.handlers)
    listener.start()
    try:
        yield queue, logger.level
    finally:
        listener.stop()


def send_logs(queue, level):
    logger = logging.getLogger(LOGGER_NAME)
    handler = QueueHandler(queue)
    logger.handlers = [handler]
    logger.setLevel(level)
    logger.propagate = False
    return handler
