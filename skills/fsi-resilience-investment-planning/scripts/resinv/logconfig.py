"""LOG_LEVEL 環境変数に合わせて、ログの出し方を設定する。

ログは標準エラー出力に出す。標準出力はレビューの結果だけに使う。
"""

import logging
import os
import sys
from collections.abc import Mapping
from typing import TextIO

LOGGER_NAME = "resinv"
DEFAULT_LEVEL_NAME = "WARN"
_LEVELS = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARN": logging.WARNING,
    "WARNING": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}
_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def resolve_level(value: str | None) -> tuple[int, bool]:
    """LOG_LEVEL の値を、logging のレベルに変える。

    戻り値の 2 つ目は、値が正しかったかどうか。
    値がない・空のときは既定の WARN を使う。
    """
    if value is None or not value.strip():
        return _LEVELS[DEFAULT_LEVEL_NAME], True
    level = _LEVELS.get(value.strip().upper())
    if level is None:
        return _LEVELS[DEFAULT_LEVEL_NAME], False
    return level, True


def configure_logging(
    environ: Mapping[str, str] | None = None,
    stream: TextIO | None = None,
) -> logging.Logger:
    """このパッケージのロガーを、標準エラー出力に出すように設定する。"""
    env = os.environ if environ is None else environ
    raw = env.get("LOG_LEVEL")
    level, valid = resolve_level(raw)
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
    handler = logging.StreamHandler(stream if stream else sys.stderr)
    handler.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(handler)
    logger.propagate = False
    if not valid:
        logger.warning(
            "LOG_LEVEL=%r is not valid; using %s instead.",
            raw,
            DEFAULT_LEVEL_NAME,
        )
    logger.debug("Logging configured at level %s.",
                 logging.getLevelName(level))
    return logger
