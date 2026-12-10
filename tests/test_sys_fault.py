"""Plan item 1.4: an unknown SYS code is a fault, identically in both engines.

Run from the repo root:   pytest tests/test_sys_fault.py

The Python engine (CPU._run_py) and the C engine (_trisc_fast.run) are called
directly, so the result does not depend on which one CPU.run_cycles would pick.
Needs the C module built first (python3 build.py); the tests skip otherwise.
"""
import os
import random
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import trisc  # noqa: E402
from trisc import (CPU, DictBus, TriscVM, BusFault, REG_NAMES, assemble,  # noqa: E402
                   signed, to_int, SYS_HALT, SYS_PRINT, SYS_WAIT)

pytestmark = pytest.mark.skipif(trisc._fast is None,
                                reason="C engine not built (python3 build.py)")

INF = float("inf")
IMM_MAX = 9841                      # the SYS immediate is 9 trits wide
ALLOWED = {SYS_HALT, SYS_PRINT, SYS_WAIT}   # raise this when new sub-codes are added


def sys_word(imm, rd=0, rs=0):
    """An opcode-0 (SYS) instruction: imm in trits 9-17, rs1 in 6-8, rd in 3-5."""
    return imm * 3**9 + signed(rs) * 3**6 + signed(rd) * 3**3


def run_engine(engine, cpu, n=100):
    try:
        if engine == "py":
            cpu._run_py(n, INF)
        else:
            trisc._fast.run(cpu, cpu.bus, n, INF)
        err = None
    except (BusFault, RuntimeError) as e:
        err = f"{type(e).__name__}: {e}"
    return err


def snapshot(cpu, err, printed=None):
    return dict(regs=list(cpu.regs), pc=cpu.pc, cycles=cpu.cycles,
                halted=cpu.halted, waiting=cpu.waiting,
                counts=list(cpu.counts), err=err, printed=list(printed or []))


def make_cpu(words, regs=None):
    bus = DictBus(words, ram_words=64)
    out = []
    cpu = CPU(bus, on_print=out.append)
    for i, v in enumerate(regs or []):
        cpu.regs[i] = v
    return cpu, out


def both(words, regs=None, n=100):
    snaps = {}
    for engine in ("py", "c"):
        cpu, out = make_cpu(words, regs)
        err = run_engine(engine, cpu, n)
        snaps[engine] = snapshot(cpu, err, out)
    return snaps


PREFIX = [to_int(w) for w in assemble("addi a0, zero, 7\nmul a1, a0, a0")]


# ---------------------------------------------------------------- exhaustive

def test_every_sys_code_exhaustive():
    """All 19,683 immediates: engines agree, and only 0/1/2 are legal."""
    rng = random.Random(1)
    for imm in range(-IMM_MAX, IMM_MAX + 1):
        rd, rs = rng.randrange(27), rng.randrange(27)
        regs = [0] + [rng.randint(-1000, 1000) for _ in range(26)]
        snaps = both(PREFIX + [sys_word(imm, rd, rs), 0], regs)
        assert snaps["py"] == snaps["c"], f"engines differ for SYS {imm}"
        s = snaps["c"]
        if imm in ALLOWED:
            assert s["err"] is None, f"SYS {imm} must stay legal"
        else:
            assert s["err"] == f"RuntimeError: illegal system call {imm}", imm
            assert s["pc"] == len(PREFIX), "pc must stay on the faulting word"
            assert s["cycles"] == len(PREFIX)
            assert not s["halted"]


def test_fault_does_not_touch_counters_or_output():
    snaps = both(PREFIX + [sys_word(3), 0])
    for s in snaps.values():
        assert s["counts"][7] == 0          # S_SYS: only counted once accepted
        assert s["printed"] == []


# ---------------------------------------------------------------- random mix

