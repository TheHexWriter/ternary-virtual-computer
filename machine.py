"""machine.py - the virtual computer around the trisc CPU.

No GUI code in here: this module can be tested (and run) headless.

Memory map (word addressed, one word = 18 trits)
    0 .. ram_words-1          RAM   (program is loaded at 0, stack grows down from the top)
    100000 ..                 VRAM  width x height pixels, one word per pixel (row by row)
    1000000 KEY               read : next key code, or 0 if none waiting
    1000001 CONSOLE           write: character code -> console
    1000002 DISK_ADDR         read/write: disk pointer
    1000003 DISK_DATA         read/write: disk[pointer]; pointer then advances by 1
    1000004 CYCLES            read : instructions executed so far
    1000005 VIDEO_W           read : screen width in pixels   (for code that must not
    1000006 VIDEO_H           read : screen height in pixels   be re-assembled, e.g. an OS
    1000007 MEM_SIZE          read : RAM size in words          loaded from disk)
    1000008 RANDOM            read : next pseudo-random word; write: set the seed
    1000009 TIME              read : whole seconds since the last reset

Booting (Machine.boot): the "ROM" copies disk sector 0 (words 0..242) into RAM at
address 0 and starts it there, if the sector's last word is BOOT_MAGIC.

The resolution is configurable (see validate_resolution); programs should use the
predefined names SCREEN_W / SCREEN_H instead of hard-coded numbers.

Pixel colour: the low 15 trits of the word are three 5-trit channels, each -121..+121
        word = R + 243*G + 59049*B     (BLACK = -7174453, WHITE = +7174453, GRAY = 0)
that is 243 levels per channel (shown as 8-bit 0..255) and 14,348,907 colours.
"""
import bisect
import json
import os
from array import array
from collections import deque
from itertools import compress
import shutil
from time import monotonic
from trisc import LIM, MOD, W, REGS, BusFault, CPU, RamBus, _fast, assemble, wrap

(KEY_PORT, CONSOLE_PORT, DISK_ADDR_PORT, DISK_DATA_PORT, CYCLES_PORT,
 VIDEO_W_PORT, VIDEO_H_PORT, MEM_SIZE_PORT,
 RANDOM_PORT, TIME_PORT) = range(1_000_000, 1_000_010)

from trisc import LIM, W, REGS, BusFault, CPU, RamBus, _fast, assemble, wrap

DEFAULT_RES = (160, 120)
SCREEN_BASE = 100_000
(KEY_PORT, CONSOLE_PORT, DISK_ADDR_PORT, DISK_DATA_PORT, CYCLES_PORT,
 VIDEO_W_PORT, VIDEO_H_PORT, MEM_SIZE_PORT) = range(1_000_000, 1_000_008)

SECTOR_WORDS = 3**5                  # 243 words per disk sector
BOOT_MAGIC = LIM                     # last word of a boot sector: all 18 trits +

MAX_RAM_WORDS = SCREEN_BASE          # RAM must end below VRAM
MAX_PIXELS = KEY_PORT - SCREEN_BASE  # VRAM must end below the first port
MIN_SIDE = 96

def validate_resolution(w, h):
    if w < MIN_SIDE or h < MIN_SIDE:
        raise ValueError(f"resolution {w}x{h}: each side must be at least {MIN_SIDE}")
    if w * h > MAX_PIXELS:
        raise ValueError(f"resolution {w}x{h} has more than {MAX_PIXELS:,} pixels")
# Ternary size units: 1 tryte = 6 trits (a word is 3 trytes),
# 1 KiT (kilotrit) = 3**6 = 729 trits, the power of 3 nearest 1000 (as KiB is 2**10).
TRITS_PER_TRYTE = 6
TRYTES_PER_WORD = W // TRITS_PER_TRYTE
TRITS_PER_KIT = 3**6

def fmt_trits(trits):
    """A size in trits as text: '486 KiT', '2.5 KiT', '54 trits'."""
    kit = trits / TRITS_PER_KIT
    if round(kit, 1) >= 100:
        return f"{kit:,.0f} KiT"
    if trits >= TRITS_PER_KIT:
        return f"{kit:.1f} KiT"
    return f"{trits:,} trits"

# ---------------------------------------------------------------- colours

CHANNEL_MAX = 121                   # each channel is -121..+121 (5 trits)
CHANNEL_LEVELS = 2 * CHANNEL_MAX + 1   # 243
G_STEP, B_STEP = CHANNEL_LEVELS, CHANNEL_LEVELS ** 2

