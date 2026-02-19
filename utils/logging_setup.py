import os
import logging
from datetime import datetime, timezone


class UTCFormatter(logging.Formatter):
    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=timezone.utc)
        if datefmt:
            s = dt.strftime(datefmt)
        else:
            s = dt.strftime('%Y-%m-%d %H:%M:%S')
        return s


def setup_logging():
    os.makedirs('logs', exist_ok=True)

    formatter = UTCFormatter(
        fmt='%(asctime)s+00:00 - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )

    logger_root = logging.getLogger()
    logger_root.setLevel(logging.INFO)

    for handler in logger_root.handlers[:]:
        logger_root.removeHandler(handler)

    file_handler = logging.FileHandler('logs/parceLogs.log')
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)

    logger_root.addHandler(file_handler)
    logger_root.addHandler(console_handler)