def test_random_programs_with_one_bad_sys():
    """Random ALU/immediate prefixes, then a random SYS word; engines must agree."""
    rng = random.Random(2)
    ops = ["add", "sub", "mul", "cmp", "tand", "tor"]
    for _ in range(300):
        lines = []
        for _ in range(rng.randint(0, 12)):
            if rng.random() < 0.5:
                lines.append(f"{rng.choice(ops)} {rng.choice(REG_NAMES[1:])}, "
                             f"{rng.choice(REG_NAMES)}, {rng.choice(REG_NAMES)}")
            else:
                lines.append(f"addi {rng.choice(REG_NAMES[1:])}, "
                             f"{rng.choice(REG_NAMES)}, {rng.randint(-9841, 9841)}")
        words = [to_int(w) for w in assemble("\n".join(lines))] if lines else []
        imm = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 100, -1, -2, 9841, -9841,
                          rng.randint(-9841, 9841)])
        words += [sys_word(imm, rng.randrange(27), rng.randrange(27)), 0]
        regs = [0] + [rng.randint(-10**6, 10**6) for _ in range(26)]
        snaps = both(words, regs, n=500)
        assert snaps["py"] == snaps["c"]


# ---------------------------------------------------------------- the legal codes

def test_halt_and_print_unchanged():
    regs = [0, 0, 0, 42]                                   # a0 = x3 = 42
    snaps = both([sys_word(SYS_PRINT, 0, 3), sys_word(SYS_HALT), 0], regs)
    assert snaps["py"] == snaps["c"]
    assert snaps["c"]["printed"] == [42]
    assert snaps["c"]["halted"] and snaps["c"]["err"] is None


def test_wait_without_keyboard_is_a_noop():
    """TriscVM's bus has no key queue: wait must not fault and must not idle."""
    snaps = both([sys_word(SYS_WAIT), sys_word(SYS_HALT), 0])
    assert snaps["py"] == snaps["c"]
    s = snaps["c"]
    assert s["err"] is None and s["halted"] and not s["waiting"]
    assert s["pc"] == 2 and s["cycles"] == 2


def _vm(engine, source):
    vm = TriscVM(assemble(source))
    err = run_engine(engine, vm, 100)
    return snapshot(vm, err)


def test_wait_on_triscvm_matches():
    assert _vm("py", "wait\nhalt") == _vm("c", "wait\nhalt")


def _machine(tmp_path, source, key=None):
    from machine import Machine
    m = Machine(disk_path=str(tmp_path / "t.tdsk"))
    m.load(source)
    if key:
        m.push_key(key)
    return m


@pytest.mark.parametrize("key", [None, 65])
def test_wait_on_machine_with_and_without_key(tmp_path, key):
    """No key: idles (pc stays, waiting set). Key queued: passes straight through."""
    snaps = {}
    for engine in ("py", "c"):
        m = _machine(tmp_path, "wait\nhalt", key)
        err = run_engine(engine, m.cpu)
        snaps[engine] = snapshot(m.cpu, err)
    assert snaps["py"] == snaps["c"]
    s = snaps["c"]
    assert s["err"] is None
    if key is None:
        assert s["waiting"] and s["pc"] == 0 and not s["halted"]
    else:
        assert s["halted"] and s["pc"] == 2          # wait, then halt executed


# ---------------------------------------------------------------- end to end

def test_machine_reports_fault_text(tmp_path):
    """Through Machine.run_cycles (whichever engine it picks): state is FAULT."""
    word = sys_word(3)
    m = _machine(tmp_path, f"addi a0, zero, 5\n.word {word}\nhalt")
    m.run_cycles(100, INF)
    assert m.state == "FAULT"
    assert m.fault == "illegal system call 3 (pc=1)"


def test_data_word_with_opcode_zero_now_faults(tmp_path):
    """A missing halt before data used to skip such words silently."""
    m = _machine(tmp_path, f"addi a0, zero, 1\n.word {sys_word(500)}")
    m.run_cycles(100, INF)
    assert m.state == "FAULT" and "illegal system call 500" in m.fault
