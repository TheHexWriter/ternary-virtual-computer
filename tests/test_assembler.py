"""Assembler: sizes, encodings, every documented error, disassembly round trip."""
import random
import re

import pytest

from trisc import REGS, assemble, decode, disasm, fields_str
from trisc_testlib import gen_program


def err(src, pattern):
    with pytest.raises(SyntaxError, match=pattern):
        assemble(src)


# ---- sizes and encodings
def test_halt_is_all_zero_word():
    assert assemble("halt") == [[0] * 18]


def test_documented_encoding_of_addi():
    (w,) = assemble("addi a0, zero, 5")
    d = decode(w)
    assert (d["op"], d["a"], d["b"], d["imm"]) == ("ADDI", REGS["a0"], REGS["zero"], 5)
    assert fields_str(w) == "00- 0+- 000 +-- 000 000"


@pytest.mark.parametrize("src,words", [
    ("li a0, 5", 1), ("li a0, 9841", 1), ("li a0, -9841", 1), ("li a0, 9842", 2),
    ("li a0, -123456", 2), ("li a0, lab\nlab: halt", 3),
    ('.string "hello"', 6), ('.tstring "hello"', 2), ('.string "a;b#c"', 6),
    (".space 7", 7), (".word 1, 2, 3", 3), ("nop\n.org 10", 10),
])
def test_sizes(src, words):
    assert len(assemble(src)) == words


def test_li_split_matches_documentation():
    assert [disasm(w) for w in assemble("li a0, 9842")] == ["lui a0, 1", "addi a0, a0, -9841"]
    assert [disasm(w) for w in assemble("li a0, -123456")] == ["lui a0, -6", "addi a0, a0, -5358"]


def test_mnemonics_case_insensitive_registers_not():
    assert assemble("ADD a0, a1, a2") == assemble("add a0, a1, a2")
    err("add A0, a1, a2", "line 1: unknown register 'A0'")


# ---- errors, with line numbers
@pytest.mark.parametrize("src,pattern", [
    ("nop\nfrob a0", r"line 2: unknown instruction 'frob'"),
    ("add a0, a1, A2", r"line 1: unknown register 'A2'"),
    ("nop\nadd a0, a1", r"line 2: wrong number of operands"),
    ("li a0", r"line 1: wrong number of operands"),
    (".word", r"line 1: wrong number of operands"),
    ("addi a0, a0, 9842", r"line 1: immediate 9842 does not fit in 9 trits"),
    ("ld a0, 9842(a1)", r"line 1: immediate 9842 does not fit in 9 trits"),
    ("st a0, -9842(a1)", r"line 1: immediate -9842 does not fit in 9 trits"),
    ("j nowhere", r"line 1: undefined label 'nowhere'"),
    ("nop\nbeq a0, a1, nowhere", r"line 2: undefined label 'nowhere'"),
    ("li a0, nowhere", r"line 1: undefined label or constant 'nowhere'"),
    (".word nowhere", r"line 1: undefined label or constant 'nowhere'"),
    ("ld a0, nowhere(zero)", r"line 1: undefined label 'nowhere' in memory operand"),
    ("a: halt\na: halt", r"line 2: label 'a' defined twice"),
    ("li a0, 193710245", r"line 1: value 193710245 does not fit in a word"),
    (".word 193710245", r"line 1: value 193710245 does not fit in a word"),
    ("ld a0, 5", r"line 1: bad memory operand"),
    (".word 1, 2\n.org 1", r"line 2: \.org 1 is below the current address 2"),
    (".space -1", r"line 1: \.space needs a count of 0 or more"),
    ("li a0, X\n.equ X, 5", r"line 1: undefined label or constant 'X'"),   # defined too late
])
def test_error(src, pattern):
    err(src, pattern)


def test_branch_reach_limits():
    ok_fwd = "beq zero, zero, far\n" + "nop\n" * 3280 + "far: halt"
    assert len(assemble(ok_fwd)) == 3282
    err("beq zero, zero, far\n" + "nop\n" * 3281 + "far: halt",
        r"line 1: branch offset 3281 does not fit in 8 trits")
    assert assemble("top: halt\n" + "nop\n" * 3278 + "beq zero, zero, top")
    err("top: halt\n" + "nop\n" * 3279 + "beq zero, zero, top",
        r"branch offset -3281 does not fit in 8 trits")


def test_jump_reach_limit():
    err("j far\n.org 270000\nfar: halt", r"line 1: jump offset 269999 does not fit in 12 trits")


def test_constants_must_be_defined_first_but_work_after():
    assert len(assemble(".equ N, 5\nli a0, N")) == 1
    assert assemble("li a0, N", {"N": 7}) == assemble("li a0, 7")


# ---- round trip: disassembling then reassembling gives the same words
@pytest.mark.parametrize("seed", range(100))
def test_disasm_roundtrip(seed):
    words = assemble(gen_program(random.Random(seed)))
    text = "\n".join(disasm(w) for w in words)
    assert assemble(text) == words