def rgb_word(r, g, b):
    """Channels are -121..+121 each."""
    return r + G_STEP * g + B_STEP * b

BLACK = rgb_word(-CHANNEL_MAX, -CHANNEL_MAX, -CHANNEL_MAX)

# channel level (0..242, i.e. value + 121) -> 8-bit brightness, all 243 distinct
LEVEL_8BIT = bytes((i * 255 + CHANNEL_MAX) // (CHANNEL_LEVELS - 1)
                   for i in range(CHANNEL_LEVELS))

def pixel_rgb(v):
    """A pixel word as 3 bytes (r, g, b), 0..255 each. Only the low 15 trits count."""
    r = (v + CHANNEL_MAX) % CHANNEL_LEVELS
    v = (v - r + CHANNEL_MAX) // CHANNEL_LEVELS
    g = (v + CHANNEL_MAX) % CHANNEL_LEVELS
    v = (v - g + CHANNEL_MAX) // CHANNEL_LEVELS
    b = (v + CHANNEL_MAX) % CHANNEL_LEVELS
    return bytes((LEVEL_8BIT[r], LEVEL_8BIT[g], LEVEL_8BIT[b]))

_M = CHANNEL_MAX
COLOR_CONSTS = {
    "BLACK": BLACK, "WHITE": rgb_word(_M, _M, _M), "GRAY": 0,
    "RED": rgb_word(_M, -_M, -_M), "GREEN": rgb_word(-_M, _M, -_M), "BLUE": rgb_word(-_M, -_M, _M),
    "YELLOW": rgb_word(_M, _M, -_M), "CYAN": rgb_word(-_M, _M, _M), "MAGENTA": rgb_word(_M, -_M, _M),
    "G_STEP": G_STEP, "B_STEP": B_STEP,
}

def device_constants():
    """Names that are the same on every machine: port addresses, screen base, colours.
    Code built once and run on any machine (like an OS on disk) uses only these and
    reads the screen and RAM size from VIDEO_W / VIDEO_H / MEM_SIZE when it starts."""
    c = {"SCREEN": SCREEN_BASE, "KEY": KEY_PORT, "CONSOLE": CONSOLE_PORT,
         "DISK_ADDR": DISK_ADDR_PORT, "DISK_DATA": DISK_DATA_PORT, "CYCLES": CYCLES_PORT,
         "VIDEO_W": VIDEO_W_PORT, "VIDEO_H": VIDEO_H_PORT, "MEM_SIZE": MEM_SIZE_PORT,
         "RANDOM": RANDOM_PORT, "TIME": TIME_PORT}
    c.update(COLOR_CONSTS)
    return c

# ---------------------------------------------------------------- devices

