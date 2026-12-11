# Writing TRISC assembly

This is the complete guide to the assembly language of the TRISC machine
(`trisc.py` defines the language, `machine.py` adds the screen, keyboard, console
and disk). For the project as a whole, see [README.md](README.md).

Every program marked as a complete example in this document was assembled and run
on the real machine, and the output shown is what it printed.

**Contents**

1. [The shape of a program](#1-the-shape-of-a-program)
2. [Syntax](#2-syntax)
3. [Registers](#3-registers)
4. [Instruction reference](#4-instruction-reference)
5. [Pseudo-instructions](#5-pseudo-instructions)
6. [Directives and constants](#6-directives-and-constants)
7. [Numbers in balanced ternary](#7-numbers-in-balanced-ternary)
8. [Functions and the stack](#8-functions-and-the-stack)
9. [Talking to the devices](#9-talking-to-the-devices)
10. [Errors and pitfalls](#10-errors-and-pitfalls)
11. [Appendix A: instruction encoding](#appendix-a-instruction-encoding)
12. [Appendix B: cheat sheet](#appendix-b-cheat-sheet)

---

## 1. The shape of a program

```asm
; Add two numbers and print the result.
        li    a0, 40        ; a0 = 40
        li    a1, 2         ; a1 = 2
        add   a2, a0, a1    ; a2 = a0 + a1
        print a2            ; show it on the console
        halt                ; stop the machine
```

> Output: 42

- Execution starts at address 0, at the first line, and goes downward one
  instruction at a time until a branch or jump changes that.
- `halt` stops the machine. If execution runs off the end of your program into
  empty memory, it stops too (an all-zero word *is* `halt`). **But if your data
  follows your code, put a `halt` before it**, otherwise the machine tries to
  execute the data.
- Every instruction takes exactly one cycle, and every instruction is exactly one
  18-trit word.

### Running your code

| How | Steps |
|---|---|
| In the window | click **Editor...**, type or paste, click **Assemble & Run** |
| From a file | save as `something.tasm` (any extension works), click **Open...** |
| From Python | `Machine().load(source)` then `run_cycles(...)`, see the README |
| From a terminal | `python3 run.py something.tasm` |

---

## 2. Syntax

```text
label:   mnemonic  operand, operand, operand   ; comment
```

| Rule | Details |
|---|---|
| One instruction per line | Spaces and tabs are free. Operands are separated by commas. |
| Comments | `;` or `#` to the end of the line. |
| Case | Mnemonics are case-insensitive (`ADD` = `add`). **Register names, labels and constants are case-sensitive**: `A0` is an error, it must be `a0`. |
| Labels | `name:` where the name is letters, digits and underscores. A label may sit on its own line or in front of an instruction, and you may stack several. Defining the same label twice is an error. |
| Numbers | Decimal, with an optional leading minus: `42`, `-7`. There is no hex, no trit literal and no arithmetic in operands (`SCREEN_W-8` is **not** allowed). |
| Memory operands | `offset(register)`, for example `4(sp)`, `-1(a0)`, or `(a0)` for offset 0. |
| Branch and jump targets | A label, or a number meaning "skip that many instructions from the next one". |

A label's value is the address of the instruction or data word that follows it.

```text
loop:   addi a0, a0, -1     ; label and instruction on one line
        bnez a0, loop
done:                       ; a label on its own line
        halt
```

---

## 3. Registers

There are 27 registers, each holding one 18-trit word (about ±193 million).
**`zero` is hardwired to 0**: reading it always gives 0, and writing to it is
silently ignored.

| Number | Name | Convention |
|---|---|---|
| x0 | `zero` | always 0 |
| x1 | `ra` | return address (set by `call`) |
| x2 | `sp` | stack pointer |
| x3 to x8 | `a0` to `a5` | arguments and return values |
| x9 to x15 | `t0` to `t6` | temporaries (a called function may change them) |
| x16 to x26 | `s0` to `s10` | saved (a called function must restore them) |

You may write either the name or the number (`a0` and `x3` are the same
register). The conventions are just that, conventions: the hardware treats
registers 1 to 26 identically. The convention matters when functions call each
other, see [section 8](#8-functions-and-the-stack).

On reset the machine clears all registers to 0 and sets `sp` to the top of RAM
(the word count of RAM, 19683 by default). A first push, `addi sp, sp, -1`,
therefore lands on the last RAM word.

---

## 4. Instruction reference

Notation: `rd` destination register, `rs1`/`rs2` source registers, `imm` a
decimal constant, `target` a label. "Word" means 18 trits.

### 4.1 Arithmetic and logic: register with register

Format: `op rd, rs1, rs2`

| Instruction | Effect |
|---|---|
| `add rd, rs1, rs2` | `rd = rs1 + rs2` |
| `sub rd, rs1, rs2` | `rd = rs1 - rs2` |
| `mul rd, rs1, rs2` | `rd = rs1 * rs2` (the low 18 trits of the product) |
| `cmp rd, rs1, rs2` | `rd = -1` if `rs1 < rs2`, `0` if equal, `+1` if `rs1 > rs2` |
| `tand rd, rs1, rs2` | trit by trit: the **minimum** of the two trits |
| `tor rd, rs1, rs2` | trit by trit: the **maximum** of the two trits |
| `shl rd, rs1, rs2` | `rd = rs1 * 3^rs2` (shift left by `rs2` trits; a negative `rs2` shifts right) |
| `shr rd, rs1, rs2` | `rd = rs1 / 3^rs2`, **rounded to the nearest integer** (a negative `rs2` shifts left) |

Arithmetic that exceeds the range **wraps around** silently, the way a clock does.
In balanced ternary the largest number plus one is the smallest number:

```asm
        li   a0, 193710244      ; the largest value a word can hold
        addi a0, a0, 1
        print a0
        halt
```

> Output: -193710244

`cmp` is exact: it never overflows, and it is what the branch instructions use
internally.

### 4.2 Arithmetic with a constant

Format: `op rd, rs1, imm`, where `imm` fits in 9 trits (**-9841 to +9841**).

| Instruction | Effect |
|---|---|
| `addi rd, rs1, imm` | `rd = rs1 + imm` |
| `shli rd, rs1, imm` | `rd = rs1 * 3^imm` |
| `shri rd, rs1, imm` | `rd = rs1 / 3^imm`, rounded to nearest |
| `lui rd, imm` | `rd = imm * 3^9` (puts `imm` in the upper 9 trits, the lower 9 are zero) |

There is no `subi`, `muli` or `andi`: use `addi` with a negative number, or
`li` a constant into a register first. `lui` is rarely written by hand because
`li` does it for you ([section 5](#5-pseudo-instructions)).

### 4.3 Memory: load and store

Only these two instructions touch memory. Addresses are **word** addresses.

| Instruction | Effect |
|---|---|
| `ld rd, off(rs1)` | `rd = memory[rs1 + off]` |
| `st rs2, off(rs1)` | `memory[rs1 + off] = rs2` |

`off` is a constant of -9841 to +9841, and may be omitted (`(a0)` means `0(a0)`).
Note that `st` puts the **value register first**: `st a0, 3(sp)` stores `a0`.

`off` may also be a **label**. With `zero` as the base register that reads or writes
a variable in one instruction, as long as it sits below address 9842:

```asm
        ld   t0, count(zero)    ; t0 = count
        addi t0, t0, 1
        st   t0, count(zero)    ; count = t0
        print t0
        halt
count:  .word 41
```

> Output: 42

The same instructions read and write the devices, because the devices are mapped
into the address space: storing a pixel value to a screen address draws it, loading
from the `KEY` address reads the keyboard. See [section 9](#9-talking-to-the-devices).

### 4.4 Branches

Format: `op rs1, rs2, target`. The comparison is signed and exact.

| Instruction | Jumps if |
|---|---|
| `beq` | `rs1 == rs2` |
| `bne` | `rs1 != rs2` |
| `blt` | `rs1 < rs2` |
| `bge` | `rs1 >= rs2` |
| `bgt` | `rs1 > rs2` |
| `ble` | `rs1 <= rs2` |

The target is **relative**: the branch can reach 3280 instructions backward or
forward from the next instruction. Farther than that is an assembly error, and
you would use `j` (which reaches 265,720).

A branch is one instruction, with no flags register. Under the hood, a branch
tests whether the three-way compare of `rs1` and `rs2` equals (or differs from) a
single trit: -1 means less, 0 equal, +1 greater. This is why exactly six
branches exist without any extra tricks.

```asm
        li   a0, 7
        li   a1, 12
        cmp  t0, a0, a1     ; a three-way compare: -1, 0 or +1
        print t0
        blt  a0, a1, less   ; or branch directly
        li   t1, 0
        print t1
        halt
less:   li   t1, 1
        print t1
        halt
```

> Output: -1, 1

### 4.5 Jumps and calls

| Instruction | Effect |
|---|---|
| `jal rd, target` | `rd = address of the next instruction`, then jump to `target` (reach: ±265,720) |
| `jalr rd, rs1, imm` | `rd = address of the next instruction`, then jump to the address `rs1 + imm` |

You will almost always use the pseudo-instructions built on these: `j`, `call`
and `ret` ([section 5](#5-pseudo-instructions)). With `rd = zero` the "return
address" is thrown away, which makes a plain jump.

`jalr zero, t0, 0` jumps to the address held in `t0`, which is how you jump
through a register.

### 4.6 System

| Instruction | Effect |
|---|---|
| `halt` | stop the machine |
| `print rs1` | write the value of `rs1`, as a decimal number followed by a newline, to the console |
| `wait` | if no key is waiting, idle until one is pressed; otherwise do nothing |

Any other SYS code is a fault (illegal system call N).

`wait` is how a program waits for the keyboard without keeping the host computer
busy, like `HLT` on an x86. While it idles, the clock keeps running: `CYCLES` goes on
counting, but no instructions execute. Use it in the polling loop (see
[section 9.3](#93-the-keyboard)).

Single characters go to the console by storing a character code to the `CONSOLE`
address instead ([section 9.1](#91-console-output)).

---

## 5. Pseudo-instructions

Pseudo-instructions are conveniences the assembler turns into the real
instructions above. They take no extra hardware.

| You write | Becomes | Meaning |
|---|---|---|
| `nop` | `addi zero, zero, 0` | do nothing |
| `mv rd, rs` | `addi rd, rs, 0` | copy a register |
| `neg rd, rs` | `sub rd, zero, rs` | negate (this is also the trit-wise NOT) |
| `li rd, value` | see below | load any constant or address |
| `j target` | `jal zero, target` | jump |
| `call target` | `jal ra, target` | call a function (return address goes in `ra`) |
| `ret` | `jalr zero, ra, 0` | return from a function |
| `beqz rs, target` | `beq rs, zero, target` | branch if `rs == 0` |
| `bnez rs, target` | `bne rs, zero, target` | branch if `rs != 0` |
| `bltz rs, target` | `blt rs, zero, target` | branch if `rs < 0` |
| `bgez rs, target` | `bge rs, zero, target` | branch if `rs >= 0` |
| `bgtz rs, target` | `bgt rs, zero, target` | branch if `rs > 0` |
| `blez rs, target` | `ble rs, zero, target` | branch if `rs <= 0` |

### `li`: loading a constant

| What you write | Result |
|---|---|
| `li a0, 5` | one instruction, `addi a0, zero, 5` |
| `li a0, 9841` | one instruction (the largest one-instruction value) |
| `li a0, 9842` | two instructions: `lui a0, 1` then `addi a0, a0, -9841` |
| `li a0, -123456` | two instructions: `lui a0, -6` then `addi a0, a0, -5358` |
| `li a0, mylabel` | always two instructions, loading the label's address |
| `li a0, 193710245` | **error**: more than a word can hold (limit ±193,710,244) |

The two-instruction form splits the number into its **upper 9 trits** and its
**lower 9 trits**. In balanced ternary the lower half is already a signed number,
so there is no off-by-one correction to do, unlike in binary.

Because a named constant is replaced by its number first, `li a0, SCREEN_W` is
one instruction (160 fits), while `li a0, SCREEN` is two (100000 does not).

---

## 6. Directives and constants

Directives start with a dot and are instructions to the assembler, not the CPU.

| Directive | Effect |
|---|---|
| `.equ NAME, value` | define a constant. Every later whole-word `NAME` becomes `value`. Must come **before** its first use. |
| `.word value, ...` | one data word per value: a number (within ±193,710,244), a constant or a label (its address). `.word 1, -2, loop` makes 3 words. |
| `.string "text"` | one word per character (its character code), then a terminating 0 word. `\n` is the only escape. May contain `;` and `#`. A 5-character string takes 6 words. |
| `.tstring "text"` | packed text: 3 characters per word, one per 6-trit tryte (lowest tryte first), ending at the first 0 tryte. A 5-character string takes 2 words. TriDOS prints it with `SYS_PUTT`. |
| `.space count` | `count` zero words, for buffers and arrays. |
| `.org address` | continue at `address`, filling the gap with zero words. The address may not go backwards. TriDOS uses `.org 243` so its kernel is built for the address it is loaded at. |

```asm
        .equ LIMIT, 10          ; a named constant

        li   a0, 0              ; running total
        li   a1, 1              ; counter
loop:   add  a0, a0, a1
        addi a1, a1, 1
        li   t0, LIMIT
        ble  a1, t0, loop       ; repeat while counter <= LIMIT
        print a0                ; 1 + 2 + ... + 10
        halt
```

> Output: 55

Data labels give you the address of data, and `ld` reads it. Put the data
**after the `halt`**:

```asm
        li   a0, table          ; address of the first word
        ld   t0, 0(a0)          ; first element
        ld   t1, 1(a0)          ; second element
        add  t2, t0, t1
        print t2
        halt
table:  .word 100
        .word -58
```

> Output: 42

### Predefined constants

Provided by the machine, available in every program:

| Name | Value | Meaning |
|---|---|---|
| `SCREEN` | 100000 | address of the first pixel |
| `SCREEN_W`, `SCREEN_H` | 160, 120 by default | resolution (they change if you change the resolution) |
| `SCREEN_SIZE` | `SCREEN_W * SCREEN_H` | number of pixels |
| `SCREEN_CX`, `SCREEN_CY` | half of the width, half of the height | the centre pixel |
| `KEY` | 1000000 | keyboard port (read) |
| `CONSOLE` | 1000001 | console port (write) |
| `DISK_ADDR` | 1000002 | disk pointer (read/write) |
| `DISK_DATA` | 1000003 | disk data (read/write) |
| `CYCLES` | 1000004 | cycle counter (read): instructions executed plus idle cycles in `wait` |
| `RAM_WORDS` | 19683 by default | size of RAM |
| `VIDEO_W`, `VIDEO_H` | 1000005, 1000006 | ports: read the screen width / height in pixels |
| `MEM_SIZE` | 1000007 | port: read the RAM size in words |
| `RANDOM` | 1000008 | read: next random word; write: seed |
| `TIME` | 1000009 | read: seconds since reset |
| `BLACK` `WHITE` `GRAY` | -7174453, 7174453, 0 | colours |
| `RED` `GREEN` `BLUE` | -7174211, -7115647, 7115405 | colours |
| `YELLOW` `CYAN` `MAGENTA` | -7115405, 7174211, 7115647 | colours |
| `G_STEP`, `B_STEP` | 243, 59049 | multipliers for the green and blue channels of a colour |

Always use the **names** `SCREEN_W` and `SCREEN_H` instead of 160 and 120, so
your program keeps working when the resolution changes.

---

## 7. Numbers in balanced ternary

Registers hold ordinary integers, but the machine works on their **trits**
(digits of -1, 0 or +1), and a few instructions let you use that directly.

### Rounding shifts

`shli`/`shl` multiply by a power of 3 and `shri`/`shr` divide by a power of 3.
Because dropping the lowest trits of a balanced number rounds to the **nearest**
integer, `shri` is a rounding division by 3, not a truncating one, and it
treats positive and negative numbers the same way:

```asm
        li   a0, 14
        shri a1, a0, 1      ; 14 / 3 = 4.67, rounded to 5
        print a1
        neg  a2, a0
        shri a3, a2, 1      ; -14 / 3 = -4.67, rounded to -5
        print a3
        li   a4, 5
        shli a5, a4, 2      ; 5 * 3^2 = 45
        print a5
        shri t0, a4, 1      ; 5 / 3 = 1.67, rounded to 2
        print t0
        halt
```

> Output: 5, -5, 45, 2

Multiplying by 3 is `shli rd, rs, 1`. There is no multiply-by-constant
instruction, so other constants need `li` and `mul`.

### Reading a number's trits

The lowest trit of `n` is `n - 3 * round(n / 3)`, which is always -1, 0 or +1.
Repeating it with `shri` walks through every trit, lowest first. Here is 5, which
is `+--` in balanced ternary (9 - 3 - 1):

```asm
        li   a0, 5          ; the number
        li   t3, 6          ; how many trits to show
loop:   shri t0, a0, 1      ; q = round(n / 3)
        shli t1, t0, 1      ; 3 * q
        sub  t2, a0, t1     ; the lowest trit
        print t2
        mv   a0, t0         ; continue with q
        addi t3, t3, -1
        bnez t3, loop
        halt
```

> Output: -1, -1, 1, 0, 0, 0

### Trit-wise logic

`tand` and `tor` act on each trit separately (minimum and maximum), the way
`&` and `|` act on each bit in binary. They are **not** numeric min and max:

```asm
        li   a0, 5          ; +--
        li   a1, -2         ; 0-+
        tand a2, a0, a1     ; trit-wise minimum:  0--
        tor  a3, a0, a1     ; trit-wise maximum:  +-+
        print a2
        print a3
        halt
```

> Output: -4, 7

`neg` is both arithmetic negation and the trit-wise NOT. In balanced ternary
they are the same operation, so there is no separate `tnot`.

For the numeric minimum or maximum, use a compare and a branch.

### Useful idioms

```text
cmp  t0, a0, zero        ; the sign of a0 as -1, 0 or +1
neg  a0, a0              ; negate
add  a0, a0, a0          ; times 2
shli a0, a0, 1           ; times 3
mv   a1, a0              ; copy
li   a0, 0               ; clear (or: mv a0, zero)
```

An absolute value:

```asm
        li   a0, -42
        call abs
        print a0
        halt
abs:    bgez a0, abs_done   ; already >= 0
        neg  a0, a0
abs_done:
        ret
```

> Output: 42

There is no divide instruction. A division by repeated subtraction, for positive
numbers, returns the quotient in `a0` and the remainder in `a1`:

```asm
        li   a0, 100
        li   a1, 7
        call divmod
        print a0            ; the quotient
        print a1            ; the remainder
        halt

divmod: mv   t0, a0         ; remainder starts as the dividend
        li   t1, 0          ; quotient
dloop:  blt  t0, a1, ddone  ; stop when remainder < divisor
        sub  t0, t0, a1
        addi t1, t1, 1
        j    dloop
ddone:  mv   a0, t1
        mv   a1, t0
        ret
```

> Output: 14, 2

---

## 8. Functions and the stack

A function is just code you `call` and then `ret` from.

- **`call f`** puts the address of the next instruction in `ra` and jumps to `f`.
- **`ret`** jumps to the address in `ra`.
- Arguments go in `a0` to `a5`, and the result comes back in `a0`
  (a second result may use `a1`).

That is all a **leaf function** (one that calls nothing else) needs. See `abs`
and `divmod` above.

### Saving registers on the stack

`call` overwrites `ra`, so a function that calls another function must save its
own `ra` first, or it can never return. The same goes for anything you need to
keep across a call.

The stack lives in RAM, grows **downward**, and each slot is one word:

```text
push a0:    addi sp, sp, -1       pop a0:     ld   a0, 0(sp)
            st   a0, 0(sp)                    addi sp, sp, 1
```

The usual pattern is to reserve space at the start of a function, save what you
need, and undo it all before `ret`:

```asm
        li   a0, 3
        li   a1, 4
        call sumsq
        print a0            ; 3*3 + 4*4
        halt

square: mul  a0, a0, a0     ; a leaf function: no stack needed
        ret

sumsq:  addi sp, sp, -3     ; make room for 3 words
        st   ra, 0(sp)      ; our return address (the calls below overwrite ra)
        st   s0, 1(sp)      ; s0 is a saved register, so we must restore it
        st   a1, 2(sp)      ; our second argument, kept safe across the call
        call square         ; a0 = a0 * a0
        mv   s0, a0         ; keep the first square in s0
        ld   a0, 2(sp)      ; fetch the second argument back
        call square
        add  a0, a0, s0     ; the sum of the two squares
        ld   s0, 1(sp)      ; restore in the same order
        ld   ra, 0(sp)
        addi sp, sp, 3      ; release the room
        ret
```

> Output: 25

The calling convention in short:

| Registers | Who must preserve them |
|---|---|
| `a0` to `a5` | the callee may change them (they carry arguments and results) |
| `t0` to `t6` | the callee may change them: save them yourself if you need them across a call |
| `s0` to `s10` | the callee must restore them before returning |
| `ra` | saved by any function that makes a call |
| `sp` | must be the same on return as on entry |

Recursion works exactly the same way. Each level pushes its own `ra` and
whatever it needs, which is how the "Factorial (recursive)" sample works.

> **If you run code outside the window**, with `TriscVM` from `trisc.py`, `sp`
> starts at 0, so begin with `li sp, 1000` (or any address). The window's machine
> sets `sp` for you.

---

## 9. Talking to the devices

Devices are reached with the ordinary `ld` and `st` instructions, at special
addresses. You never need new instructions for them.

### 9.1 Console output

Store a character code to `CONSOLE` and that character appears in the console:

```asm
        li   a0, msg
        call puts
        halt

puts:   li   t1, CONSOLE    ; prints the 0-terminated string at address a0
pl:     ld   t0, 0(a0)
        beqz t0, pdone
        st   t0, 0(t1)      ; storing to CONSOLE prints one character
        addi a0, a0, 1
        j    pl
pdone:  ret

msg:    .string "Hello from a ternary machine!\n"
```

> Output: Hello from a ternary machine!

Character code 10 is a newline. `print` is simpler for numbers, and `CONSOLE`
is for text.

### 9.2 The screen

The screen is `SCREEN_W` x `SCREEN_H` pixels, one word per pixel, stored row by
row starting at the address `SCREEN`. The address of pixel `(x, y)` is:

```text
SCREEN + y * SCREEN_W + x
```

**Colour.** The lowest 15 trits of the stored word are three 5-trit channels, each
with a value from -121 to +121:

```text
word = R + 243*G + 59049*B       R, G and B each in -121 .. +121
```

That gives 243 brightness levels per channel (shown as 8-bit 0 to 255) and
14,348,907 colours. -121 is dark, 0 is medium, +121 is full brightness. The
predefined names cover the common colours: `BLACK` (-7174453) is all three at -121,
`WHITE` (7174453) is all three at +121, and `GRAY` is 0. Any other value works too:
only its low 15 trits matter, so large numbers wrap around, which is how the
"Color pattern" sample produces its patterns.

To build a colour at run time, multiply by the predefined `G_STEP` (243) and
`B_STEP` (59049), because operands cannot contain arithmetic:

```asm
; t0 = colour with r = s0, g = s1, b = s2 (each -121..+121)
        li   t1, G_STEP
        mul  t1, t1, s1     ; 243 * g
        li   t2, B_STEP
        mul  t2, t2, s2     ; 59049 * b
        add  t0, s0, t1
        add  t0, t0, t2     ; r + 243 g + 59049 b
```

The "Gradient (243 levels)" sample uses this to show every level of red and green.

The screen starts out `BLACK`, not 0.

```asm
; Draw a diagonal line. plot: a0 = x, a1 = y, a2 = colour.
        li   s0, 0
diag:   mv   a0, s0
        mv   a1, s0
        li   a2, CYAN
        call plot
        addi s0, s0, 1
        li   t0, 90
        blt  s0, t0, diag
        halt

plot:   li   t0, SCREEN_W
        mul  t0, t0, a1     ; y * width
        add  t0, t0, a0     ; + x
        li   t1, SCREEN
        add  t0, t0, t1     ; + base address
        st   a2, 0(t0)      ; write the pixel
        ret
```

This draws 90 cyan pixels from the top-left corner. It works at every
resolution because it uses `SCREEN_W` and `SCREEN`.

To animate without flicker, draw the new picture first and erase only what
is no longer covered. The "Bouncing square" sample shows this.

### 9.3 The keyboard

Load from `KEY` to read the next key. It returns **0 if no key is waiting**, so
a program polls in a loop; put a `wait` in that loop so the CPU idles instead of
spinning:

```asm
        li   a0, KEY
        li   a1, CONSOLE
next:   ld   t0, 0(a0)
        bnez t0, got
        wait                    ; nothing yet: sleep until a key is pressed
        j    next
got:    st   t0, 0(a1)          ; echo it to the console
        j    next
```
 Each read removes one key from the queue (up to 64 keys are
kept). Keys are only forwarded while the program is running, so click the screen
first to make sure no other control has the focus.

| Key | Code |
|---|---|
| printable characters | their character code (`a` = 97) |
| Left, Right, Up, Down | 1, 2, 3, 4 |
| Enter | 10 |
| Backspace | 8 |

A dot you move with the arrow keys:

```asm
        li   s0, SCREEN_CX      ; dot position
        li   s1, SCREEN_CY
        li   s4, KEY
main:   ld   s2, 0(s4)          ; poll the keyboard (s2: "plot" below would overwrite a t register)
        beqz s2, main           ; nothing pressed: keep polling
        mv   a0, s0             ; erase the dot at the old position
        mv   a1, s1
        li   a2, BLACK
        call plot
        li   t1, 1
        bne  s2, t1, notl
        addi s0, s0, -1         ; left
notl:   li   t1, 2
        bne  s2, t1, notr
        addi s0, s0, 1          ; right
notr:   li   t1, 3
        bne  s2, t1, notu
        addi s1, s1, -1         ; up
notu:   li   t1, 4
        bne  s2, t1, notd
        addi s1, s1, 1          ; down
notd:   mv   a0, s0             ; draw the dot at the new position
        mv   a1, s1
        li   a2, WHITE
        call plot
        j    main

plot:   li   t0, SCREEN_W
        mul  t0, t0, a1
        add  t0, t0, a0
        li   t1, SCREEN
        add  t0, t0, t1
        st   a2, 0(t0)
        ret
```

### 9.4 The disk

The disk is a long row of words that survives resetting the machine and closing
the program. Two ports work together:

| Port | Read | Write |
|---|---|---|
| `DISK_ADDR` | the current position | set the position |
| `DISK_DATA` | the word at the position, then the position moves +1 | store at the position, then the position moves +1 |

The automatic +1 makes sequential access easy. This writes five squares and reads
them back:

```asm
        li   a0, DISK_ADDR
        li   a1, DISK_DATA
        st   zero, 0(a0)        ; position = 0
        li   t0, 1
w:      mul  t1, t0, t0
        st   t1, 0(a1)         ; disk[position] = t0*t0, position moves on
        addi t0, t0, 1
        li   t2, 6
        blt  t0, t2, w          ; t0 = 1, 2, 3, 4, 5
        st   zero, 0(a0)        ; rewind
        li   t0, 5
        li   a2, 0
r:      ld   t1, 0(a1)          ; read one word, position moves on
        add  a2, a2, t1
        addi t0, t0, -1
        bgtz t0, r
        print a2                ; 1 + 4 + 9 + 16 + 25
        halt
```

> Output: 55

Rewinding with `st zero, 0(a0)` is needed after reading and before writing
the same spot, because each access moves the position. The app saves the disk to
the file `disk.tdsk` half a second after a program changes it (**Save disk** saves
at once).
A position outside the disk causes a fault.

### 9.5 Counting cycles

Loading from `CYCLES` gives the number of cycles so far: one per instruction
executed, plus the cycles spent idling in `wait`. It lets a program time itself:

```asm
        li   a0, CYCLES
        ld   t0, 0(a0)
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        ld   t1, 0(a0)
        sub  t2, t1, t0
        print t2            ; the 10 nops plus the first ld
        halt
```

> Output: 11


### 9.6 Random numbers and the clock

Loading from `RANDOM` gives the next word of a pseudo-random sequence, spread
evenly over the whole word range. Storing a word to `RANDOM` seeds it. Reset
seeds it with 0, so a program that never seeds it gets the same numbers on every
run, which is handy for testing.

Loading from `TIME` gives whole seconds of real time since the last reset. It keeps
counting while the machine is paused. A program that reads it right after starting
gets 0, so it is no use as a seed at that point. To get different numbers on every
run, seed from something the user does, such as how long they take to press a key:

```asm
        li   t0, KEY
wk:     wait
        ld   t1, 0(t0)
        beqz t1, wk             ; wait for a key
        li   t0, CYCLES
        ld   t2, 0(t0)          ; the cycles spent waiting are the seed
        li   t0, RANDOM
        st   t2, 0(t0)
        ld   a0, 0(t0)          ; a random word
        shri a1, a0, 17         ; a random trit: -1, 0 or +1, each 1/3
        print a1
        halt
```

> Output: -1, 0 or 1, depending on when the key was pressed

---

## 10. Errors and pitfalls

### Assembly errors

The assembler reports the line number. Nothing runs until the whole program
assembles.

| Message | Cause |
|---|---|
| `unknown instruction 'x'` | a misspelled mnemonic |
| `unknown register 'x'` | a bad register name. Registers are lowercase: `a0`, not `A0` |
| `wrong number of operands` | too few operands for the instruction |
| `immediate N does not fit in 9 trits (+-9841)` | a constant too big for `addi`, `ld`, `st`, ... Use `li` into a register first |
| `branch offset N does not fit in 8 trits (+-3280)` | the target is too far for a branch. Branch to a nearby `j` |
| `jump offset N does not fit in 12 trits` | `j`/`jal` target too far |
| `undefined label 'x'` | a branch or jump to a label that does not exist |
| `undefined label or constant 'x'` | `li` with a name that is neither a label nor a constant |
| `label 'x' defined twice` | two labels with the same name |
| `value N does not fit in a word (+-193710244)` | a `.word` or `li` number beyond a word |
| `bad memory operand 'x', expected imm(reg)` | a `ld`/`st` operand that is not `offset(register)` |

### Faults while running

A fault stops the machine. The state shows `FAULT`, and the console shows the
reason and the address of the instruction (`pc`):

| Message | Cause |
|---|---|
| `read from unmapped address N` | a `ld` from an address that is not RAM, screen or a readable port. Typical cause: a wild or negative pointer |
| `write to unmapped or read-only address N` | a `st` to nowhere, or to a read-only port (`KEY`, `CYCLES`, `VIDEO_W`, `VIDEO_H`, `MEM_SIZE`, `TIME`) |
| `instruction fetch from unmapped address N` | the program counter left RAM, usually after `ret` with a damaged `ra` |
| `illegal opcode N` | the machine tried to execute data (a missing `halt` before data) |
| `disk pointer N outside 0..M` | a disk access past the end |
| `illegal system call N` | the machine executed a word with opcode SYS and a code other than 0 (halt), 1 (print) or 2 (wait). Usually data being executed after a missing halt |

### Common mistakes

- **Data after code without a `halt`.** The machine runs into the data and
  faults with illegal opcode or illegal system call.
- **A function that calls another but does not save `ra`.** The second `call`
  overwrites `ra`, and `ret` then jumps to the wrong place, often looping forever.
- **`st` operand order.** The value comes first: `st a0, 0(t1)`.
- **Forgetting `sp` outside the window.** In plain Python use, `sp` is 0 until
  you set it.
- **Using `tand`/`tor` as numeric min/max.** They work on trits, not numbers.
- **Hard-coded screen sizes.** Use `SCREEN_W`, `SCREEN_H`, `SCREEN_CX`, `SCREEN_CY`.
- **Assuming a `t` register survives a call.** It does not: the callee may use
  it freely. Keep anything you need across a call in an `s` register or on the
  stack. (The keyboard example in section 9.3 keeps the key in `s2` for exactly
  this reason.)
- **Overflow is silent.** `add`, `sub`, `mul`, `addi` and shifts wrap around at
  18 trits and never report it. Comparisons, however, are exact.
- **The stack has no guard.** It grows down from the top of RAM, and if it
  collides with your program or data it corrupts them without warning.
- **Strings are one word per character**, plus the 0 terminator.
- **A constant must be defined before use.** `.equ` only affects the lines below it.
- **Quotes inside `.string` text are not supported**, and there are no escapes
  other than `\n`. A `;` or `#` inside the quotes is fine.

---

## Appendix A: instruction encoding

You never need this to write programs. It is here for the curious and for
anyone building tools.

Every instruction is **18 trits**. Trit 0 is the least significant one.
Fields are stored low to high (`op` occupies trits 0 to 2) and are written here
with the most significant trit first within each field.

| Format | trits 0-2 | 3-5 | 6-8 | 9-11 | 12-14 | 15-17 | Instructions |
|---|---|---|---|---|---|---|---|
| **R** | op | rd | rs1 | rs2 | funct | 000 | `add sub mul cmp tand tor shl shr` |
| **I** | op | rd | rs1 | imm (trits 9-17, 9 trits) | | | `addi shli shri lui ld jalr` and `halt`/`print` |
| **S** | op | rs2 (the data) | rs1 (the base) | imm (trits 9-17) | | | `st` |
| **B** | op | rs1 | rs2 | cond (trit 9) | offset (trits 10-17, 8 trits) | | `beq bne blt bge bgt ble` |
| **J** | op | rd | offset (trits 6-17, 12 trits) | | | | `jal` |

The same fields are always in the same places, which keeps the decoder simple.

**Opcodes** (the 3-trit field, as a signed value):

| Opcode | Value | Trits | | Opcode | Value | Trits |
|---|---|---|---|---|---|---|
| `SYS` | 0 | `000` | | `LD` | -3 | `0-0` |
| `OP` | +1 | `00+` | | `ST` | +4 | `0++` |
| `ADDI` | -1 | `00-` | | `BR` | -4 | `0--` |
| `LUI` | +2 | `0+-` | | `BRN` | +5 | `+--` |
| `SHLI` | -2 | `0-+` | | `JAL` | -5 | `-++` |
| `SHRI` | +3 | `0+0` | | `JALR` | +6 | `+-0` |

An all-zero word is `SYS` with immediate 0, which is `halt`. For `SYS`, the
immediate selects the call: 0 is halt, 1 is print (printing the register in the rs1 field) and 2 is wait. Any other code is a fault.

**ALU functions** (R format, the `funct` field): `add` 0, `sub` +1, `mul` -1,
`cmp` +2, `tand` -2, `tor` +3, `shl` -3, `shr` +4.

**Branch conditions.** `BR` jumps if the three-way compare of `rs1` and `rs2`
equals the `cond` trit, and `BRN` jumps if it differs:

| Instruction | Opcode | cond |
|---|---|---|
| `beq` | BR | 0 |
| `blt` | BR | -1 |
| `bgt` | BR | +1 |
| `bne` | BRN | 0 |
| `bge` | BRN | -1 |
| `ble` | BRN | +1 |

**Register fields.** A register number `n` is stored as a signed value, so that
number 0 (`zero`) is all-zero trits: 0, +1, -1, +2, -2, and so on.

| Reg | Field | | Reg | Field | | Reg | Field |
|---|---|---|---|---|---|---|---|
| `zero` | 0 | | `t0` | +5 | | `s1` | +9 |
| `ra` | +1 | | `t1` | -5 | | `s2` | -9 |
| `sp` | -1 | | `t2` | +6 | | `s3` | +10 |
| `a0` | +2 | | `t3` | -6 | | `s4` | -10 |
| `a1` | -2 | | `t4` | +7 | | `s5` | +11 |
| `a2` | +3 | | `t5` | -7 | | `s6` | -11 |
| `a3` | -3 | | `t6` | +8 | | `s7` | +12 |
| `a4` | +4 | | `s0` | -8 | | `s8` | -12 |
| `a5` | -4 | | | | | `s9` | +13 |
| | | | | | | `s10` | -13 |

**A worked encoding.** `addi a0, zero, 5` is stored as

```text
op    rd    rs1   imm (9 trits, as three groups)
00-   0+-   000   +--  000  000
```

`00-` is `ADDI` (-1), `0+-` is register `a0` (+2), `000` is `zero`, and the
immediate is 5 = 9 - 3 - 1 = `+--` in its lowest three trits. To see the encoding of
your own program, in Python:

```python
from trisc import listing
from machine import Machine

source = "li a0, 5\nhalt"
listing(source, Machine().constants())
```

---

## Appendix B: cheat sheet

```text
REGISTERS   zero ra sp   a0-a5   t0-t6   s0-s10        (also x0 .. x26)

ALU         add sub mul cmp tand tor shl shr           rd, rs1, rs2
ALU imm     addi shli shri                             rd, rs1, imm      imm: -9841..9841
            lui                                        rd, imm           rd = imm * 3^9
MEMORY      ld  rd,  off(rs1)       st  rs2, off(rs1)  off: -9841..9841
BRANCH      beq bne blt bge bgt ble                    rs1, rs2, label   reach: +-3280
            beqz bnez bltz bgez bgtz blez              rs, label
JUMP        jal rd, label   jalr rd, rs1, imm   j label   call label   ret
SYSTEM      halt            print rs        wait (idle until a key)
OTHER       li rd, value    mv rd, rs   neg rd, rs   nop

DIRECTIVES  .equ NAME, value   .word a, b, label   .string "text"   .tstring "text"
            .space n   .org addr
COMMENTS    ; ...   or   # ...

DEVICES     SCREEN + y*SCREEN_W + x    pixel = R + 243G + 59049B, each -121..+121
            KEY (ld)   CONSOLE (st)   DISK_ADDR (ld/st)   DISK_DATA (ld/st)   CYCLES (ld)
            VIDEO_W VIDEO_H MEM_SIZE (ld): screen size and RAM size, read at run time
            RANDOM (ld: next random word, st: seed)   TIME (ld: seconds since reset)
MEMORY OP   off may be a label: ld t0, var(zero) for variables below 9842

COLOURS     BLACK WHITE GRAY RED GREEN BLUE YELLOW CYAN MAGENTA   G_STEP B_STEP
SCREEN      SCREEN SCREEN_W SCREEN_H SCREEN_SIZE SCREEN_CX SCREEN_CY
```
