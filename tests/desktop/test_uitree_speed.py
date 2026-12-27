"""Reading the screen must not wait on unresponsive windows."""

import time

import pytest

from airhail import uitree


def test_window_titles_are_fast_and_skip_airhail():
    t = time.perf_counter()
    titles = uitree.top_window_titles()
    assert time.perf_counter() - t < 0.5
    assert all(isinstance(x, str) and x for x in titles)
    assert "AirHail status" not in titles


@pytest.mark.skipif(uitree.auto is None, reason="needs uiautomation")
def test_snapshot_never_lists_windows_through_ui_automation(monkeypatch):
    def hung_root():                      # what a frozen window did to the old code
        time.sleep(5)
        raise AssertionError("snapshot asked UI Automation for every window")
    monkeypatch.setattr(uitree.auto, "GetRootControl", hung_root)
    t = time.perf_counter()
    snap = uitree.snapshot((0, 0, 1920, 1080))
    assert time.perf_counter() - t < 3
    assert isinstance(snap.windows, list)
