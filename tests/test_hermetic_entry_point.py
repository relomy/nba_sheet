"""The ``hermetic_entry_point`` fixture leaves no runtime path pointing at a live file."""

import inspect

import pytest

from nba_sheet import config


@pytest.mark.usefixtures("hermetic_entry_point")
def test_every_runtime_path_is_redirected_to_the_test_directory(tmp_path):
    live = []
    for name, function in inspect.getmembers(config, inspect.isfunction):
        if name.startswith("_") or not name.endswith("_path"):
            continue
        sources = ("Main", "Mini", "Showdown") if inspect.signature(function).parameters else (None,)
        for source in sources:
            path = function(source) if source else function()
            if not path.is_relative_to(tmp_path):
                live.append((name, source, path))

    assert live == []
