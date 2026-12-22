import logging
from pathlib import Path

import nba_sheet.logging as logging_module
from tests.clock_lock import FIXED_NOW, as_read_in, fixed_clock


def test_configure_logging_sets_level_and_squelches_noisy_loggers(monkeypatch, tmp_path):
    root_logger = logging.getLogger()
    original_handlers = list(root_logger.handlers)
    original_level = root_logger.level
    root_logger.handlers.clear()
    root_logger.setLevel(logging.NOTSET)
    try:
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        monkeypatch.setenv("NBA_SHEET_LOG_DIR", str(tmp_path))
        logging.getLogger("googleapiclient.discovery").setLevel(logging.DEBUG)
        logging.getLogger("urllib3").setLevel(logging.DEBUG)
        logging.getLogger("pulp.apis.core").setLevel(logging.DEBUG)

        with fixed_clock(FIXED_NOW):
            logging_module.configure_logging()

        assert root_logger.level == logging.DEBUG
        assert len(root_logger.handlers) == 2
        assert sum(1 for handler in root_logger.handlers if type(handler) is logging.StreamHandler) == 1

        file_handlers = [handler for handler in root_logger.handlers if isinstance(handler, logging.FileHandler)]
        assert len(file_handlers) == 1
        expected_filename = f"{as_read_in(FIXED_NOW):%Y-%m-%d}.log"
        assert Path(file_handlers[0].baseFilename) == tmp_path / expected_filename

        # At DEBUG, botocore logs every R2 request's signed headers.
        quieted = ["googleapiclient.discovery", "urllib3", "pulp.apis.core", "boto3", "botocore", "s3transfer"]
        assert [logging.getLogger(name).level for name in quieted] == [logging.INFO] * len(quieted)

        logging_module.configure_logging()
        assert len(root_logger.handlers) == 2
        assert sum(1 for handler in root_logger.handlers if type(handler) is logging.StreamHandler) == 1
        assert sum(1 for handler in root_logger.handlers if isinstance(handler, logging.FileHandler)) == 1
    finally:
        for handler in root_logger.handlers:
            handler.close()
        root_logger.handlers.clear()
        for handler in original_handlers:
            root_logger.addHandler(handler)
        root_logger.setLevel(original_level)
