"""trisc: a RISC-style instruction set for a balanced-ternary machine.

RISC principles used here
  * fixed-length instructions     : every instruction is exactly one 18-trit word
  * few, regular formats          : same field positions in every format
  * load/store architecture       : only LD and ST touch memory
  * 3-operand register ALU ops    : add rd, rs1, rs2
  * many registers, one hardwired : 27 registers, x0 ("zero") always reads 0
  * small core, rich pseudo-ops   : li, mv, j, call, ret ... expand to core ops

Trit values are -1, 0, +1. Lists are little-endian (index 0 = least significant).
"""
import re

W = 18  # trits per word; range is +-193,710,244

# --------------------------------------------------------------------------
# Trit arithmetic (all digit by digit; Python ints only at the edges)
# --------------------------------------------------------------------------

def from_int(n, width=W):
    out = []
    for _ in range(width):
        r = n % 3
        if r == 2:
            r = -1
        out.append(r)
        n = (n - r) // 3
    return out

def to_int(t):
    return sum(x * 3**i for i, x in enumerate(t))

def add(a, b):
    out, carry = [], 0
    for x, y in zip(a, b):
        s = x + y + carry
        carry = 0
        if s > 1:
            s -= 3; carry = 1
        elif s < -1:
            s += 3; carry = -1
        out.append(s)
    return out

def neg(a):           return [-t for t in a]        # also serves as trit-wise NOT
def sub(a, b):        return add(a, neg(b))
def tand(a, b):       return [min(x, y) for x, y in zip(a, b)]
def tor(a, b):        return [max(x, y) for x, y in zip(a, b)]

def shl(a, n):
    """Multiply by 3**n (negative n shifts the other way)."""
    if n < 0:
        return shr(a, -n)
    if n >= len(a):
        return [0] * len(a)
    return [0] * n + a[:len(a) - n]

def shr(a, n):
    """Divide by 3**n. Dropping low trits ROUNDS TO NEAREST and keeps the sign."""
    if n < 0:
        return shl(a, -n)
    if n >= len(a):
        return [0] * len(a)
    return a[n:] + [0] * n

def mul(a, b):
    result = [0] * len(a)
    for i, t in enumerate(b):
        if t == 1:
            result = add(result, shl(a, i))
        elif t == -1:
            result = sub(result, shl(a, i))
    return result

def compare(a, b):
    """Three-way compare WITHOUT subtracting: the first differing trit from the
    top decides. (Balanced ternary is ordered lexicographically.) Returns -1/0/+1."""
    for x, y in zip(reversed(a), reversed(b)):
        if x != y:
            return 1 if x > y else -1
    return 0

# --------------------------------------------------------------------------
# Instruction set definition
# --------------------------------------------------------------------------

