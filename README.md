# TRISC: a balanced-ternary computer in Python

TRISC is a small simulated computer whose numbers are written in **base 3** instead
of base 2. It has a RISC-style CPU, RAM, a pixel screen, a keyboard, a console and a
disk, an assembler to program it with, and a window that lets you watch it work.

Everything is plain Python with no third-party packages. The window uses `tkinter`,
which ships with Python. An optional C module (`_trisc_fast.c`, one command to build)
runs the CPU about 100 times faster: hundreds of millions of instructions per second.

- **To run it:** see [Quick start](#1-quick-start).
- **To write programs for it:** see [INSTRUCTIONS.md](INSTRUCTIONS.md), the complete
  assembly guide.
- **To boot its operating system, TriDOS:** `python3 mkdisk.py` then
  `python3 app.py --boot`. It has a file system, a command shell, and an assembler
  that runs `.TASM` programs straight from the disk. See [TRIDOS.md](TRIDOS.md).

> TRISC runs on ordinary binary hardware, so it is an **emulation**: you get a
> ternary *architecture* to design for and experiment with, but no speed or
> efficiency advantage. That would need real ternary hardware.

**Contents**

1. [Quick start](#1-quick-start)
2. [The window](#2-the-window)
3. [Balanced ternary in two minutes](#3-balanced-ternary-in-two-minutes)
4. [The machine](#4-the-machine)
5. [Writing and running programs](#5-writing-and-running-programs)
6. [How the code is organised](#6-how-the-code-is-organised)
7. [Design notes](#7-design-notes)
8. [Extending TRISC](#8-extending-trisc)
9. [Limitations](#9-limitations)
10. [Troubleshooting](#10-troubleshooting)
11. [Reference: files and formats](#11-reference-files-and-formats)

---

## 1. Quick start

**Requirements:** Python 3.9 or newer (developed and tested on 3.9 and 3.12) with `tkinter`.
Windows and macOS installers include it. On Linux you may need a package, see
[Troubleshooting](#10-troubleshooting).

Put these files in one folder:

```text
trisc.py   machine.py   samples.py   app.py   run.py   _trisc_fast.c   build.py
```

For TriDOS, also `mkdisk.py`, `tridosfs.py` and the `tridos/` folder.

then, once, build the fast CPU engine (needs a C compiler: gcc or clang on
Linux/macOS, Visual Studio Build Tools plus `pip install setuptools` on Windows):

```text
python3 build.py
```

and run:

```text
python3 app.py
```

The first console line says which engine is in use. If the build was skipped or
failed, TRISC still works with the pure-Python engine, just slower (see
[Speed](#speed)). Rebuild after changing `_trisc_fast.c` or switching to another
Python version.

The window opens and starts the "Color pattern" sample. Things to try first:

- Pick a different program from the drop-down at the top left (it loads and runs at once).
- Drag the **clock slider** in the Virtual CPU panel. Lower it to about 1 kHz and
  watch the colour pattern fill in row by row.
- Choose **Bouncing square**, then change the clock and see the frame rate follow.
- Change **Pixel size** above the screen, or **Resolution**.
- Open **Editor...**, change some assembly, and click **Assemble & Run**.

### Command-line options

| Option | Default | Meaning |
|---|---|---|
| `--ram N` | 19683 (3⁹) | RAM size in words (64 to 100000) |
| `--disk N` | 59049 (3¹⁰) | disk size in words |
| `--disk-file PATH` | `disk.tdsk` | host file that stores the disk |
| `--boot [PATH]` | | boot from a disk image at start, like a PC: `tridos.tdsk` next to `app.py` unless a path is given. Changes the defaults below to 320x240, 3×, full speed. |
| `--hz N` | 100000 | initial CPU clock, in instructions per second (the slider goes up to 1 GHz) |
| `--res WxH` | `160x120` | virtual screen resolution, for example `640x480` |
| `--scale N` | 4 | real pixels per virtual pixel (`1` is one to one) |

```text
python3 app.py --res 640x480 --scale 1      # one virtual pixel = one real pixel
python3 app.py --ram 6561 --hz 2000         # small, slow machine
python3 app.py --boot                       # boot TriDOS (build it first: python3 mkdisk.py)
```

### Headless options

```text
python3 run.py prog.tasm [--max-cycles N] [--keys "text\n"] [--seed N]
                         [--res WxH] [--ram N] [--screenshot out.ppm] [--stats]
                         [--disk-file F [--save-disk]] [--engine python]
python3 run.py - < prog.tasm            # source from stdin
python3 run.py --boot [DISK] --keys "VER\n"   # headless TriDOS
```

---

## 2. The window

```text
+---------------------------------+----------------------------------------------+
| [sample          v][Edit][Open] | Resolution [160x120 v] Pixel [4x v]          |
| [Pause] [Step] [Reset]          |      640 x 480 px on your screen             |
| Virtual CPU                     | +--------------------------------+           |
|   state, clock, cycles, pc      | |                                |           |
|   [clock slider]                | |      the virtual screen        |           |
| Virtual RAM                     | |                                |           |
|   size, in use, bar             | +--------------------------------+           |
| Virtual storage                 | Console                                      |
|   capacity, stored, bar         | > loaded Color pattern: 14 words             |
| [Stats|Registers|Help]          | 42                                           |
+---------------------------------+----------------------------------------------+
```

### Left side

| Area | What it shows or does |
|---|---|
| **Program drop-down** | choose a built-in sample. It loads and starts immediately. The last entry, **Boot from disk (TriDOS)**, boots the disk instead. |
| **Editor...** | open an assembly editor window with **Assemble & Run**. |
| **Open...** | load an assembly file from disk. |
| **Run / Pause** | start or stop the CPU. After a program has halted, **Run** restarts it. |
| **Step** | execute exactly one instruction (pauses first). |
| **Reset** | power-cycle: clears RAM, registers and screen, reloads the program. The disk is kept. |
| **Virtual CPU** | *State* (`RUNNING`, `WAITING for a key`, `READY`, `HALTED`, `BREAKPOINT`, `FAULT`), *Clock target* (from the slider), *Clock actual* (measured), *Cycles*, and the *Next instruction* with its address and, when known, its label (`388 (putc)`). |
| **Clock slider** | 1 Hz to 1 GHz on a logarithmic scale (to 10 MHz with the Python engine). One instruction is one cycle. The far right means "as fast as this computer can go". |
| **Virtual RAM** | size in words, trytes and KiT (19,683 words = 59,049 trytes = 486 KiT by default), words in use with the stack depth, a usage bar, and read/write counts. |
| **Virtual storage** | disk capacity (in words, trytes and KiT), words stored, a usage bar, read/write counts, **Save disk** and **Format** (erase everything). |
| **Stats tab** | the instruction mix (ALU, immediate, load, store, branch, jump, system) as bars and percentages, the share of branches taken, number of multiplications, pixel writes and device accesses. |
| **Registers tab** | all 27 registers as numbers. |
| **Debug tab** | **Break at**: an address or a label to stop before (the program pauses and the console says `break at ...`; **Run** or **Step** goes on). **Memory at**: 7 words from an address, a label, or `pc`, with their labels and disassembly (`>` marks the pc, `*` a breakpoint). |
| **Help tab** | memory map, colour format, keyboard codes and an assembly summary. |

### Right side

| Area | What it shows or does |
|---|---|
| **Resolution** | how many virtual pixels the screen has: 160×120, 320×240, 400×300 or 640×480. Changing it restarts the program. |
| **Pixel size** | how many real pixels each virtual pixel covers (1× to 8×). Changes instantly. Sizes that would not fit on your display are not offered. |
| **Screen** | the virtual screen. Click it before typing so the keyboard goes to the machine. |
| **Console** | text from `print` and from the console port, plus messages from the app (`> loaded ...`, `! FAULT: ...`). The last 500 lines are kept. |

The window size is the screen size multiplied by the pixel size, plus the side
panel. 640×480 at 1× and 160×120 at 4× both give a 640×480 screen.

### Keyboard

Keys go to the running program, not to the app, and only while it runs.

| Key | Code the program reads |
|---|---|
| printable characters | their character code (`a` = 97) |
| Left, Right, Up, Down | 1, 2, 3, 4 |
| Enter | 10 |
| Backspace | 8 |

---

## 3. Balanced ternary in two minutes

Ordinary ternary uses the digits 0, 1, 2. **Balanced** ternary uses **-1, 0, +1**
(written `-`, `0`, `+`). A digit is called a **trit**. Each position is worth a power
of 3, exactly as positions in decimal are worth powers of 10:

```text
        + - 0      =  1*9 + (-1)*3 + 0*1  =  6
```

| Number | Trits | | Number | Trits |
|---|---|---|---|---|
| 0 | `0` | | -1 | `-` |
| 1 | `+` | | -2 | `-+` |
| 2 | `+-` | | -3 | `-0` |
| 3 | `+0` | | -4 | `--` |
| 4 | `++` | | -5 | `-++` |
| 5 | `+--` | | | |
| 9 | `+00` | | | |
| 13 | `+++` | | | |

Handy properties, and where TRISC uses them:

| Property | Consequence in TRISC |
|---|---|
| **Negation is flipping every trit.** | There is no sign bit and no two's complement. `neg` flips the trits, and it is also the logical NOT. |
| **The sign is the top nonzero trit.** | Sign tests are trivial. |
| **A comparison has three outcomes** (less, equal, greater), and one trit holds that. | `cmp` returns -1/0/+1, and a branch condition is a single trit. |
| **Numbers are ordered like words in a dictionary.** The first differing trit from the top decides. | Comparison needs no subtraction and cannot overflow. |
| **Dropping the lowest trits rounds to the nearest integer.** | `shri` is a rounding divide by a power of 3, the same for positive and negative numbers. |
| **The range is symmetric.** | An 18-trit word holds -193,710,244 to +193,710,244, so negating never overflows. |

Sizes are measured in ternary units, never in bits or bytes:

| Unit | Size | Notes |
|---|---|---|
| **trit** | one ternary digit (-1, 0, +1) | the ternary counterpart of a bit |
| **tryte** | 6 trits, 729 values | the ternary counterpart of a byte (as on the Soviet Setun computer). A word is 3 trytes. |
| **KiT** (kilotrit) | 729 trits = 3⁶ | the power of 3 nearest 1000, as a KiB is the power of 2 nearest 1000 |

The default RAM is 19,683 words = 59,049 trytes = 354,294 trits = 486 KiT.

---

## 4. The machine

### 4.1 The CPU

| | |
|---|---|
| **Word size** | 18 trits = 3 trytes (±193,710,244). Instructions and data are both one word. |
| **Registers** | 27 (`zero`, `ra`, `sp`, `a0`-`a5`, `t0`-`t6`, `s0`-`s10`). `zero` always reads 0 and ignores writes. |
| **Addressing** | by word, not by tryte. |
| **Instruction length** | fixed: every instruction is exactly one word. |
| **Speed** | one instruction per cycle. The cycle rate is set by the clock slider. |
| **Arithmetic** | wraps silently at 18 trits. Comparisons are exact. |

On **reset**, all registers are 0 except `sp`, which is set to the top of RAM, the
program is loaded at address 0, and the program counter starts at 0. A word of all
zero trits is `halt`, so execution that runs into empty memory simply stops.

### 4.2 Instruction set at a glance

It follows RISC principles: fixed-length instructions, a few regular formats, only
`ld`/`st` touch memory, three-register arithmetic, many registers, and a
small core with convenience pseudo-instructions built on top.

| Group | Instructions |
|---|---|
| Arithmetic and logic | `add sub mul cmp tand tor shl shr` |
| With a constant | `addi shli shri lui` |
| Memory | `ld st` |
| Branches | `beq bne blt bge bgt ble` |
| Jumps | `jal jalr` |
| System | `halt print wait` |
| Pseudo-instructions | `nop mv neg li j call ret beqz bnez bltz bgez bgtz blez` |

There are 12 opcodes of 27 possible, so there is room to grow. Everything about
writing programs, with examples, is in [INSTRUCTIONS.md](INSTRUCTIONS.md).

### 4.3 Memory map

Addresses are word addresses. Reaching an address that nothing is mapped to stops the
machine with a **fault**.

| Address | What | Access |
|---|---|---|
| `0` to `RAM-1` | RAM (default 19683 words). The program is loaded at 0 and the stack grows downward from the top. | read/write |
| `100000` onward | **Screen**: `width × height` words, row by row, one word per pixel | read/write |
| `1000000` (`KEY`) | next key code, or 0 if none | read |
| `1000001` (`CONSOLE`) | print one character | write |
| `1000002` (`DISK_ADDR`) | disk position | read/write |
| `1000003` (`DISK_DATA`) | word at the disk position, then the position advances | read/write |
| `1000004` (`CYCLES`) | cycles so far (instructions executed, plus idle cycles in `wait`) | read |
| `1000005` (`VIDEO_W`), `1000006` (`VIDEO_H`) | screen width / height in pixels | read |
| `1000007` (`MEM_SIZE`) | RAM size in words | read |
| `1000008` (`RANDOM`) | next pseudo-random word; writing a word sets the seed | read/write |
| `1000009` (`TIME`) | whole seconds since the last reset | read |

RAM can be at most 100,000 words, and the screen at most 900,000 pixels, so neither
can overlap the next region.

### 4.4 Devices

**Screen and colour.** A pixel is one word. The lowest 15 trits are three 5-trit
channels, each from -121 to +121:

```text
word = R + 243*G + 59049*B        (G_STEP = 243, B_STEP = 59049)
```

That gives 243 levels per channel, shown as 8-bit brightness 0 to 255 (every level
a different value), and 14,348,907 colours. The balanced midpoint 0 is a medium
level, so `GRAY` is 0 and `BLACK` is -7174453 (all three channels at -121). Only the
low 15 trits matter, so bigger numbers wrap around. The screen starts black.

| `BLACK` | `WHITE` | `GRAY` | `RED` | `GREEN` | `BLUE` | `YELLOW` | `CYAN` | `MAGENTA` |
|---|---|---|---|---|---|---|---|---|
| -7174453 | 7174453 | 0 | -7174211 | -7115647 | 7115405 | -7115405 | 7174211 | 7115647 |

**Keyboard.** Key presses wait in a queue of up to 64. Reading `KEY` takes one out,
or returns 0 if the queue is empty, so programs poll.

**Console.** Storing a character code to `CONSOLE` prints that character. The `print`
instruction prints a number and a newline.

**Disk.** A long row of words that survives resets. `DISK_ADDR` is a position, and
`DISK_DATA` reads or writes the word there and then advances the position, which
makes sequential access easy. The disk is backed by the file `disk.tdsk`: half a
second after a program changes the disk, the app writes it to that file (and **Save
disk** writes it at once). If the file is rebuilt on the host meanwhile (for example
by `mkdisk.py`), booting reads it again.

**Cycle counter.** Loading `CYCLES` returns the number of cycles so far, for timing:
one per instruction executed, plus the cycles spent idling in `wait`.

**Screen and memory size.** Loading `VIDEO_W`, `VIDEO_H` and `MEM_SIZE` returns the
screen size in pixels and the RAM size in words. Ordinary programs get these as
constants (`SCREEN_W` and so on) when they are assembled; code built once and loaded
from disk, like TriDOS, asks the machine at run time instead.

**Booting.** `Machine.boot()` (the **Boot from disk** entry, or `--boot`) works like a
PC's BIOS: if the last word of disk sector 0 (words 0 to 242) is the boot signature
(all 18 trits `+`), the sector is copied to address 0 and started there. What happens
next is up to that code; see [TRIDOS.md](TRIDOS.md).

**Random numbers.** Loading `RANDOM` returns the next word of a xorshift generator,
uniform over the whole word range. Storing a word to `RANDOM` seeds it, and Reset
reseeds it with 0, so a run repeats exactly unless the program seeds it from
something that changes. `shri a0, a0, 17` turns a random word into a uniform
random trit (-1, 0 or +1).

**Time.** Loading `TIME` returns whole seconds of wall-clock time since the last
reset. It keeps counting while the machine is paused, so unlike `CYCLES` it is not
reproducible from run to run.

### 4.5 Resolution and pixel size

These are two independent settings.

| Setting | Changes | Effect |
|---|---|---|
| **Resolution** | the virtual screen: how many pixels the program has | restarts the program, because `SCREEN_W`/`SCREEN_H` are part of the compiled code |
| **Pixel size** | how big each virtual pixel looks on your real display | instant, no restart |

Resolution must be at least 96 on each side and at most 900,000 pixels in total.
Programs should use the predefined names `SCREEN_W`, `SCREEN_H`, `SCREEN_CX` and
`SCREEN_CY`, never hard-coded sizes, so they work at any resolution.

---

## 5. Writing and running programs

### In the window

1. Click **Editor...**, write or paste assembly, click **Assemble & Run**. If the
   assembler finds a mistake, a dialog shows the line number and the problem.
2. Or save a text file (the extension does not matter, `.tasm` is a good choice) and
   use **Open...**.
3. **Step**, the Registers tab and the **Debug** tab are the debugger: set
   breakpoints by address or label, step through the program, and watch the
   registers, memory and the *Next instruction* line.

### The built-in samples

| Sample | What it shows |
|---|---|
| Hello (console) | a function that prints a string through the console port |
| Color pattern (x*y) | filling the screen, and how large numbers wrap around a colour channel |
| Gradient (243 levels) | all 243 levels of red and green, and scaling without a divide instruction |
| Ternary carpet | a Sierpinski carpet computed from the balanced trits of x and y |
| Bouncing square | animation without flicker, using the clock to set the frame rate |
| Disk run counter | a count that survives Reset and closing the app (run it repeatedly) |
| Echo keyboard | polling the keyboard and echoing keys to the console |
| Factorial (recursive) | function calls, the stack, and `print` |

The sources are in `samples.py`.

### From Python, without a window

The machine has no GUI code, so you can run it from a script or test it:

```python
from machine import Machine

m = Machine(disk_path="scratch.tdsk")             # default 160x120, 19683 words of RAM
m.load("li a0, 6\nli a1, 7\nmul a2, a0, a1\nprint a2\nhalt")
m.run_cycles(1_000_000, float("inf"))             # (instructions, deadline in perf_counter time)
print(m.console.take())                           # '42\n'
print(m.state, m.cpu.cycles)                      # HALTED 5
```

Useful pieces of the `Machine` object:

| Member | Meaning |
|---|---|
| `Machine(ram_words, disk_words, disk_path, resolution)` | construct a machine |
| `load(source)` | assemble and load. Raises `SyntaxError` with a line number on a mistake |
| `reset()` | power-cycle (the disk is kept) |
| `step()` / `run_cycles(n, deadline)` | execute one instruction / up to `n` instructions (`deadline` in `perf_counter` time) |
| `state`, `fault`, `stopped` | `READY`, `HALTED`, `FAULT`, `NO PROGRAM`, and the fault message |
| `console.take()` | text printed since the last call |
| `screen.pix`, `screen.w`, `screen.h` | pixel values (an `array`, row by row) and the size |
| `cpu.regs`, `cpu.pc`, `cpu.cycles` | registers as integers, program counter, cycle count (`cpu.R` gives the registers as trit lists) |
| `push_key(code)` | queue a key press |
| `set_resolution(w, h)` | change the screen (re-assembles the program) |
| `save_disk()` | write the disk to its file |
| `boot()` | power on from the disk: sector 0 runs at address 0 (raises `ValueError` if the disk has no boot signature). `reset()` then boots again. |
| `set_breakpoint(addr)`, `clear_breakpoints()`, `resume()` | stop before `addr`; `cpu.hit_break` says a run stopped there, and `resume()` lets the next run pass it |
| `symbols`, `where(addr)`, `resolve(text)` | labels of the loaded program (or the booted disk's `.sym` file): `where(390)` gives `'putc+2'`, `resolve('putc')` gives `388` |
| `cpu.waiting` | the last run ended idling in `wait` for a key |

For just the CPU on an unbounded memory, with printed numbers collected in a list:

```python
from trisc import TriscVM, assemble

vm = TriscVM(assemble("li a0, 6\nli a1, 7\nmul a2, a0, a1\nprint a2\nhalt"))
vm.run()
print(vm.output)                                  # [42]
```

To see how a program is encoded or to disassemble a word:

```python
from trisc import listing, disasm
from machine import Machine

listing("li a0, 5\nhalt", Machine().constants())
```

For plain scripting, `run.py` saves writing the `Machine` boilerplate.

---

## 6. How the code is organised

| File | Role |
|---|---|
| `trisc.py` | the **language and the CPU**: trit arithmetic, the instruction set and its encoding, the assembler, the `CPU` (with its pure-Python engine), and the small `TriscVM`. Run it directly for three demo programs. |
| `_trisc_fast.c` | the **fast engine**: the same CPU loop in C, used automatically when built. |
| `build.py` | compiles `_trisc_fast.c` into a Python module next to it. |
| `machine.py` | the **computer around the CPU**: screen, console, keyboard queue, disk, the bus that maps them into the address space, and the `Machine` that ties it together. No GUI code. |
| `samples.py` | the example programs, as assembly text. |
| `run.py` | the **headless runner**: assembles a program (or boots TriDOS), runs it, prints the console and exits with a code for halt, fault or timeout. |
| `app.py` | the **window** (tkinter). It displays machine state and forwards clicks and keys. All behaviour lives in `machine.py`. |
| `INSTRUCTIONS.md` | the assembly language guide. |
| `tridos/` | **TriDOS**, the operating system: `boot.tasm` (boot sector), `kernel.tasm` (console, file system, shell, assembler), `font.txt` (the ternary console font), `files/` (the files put on a new disk). |
| `mkdisk.py` | builds the bootable disk image `tridos.tdsk` and its symbol file `tridos.sym`, keeping the files already on it. |
| `tridosfs.py` | the TriDOS file system from the host: list, copy in and out, delete. |
| `TRIDOS.md` | TriDOS: commands, file system, programs, system calls, how it boots. |
| `tests/` | the pytest suite: trit arithmetic, assembler errors, a fuzz test that both engines agree, the samples, TriDOS, disk saves and `run.py`. |
| `CONTRIBUTING.md` | what to change where, so both engines and both assemblers stay in step. |
| `LICENSE` | the MIT licence. |
| `disk.tdsk` | created at run time: the contents of the virtual disk. `disk.tdsk.bak` is the previous version, kept by each save. |
| `_trisc_fast.*.so` / `.pyd` | created by `build.py`: the compiled engine for this Python version. |

```text
        app.py  (window, clock, drawing)
           |
        machine.py  Machine -- Bus -- RAM / Screen / Keyboard / Console / Disk
           |            \
           |             CPU talks to everything only through the Bus
        trisc.py   CPU, assembler, trit arithmetic
           |
        _trisc_fast  (optional) the CPU loop in C, same behaviour
```

### What happens in one tick of the window

About every 4 ms the app does the following:

1. **Pay the CPU its cycles.** The clock slider gives a rate in instructions per
   second. The app works out how many instructions are owed since the last tick
   and runs them, but never for more than about 10 ms in one go, so the window
   stays responsive. If the Python simulation cannot keep up with the target, the
   *actual* clock shows the lower real rate.
2. **Collect output.** New console text is appended to the console.
3. **Redraw the screen** at most about 30 times a second. The screen remembers which
   rows changed, and only those are sent to Tk. A per-frame limit on rows keeps
   large screens smooth: leftover rows are drawn on the next frame.
4. **Refresh the panels** about every 150 ms.

### Inside the CPU

The assembler and the documentation think in trits, but inside the CPU a word is
a plain integer that is always kept in -193,710,244..+193,710,244, the exact range
of 18 trits. "Wrapping" an integer into that range is the same as keeping its lowest
18 trits, and dropping low trits is the same as a rounding division by a power of 3.
So `add`, `mul`, `cmp`, the shifts and the rest give exactly the results digit-by-digit
trit arithmetic would, at integer speed. Only `tand`/`tor` work trit by trit.

`CPU.run_cycles` runs the instruction loop in one of two engines:

| Engine | When | Speed (typical) |
|---|---|---|
| **C** (`_trisc_fast`) | after `python3 build.py` | 300+ million instructions/s headless, about 200 MHz in the window |
| **Python** (`CPU._run_py`) | without the compiled module, or with `trace=True` | 3 to 4 million instructions/s |

Both work on the same state, so they can be mixed freely and give identical results:

- **RAM and the screen are flat arrays** (`bus.ram`, `screen.pix`, both `array('i')`),
  which the C engine reads and writes directly. A byte per screen row
  (`screen.dirty`) records which rows need repainting.
- **Decode cache.** Each address's instruction is decoded once and remembered; a
  store to that address forgets it, so self-modifying code still works.
- **Device ports** are handled by `Bus.read_io` / `Bus.write_io` in Python. Polling an
  empty keyboard queue and reading `CYCLES` are answered inside the C loop, so busy-wait
  loops stay fast.
- A fault raises `BusFault` or `RuntimeError` with the program counter left on the
  faulting instruction. That is how a fault is reported without crashing the app.

### The assembler

The assembler makes two passes over the source. Pass 1 collects labels and
constants and counts how many words each line produces (a pseudo-instruction may
become one or two instructions). Pass 2 expands the pseudo-instructions and encodes
every instruction, computing branch offsets from the label addresses. Errors carry a
line number.

---

## 7. Design notes

**Why 18 trits per word.** An instruction must fit in one word. With 3-trit
register fields (27 registers), an arithmetic instruction needs an opcode, three
registers and a function code, and a constant-carrying instruction needs an opcode,
two registers and a constant. At 18 trits the constant gets 9 trits (±9,841), and a
full word splits into exactly 9 + 9 trits for loading large values. Fewer trits would
leave almost no room for constants. More would cost more with no benefit for this design.
(`W` is not yet a single setting: the field positions in `trisc.py` use literal
numbers, see [Extending](#8-extending-trisc).)

**One layout for all instructions.** Fields sit in the same trit positions in every
format, so the decoder is simple and the listing is easy to read.

**The branch condition is a trit.** `BR` branches if the three-way compare equals a
trit, and `BRN` if it differs. Two opcodes give all six comparisons.

**Comparing without subtracting.** Because balanced numbers sort like dictionary
words, `compare` scans from the top trit until two differ. It cannot overflow, unlike
comparing by subtracting.

**Loading constants.** `li` splits a number into upper and lower 9 trits, and the
lower part is already signed, so no correction step is needed. (Binary RISC machines
must adjust the upper half when the lower half is negative.)

**Five trits per colour channel.** 3^5 = 243 levels is the closest a whole number of
trits gets to the 256 of an 8-bit channel, and three channels (15 trits) still fit in
one 18-trit word. Pixel channels use the full balanced range -121 to +121, which keeps
all 14,348,907 colours, but means 0 is medium grey. The screen is therefore
initialised to `BLACK` (-7174453) and not to 0.

**The window draws with binary images.** Changed screen rows are converted to RGB
bytes (in C when the fast engine is built) and handed to Tk as a PPM image, so a full
640×480 frame takes a few milliseconds.

**Memory is a flat array.** RAM is one integer per word (4 bytes each, so even the
largest RAM is only 400 KB). An untouched word reads as zero, which is `halt`. A
separate byte per word records whether anything was ever stored there, and the
"words in use" figure counts those.

**Device ports sit above the largest possible screen.** The ports were moved to
address 1,000,000 so they can never collide with screen memory at any supported
resolution.

**Errors are specific.** The assembler rejects out-of-range constants and offsets,
unknown labels, duplicate labels and oversized values instead of silently wrapping
or assembling address 0.

---

## 8. Extending TRISC

### Add a register-register instruction

Example: an `imax rd, rs1, rs2` that puts the numerically larger value in `rd`.

1. In `trisc.py`, append the name to the `FUNCT` list: `FUNCT = [..., "shr", "imax"]`.
   The assembler, the encoder and the disassembler pick it up from there.
2. In `CPU._run_py` (trisc.py), give it a branch in the `OP_OP` case, with
   `x`, `y` as the operand values: `elif f == len(FUNCT) - 1: v = max(x, y)`.
   Also add the name to the `F_ADD, F_SUB, ...` line if you like named constants.
3. In `_trisc_fast.c`, add `F_IMAX` to the `F_...` enum before `N_FUNCT`, and a case
   in the `OP_OP` switch: `case F_IMAX: v = x > y ? x : y; break;`. Rebuild with
   `python3 build.py`.

Results stay in range on their own if the operation cannot overflow; otherwise pass
them through `wrap`. There are 27 function codes available and 8 are used.

### Add an instruction of a new shape

1. Add its name to `OPNAMES` (there are 27 opcode values, 12 used).
2. Add an encoder in the encoding section and a case in `encode_core`.
3. Add its behaviour to `CPU._run_py`, and as a `case` in the `switch` of
   `_trisc_fast.c` (with an `OP_...` entry in its enum), then rebuild.
4. Add a line to `disasm`.
5. If it is a new `SYS` code, add it to the allowed list in both engines (and to `SYS_*` in `trisc.py`), otherwise it faults as `illegal system call`.

Running the same programs with and without the compiled module, and comparing
registers and memory, is a quick check that both engines agree.

### Add a device

In `machine.py`:

1. Define a port address above the screen region (alongside `KEY_PORT` and friends).
2. Handle the address in `Bus.read_io` and/or `Bus.write_io`.
3. Add the name to `Machine.constants()` so programs can use it.

### Add a sample program

Add an entry to the `SAMPLES` dictionary in `samples.py`. It appears in the
drop-down automatically.

### Change the word size

Not a one-line change. The register, opcode and immediate fields are placed with
literal trit numbers in `trisc.py` (the slices in `decode`, the `enc_*` functions,
the `9` in `lui` and `li`, and the limits). A cleaner design would derive them from
named constants. This is a worthwhile refactor if you want to experiment with other sizes.

---

## 9. Limitations

- **No hardware division or modulo.** Use `shri` for powers of 3, or a software
  routine (an example is in INSTRUCTIONS.md).
- **No interrupts or timers.** Programs poll the keyboard (with `wait` to idle in
  between). `CYCLES` and `TIME` can be used for timing. So TriDOS is single-tasking, like MS-DOS.
- **No memory protection.** A program can overwrite anything, the OS included.
- **Word addressing only.** Trytes cannot be addressed one by one, and there is no floating point.
- **No stack protection.** The stack grows down from the top of RAM and nothing stops it
  colliding with your program or data.
- **One word per pixel and per character**, which is simple but not compact.
- <a id="speed"></a>**Speed depends on the engine.** With the C engine, a few hundred million
  instructions per second headless, and about 200 million in the window (the rest of
  the time goes to drawing and keeping the window responsive). With the pure-Python
  engine, 3 to 4 million. Device accesses other than `KEY`/`CYCLES` polling go through
  Python and cost more. A full redraw of a large screen is also costly.
- **The disk is saved as a text file**, half a second after a program changes it.
  Killing the app within that half second loses the last change, but never
  corrupts the file: saves are atomic, and the previous version is kept as
  `disk.tdsk.bak`.
- **The window layer has the least automated testing.** The assembler, CPU and
  devices are checked headless. The Tk calls themselves were not exercised by
  automated tests, so a Tk-specific problem on your platform is possible.

---

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| `No module named 'tkinter'` | Install tkinter. Debian/Ubuntu: `sudo apt install python3-tk`. Fedora: `sudo dnf install python3-tkinter`. macOS with Homebrew: `brew install python-tk`. On Windows, make sure tcl/tk was ticked in the Python installer. |
| The window is bigger than my display | Choose a smaller **Pixel size**, or start with `--scale 2` or `--scale 1`. |
| Typing does nothing | Click the screen first, and make sure the program is running (and actually reads `KEY`). |
| State shows `FAULT` | The console tells you what and where, for example `read from unmapped address -1 (pc=7)`. Check the pointer that program line uses. |
| An error dialog when loading | The assembler found a mistake. The dialog gives the line number and the reason. See the error table in INSTRUCTIONS.md. |
| The program ends right away | It ran off the end, or into data. Put a `halt` before your data. |
| Nothing moves or draws | The clock may be very low (the slider), or the program is paused. |
| The actual clock is below the target | The computer cannot simulate that fast. With the Python engine, build the C engine (`python3 build.py`). |
| Console says `CPU engine: Python` | The compiled module is missing, or was built for another Python version. Run `python3 build.py`. |
| `build.py` fails | Install a C compiler (`gcc`, or Xcode command line tools on macOS, or Visual Studio Build Tools on Windows). The app works without it. |
| I want to start with an empty disk | Press **Format**, or delete `disk.tdsk`. |
| The disk file is somewhere unexpected | It is created in the folder you start the app from. Use `--disk-file` to choose a path. |

---

## 11. Reference: files and formats

**Disk file (`disk.tdsk`).** A JSON text file with only the non-zero words:

```json
{"capacity": 59049, "data": {"0": 7, "1": -3}}
```

Each save writes a temporary file, then renames it over `disk.tdsk`, keeping the
previous version as `disk.tdsk.bak`. On start the app loads the disk file if it
exists. If the file is corrupt, the `.bak` copy is loaded and put back in place.
If neither can be read, the disk starts empty.

**Self-test.** A quick check that the trit arithmetic agrees with ordinary integers:

```python
import random
from trisc import from_int, to_int, add, sub, mul, compare

wrap = lambda n: to_int(from_int(n))          # what an 18-trit word does to n
for _ in range(2000):
    a, b = random.randint(-10**8, 10**8), random.randint(-10**8, 10**8)
    A, B = from_int(a), from_int(b)
    assert to_int(add(A, B)) == wrap(a + b)
    assert to_int(sub(A, B)) == wrap(a - b)
    assert to_int(mul(A, B)) == wrap(a * b)
    assert compare(A, B) == (a > b) - (a < b)
print("ok")
```

**Demo programs.** Running `python3 trisc.py` prints an annotated listing of a tiny
program and runs three demos (iterative factorial, recursive factorial, array sum).

**Assembly language.** Everything about writing programs is in
[INSTRUCTIONS.md](INSTRUCTIONS.md).
