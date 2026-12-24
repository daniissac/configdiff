"""Tests for logging setup idempotency."""

from __future__ import annotations

import logging

from configdiff.utils.logging import setup_logging


def test_setup_logging_does_not_duplicate_handlers() -> None:
    logger = logging.getLogger("configdiff")
    setup_logging(verbose=True)
    first = [
        handler
        for handler in logger.handlers
        if getattr(handler, "_configdiff_stderr", False)
    ]
    setup_logging(verbose=False)
    setup_logging(verbose=True)
    second = [
        handler
        for handler in logger.handlers
        if getattr(handler, "_configdiff_stderr", False)
    ]
    assert len(first) == 1
    assert len(second) == 1
    assert first[0] is second[0]