class Screen:
    """pix: one word per pixel, row by row. dirty: 1 byte per row, 1 = changed.
    Both are flat arrays because the C engine writes into them directly."""
    def __init__(self, w=DEFAULT_RES[0], h=DEFAULT_RES[1]):
        self.w, self.h, self.size = w, h, w * h
        self.writes = 0
        self._rgb_cache = {}
        self.clear()

    def clear(self):
        self.pix = array("i", [BLACK]) * self.size
        self.mark_all_dirty()

    def mark_all_dirty(self):
        self.dirty = bytearray(b"\x01") * self.h

    def write(self, index, value):
        self.writes += 1
        if self.pix[index] != value:
            self.pix[index] = value
            self.dirty[index // self.w] = 1

    def rgb_rows(self, y0, y1):
        """Rows y0..y1-1 as raw RGB bytes (3 per pixel), ready for a PPM image."""
        a, b = y0 * self.w, y1 * self.w
        if _fast is not None:
            return _fast.rgb(self.pix, a, b - a, LEVEL_8BIT)
        cache = self._rgb_cache
        out = []
        for v in self.pix[a:b]:
            c = cache.get(v)
            if c is None:
                if len(cache) > 100_000:
                    cache.clear()
                c = cache[v] = pixel_rgb(v)
            out.append(c)
        return b"".join(out)

    def take_dirty_rows(self, limit=None):
        """Return (and forget) up to `limit` changed rows, top first."""
        rows = list(compress(range(self.h), self.dirty))
        if limit is not None:
            rows = rows[:limit]
        for y in rows:
            self.dirty[y] = 0
        return rows


class Console:
    def __init__(self):
        self.chunks = []

    def write_text(self, text):
        self.chunks.append(text)

    def write_char(self, code):
        if code == 10 or 32 <= code < 0x110000:
            self.chunks.append(chr(code))

    def take(self):
        out = "".join(self.chunks)
        self.chunks.clear()
        return out


def _copy_atomic(src, dst):
    """Copy src over dst so that dst is either the old or the new file, never half of one."""
    tmp = dst + ".tmp"
    shutil.copyfile(src, tmp)
    os.replace(tmp, dst)


def _fsync_dir(path):
    """Make the rename itself durable (POSIX only; harmless to skip elsewhere)."""
    if os.name == "nt":
        return
    try:
        fd = os.open(os.path.dirname(os.path.abspath(path)), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


class Storage:
    """A word-addressed disk. Persists to a JSON file on the host."""
    def __init__(self, capacity_words):
        self.capacity = capacity_words
        self.data = {}                 # only non-zero words are kept
        self.addr = 0
        self.reads = self.writes = 0
        self.dirty = False             # changed since it was loaded or saved

    def _check(self):
        if not 0 <= self.addr < self.capacity:
            raise BusFault(f"disk pointer {self.addr} outside 0..{self.capacity - 1}")

    def read_next(self):
        self._check()
        self.reads += 1
        v = self.data.get(self.addr, 0)
        self.addr += 1
        return v

    def write_next(self, value):
        self._check()
        self.writes += 1
        self.dirty = True
        if value:
            self.data[self.addr] = value
        else:
            self.data.pop(self.addr, None)
        self.addr += 1

    def format(self):
        self.data.clear()
        self.addr = 0
        self.dirty = True

    def save(self, path):
        """Write the disk so that `path` is always a complete file: write a temp
        file, fsync it, keep the previous version as path + '.bak', then rename."""
        tmp = path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump({"capacity": self.capacity,
                           "data": {str(k): v for k, v in self.data.items()}}, f)
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(path):
                _copy_atomic(path, path + ".bak")
            os.replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        _fsync_dir(path)
        self.dirty = False

    @staticmethod
    def _read(path):
        with open(path) as f:
            blob = json.load(f)
        return {int(k): v for k, v in blob["data"].items()}

    def load(self, path):
        """Read the disk. If the file is corrupt (not merely missing) and a .bak
        exists, use that and put it back in place."""
        try:
            words = self._read(path)
        except (ValueError, KeyError, TypeError, AttributeError):
            bak = path + ".bak"
            if not os.path.exists(bak):
                raise
            words = self._read(bak)
            _copy_atomic(bak, path)
        self.data = {k: v for k, v in words.items() if k < self.capacity}
        self.dirty = False


_M64 = (1 << 64) - 1

class Random:
    """The RANDOM port: xorshift64. Writing a word to the port seeds it, so a
    run can be repeated exactly. Reset reseeds with DEFAULT_SEED."""
    DEFAULT_SEED = 0

    def __init__(self):
        self.seed(self.DEFAULT_SEED)

    def seed(self, value):
        z = (value + 0x9E3779B97F4A7C15) & _M64          # splitmix64 scramble,
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & _M64  # so nearby seeds
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & _M64  # give unrelated streams
        z ^= z >> 31
        self.state = z or 0x9E3779B97F4A7C15             # xorshift must not be 0

    def next(self):
        x = self.state
        x ^= (x << 13) & _M64
        x ^= x >> 7
        x ^= (x << 17) & _M64
        self.state = x
        return x % MOD - LIM                             # uniform over -LIM..+LIM

# ---------------------------------------------------------------- bus

class Bus(RamBus):
    """RAM and the screen are handled inside the CPU loop (see trisc.RamBus);
    every other address arrives here."""
    screen_base = SCREEN_BASE
    key_port, cycles_port = KEY_PORT, CYCLES_PORT

    def __init__(self, ram_words, screen, disk, console, keys, cycles_fn, clock_fn=None):
        super().__init__(ram_words)
        self.disk, self.console = disk, console
        self.attach_screen(screen)
        self.keys, self.cycles_fn = keys, cycles_fn
        self.clock_fn = clock_fn or (lambda: 0)
        self.rng = Random()
        self.mmio_ops = 0

    def attach_screen(self, screen):
        self.screen, self.vram_size = screen, screen.size

    def read_io(self, addr):
        if addr == KEY_PORT:
            self.mmio_ops += 1
            return wrap(self.keys.popleft() if self.keys else 0)
        if addr == DISK_DATA_PORT:
            self.mmio_ops += 1
            return wrap(self.disk.read_next())
        if addr == DISK_ADDR_PORT:
            self.mmio_ops += 1
            return wrap(self.disk.addr)
        if addr == CYCLES_PORT:
            self.mmio_ops += 1
            return wrap(self.cycles_fn())
        if addr == VIDEO_W_PORT:
            self.mmio_ops += 1
            return self.screen.w
        if addr == VIDEO_H_PORT:
            self.mmio_ops += 1
            return self.screen.h
        if addr == MEM_SIZE_PORT:
            self.mmio_ops += 1
            return self.ram_words
        if addr == RANDOM_PORT:
            self.mmio_ops += 1
            return self.rng.next()
        if addr == TIME_PORT:
            self.mmio_ops += 1
            return wrap(self.clock_fn())
        raise BusFault(f"read from unmapped address {addr}")

    def write_io(self, addr, value):
        if addr == CONSOLE_PORT:
            self.mmio_ops += 1
            self.console.write_char(value)
        elif addr == DISK_DATA_PORT:
            self.mmio_ops += 1
            self.disk.write_next(value)
        elif addr == DISK_ADDR_PORT:
            self.mmio_ops += 1
            self.disk.addr = value
        elif addr == RANDOM_PORT:
            self.mmio_ops += 1
            self.rng.seed(value)
        else:
            raise BusFault(f"write to unmapped or read-only address {addr}")


# ---------------------------------------------------------------- machine

class Machine:
    def __init__(self, ram_words=3**9, disk_words=3**10, disk_path="disk.tdsk",
                 resolution=DEFAULT_RES):
        if not 64 <= ram_words <= MAX_RAM_WORDS:
            raise ValueError(f"RAM must be 64..{MAX_RAM_WORDS} words")
        validate_resolution(*resolution)
        self.ram_words, self.disk_path = ram_words, disk_path
        self.screen, self.console = Screen(*resolution), Console()
        self.disk, self.keys = Storage(disk_words), deque(maxlen=64)
        self._t0 = monotonic()
        self.bus = Bus(ram_words, self.screen, self.disk, self.console, self.keys,
                       lambda: self.cpu.cycles,
                       lambda: int(monotonic() - self._t0))
        self.cpu = CPU(self.bus, on_print=lambda n: self.console.write_text(f"{n}\n"))
        self.program, self.fault, self.source = [], None, None
        self.booted = False            # True: Reset boots from the disk again
        self.symbols = {}              # label -> address, for the debugger
        self._sym_addrs, self._sym_names = [], []
        self.breakpoints = set()
        self._disk_mtime = None
        self.reload_disk_if_changed()

    def reload_disk_if_changed(self):
        """Read the disk file again if it changed on the host since it was read
        (e.g. mkdisk.py was run), unless a program has changed the disk since."""
        try:
            mtime = os.path.getmtime(self.disk_path)
        except OSError:
            return False
        if mtime == self._disk_mtime or self.disk.dirty:
            return False
        try:
            self.disk.load(self.disk_path)
        except (OSError, ValueError, KeyError):
            return False               # unreadable disk image: keep what we have
        self._disk_mtime = mtime
        return True

    # ---- program loading
    def constants(self):
        """Names every program can use: device_constants() plus the screen size and
        RAM size of this machine, which are fixed into the program when assembled."""
        scr = self.screen
        c = device_constants()
        c.update({"SCREEN_W": scr.w, "SCREEN_H": scr.h, "SCREEN_SIZE": scr.size,
                  "SCREEN_CX": scr.w // 2, "SCREEN_CY": scr.h // 2,
                  "RAM_WORDS": self.ram_words})
        return c

    def load(self, source):
        """Assemble and load. Raises SyntaxError (with line number) on bad source."""
        symbols = {}
        words = assemble(source, self.constants(), symbols)
        if len(words) > self.ram_words:
            raise ValueError(f"program ({len(words)} words) does not fit in RAM")
        self.program, self.source, self.booted = words, source, False
        self.set_symbols(symbols)
        self.reset()

    def _boot_sector(self):
        words = [self.disk.data.get(i, 0) for i in range(SECTOR_WORDS)]
        if words[-1] != BOOT_MAGIC:
            raise ValueError("the disk is not bootable (no boot signature in sector 0); "
                             "build one with mkdisk.py")
        return words

    def boot(self):
        """Power on and boot from the disk, like a PC BIOS: sector 0 is copied to
        address 0 and run. Reset boots again. Symbols come from the disk's .sym file.
        A disk file rebuilt on the host since it was read is read again first."""
        self.reload_disk_if_changed()
        self.program = self._boot_sector()
        self.source, self.booted = None, True
        sym_path = os.path.splitext(self.disk_path)[0] + ".sym"
        try:
            with open(sym_path) as f:
                self.set_symbols(json.load(f))
        except (OSError, ValueError):
            self.set_symbols({})
        self.reset()

    # ---- debugging
    def set_symbols(self, symbols):
        self.symbols = dict(symbols)
        pairs = sorted((a, n) for n, a in self.symbols.items())
        self._sym_addrs = [a for a, _ in pairs]
        self._sym_names = [n for _, n in pairs]

    def where(self, addr):
        """'label' or 'label+3' for the nearest label at or below addr, else ''."""
        i = bisect.bisect_right(self._sym_addrs, addr) - 1
        if i < 0:
            return ""
        off = addr - self._sym_addrs[i]
        return self._sym_names[i] + (f"+{off}" if off else "")

    def resolve(self, text):
        """An address from a number or a label name. Raises ValueError."""
        text = text.strip()
        if text in self.symbols:
            return self.symbols[text]
        try:
            return int(text)
        except ValueError:
            raise ValueError(f"'{text}' is neither a number nor a known label")

    def set_breakpoint(self, addr, on=True):
        if not 0 <= addr < self.ram_words:
            raise ValueError(f"address {addr} is outside RAM")
        (self.breakpoints.add if on else self.breakpoints.discard)(addr)
        self._sync_breaks()

    def clear_breakpoints(self):
        self.breakpoints.clear()
        self._sync_breaks()

    def _sync_breaks(self):
        if not self.breakpoints:
            self.bus.breaks = None
            return
        b = bytearray(self.ram_words)
        for a in self.breakpoints:
            b[a] = 1
        self.bus.breaks = b

    def resume(self):
        """Let the next run pass a breakpoint at the current pc."""
        self.cpu.skip_break = True

    def set_resolution(self, w, h):
        """Swap the screen for one of another size. The program (if any) is
        re-assembled, because SCREEN_W / SCREEN_H are baked into the code."""
        validate_resolution(w, h)
        self.screen = Screen(w, h)
        self.bus.attach_screen(self.screen)
        try:
            if self.source is not None:
                self.load(self.source)
                return
        except (SyntaxError, ValueError):
            self.reset()
            raise
        self.reset()

    def reset(self):
        """Power-cycle: RAM, registers and screen are cleared; the disk is kept.
        A booted machine boots from the disk again."""
        if self.booted:
            self.reload_disk_if_changed()
            try:
                self.program = self._boot_sector()
            except ValueError as e:
                self.program = []
                self.fault = str(e)
        self.bus.clear_ram(self.program)
        self.bus.mmio_ops = 0
        self._t0 = monotonic()
        self.bus.rng.seed(Random.DEFAULT_SEED)
        self.screen.clear()
        self.screen.writes = 0
        self.keys.clear()
        self.disk.addr = 0
        self.disk.reads = self.disk.writes = 0
        self.cpu.reset(sp=self.ram_words)
        if not (self.booted and not self.program):
            self.fault = None

    # ---- execution
    @property
    def state(self):
        if self.fault:
            return "FAULT"
        if not self.program:
            return "NO PROGRAM"
        return "HALTED" if self.cpu.halted else "READY"

    @property
    def stopped(self):
        return bool(self.fault) or self.cpu.halted or not self.program

    def step(self):
        self.resume()
        return self.run_cycles(1, float("inf"))

    def run_cycles(self, n, deadline):
        """Execute up to n instructions, stopping early at `deadline` (perf_counter time)."""
        cpu = self.cpu
        start = cpu.cycles
        try:
            cpu.run_cycles(n, deadline)
        except (BusFault, RuntimeError) as e:
            self.fault = f"{e} (pc={cpu.pc})"
        return cpu.cycles - start

    def push_key(self, code):
        self.keys.append(code)

    # ---- statistics helpers
    def ram_used(self):
        return self.bus.touched.count(1)

    def stack_depth(self):
        sp = self.cpu.regs[REGS["sp"]]
        return max(0, self.ram_words - sp) if 0 <= sp <= self.ram_words else 0

    def size_text(self, words):
        """`words` words as '19,683 words = 59,049 trytes (486 KiT)'."""
        return (f"{words:,} words = {words * TRYTES_PER_WORD:,} trytes "
                f"({fmt_trits(words * W)})")

    def save_disk(self):
        """Write the disk to its file (and remember that file version as ours)."""
        self.disk.save(self.disk_path)
        try:
            self._disk_mtime = os.path.getmtime(self.disk_path)
        except OSError:
            pass
