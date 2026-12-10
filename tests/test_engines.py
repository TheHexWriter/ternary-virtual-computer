"""Differential fuzz: the C engine and the Python engine must agree exactly.

Random programs run through both; registers, pc, cycles, RAM, counters, printed
output, screen, console and faults are compared. Scale it up with TRISC_FUZZ_N=2000.
A failure message names the seed and shows the program, so it can be replayed.
"""
import random

import pytest

import trisc
from trisc import LIM, OPNAMES, assemble, decode_fast, signed
from trisc_testlib import (FUZZ_N, diff, gen_program, random_regs, run_bare,
                           run_machine)

pytestmark = pytest.mark.usefixtures("need_c")
SEEDS = range(FUZZ_N)


def _decode(fn, w):
    try:
        return fn(w)
    except RuntimeError as e:
        return ("error", str(e))


def test_decode_agrees_on_random_words():
    rng = random.Random(1234)
    words = [rng.randint(-LIM, LIM) for _ in range(20000)] + [0, 1, -1, LIM, -LIM]
    for w in words:
        assert _decode(trisc._fast.decode, w) == _decode(decode_fast, w), f"word {w}"


@pytest.mark.parametrize("seed", SEEDS)
def test_random_programs(seed):
    rng = random.Random(seed)
    src = gen_program(rng, selfmod=(seed % 3 == 0))
    words, regs = assemble(src), random_regs(rng)
    c = run_bare(words, regs, "c")
    py = run_bare(words, regs, "py")
    problems = diff(c, py)
    assert not problems, f"seed {seed}: {problems}\n{src}"


@pytest.mark.parametrize("seed", range(FUZZ_N // 2))
def test_c_run_in_pieces_matches_python_run_whole(seed):
    """The C engine is called many times with small budgets (as the app does)."""
    rng = random.Random(10_000 + seed)
    src = gen_program(rng, selfmod=(seed % 2 == 0))
    words, regs = assemble(src), random_regs(rng)
    c = run_bare(words, regs, "c", rng=random.Random(seed))
    py = run_bare(words, regs, "py")
    problems = diff(c, py)
    assert not problems, f"seed {seed}: {problems}\n{src}"


LEGAL_OPS = [signed(i) for i in range(len(OPNAMES))]


@pytest.mark.parametrize("seed", range(FUZZ_N // 2))
def test_random_raw_words(seed):
    """Programs built from random words with a legal opcode: exercises decode,
    illegal ALU functions, wild jumps and the fault messages."""
    rng = random.Random(20_000 + seed)
    lim27 = LIM // 27
    words = [rng.randint(-LIM, LIM) if rng.random() < 0.1
             else rng.choice(LEGAL_OPS) + 27 * rng.randint(-lim27, lim27)
             for _ in range(30)]
    regs = random_regs(rng)
    problems = diff(run_bare(words, regs, "c"), run_bare(words, regs, "py"))
    assert not problems, f"seed {seed}: {problems}\nwords {words}"


@pytest.mark.parametrize("seed", SEEDS)
def test_machine_programs(seed, tmp_path):
    """Same, on a full Machine: screen, console, KEY, CYCLES and VIDEO_W ports."""
    rng = random.Random(30_000 + seed)
    src = gen_program(rng, machine=True, selfmod=(seed % 3 == 0))
    regs = random_regs(rng)
    keys = [rng.choice([1, 2, 3, 4, 10, 97]) for _ in range(rng.randint(0, 3))]
    c = run_machine(tmp_path / "c.tdsk", src, regs, keys, "c")
    py = run_machine(tmp_path / "py.tdsk", src, regs, keys, "py")
    problems = diff(c, py)
    assert not problems, f"seed {seed}: {problems}\n{src}"
