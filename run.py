"""run.py - run a TRISC program without a window.

    python3 run.py prog.tasm                       assemble and run
    python3 run.py prog.tasm --max-cycles 5000000  stop after that many cycles
    python3 run.py - < prog.tasm                   read the source from stdin
    python3 run.py prog.tasm --keys "hello\\n"      type keys for the program
    python3 run.py --boot --keys "VER\\n"           boot TriDOS and type a command
    python3 run.py prog.tasm --screenshot out.ppm  save the final screen

Console text (the CONSOLE port and `print`) goes to stdout as the program runs.
Everything else (errors, --stats) goes to stderr, so stdout can be piped or compared.
If stdout is closed early (for example piped into `head`), the rest of the console
text is dropped and the program still runs to its end, so the exit code is its own.

Exit code
    0  the program halted
    1  the machine faulted (bad address, illegal instruction ...)
    2  bad input: the source does not assemble, a file is missing, bad options
    3  --max-cycles was reached without halting
    4  the program is waiting for a key and --keys has no more

Cycles count like the CYCLES port: one per instruction, plus cycles spent idling in
`wait`. The disk is a fresh empty one unless --disk-file or --boot names a file, and a
disk file is never written unless --save-disk is given.
"""
import argparse
import io
import os
import re
import sys
import tempfile
from collections import deque
from time import perf_counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import trisc  # noqa: E402
from machine import DEFAULT_RES, Machine, validate_resolution  # noqa: E402

EXIT_HALTED, EXIT_FAULT, EXIT_BAD_INPUT, EXIT_TIMEOUT, EXIT_NO_INPUT = range(5)

DEFAULT_MAX_CYCLES = 100_000_000
CHUNK = 1_000_000            # instructions per slice: output is flushed between slices
KEY_QUEUE = 64               # the machine's key queue holds this many
BOOT_RES = (320, 240)        # as `app.py --boot`
DEFAULT_BOOT_DISK = os.path.join(HERE, "tridos.tdsk")

_KEY_ESCAPES = {"n": 10, "b": 8, "\\": 92}


class InputError(Exception):
    """Something the user gave us is unusable (exit code 2)."""


def parse_keys(text):
    """Key codes for a --keys string. `\\n` is Enter (10), `\\b` Backspace (8) and
    `\\\\` a backslash; every other character is its own character code."""
    codes, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in _KEY_ESCAPES:
            codes.append(_KEY_ESCAPES[text[i + 1]])
            i += 2
        else:
            codes.append(ord(text[i]))
            i += 1
    return codes


def parse_resolution(text):
    m = re.fullmatch(r"(\d+)[xX](\d+)", text)
    if not m:
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, e.g. 320x240")
    w, h = int(m.group(1)), int(m.group(2))
    try:
        validate_resolution(w, h)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e))
    return w, h


def drive(m, max_cycles, keys=(), out=None):
    """Run machine `m` until it halts, faults, uses `max_cycles` more cycles, or
    waits for a key that `keys` (a list of key codes) cannot supply.
    Console text is written to `out` (default: stdout) as it appears.
    Returns (exit code, message or None)."""
    out = out if out is not None else sys.stdout
    pending = deque(keys)
    start = m.cpu.cycles

    def flush():
        nonlocal out
        text = m.console.take()
        if text and out is not None:
            try:
                out.write(text)
                out.flush()
            except BrokenPipeError:
                _discard(out)
                out = None

    while True:
        while pending and len(m.keys) < KEY_QUEUE:
            m.push_key(pending.popleft())
        used = m.cpu.cycles - start
        m.run_cycles(min(CHUNK, max_cycles - used), float("inf"))
        flush()
        if m.fault:
            return EXIT_FAULT, f"FAULT: {m.fault}"
        if m.cpu.halted:
            return EXIT_HALTED, None
        if m.cpu.waiting and not m.keys and not pending:
            return EXIT_NO_INPUT, "waiting for a key and there are no more (see --keys)"
        if m.cpu.cycles - start >= max_cycles:
            return EXIT_TIMEOUT, (f"stopped after {m.cpu.cycles - start:,} cycles without "
                                  f"halting (see --max-cycles)")


