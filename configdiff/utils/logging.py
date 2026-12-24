"""Logging configuration for ConfigDiff."""

from __future__ import annotations

import logging
import sys

_HANDLER_MARKER = "_configdiff_stderr"


def setup_logging(*, verbose: bool = False) -> None:
    """Configure the root ``configdiff`` logger.

    Safe to call more than once: existing ConfigDiff stderr handlers are
    reused so repeated CLI ``run()`` invocations do not duplicate log lines.
    """
    level = logging.DEBUG if verbose else logging.WARNING
    logger = logging.getLogger("configdiff")
    logger.setLevel(level)
    logger.propagate = False

    handler: logging.Handler | None = None
    for existing in logger.handlers:
        if getattr(existing, _HANDLER_MARKER, False):
            handler = existing
            break

    if handler is None:
        handler = logging.StreamHandler(sys.stderr)
        setattr(handler, _HANDLER_MARKER, True)
        handler.setFormatter(
            logging.Formatter("%(levelname)s: %(name)s: %(message)s")
        )
        logger.addHandler(handler)

    handler.setLevel(level)
