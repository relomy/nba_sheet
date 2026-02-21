import logging

import nba_sheet.logging as logging_module


def test_configure_logging_sets_level_and_squelches_noisy_loggers(monkeypatch):
    root_logger = logging.getLogger()
    original_handlers = list(root_logger.handlers)
    original_level = root_logger.level
    root_logger.handlers.clear()
    root_logger.setLevel(logging.NOTSET)
    try:
        monkeypatch.setenv("LOG_LEVEL", "DEBUG")
        logging.getLogger("googleapiclient.discovery").setLevel(logging.DEBUG)
        logging.getLogger("urllib3").setLevel(logging.DEBUG)

        logging_module.configure_logging()

        assert root_logger.level == logging.DEBUG
        assert len(root_logger.handlers) == 1
        assert logging.getLogger("googleapiclient.discovery").level == logging.INFO
        assert logging.getLogger("urllib3").level == logging.INFO

        logging_module.configure_logging()
        assert len(root_logger.handlers) == 1
    finally:
        root_logger.handlers.clear()
        for handler in original_handlers:
            root_logger.addHandler(handler)
        root_logger.setLevel(original_level)
