import pytest
from machine import Machine, Random

SEQ = """
        li   t0, RANDOM
        li   t1, {seed}
        st   t1, 0(t0)
        ld   a0, 0(t0)
        print a0
        ld   a0, 0(t0)
        print a0
        halt
"""

@pytest.fixture(params=[False, True], ids=["default-engine", "python-engine"])
def m(request, tmp_path):
    m = Machine(disk_path=str(tmp_path / "d.tdsk"))
    m.cpu.trace = request.param          # trace=True forces the Python engine
    return m

def run(m):
    m.run_cycles(10_000, float("inf"))
    assert not m.fault, m.fault
    return m.console.take()

def test_same_seed_same_numbers(m):
    m.load(SEQ.format(seed=42))
    first = run(m)
    m.reset()
    assert run(m) == first

def test_different_seed_differs(m):
    m.load(SEQ.format(seed=1)); a = run(m)
    m.load(SEQ.format(seed=2)); b = run(m)
    assert a != b

def test_unseeded_is_reproducible_after_reset(m):
    m.load("li t0, RANDOM\nld a0, 0(t0)\nprint a0\nhalt")
    a = run(m); m.reset(); assert run(m) == a

def test_range():
    r = Random()
    assert all(-193710244 <= r.next() <= 193710244 for _ in range(10000))

def test_time_counts_seconds(m):
    m.load("li t0, TIME\nld a0, 0(t0)\nprint a0\nhalt")
    m._t0 -= 100
    assert int(run(m)) in (100, 101)

def test_time_is_read_only(m):
    m.load("li t0, TIME\nst zero, 0(t0)\nhalt")
    run_ = m.run_cycles(10, float("inf"))
    assert "read-only" in m.fault