"""Every built-in sample assembles and runs, and both engines agree on each."""
import pytest

from machine import Machine
from samples import SAMPLES
from trisc_testlib import diff, run_machine


def _run(tmp_path, name, cycles=3_000_000):
    m = Machine(disk_path=str(tmp_path / "d.tdsk"))
    m.load(SAMPLES[name])
    m.run_cycles(cycles, float("inf"))
    return m


@pytest.mark.parametrize("name", list(SAMPLES))
def test_sample_runs_without_fault(name, tmp_path):
    m = _run(tmp_path, name, 500_000)
    assert m.fault is None
    assert m.state in ("READY", "HALTED")


def test_hello(tmp_path):
    m = _run(tmp_path, "Hello (console)")
    assert m.state == "HALTED"
    assert m.console.take() == "Hello from a ternary machine!\n"


def test_factorial(tmp_path):
    m = _run(tmp_path, "Factorial (recursive)")
    assert m.state == "HALTED" and m.console.take() == "40320\n"


@pytest.mark.parametrize("name", ["Color pattern (x*y)", "Gradient (243 levels)",
                                  "Ternary carpet"])
def test_drawing_samples_finish(name, tmp_path):
    assert _run(tmp_path, name, 20_000_000).state == "HALTED"


def test_disk_counter_counts_runs(tmp_path):
    first = _run(tmp_path, "Disk run counter")
    assert first.console.take().endswith("times: 1\n")
    assert first.disk.data[0] == 1


@pytest.mark.usefixtures("need_c")
@pytest.mark.parametrize("name", list(SAMPLES))
def test_engines_agree_on_sample(name, tmp_path):
    c = run_machine(tmp_path / "c.tdsk", SAMPLES[name], None, [], "c", 300_000)
    py = run_machine(tmp_path / "py.tdsk", SAMPLES[name], None, [], "py", 300_000)
    assert not diff(c, py)
