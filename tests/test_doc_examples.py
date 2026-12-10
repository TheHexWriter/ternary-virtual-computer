"""The complete examples in INSTRUCTIONS.md, run for real, with the output the
guide prints. If the language changes, the guide must change too."""
import pytest

from machine import Machine

EXAMPLES = {
"add": ("""
        li    a0, 40
        li    a1, 2
        add   a2, a0, a1
        print a2
        halt
""", "42\n"),
"wraparound": ("""
        li   a0, 193710244
        addi a0, a0, 1
        print a0
        halt
""", "-193710244\n"),
"variable": ("""
        ld   t0, count(zero)
        addi t0, t0, 1
        st   t0, count(zero)
        print t0
        halt
count:  .word 41
""", "42\n"),
"branch": ("""
        li   a0, 7
        li   a1, 12
        cmp  t0, a0, a1
        print t0
        blt  a0, a1, less
        li   t1, 0
        print t1
        halt
less:   li   t1, 1
        print t1
        halt
""", "-1\n1\n"),
"sum_loop": ("""
        .equ LIMIT, 10
        li   a0, 0
        li   a1, 1
loop:   add  a0, a0, a1
        addi a1, a1, 1
        li   t0, LIMIT
        ble  a1, t0, loop
        print a0
        halt
""", "55\n"),
"table": ("""
        li   a0, table
        ld   t0, 0(a0)
        ld   t1, 1(a0)
        add  t2, t0, t1
        print t2
        halt
table:  .word 100
        .word -58
""", "42\n"),
"rounding_shifts": ("""
        li   a0, 14
        shri a1, a0, 1
        print a1
        neg  a2, a0
        shri a3, a2, 1
        print a3
        li   a4, 5
        shli a5, a4, 2
        print a5
        shri t0, a4, 1
        print t0
        halt
""", "5\n-5\n45\n2\n"),
"trits_of_5": ("""
        li   a0, 5
        li   t3, 6
loop:   shri t0, a0, 1
        shli t1, t0, 1
        sub  t2, a0, t1
        print t2
        mv   a0, t0
        addi t3, t3, -1
        bnez t3, loop
        halt
""", "-1\n-1\n1\n0\n0\n0\n"),
"tand_tor": ("""
        li   a0, 5
        li   a1, -2
        tand a2, a0, a1
        tor  a3, a0, a1
        print a2
        print a3
        halt
""", "-4\n7\n"),
"abs": ("""
        li   a0, -42
        call abs
        print a0
        halt
abs:    bgez a0, abs_done
        neg  a0, a0
abs_done:
        ret
""", "42\n"),
"divmod": ("""
        li   a0, 100
        li   a1, 7
        call divmod
        print a0
        print a1
        halt
divmod: mv   t0, a0
        li   t1, 0
dloop:  blt  t0, a1, ddone
        sub  t0, t0, a1
        addi t1, t1, 1
        j    dloop
ddone:  mv   a0, t1
        mv   a1, t0
        ret
""", "14\n2\n"),
"sumsq": ("""
        li   a0, 3
        li   a1, 4
        call sumsq
        print a0
        halt
square: mul  a0, a0, a0
        ret
sumsq:  addi sp, sp, -3
        st   ra, 0(sp)
        st   s0, 1(sp)
        st   a1, 2(sp)
        call square
        mv   s0, a0
        ld   a0, 2(sp)
        call square
        add  a0, a0, s0
        ld   s0, 1(sp)
        ld   ra, 0(sp)
        addi sp, sp, 3
        ret
""", "25\n"),
"console": (r"""
        li   a0, msg
        call puts
        halt
puts:   li   t1, CONSOLE
pl:     ld   t0, 0(a0)
        beqz t0, pdone
        st   t0, 0(t1)
        addi a0, a0, 1
        j    pl
pdone:  ret
msg:    .string "Hello from a ternary machine!\n"
""", "Hello from a ternary machine!\n"),
"disk": ("""
        li   a0, DISK_ADDR
        li   a1, DISK_DATA
        st   zero, 0(a0)
        li   t0, 1
w:      mul  t1, t0, t0
        st   t1, 0(a1)
        addi t0, t0, 1
        li   t2, 6
        blt  t0, t2, w
        st   zero, 0(a0)
        li   t0, 5
        li   a2, 0
r:      ld   t1, 0(a1)
        add  a2, a2, t1
        addi t0, t0, -1
        bgtz t0, r
        print a2
        halt
""", "55\n"),
"cycles": ("""
        li   a0, CYCLES
        ld   t0, 0(a0)
""" + "        nop\n" * 10 + """
        ld   t1, 0(a0)
        sub  t2, t1, t0
        print t2
        halt
""", "11\n"),
"zero_ignores_writes": ("addi zero, zero, 5\nprint zero\nhalt\n", "0\n"),
}


@pytest.mark.parametrize("name", list(EXAMPLES))
def test_example(name, tmp_path):
    source, expected = EXAMPLES[name]
    m = Machine(disk_path=str(tmp_path / "d.tdsk"))
    m.load(source)
    m.run_cycles(1_000_000, float("inf"))
    assert m.fault is None
    assert m.state == "HALTED"
    assert m.console.take() == expected
