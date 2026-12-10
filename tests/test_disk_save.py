import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from machine import Storage  # noqa: E402


def make(words):
    s = Storage(3**10)
    for i, w in words.items():
        s.data[i] = w
    return s


def test_roundtrip_leaves_no_temp(tmp_path):
    p = str(tmp_path / "d.tdsk")
    make({1: 5, 7: -3}).save(p)
    s = Storage(3**10)
    s.load(p)
    assert s.data == {1: 5, 7: -3}
    assert sorted(os.listdir(tmp_path)) == ["d.tdsk"]


def test_second_save_keeps_previous_as_bak(tmp_path):
    p = str(tmp_path / "d.tdsk")
    make({1: 1}).save(p)
    make({1: 2}).save(p)
    assert json.load(open(p))["data"] == {"1": 2}
    assert json.load(open(p + ".bak"))["data"] == {"1": 1}


def test_crash_mid_save_keeps_old_disk(tmp_path, monkeypatch):
    p = str(tmp_path / "d.tdsk")
    make({1: 1}).save(p)

    def boom(obj, f):
        f.write('{"capacity": 59049, "da')      # a half-written file
        raise OSError("killed")
    monkeypatch.setattr(json, "dump", boom)
    with pytest.raises(OSError):
        make({1: 99}).save(p)
    monkeypatch.undo()
    s = Storage(3**10)
    s.load(p)
    assert s.data == {1: 1}
    assert not os.path.exists(p + ".tmp")


def test_corrupt_disk_recovers_from_bak(tmp_path):
    p = str(tmp_path / "d.tdsk")
    make({1: 1}).save(p)
    make({1: 2}).save(p)
    open(p, "w").write("{broken")
    s = Storage(3**10)
    s.load(p)
    assert s.data == {1: 1}
    assert json.load(open(p))["data"] == {"1": 1}   # main file repaired


def test_missing_disk_is_not_resurrected_from_bak(tmp_path):
    p = str(tmp_path / "d.tdsk")
    make({1: 1}).save(p)
    make({1: 2}).save(p)
    os.remove(p)
    with pytest.raises(FileNotFoundError):
        Storage(3**10).load(p)