def _discard(stream):
    """The reader of `stream` has gone: point its file descriptor at the null device,
    so Python's final flush at exit does not fail on the closed pipe as well."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, stream.fileno())
        finally:
            os.close(devnull)
    except (OSError, ValueError, AttributeError, io.UnsupportedOperation):
        pass


def write_ppm(machine, path):
    """The screen as a binary PPM (P6) image."""
    scr = machine.screen
    with open(path, "wb") as f:
        f.write(b"P6 %d %d 255\n" % (scr.w, scr.h))
        f.write(scr.rgb_rows(0, scr.h))


def build_parser():
    ap = argparse.ArgumentParser(
        description="Run a TRISC program without a window.",
        epilog="exit code: 0 halted, 1 fault, 2 bad input, 3 cycle limit reached, "
               "4 waiting for a key with none left")
    ap.add_argument("source", nargs="?",
                    help="assembly file to run, or - for stdin (not used with --boot)")
    ap.add_argument("--max-cycles", type=int, default=DEFAULT_MAX_CYCLES, metavar="N",
                    help=f"give up after N cycles (default {DEFAULT_MAX_CYCLES:,})")
    ap.add_argument("--keys", default="", metavar="TEXT",
                    help=r"key presses for the program: \n is Enter, \b Backspace, \\ a backslash")
    ap.add_argument("--boot", nargs="?", const=DEFAULT_BOOT_DISK, metavar="DISK",
                    help="boot a disk image instead of running a source file "
                         "(default tridos.tdsk next to run.py; build it with mkdisk.py)")
    ap.add_argument("--disk-file", metavar="PATH",
                    help="use this disk image (default: a fresh empty disk)")
    ap.add_argument("--save-disk", action="store_true",
                    help="write the disk back to its file at the end (needs --disk-file or --boot)")
    ap.add_argument("--res", type=parse_resolution, default=None, metavar="WxH",
                    help="screen resolution (default 160x120, or 320x240 with --boot)")
    ap.add_argument("--ram", type=int, default=3**9, metavar="N",
                    help="RAM size in words (default 19683)")
    ap.add_argument("--seed", type=int, default=None, metavar="N",
                    help="seed the RANDOM port (default: the machine's fixed seed)")
    ap.add_argument("--engine", choices=("auto", "python"), default="auto",
                    help="python: do not use the C engine even if it is built")
    ap.add_argument("--screenshot", metavar="FILE.ppm",
                    help="save the final screen as a PPM image")
    ap.add_argument("--stats", action="store_true",
                    help="print cycles, time and speed to stderr when done")
    return ap


def _read_source(path):
    if path == "-":
        return sys.stdin.read()
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError as e:
        raise InputError(f"cannot read {path}: {e.strerror or e}")


def _make_machine(args, tmp):
    booting = args.boot is not None
    resolution = args.res or (BOOT_RES if booting else DEFAULT_RES)
    disk_path = args.boot if booting else args.disk_file
    if booting and not os.path.exists(disk_path):
        raise InputError(f"no disk image {disk_path} (build one with: python3 mkdisk.py)")
    if args.save_disk and not disk_path:
        raise InputError("--save-disk needs --disk-file or --boot")
    if disk_path is None:
        disk_path = os.path.join(tmp, "disk.tdsk")     # does not exist: an empty disk
    try:
        m = Machine(args.ram, disk_path=disk_path, resolution=resolution)
    except ValueError as e:
        raise InputError(str(e))
    try:
        if booting:
            m.boot()
        else:
            m.load(_read_source(args.source))
    except (SyntaxError, ValueError) as e:
        raise InputError(str(e))
    if args.seed is not None:
        m.bus.rng.seed(args.seed)                      # after load: reset reseeds
    return m


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if (args.boot is None) == (args.source is None):
        ap.error("give a source file to run, or --boot (not both)")
    if args.max_cycles < 1:
        ap.error("--max-cycles must be at least 1")

    saved_engine = trisc._fast
    if args.engine == "python":
        trisc._fast = None          # before the Machine exists, so no C caches are made
    try:
        with tempfile.TemporaryDirectory() as tmp:
            try:
                m = _make_machine(args, tmp)
                t0 = perf_counter()
                code, message = drive(m, args.max_cycles, parse_keys(args.keys))
                elapsed = perf_counter() - t0
                if args.screenshot:
                    write_ppm(m, args.screenshot)
                if args.save_disk:
                    m.save_disk()
            except (InputError, OSError) as e:
                print(f"run: {e}", file=sys.stderr)
                return EXIT_BAD_INPUT
            if message:
                print(f"run: {message}", file=sys.stderr)
            if args.stats:
                cycles = m.cpu.cycles
                rate = cycles / elapsed if elapsed > 0 else 0
                print(f"run: {m.state}, {cycles:,} cycles in {elapsed:.3f}s "
                      f"({rate:,.0f}/s, {trisc.ENGINE if trisc._fast else 'Python'} engine)",
                      file=sys.stderr)
            return code
    finally:
        trisc._fast = saved_engine


if __name__ == "__main__":
    sys.exit(main())
