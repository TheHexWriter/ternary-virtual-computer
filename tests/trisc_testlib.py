"""Helpers shared by the tests: a random program generator and state snapshots.

Any CPU change goes in BOTH engines (trisc.py and _trisc_fast.c). These helpers let
a test run the same program through each and compare everything observable.
"""
import os
import random  # noqa: F401  (tests import it from here for convenience)
from array import array

from machine import Machine
from trisc import BusFault, CPU, DictBus

FUZZ_N = int(os.environ.get("TRISC_FUZZ_N", "300"))   # programs per fuzz test
CYCLES = 2000                                         # instructions per program
FAULTS = (BusFault, RuntimeError)

# registers a random program may write; s5..s10 hold base addresses set at the start
GENERAL = (["zero", "ra", "sp"] + [f"a{i}" for i in range(6)]
           + [f"t{i}" for i in range(7)] + [f"s{i}" for i in range(5)])
ALL_SRC = GENERAL + [f"s{i}" for i in range(5, 11)]
R_OPS = ["add", "sub", "mul", "cmp", "tand", "tor", "shl", "shr"]
BRANCHES = ["beq", "bne", "blt", "bge", "bgt", "ble"]
ZBRANCHES = ["beqz", "bnez", "bltz", "bgez", "bgtz", "blez"]
LIM = 193_710_244


# ---------------------------------------------------------------- generator

def gen_program(rng, length=40, machine=False, selfmod=False):
    """Random assembly source. machine=True adds loads/stores to the screen, console,
    KEY, CYCLES and VIDEO_W (names only a Machine knows). selfmod=True adds stores
    into the program's own words."""
    lines = ["li s10, 4000"]            # base of a safe data area, never overwritten
    if machine:
        lines += ["li s9, SCREEN", "li s8, CONSOLE", "li s7, KEY",
                  "li s6, CYCLES", "li s5, VIDEO_W"]
    for _ in range(length):
        lines.append(_one(rng, machine, selfmod, length))
    return "\n".join(lines) + "\n"


def _one(rng, machine, selfmod, length):
    r = rng.random()
    d, a, b = rng.choice(GENERAL), rng.choice(ALL_SRC), rng.choice(ALL_SRC)
    if r < 0.26:
        return f"{rng.choice(R_OPS)} {d}, {a}, {b}"
    if r < 0.38:
        return f"addi {d}, {a}, {rng.randint(-9841, 9841)}"
    if r < 0.45:
        return f"{rng.choice(['shli', 'shri'])} {d}, {a}, {rng.randint(-22, 22)}"
    if r < 0.48:
        return f"lui {d}, {rng.randint(-9841, 9841)}"
    if r < 0.54:
        value = rng.choice([rng.randint(-LIM, LIM), rng.randint(-9841, 9841), LIM, -LIM])
        return f"li {d}, {value}"
    if r < 0.58:
        return rng.choice([f"mv {d}, {a}", f"neg {d}, {a}", "nop"])
    if r < 0.78:
        return _mem(rng, d, a, machine, selfmod, length)
    if r < 0.90:
        if rng.random() < 0.6:
            return f"{rng.choice(BRANCHES)} {a}, {b}, {rng.randint(-8, 10)}"
        return f"{rng.choice(ZBRANCHES)} {a}, {rng.randint(-8, 10)}"
    if r < 0.94:
        return rng.choice([f"jal {d}, {rng.randint(-6, 10)}",
                           f"j {rng.randint(-6, 10)}",
                           f"call {rng.randint(-6, 10)}",
                           f"jalr {d}, zero, {rng.randint(0, length + 12)}"])
    if r < 0.97:
        return f"print {a}"
    return "wait" if rng.random() < 0.8 else "halt"


def _mem(rng, d, a, machine, selfmod, length):
    load = rng.random() < 0.5
    if machine and rng.random() < 0.5:
        if load:
            base, off = rng.choice([("s9", rng.randint(0, 9000)), ("s7", 0),
                                    ("s6", 0), ("s5", 0)])
        else:
            base, off = rng.choice([("s9", rng.randint(0, 9000)), ("s8", 0)])
    elif rng.random() < 0.12:
        base, off = a, rng.randint(-9841, 9841)          # a wild pointer
    elif not load and selfmod and rng.random() < 0.4:
        base, off = "zero", rng.randint(0, length + 10)  # into the program itself
    else:
        base, off = "s10", rng.randint(-300, 300)
    return f"ld {d}, {off}({base})" if load else f"st {a}, {off}({base})"


def random_regs(rng):
    return [0] + [rng.randint(-LIM, LIM) for _ in range(26)]


# ---------------------------------------------------------------- running

def run_engine(cpu, engine, cycles, rng=None):
    """Run `cycles` instructions on the C ('c') or pure-Python ('py') engine.
    With rng, the run is cut into random-sized pieces (tests resuming).
    Returns None, or 'Type: message' if the CPU faulted."""
    try:
        left = cycles
        while left > 0 and not cpu.halted:
            n = left if rng is None else min(left, rng.randint(1, 150))
            if engine == "c":
                cpu.run_cycles(n)
            else:
                cpu._run_py(n, float("inf"))
            left -= n
    except FAULTS as e:
        return f"{type(e).__name__}: {e}"
    return None


def snapshot(cpu, bus, fault):
    return dict(fault=fault, pc=cpu.pc, cycles=cpu.cycles, halted=cpu.halted,
                waiting=cpu.waiting, regs=list(cpu.regs), counts=list(cpu.counts),
                ram=bus.ram.tobytes(), touched=bytes(bus.touched),
                ram_reads=bus.ram_reads, ram_writes=bus.ram_writes)


def run_bare(words, regs, engine, cycles=CYCLES, rng=None):
    """A CPU on a DictBus (no devices). Returns a snapshot dict."""
    printed = []
    bus = DictBus(words)
    cpu = CPU(bus, on_print=printed.append)
    cpu.regs = array("q", regs)
    fault = run_engine(cpu, engine, cycles, rng)
    snap = snapshot(cpu, bus, fault)
    snap["printed"] = printed
    snap["io"] = dict(bus.io)
    return snap


def run_machine(path, source, regs, keys, engine, cycles=CYCLES):
    """A full Machine (screen, console, keyboard, disk). Returns a snapshot dict."""
    m = Machine(disk_path=str(path))
    m.load(source)
    if regs is not None:
        m.cpu.regs = array("q", regs)
    for k in keys:
        m.push_key(k)
    fault = run_engine(m.cpu, engine, cycles)
    snap = snapshot(m.cpu, m.bus, fault)
    snap.update(pix=m.screen.pix.tobytes(), dirty=bytes(m.screen.dirty),
                screen_writes=m.screen.writes, console=m.console.take(),
                mmio_ops=m.bus.mmio_ops, keys=list(m.keys),
                disk=dict(m.disk.data), disk_addr=m.disk.addr,
                disk_rw=(m.disk.reads, m.disk.writes))
    return snap


def diff(c, py):
    """Human-readable list of what differs between two snapshots."""
    out = []
    for key in c:
        x, y = c[key], py[key]
        if x == y:
            continue
        if isinstance(x, (list, bytes)) and isinstance(y, type(x)) and len(x) == len(y):
            i = next(i for i, (p, q) in enumerate(zip(x, y)) if p != q)
            out.append(f"{key}[{i}]: C={x[i]!r} Python={y[i]!r}")
        else:
            out.append(f"{key}: C={str(x)[:120]!r} Python={str(y)[:120]!r}")
    return out
