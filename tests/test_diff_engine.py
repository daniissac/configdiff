"""Tests for the diff engine."""

from __future__ import annotations

from configdiff.diff_engine import ChangeType, compare


class TestScalarChanges:
    def test_no_changes(self) -> None:
        result = compare({"a": 1}, {"a": 1})
        assert not result.has_changes

    def test_modified_value(self) -> None:
        result = compare({"a": 1}, {"a": 2})
        assert len(result.entries) == 1
        entry = result.entries[0]
        assert entry.path == "a"
        assert entry.change_type is ChangeType.MODIFIED
        assert entry.old_value == 1
        assert entry.new_value == 2

    def test_added_key(self) -> None:
        result = compare({"a": 1}, {"a": 1, "b": 2})
        assert len(result.entries) == 1
        entry = result.entries[0]
        assert entry.path == "b"
        assert entry.change_type is ChangeType.ADDED
        assert entry.new_value == 2

    def test_removed_key(self) -> None:
        result = compare({"a": 1, "b": 2}, {"a": 1})
        assert len(result.entries) == 1
        entry = result.entries[0]
        assert entry.path == "b"
        assert entry.change_type is ChangeType.REMOVED
        assert entry.old_value == 2

    def test_type_changed(self) -> None:
        result = compare({"a": "1"}, {"a": 1})
        assert len(result.entries) == 1
        entry = result.entries[0]
        assert entry.path == "a"
        assert entry.change_type is ChangeType.TYPE_CHANGED
        assert entry.old_value == "1"
        assert entry.new_value == 1


class TestNestedChanges:
    def test_nested_modified(self) -> None:
        before = {"top": {"mid": {"deep": "old"}}}
        after = {"top": {"mid": {"deep": "new"}}}
        result = compare(before, after)
        assert result.entries[0].path == "top.mid.deep"
        assert result.entries[0].change_type is ChangeType.MODIFIED

    def test_nested_added(self) -> None:
        before = {"top": {"a": 1}}
        after = {"top": {"a": 1, "b": 2}}
        result = compare(before, after)
        assert result.entries[0].path == "top.b"
        assert result.entries[0].change_type is ChangeType.ADDED

    def test_nested_removed(self) -> None:
        before = {"top": {"a": 1, "b": 2}}
        after = {"top": {"a": 1}}
        result = compare(before, after)
        assert result.entries[0].path == "top.b"
        assert result.entries[0].change_type is ChangeType.REMOVED


class TestListChanges:
    def test_list_element_modified(self) -> None:
        result = compare({"a": [1, 2, 3]}, {"a": [1, 99, 3]})
        assert len(result.entries) == 1
        assert result.entries[0].path == "a[1]"
        assert result.entries[0].change_type is ChangeType.MODIFIED

    def test_list_element_added(self) -> None:
        result = compare({"a": [1, 2]}, {"a": [1, 2, 3]})
        assert len(result.entries) == 1
        assert result.entries[0].path == "a[2]"
        assert result.entries[0].change_type is ChangeType.ADDED

    def test_list_element_removed(self) -> None:
        result = compare({"a": [1, 2, 3]}, {"a": [1, 2]})
        assert len(result.entries) == 1
        assert result.entries[0].path == "a[2]"
        assert result.entries[0].change_type is ChangeType.REMOVED

    def test_ignore_order(self) -> None:
        result = compare(
            {"a": [3, 1, 2]},
            {"a": [2, 3, 1]},
            ignore_order=True,
        )
        assert not result.has_changes

    def test_ignore_order_canonicalizes_nested_mappings(self) -> None:
        result = compare(
            {"a": [{"name": "dns", "servers": ["1.1.1.1", "8.8.8.8"]}]},
            {"a": [{"servers": ["8.8.8.8", "1.1.1.1"], "name": "dns"}]},
            ignore_order=True,
        )
        assert not result.has_changes

    def test_ignore_order_detects_real_diff(self) -> None:
        result = compare(
            {"a": [1, 2, 3]},
            {"a": [1, 2, 4]},
            ignore_order=True,
        )
        assert result.has_changes

    def test_ignore_order_insertion_is_single_added(self) -> None:
        result = compare(
            {"a": [1, 2, 3]},
            {"a": [0, 1, 2, 3]},
            ignore_order=True,
        )
        assert len(result.entries) == 1
        entry = result.entries[0]
        assert entry.change_type is ChangeType.ADDED
        assert entry.new_value == 0

    def test_ignore_order_removal_is_single_removed(self) -> None:
        result = compare(
            {"a": [1, 2, 3, 4]},
            {"a": [1, 3, 4]},
            ignore_order=True,
        )
        assert len(result.entries) == 1
        entry = result.entries[0]
        assert entry.change_type is ChangeType.REMOVED
        assert entry.old_value == 2

    def test_ignore_order_duplicate_multiset(self) -> None:
        result = compare(
            {"a": [1, 1, 2]},
            {"a": [1, 2]},
            ignore_order=True,
        )
        assert len(result.entries) == 1
        assert result.entries[0].change_type is ChangeType.REMOVED
        assert result.entries[0].old_value == 1


class TestEdgeCases:
    def test_both_empty(self) -> None:
        assert not compare({}, {}).has_changes

    def test_before_empty(self) -> None:
        result = compare({}, {"a": 1})
        assert len(result.entries) == 1
        assert result.entries[0].change_type is ChangeType.ADDED

    def test_after_empty(self) -> None:
        result = compare({"a": 1}, {})
        assert len(result.entries) == 1
        assert result.entries[0].change_type is ChangeType.REMOVED

    def test_dict_to_scalar_type_change(self) -> None:
        result = compare({"a": {"nested": 1}}, {"a": "flat"})
        assert result.entries[0].change_type is ChangeType.TYPE_CHANGED

    def test_mixed_int_str_keys_do_not_crash(self) -> None:
        before = {1: "one", 2: "two", "foo": "bar"}
        after = {1: "one", 2: "two", "foo": "baz"}
        result = compare(before, after)
        assert result.has_changes
        assert len(result.entries) == 1
        assert result.entries[0].path == "foo"
        assert result.entries[0].new_value == "baz"

    def test_non_string_keys_use_bracket_paths(self) -> None:
        result = compare({1: "old"}, {1: "new"})
        assert result.entries[0].path == "[1]"


class TestDiffResult:
    def test_summary(self) -> None:
        result = compare(
            {"a": 1, "b": 2, "c": 3},
            {"a": 99, "c": 3, "d": 4},
        )
        summary = result.summary
        assert summary["modified"] == 1
        assert summary["removed"] == 1
        assert summary["added"] == 1

    def test_metadata(self) -> None:
        result = compare({"a": 1}, {"a": 2}, metadata={"file": "test"})
        assert result.metadata["file"] == "test"

    def test_to_dict(self) -> None:
        result = compare({"a": 1}, {"a": 2})
        d = result.entries[0].to_dict()
        assert d["path"] == "a"
        assert d["type"] == "modified"
        assert d["old"] == 1
        assert d["new"] == 2