def signed(i):
    """0, +1, -1, +2, -2, ... so index 0 encodes as all-zero trits."""
    return 0 if i == 0 else ((i + 1) // 2) * (1 if i % 2 else -1)

# 27 registers. A 3-trit field holds -13..+13 = 27 values.
REG_NAMES = (["zero", "ra", "sp"] + [f"a{i}" for i in range(6)]
             + [f"t{i}" for i in range(7)] + [f"s{i}" for i in range(11)])
REGS = {n: i for i, n in enumerate(REG_NAMES)}
REGS.update({f"x{i}": i for i in range(27)})
REG_BY_VAL = {signed(i): i for i in range(27)}

# Core opcodes (3-trit field).
OPNAMES = ["SYS", "OP", "ADDI", "LUI", "SHLI", "SHRI", "LD", "ST",
           "BR", "BRN", "JAL", "JALR"]
OPV = {n: signed(i) for i, n in enumerate(OPNAMES)}
OP_BY_VAL = {v: n for n, v in OPV.items()}

# Register-register ALU operations, selected by the 3-trit funct field.
FUNCT = ["add", "sub", "mul", "cmp", "tand", "tor", "shl", "shr"]
FUNC_V = {n: signed(i) for i, n in enumerate(FUNCT)}
FUNC_BY_VAL = {v: n for n, v in FUNC_V.items()}

# Branches test the 3-way compare result against a TRIT 'cond'.
#   BR : branch if compare(rs1, rs2) == cond      BRN: branch if != cond
BR_TABLE = {"beq": ("BR", 0), "blt": ("BR", -1), "bgt": ("BR", 1),
            "bne": ("BRN", 0), "bge": ("BRN", -1), "ble": ("BRN", 1)}
BR_NAME = {v: k for k, v in BR_TABLE.items()}
ZERO_BRANCH = {"beqz": "beq", "bnez": "bne", "bltz": "blt",
               "bgez": "bge", "bgtz": "bgt", "blez": "ble"}

SYS_HALT, SYS_PRINT, SYS_WAIT = 0, 1, 2

# --------------------------------------------------------------------------
# Encoding.  Every instruction = 18 trits; fields always start at the same place.
#
#   trits  0-2   3-5   6-8    9-11    12-14    15-17
#   R      op    rd    rs1    rs2     funct    (0)
#   I      op    rd    rs1    imm (9 trits: 9-17)         addi, ld, jalr, sys ...
#   S      op    rs2   rs1    imm (9 trits: 9-17)         st
#   B      op    rs1   rs2    cond(9) offset (8 trits: 10-17)
#   J      op    rd    offset (12 trits: 6-17)            jal
# --------------------------------------------------------------------------

def _lim(trits):
    return (3**trits - 1) // 2

def _check(n, trits, what):
    if abs(n) > _lim(trits):
        raise ValueError(f"{what} {n} does not fit in {trits} trits (+-{_lim(trits)})")

def _rf(r):
    return from_int(signed(r), 3)

def enc_r(funct, rd, rs1, rs2):
    return from_int(OPV["OP"], 3) + _rf(rd) + _rf(rs1) + _rf(rs2) + from_int(FUNC_V[funct], 3) + [0, 0, 0]

def enc_i(op, a, b, imm):
    _check(imm, 9, "immediate")
    return from_int(OPV[op], 3) + _rf(a) + _rf(b) + from_int(imm, 9)

def enc_b(op, rs1, rs2, cond, off):
    _check(off, 8, "branch offset")
    return from_int(OPV[op], 3) + _rf(rs1) + _rf(rs2) + [cond] + from_int(off, 8)

def enc_j(rd, off):
    _check(off, 12, "jump offset")
    return from_int(OPV["JAL"], 3) + _rf(rd) + from_int(off, 12)

ZERO_WORD = [0] * W

class BusFault(Exception):
    """Raised when the CPU touches an address nothing is mapped to."""

def decode(w):
    opv = to_int(w[0:3])
    if opv not in OP_BY_VAL:
        raise RuntimeError(f"illegal opcode {opv}")
    imm = to_int(w[9:18])
    return dict(op=OP_BY_VAL[opv],
                a=REG_BY_VAL[to_int(w[3:6])], b=REG_BY_VAL[to_int(w[6:9])],
                c=REG_BY_VAL[to_int(w[9:12])], funct=to_int(w[12:15]),
                fname=FUNC_BY_VAL.get(to_int(w[12:15])),
                imm=imm, immw=from_int(imm), luiw=[0] * 9 + w[9:18],
                cond=w[9], boff=to_int(w[10:18]), joff=to_int(w[6:18]))

def disasm(w):
    d, n = decode(w), REG_NAMES
    op, a, b = d["op"], d["a"], d["b"]
    if op == "SYS":
        return {SYS_HALT: "halt", SYS_PRINT: f"print {n[b]}", SYS_WAIT: "wait"}.get(
            d["imm"], f"sys {d['imm']}")
    if op == "OP":      return f"{d['fname'] or '???'} {n[a]}, {n[b]}, {n[d['c']]}"
    if op == "ADDI":    return f"addi {n[a]}, {n[b]}, {d['imm']}"
    if op == "LUI":     return f"lui {n[a]}, {d['imm']}"
    if op == "SHLI":    return f"shli {n[a]}, {n[b]}, {d['imm']}"
    if op == "SHRI":    return f"shri {n[a]}, {n[b]}, {d['imm']}"
    if op == "LD":      return f"ld {n[a]}, {d['imm']}({n[b]})"
    if op == "ST":      return f"st {n[a]}, {d['imm']}({n[b]})"
    if op in ("BR", "BRN"):
        return f"{BR_NAME[(op, d['cond'])]} {n[a]}, {n[b]}, {d['boff']:+d}"
    if op == "JAL":     return f"jal {n[a]}, {d['joff']:+d}"
    if op == "JALR":    return f"jalr {n[a]}, {n[b]}, {d['imm']}"

def trits_str(t):
    return "".join("+" if x == 1 else "-" if x == -1 else "0" for x in reversed(t))

def fields_str(w):
    """Show fields in storage order, each written MSB-first."""
    return " ".join(trits_str(w[i:i + 3]) for i in range(0, 18, 3))

# --------------------------------------------------------------------------
# Assembler: pseudo-instruction expansion, two passes
# --------------------------------------------------------------------------

def expand(m, a, labels):
    """Pseudo-instructions -> core instructions. The COUNT of core instructions
    never depends on label values, so pass 1 can use labels=None."""
    if m == "nop":  return [("addi", ["zero", "zero", "0"])]
    if m == "mv":   return [("addi", [a[0], a[1], "0"])]
    if m == "neg":  return [("sub", [a[0], "zero", a[1]])]
    if m == "j":    return [("jal", ["zero", a[0]])]
    if m == "call": return [("jal", ["ra", a[0]])]
    if m == "ret":  return [("jalr", ["zero", "ra", "0"])]
    if m in ZERO_BRANCH:
        return [(ZERO_BRANCH[m], [a[0], "zero", a[1]])]
    if m == "li":
        if len(a) != 2:
            raise IndexError
        rd, x = a
        try:
            n, literal = int(x), True
        except ValueError:
            literal = False
            if labels is None:                 # pass 1: only the SIZE matters
                n = 0
            elif x in labels:
                n = labels[x]
            else:
                raise ValueError(f"undefined label or constant '{x}'")
        if literal and abs(n) > _lim(W):
            raise ValueError(f"value {n} does not fit in a word (+-{_lim(W)})")
        if literal and abs(n) <= _lim(9):
            return [("addi", [rd, "zero", str(n)])]
        lo = to_int(from_int(n, 9))        # low 9 trits, already signed
        hi = (n - lo) // 3**9              # the remaining upper trits - no fix-up
        return [("lui", [rd, str(hi)]), ("addi", [rd, rd, str(lo)])]
    return [(m, a)]

def _reg(tok):
    if tok not in REGS:
        raise ValueError(f"unknown register '{tok}'")
    return REGS[tok]

def _memop(tok, labels):
    """'off(reg)' where off is a number, a label, or empty (0)."""
    m = re.fullmatch(r"(-?\w*)\((\w+)\)", tok)
    if not m:
        raise ValueError(f"bad memory operand '{tok}', expected imm(reg)")
    off = m.group(1)
    if not off:
        return 0, _reg(m.group(2))
    try:
        return int(off), _reg(m.group(2))
    except ValueError:
        pass
    if off not in labels:
        raise ValueError(f"undefined label '{off}' in memory operand")
    return labels[off], _reg(m.group(2))

def encode_core(m, a, pc, labels):
    def target(tok):  # relative to the NEXT instruction
        if tok in labels:
            return labels[tok] - (pc + 1)
        try:
            return int(tok)
        except ValueError:
            raise ValueError(f"undefined label '{tok}'")
    if m in FUNCT:  return enc_r(m, _reg(a[0]), _reg(a[1]), _reg(a[2]))
    if m == "addi": return enc_i("ADDI", _reg(a[0]), _reg(a[1]), int(a[2]))
    if m == "shli": return enc_i("SHLI", _reg(a[0]), _reg(a[1]), int(a[2]))
    if m == "shri": return enc_i("SHRI", _reg(a[0]), _reg(a[1]), int(a[2]))
    if m == "lui":  return enc_i("LUI", _reg(a[0]), 0, int(a[1]))
    if m == "ld":
        imm, base = _memop(a[1], labels); return enc_i("LD", _reg(a[0]), base, imm)
    if m == "st":
        imm, base = _memop(a[1], labels); return enc_i("ST", _reg(a[0]), base, imm)
    if m in BR_TABLE:
        op, cond = BR_TABLE[m]
        return enc_b(op, _reg(a[0]), _reg(a[1]), cond, target(a[2]))
    if m == "jal":  return enc_j(_reg(a[0]), target(a[1]))
    if m == "jalr": return enc_i("JALR", _reg(a[0]), _reg(a[1]), int(a[2]))
    if m == "halt": return enc_i("SYS", 0, 0, SYS_HALT)
    if m == "wait": return enc_i("SYS", 0, 0, SYS_WAIT)
    if m == "print": return enc_i("SYS", 0, _reg(a[0]), SYS_PRINT)
    raise ValueError(f"unknown instruction '{m}'")

def pack_text(text):
    """Characters 3 to a word, one per 6-trit tryte (lowest first), ending with
    at least one 0 tryte: len(text) // 3 + 1 words."""
    for ch in text:
        if not 0 < ord(ch) <= 364:
            raise ValueError(f"character {ch!r} does not fit in a tryte")
    return [sum(ord(c) * 729**j for j, c in enumerate(text[i:i + 3]))
            for i in range(0, len(text) + 1, 3)]

def _why(e):
    return "wrong number of operands" if isinstance(e, IndexError) else str(e)

def assemble(source, consts=None, symbols=None):
    """Two-pass assembler.
    consts : dict of predefined names (e.g. device addresses) usable as numbers.
    symbols: if a dict is given, it receives every label and its address.
    Directives: .equ NAME, value   .word values or labels, comma-separated
                .string "text"  (one character per word, then a 0 word)
                .tstring "text" (3 characters per word, one per tryte, lowest
                                 first; ends at the first 0 tryte)
                .org address   (continue at that address; the gap is zero words)
                .space count   (that many zero words)
    """
    consts = dict(consts or {})

    def subst(text):
        if not consts:
            return text
        names = sorted(consts, key=len, reverse=True)
        pattern = r"\b(" + "|".join(map(re.escape, names)) + r")\b"
        text = re.sub(pattern, lambda m: str(consts[m.group(1)]), text)
        return re.sub(r"(?<![\w-])--(?=\d)", "", text)    # -NAME with NAME < 0

    items, labels, addr = [], {}, 0

    def define(label, lineno):
        if label in labels:
            raise SyntaxError(f"line {lineno}: label '{label}' defined twice")
        labels[label] = addr

    for lineno, raw in enumerate(source.splitlines(), 1):
        # .string / .tstring are handled first so the text may contain ; or #
        sm = re.match(r'\s*((?:\w+:\s*)*)\.(t?string)\s+"([^"]*)"', raw, re.I)
        if sm:
            for lab in re.findall(r"(\w+):", sm.group(1)):
                define(lab, lineno)
            kind = "." + sm.group(2).lower()
            text = sm.group(3).replace("\\n", "\n")
            items.append((lineno, kind, [text], addr))
            addr += len(text) + 1 if kind == ".string" else len(text) // 3 + 1
            continue
        line = re.split(r"[;#]", raw)[0].strip()
        while True:
            m = re.match(r"(\w+):\s*(.*)", line)
            if not m:
                break
            define(m.group(1), lineno)
            line = m.group(2)
        if not line:
            continue
        parts = line.split(None, 1)
        mnem = parts[0].lower()
        rest = parts[1] if len(parts) > 1 else ""
        try:
            if mnem == ".equ":
                name, value = [x.strip() for x in rest.split(",")]
                consts[name] = int(subst(value))
                continue
            if mnem == ".space":
                count = int(subst(rest).strip())
                if count < 0:
                    raise ValueError(".space needs a count of 0 or more")
                items.append((lineno, ".org", [count], addr))
                addr += count
                continue
            if mnem == ".org":
                target = int(subst(rest).strip())
                if target < addr:
                    raise ValueError(f".org {target} is below the current address {addr}")
                items.append((lineno, ".org", [target - addr], addr))
                addr = target
                continue
            args = [x.strip() for x in subst(rest).split(",")] if rest else []
            if mnem == ".word" and not args:
                raise IndexError
            size = len(args) if mnem == ".word" else len(expand(mnem, args, None))
        except Exception as e:
            raise SyntaxError(f"line {lineno}: {_why(e)}")
        items.append((lineno, mnem, args, addr))
        addr += size

    program = []
    for lineno, mnem, args, addr in items:
        try:
            if mnem == ".org":
                program.extend(from_int(0) for _ in range(args[0]))
            elif mnem == ".string":
                program.extend(from_int(ord(ch)) for ch in args[0])
                program.append(from_int(0))
            elif mnem == ".tstring":
                program.extend(from_int(w) for w in pack_text(args[0]))
            elif mnem == ".word":
                for arg in args:
                    try:
                        value = int(arg)
                    except ValueError:
                        if arg not in labels:
                            raise ValueError(f"undefined label or constant '{arg}'")
                        value = labels[arg]
                    if abs(value) > _lim(W):
                        raise ValueError(f"value {value} does not fit in a word (+-{_lim(W)})")
                    program.append(from_int(value))
            else:
                for i, (m, a) in enumerate(expand(mnem, args, labels)):
                    program.append(encode_core(m, a, addr + i, labels))
        except Exception as e:
            raise SyntaxError(f"line {lineno}: {_why(e)}")
    if symbols is not None:
        symbols.update(labels)
    return program

# --------------------------------------------------------------------------
# The machine
#
# Inside the CPU a word is kept as a plain Python int that always lies in
# -LIM..+LIM: exactly the numbers an 18-trit word can hold. Wrapping an int
# into that range gives the same result as keeping its lowest 18 trits, so
# add/sub/mul/compare/shift give bit-for-bit (trit-for-trit) the same answers
# as the trit-list functions above, only much faster.
#
# If the compiled helper _trisc_fast is present (see build.py), the inner loop
# runs in C; otherwise the pure-Python loop below is used. Both behave alike.
# --------------------------------------------------------------------------

from array import array
from time import perf_counter

MOD = 3**W                 # 387,420,489 distinct words
LIM = (MOD - 1) // 2       # 193,710,244 = largest word
_P3 = [3**i for i in range(W + 1)]

def wrap(n):
    """Keep the lowest 18 balanced trits of n (what storing n in a word does)."""
    return (n + LIM) % MOD - LIM

def shift(x, n):
    """Multiply x by 3**n (n > 0) or drop -n low trits, rounding (n < 0)."""
    if n == 0:
        return x
    if n >= W or n <= -W:
        return 0
    if n > 0:
        return wrap(x * _P3[n])
    p = _P3[-n]
    r = x % p
    if r > p // 2:
        r -= p
    return (x - r) // p

def tritwise(x, y, f):
    return to_int([f(a, b) for a, b in zip(from_int(x), from_int(y))])

(OP_SYS, OP_OP, OP_ADDI, OP_LUI, OP_SHLI, OP_SHRI, OP_LD, OP_ST,
 OP_BR, OP_BRN, OP_JAL, OP_JALR) = range(len(OPNAMES))
F_ADD, F_SUB, F_MUL, F_CMP, F_TAND, F_TOR, F_SHL, F_SHR = range(len(FUNCT))

def decode_fast(value):
    """Decode an instruction given as an int, for the CPU loop:
    (op, a, b, c, funct_index or -1, funct, imm, cond, boff, joff)."""
    d = decode(from_int(value))
    fname = d["fname"]
    return (OPNAMES.index(d["op"]), d["a"], d["b"], d["c"],
            FUNCT.index(fname) if fname in FUNCT else -1, d["funct"],
            d["imm"], d["cond"], d["boff"], d["joff"])

try:
    import _trisc_fast as _fast
    if getattr(_fast, "VERSION", None) != 5:
        raise ImportError("stale _trisc_fast build, run build.py again")
    _fast.setup(BusFault, perf_counter)
except ImportError:
    _fast = None

ENGINE = "C (_trisc_fast)" if _fast else "Python"


class RamBus:
    """RAM plus an optional screen; any other address goes to read_io/write_io.

    Shared with the C engine, so the layout is fixed:
      ram      array('i')   one word per address
      touched  bytearray    1 where something was ever stored (for "words in use")
      pycache  list         decoded instructions for the Python engine
      ccache   bytearray    decoded instructions for the C engine
    A RAM write by one engine marks the other engine's cache as stale."""
    screen, screen_base, vram_size = None, 0, 0
    breaks = None          # bytearray(ram_words), 1 = stop before this address; or None

    def __init__(self, ram_words, program=()):
        self.ram_words = ram_words
        self.clear_ram(program)

    def clear_ram(self, program=()):
        n = self.ram_words
        self.ram = array("i", bytes(4 * n))
        self.touched = bytearray(n)
        for i, word in enumerate(program):
            self.ram[i] = to_int(word) if isinstance(word, list) else word
            self.touched[i] = 1
        self.pycache = [None] * n
        self.ccache = bytearray(_fast.DEC_SIZE * n) if _fast else None
        self.pycache_stale = self.ccache_stale = False
        self.ram_reads = self.ram_writes = 0

    def word_at(self, addr):
        """The word at a RAM address as a trit list (for disasm)."""
        return from_int(self.ram[addr])

    def read_io(self, addr):
        raise BusFault(f"read from unmapped address {addr}")

    def write_io(self, addr, value):
        raise BusFault(f"write to unmapped or read-only address {addr}")


class DictBus(RamBus):
    """RAM, with every other address an unbounded sparse store (used by TriscVM)."""
    def __init__(self, program=(), ram_words=3**10):
        super().__init__(max(ram_words, len(program)), program)
        self.io = {}

    def read_io(self, addr):
        return self.io.get(addr, 0)

    def write_io(self, addr, value):
        self.io[addr] = value


class CPU:
    """The processor. Registers are ints in self.regs; memory is the bus."""
    STAT_KEYS = ("alu", "alui", "load", "store", "branch", "taken", "jump", "sys", "mul")

    def __init__(self, bus, on_print=None, trace=False):
        self.bus, self.trace = bus, trace
        self.on_print = on_print or (lambda n: print(n))
        self.reset()

    def reset(self, sp=0):
        self.regs = array("q", bytes(8 * 27))
        self.counts = array("q", bytes(8 * len(self.STAT_KEYS)))
        self.pc, self.halted, self.cycles = 0, False, 0
        self.hit_break = self.waiting = self.skip_break = False
        if sp:
            self.regs[REGS["sp"]] = wrap(sp)

    @property
    def R(self):
        """Registers as trit lists (a snapshot, for display and old code)."""
        return [from_int(v) for v in self.regs]

    @property
    def stats(self):
        return dict(zip(self.STAT_KEYS, self.counts))

    def step(self):
        self.run_cycles(1)

    def run(self, max_steps=1_000_000):
        return self.run_cycles(max_steps)

    def run_cycles(self, n, deadline=float("inf")):
        """Execute up to n instructions (fewer if halted or past `deadline`,
        in perf_counter time). Returns how many ran. Faults raise BusFault or
        RuntimeError with pc left on the faulting instruction.

        Breakpoints (bus.breaks): stops BEFORE an address marked there and sets
        hit_break, unless skip_break is set, which lets the first one pass (to resume).
        wait with an empty keyboard queue idles: the rest of the n cycles pass at
        once, pc stays on the wait, and waiting is set."""
        if _fast is not None and not self.trace:
            return _fast.run(self, self.bus, n, deadline)
        return self._run_py(n, deadline)

    def _trace(self, pc, d, R):
        live = {REG_NAMES[i]: v for i, v in enumerate(R) if v}
        text = f"{OPNAMES[d[0]].lower()} a={REG_NAMES[d[1]]} b={REG_NAMES[d[2]]} imm={d[6]}"
        print(f"{pc:4d}  {text:26s} {live}")

    def _run_py(self, n, deadline):
        bus = self.bus
        if bus.pycache_stale:
            bus.pycache = [None] * bus.ram_words
            bus.pycache_stale = False
        cache, ram, touched, ram_words = bus.pycache, bus.ram, bus.touched, bus.ram_words
        screen, vbase, vsize = bus.screen, bus.screen_base, bus.vram_size
        R, cnt = list(self.regs), list(self.counts)
        pc, cycles, halted, trace = self.pc, self.cycles, self.halted, self.trace
        breaks, skip, keys = bus.breaks, self.skip_break, getattr(bus, "keys", None)
        hit = waiting = False
        check_time = deadline != float("inf")
        done = reads = writes = 0
        wrote = False
        try:
            while done < n and not halted:
                if not 0 <= pc < ram_words:
                    raise BusFault(f"instruction fetch from unmapped address {pc}")
                if breaks is not None and breaks[pc]:
                    if skip:
                        skip = False
                    else:
                        hit = True
                        break
                d = cache[pc]
                if d is None:
                    d = cache[pc] = decode_fast(ram[pc])
                op, a, b, c, f, funct, imm, cond, boff, joff = d
                if trace:
                    self._trace(pc, d, R)
                npc = pc + 1

                if op == OP_ADDI:
                    cnt[1] += 1
                    if a:
                        v = R[b] + imm
                        if v > LIM:
                            v -= MOD
                        elif v < -LIM:
                            v += MOD
                        R[a] = v
                elif op == OP_BR or op == OP_BRN:
                    cnt[4] += 1
                    x, y = R[a], R[b]
                    if (((x > y) - (x < y)) == cond) == (op == OP_BR):
                        cnt[5] += 1
                        npc += boff
                elif op == OP_OP:
                    if f < 0:
                        raise RuntimeError(f"illegal ALU function {funct}")
                    cnt[0] += 1
                    x, y = R[b], R[c]
                    if f == F_ADD:
                        v = x + y
                        if v > LIM:
                            v -= MOD
                        elif v < -LIM:
                            v += MOD
                    elif f == F_SUB:
                        v = x - y
                        if v > LIM:
                            v -= MOD
                        elif v < -LIM:
                            v += MOD
                    elif f == F_MUL:
                        cnt[8] += 1
                        v = wrap(x * y)
                    elif f == F_CMP:
                        v = (x > y) - (x < y)
                    elif f == F_SHL:
                        v = shift(x, y)
                    elif f == F_SHR:
                        v = shift(x, -y)
                    elif f == F_TAND:
                        v = tritwise(x, y, min)
                    else:
                        v = tritwise(x, y, max)
                    if a:
                        R[a] = v
                elif op == OP_LD:
                    cnt[2] += 1
                    addr = wrap(R[b] + imm)
                    if 0 <= addr < ram_words:
                        reads += 1
                        v = ram[addr]
                    elif 0 <= addr - vbase < vsize:
                        v = screen.pix[addr - vbase]
                    else:
                        self.cycles = cycles
                        v = bus.read_io(addr)
                    if a:
                        R[a] = v
                elif op == OP_ST:
                    cnt[3] += 1
                    addr = wrap(R[b] + imm)
                    v = R[a]
                    if 0 <= addr < ram_words:
                        writes += 1
                        ram[addr] = v
                        touched[addr] = 1
                        cache[addr] = None
                        wrote = True
                    elif 0 <= addr - vbase < vsize:
                        screen.write(addr - vbase, v)
                    else:
                        self.cycles = cycles
                        bus.write_io(addr, v)
                elif op == OP_JAL:
                    cnt[6] += 1
                    if a:
                        R[a] = wrap(npc)
                    npc += joff
                elif op == OP_JALR:
                    cnt[6] += 1
                    dest = wrap(R[b] + imm)
                    if a:
                        R[a] = wrap(npc)
                    npc = dest
                elif op == OP_LUI:
                    cnt[1] += 1
                    if a:
                        R[a] = imm * 19683
                elif op == OP_SHLI:
                    cnt[1] += 1
                    if a:
                        R[a] = shift(R[b], imm)
                elif op == OP_SHRI:
                    cnt[1] += 1
                    if a:
                        R[a] = shift(R[b], -imm)
                else:
                    if imm not in (SYS_HALT, SYS_PRINT, SYS_WAIT):
                        raise RuntimeError(f"illegal system call {imm}")
                    cnt[7] += 1
                    if imm == SYS_HALT:
                        halted = True
                    elif imm == SYS_PRINT:
                        self.cycles = cycles
                        self.on_print(R[b])
                    elif imm == SYS_WAIT and keys is not None and not keys:
                        cycles += n - done      # idle: the rest of the budget passes
                        done = n
                        waiting = True
                        break
                pc = npc
                cycles += 1
                done += 1
                skip = False
                if check_time and not done & 63 and perf_counter() > deadline:
                    break
        finally:
            self.regs = array("q", R)
            self.counts = array("q", cnt)
            self.pc, self.cycles, self.halted = pc, cycles, halted
            self.hit_break, self.waiting = hit, waiting
            if done:
                self.skip_break = skip
            bus.ram_reads += reads
            bus.ram_writes += writes
            if wrote:
                bus.ccache_stale = True
        return done


class TriscVM(CPU):
    """Convenience: a CPU on a large memory, collecting printed output."""
    def __init__(self, program, trace=False):
        self.output = []
        super().__init__(DictBus(program), on_print=self._collect, trace=trace)
    def _collect(self, n):
        self.output.append(n)
        print(n)
    @property
    def mem(self):
        """Every stored word as a trit list, keyed by address."""
        out = {i: from_int(v) for i, v in enumerate(self.bus.ram) if self.bus.touched[i]}
        out.update({k: from_int(v) for k, v in self.bus.io.items()})
        return out

# --------------------------------------------------------------------------
# Demos
# --------------------------------------------------------------------------

def listing(source, consts=None):
    prog = assemble(source, consts)
    print("addr  op  | A   | B   | C   | fn  | -    (fields, each MSB-first)")
    for i, w in enumerate(prog):
        print(f"{i:4d}  {fields_str(w)}   {disasm(w)}")

DEMO_LOOP = """
        li   a0, 5          ; n
        li   a1, 1          ; acc
loop:   beqz a0, done
        mul  a1, a1, a0
        addi a0, a0, -1
        j    loop
done:   print a1            ; 5! = 120
        halt
"""

DEMO_RECURSIVE = """
        li   sp, 1000       ; stack grows downward
        li   a0, 6
        call fact
        print a0            ; 6! = 720
        halt
fact:   bgtz a0, rec        ; if n > 0 recurse
        li   a0, 1
        ret
rec:    addi sp, sp, -2     ; push ra and n
        st   ra, 0(sp)
        st   a0, 1(sp)
        addi a0, a0, -1
        call fact
        ld   t0, 1(sp)
        ld   ra, 0(sp)
        addi sp, sp, 2
        mul  a0, a0, t0
        ret
"""

DEMO_DATA = """
        li   a0, data       ; pointer (a label: always lui+addi)
        li   a1, 5          ; count
        li   a2, 0          ; sum
sum:    beqz a1, end
        ld   t0, 0(a0)
        add  a2, a2, t0
        addi a0, a0, 1
        addi a1, a1, -1
        j    sum
end:    print a2            ; 10 - 3 + 7 + 100 - 4 = 110
        halt
data:   .word 10
        .word -3
        .word 7
        .word 100
        .word -4
"""

if __name__ == "__main__":
    print("--- listing of a tiny program ---")
    listing("li a0, 5\nli a1, 123456\nadd a2, a0, a1\nbeq a0, a2, 2\nhalt")
    for name, src in [("iterative factorial", DEMO_LOOP),
                      ("recursive factorial (call/ret + stack)", DEMO_RECURSIVE),
                      ("array sum (.word data)", DEMO_DATA)]:
        vm = TriscVM(assemble(src))
        print(f"\n--- {name} ---")
        print(f"halted after {vm.run()} steps")
