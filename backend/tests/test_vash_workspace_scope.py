"""Unit tests for the Stage 3B write-scope contract.

These tests cover the pure scope parsing and overlap rules without a
database; the PostgreSQL lease suite covers the persisted behaviour.
"""

from __future__ import annotations

import pytest

from app.services.vash_workspace_scope import (
    WriteScopeError,
    parse_write_scope,
)


def test_missing_or_unrecognized_scope_is_workspace_wide():
    for value in (None, {}, {"mode": "paths"}, {"paths": []}, "not-a-mapping"):
        scope = parse_write_scope(value)
        assert scope.paths is None
        assert scope.is_workspace_wide


def test_declared_paths_are_normalized():
    scope = parse_write_scope(
        {"paths": ["SRC\\api", "src//x", "src/./y", "src", "src"]}
    )
    assert scope.paths == ("src", "src/api", "src/x", "src/y")


def test_declared_paths_overlap_by_equality_ancestor_and_descendant():
    src = parse_write_scope({"paths": ["src"]})
    src_api = parse_write_scope({"paths": ["src/api"]})
    srcx = parse_write_scope({"paths": ["srcx"]})

    assert src.overlaps(src_api)
    assert src_api.overlaps(src)
    assert src.overlaps(src)
    assert not src.overlaps(srcx)
    assert not src_api.overlaps(srcx)


def test_workspace_wide_scope_overlaps_every_path_scope():
    workspace_wide = parse_write_scope({})
    path_scope = parse_write_scope({"paths": ["src/api"]})
    assert workspace_wide.overlaps(path_scope)
    assert path_scope.overlaps(workspace_wide)


def test_unsafe_declared_paths_are_rejected():
    unsafe = [
        "/absolute",
        "C:\\windows",
        "../escape",
        "..",
        "",
        "   ",
        ".",
        5,
    ]
    for value in unsafe:
        with pytest.raises(WriteScopeError):
            parse_write_scope({"paths": [value]})


def test_too_many_declared_paths_are_rejected():
    with pytest.raises(WriteScopeError):
        parse_write_scope({"paths": [f"path-{index}" for index in range(65)]})


def test_overlong_declared_path_is_rejected():
    with pytest.raises(WriteScopeError):
        parse_write_scope({"paths": ["x" * 257]})
