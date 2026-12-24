"""Recursive structure-aware diff engine."""

from __future__ import annotations

import json
import logging
import re
from collections import defaultdict
from typing import Any

from configdiff.diff_engine.models import ChangeType, DiffEntry, DiffResult

logger = logging.getLogger(__name__)

# Keys that can be joined with dots without colliding with nested paths or
# list-index syntax. Anything else is emitted in bracket/quoted form.
_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9_/-]+$")


def _sort_key(item: Any) -> str:
    """Return a deterministic key that ignores mapping and nested-list order."""
    normalized: object
    if isinstance(item, dict):
        normalized = tuple(
            (_sort_key(key), _sort_key(value))
            for key, value in sorted(item.items(), key=lambda pair: _sort_key(pair[0]))
        )
    elif isinstance(item, list):
        normalized = tuple(sorted(_sort_key(element) for element in item))
    else:
        normalized = (type(item).__qualname__, repr(item))
    return repr(normalized)


def _mapping_key_sort(key: Any) -> str:
    """Sort mapping keys of mixed types without raising ``TypeError``."""
    return _sort_key(key)


def format_path_key(key: Any) -> str:
    """Render one mapping key for use in a dotted/bracket diff path.

    Simple identifier-like string keys stay bare (``hostname``). Keys that
    contain dots, brackets, quotes, or non-string types are emitted in
    bracket notation so ``{"a.b": 1}`` is distinct from ``{"a": {"b": 1}}``.
    """
    if isinstance(key, str) and key and _SAFE_KEY_RE.fullmatch(key):
        return key
    if isinstance(key, str):
        return f"[{json.dumps(key, ensure_ascii=False)}]"
    try:
        encoded = json.dumps(key)
    except (TypeError, ValueError):
        encoded = repr(key)
    return f"[{encoded}]"


def join_path(path: str, key: Any) -> str:
    """Append *key* to *path* using dotted or bracket notation as needed."""
    segment = format_path_key(key)
    if segment.startswith("["):
        return f"{path}{segment}" if path else segment
    return f"{path}.{segment}" if path else segment


def _deep_diff(
    before: Any,
    after: Any,
    path: str,
    *,
    ignore_order: bool,
) -> list[DiffEntry]:
    """Recursively compare *before* and *after*, returning diff entries."""

    if type(before) is not type(after):
        return [
            DiffEntry(
                path=path,
                change_type=ChangeType.TYPE_CHANGED,
                old_value=before,
                new_value=after,
            )
        ]

    if isinstance(before, dict):
        return _diff_dicts(before, after, path, ignore_order=ignore_order)

    if isinstance(before, list):
        return _diff_lists(before, after, path, ignore_order=ignore_order)

    if before != after:
        return [
            DiffEntry(
                path=path,
                change_type=ChangeType.MODIFIED,
                old_value=before,
                new_value=after,
            )
        ]

    return []


def _diff_dicts(
    before: dict[Any, Any],
    after: dict[Any, Any],
    path: str,
    *,
    ignore_order: bool,
) -> list[DiffEntry]:
    entries: list[DiffEntry] = []
    all_keys = set(before) | set(after)

    for key in sorted(all_keys, key=_mapping_key_sort):
        child_path = join_path(path, key)

        if key not in before:
            entries.append(
                DiffEntry(
                    path=child_path,
                    change_type=ChangeType.ADDED,
                    new_value=after[key],
                )
            )
        elif key not in after:
            entries.append(
                DiffEntry(
                    path=child_path,
                    change_type=ChangeType.REMOVED,
                    old_value=before[key],
                )
            )
        else:
            entries.extend(
                _deep_diff(
                    before[key],
                    after[key],
                    child_path,
                    ignore_order=ignore_order,
                )
            )

    return entries


def _diff_lists(
    before: list[Any],
    after: list[Any],
    path: str,
    *,
    ignore_order: bool,
) -> list[DiffEntry]:
    if ignore_order:
        return _diff_lists_unordered(before, after, path)

    entries: list[DiffEntry] = []
    max_len = max(len(before), len(after))

    for i in range(max_len):
        child_path = f"{path}[{i}]"

        if i >= len(before):
            entries.append(
                DiffEntry(
                    path=child_path,
                    change_type=ChangeType.ADDED,
                    new_value=after[i],
                )
            )
        elif i >= len(after):
            entries.append(
                DiffEntry(
                    path=child_path,
                    change_type=ChangeType.REMOVED,
                    old_value=before[i],
                )
            )
        else:
            entries.extend(
                _deep_diff(
                    before[i],
                    after[i],
                    child_path,
                    ignore_order=ignore_order,
                )
            )

    return entries


def _diff_lists_unordered(
    before: list[Any],
    after: list[Any],
    path: str,
) -> list[DiffEntry]:
    """Compare lists as multisets, then pair leftover items for nested diffs.

    Identical items (including nested structure, ignoring mapping/list order)
    cancel out. Inserting or removing one element therefore yields a single
    ADDED or REMOVED entry instead of a cascade of index-shifted MODIFIED
    entries. Remaining unmatched items are paired in canonical order so a
    changed object still produces nested field diffs.
    """
    before_groups: dict[str, list[int]] = defaultdict(list)
    after_groups: dict[str, list[int]] = defaultdict(list)
    for index, item in enumerate(before):
        before_groups[_sort_key(item)].append(index)
    for index, item in enumerate(after):
        after_groups[_sort_key(item)].append(index)

    unmatched_before: list[int] = []
    unmatched_after: list[int] = []
    for key in set(before_groups) | set(after_groups):
        before_idxs = before_groups.get(key, [])
        after_idxs = after_groups.get(key, [])
        matched = min(len(before_idxs), len(after_idxs))
        unmatched_before.extend(before_idxs[matched:])
        unmatched_after.extend(after_idxs[matched:])

    unmatched_before.sort(key=lambda index: _sort_key(before[index]))
    unmatched_after.sort(key=lambda index: _sort_key(after[index]))

    entries: list[DiffEntry] = []
    paired = min(len(unmatched_before), len(unmatched_after))
    for offset in range(paired):
        after_index = unmatched_after[offset]
        entries.extend(
            _deep_diff(
                before[unmatched_before[offset]],
                after[after_index],
                f"{path}[{after_index}]",
                ignore_order=True,
            )
        )

    for after_index in unmatched_after[paired:]:
        entries.append(
            DiffEntry(
                path=f"{path}[{after_index}]",
                change_type=ChangeType.ADDED,
                new_value=after[after_index],
            )
        )
    for before_index in unmatched_before[paired:]:
        entries.append(
            DiffEntry(
                path=f"{path}[{before_index}]",
                change_type=ChangeType.REMOVED,
                old_value=before[before_index],
            )
        )

    return entries


def compare(
    before: dict[Any, Any],
    after: dict[Any, Any],
    *,
    ignore_order: bool = False,
    metadata: dict[str, Any] | None = None,
) -> DiffResult:
    """Public API: compare two parsed config dicts and return a :class:`DiffResult`."""
    logger.debug("Starting diff (ignore_order=%s)", ignore_order)
    entries = _deep_diff(before, after, path="", ignore_order=ignore_order)
    return DiffResult(entries=entries, metadata=metadata or {})
