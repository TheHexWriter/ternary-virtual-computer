# TriDOS: an operating system for the TRISC machine

TriDOS is a small single-tasking operating system for TRISC, in the spirit of
MS-DOS. It boots from the virtual disk, draws its own text console on the pixel
screen with a ternary font, keeps files in a file system on the disk, and runs
programs. Programs are written in TRISC assembly: TriDOS **assembles `.TASM` files
itself**, with an assembler written in TRISC assembly, and runs the result.

```text
TriDOS 0.2 - a balanced ternary operating system
------------------------------------------
Memory  19683 words, kernel at 243-5478
Screen  320x240 pixels, 53x24 characters
Disk    5 files, 46656 words free

Type HELP for the commands.

T:\> hello
Hello from a program TriDOS assembled itself!
T:\> dir
ARGS.TASM       725 words
COLORS.TASM    1658 words
HELLO.TASM      301 words
NOTE.TASM      1624 words
README.TXT      641 words
5 files, 46656 words free
T:\> _
```

**Contents**

1. [Running it](#1-running-it)
2. [Commands](#2-commands)
3. [Writing a program](#3-writing-a-program)
4. [System calls](#4-system-calls)
5. [The file system](#5-the-file-system)
6. [Files from the host](#6-files-from-the-host)
7. [The assembler inside TriDOS](#7-the-assembler-inside-tridos)
8. [How it boots, and the memory map](#8-how-it-boots-and-the-memory-map)
9. [The console and the ternary font](#9-the-console-and-the-ternary-font)
10. [Changing and debugging TriDOS](#10-changing-and-debugging-tridos)
11. [Limits](#11-limits)
12. [Roadmap](#roadmap)

---

## 1. Running it

```text
python3 mkdisk.py          # build the disk image tridos.tdsk (and tridos.sym)
python3 app.py --boot      # boot it
```

`--boot` starts at 320×240 pixels shown 3× (53×24 characters) at full speed.
Any resolution works, because TriDOS asks the machine for the screen size when it
boots: 160×120 gives 26×12 characters, 640×480 gives 106×48.

In a running app, **Boot from disk (TriDOS)** at the end of the program list does
the same. **Reset** boots again; changing the resolution reboots too.

Click the screen, then type. Enter ends a line, Backspace corrects it. While
TriDOS waits for a key, the CPU state shows `WAITING for a key`: the `wait`
instruction idles the CPU, so a waiting TriDOS costs almost no host CPU time.

**Files are kept.** Half a second after TriDOS changes the disk, the app writes it
to `tridos.tdsk`, so files survive closing the app. Running `mkdisk.py` again
rebuilds the kernel but keeps the files on the disk (`--fresh` starts over).

**Headless.** `python3 run.py --boot --keys "DIR\n" --screenshot out.ppm`. TriDOS
draws text on the pixel screen rather than the console, so output from a boot run
comes from `--screenshot`. A boot run normally ends with exit code 4: once the keys
are used up, TriDOS sits at the prompt waiting for the next one.

---

## 2. Commands

Commands and file names may be typed in any case; file names are stored in
capitals.

| Command | What it does |
|---|---|
| `DIR` | list the files, their size in words, and the free space |
| `TYPE file` | show a text file |
| `WRITE file` | type in a text file, line by line. A line with just `.` ends it. Replaces a file of that name. |
| `COPY from to` | copy a file |
| `REN old new` | rename a file |
| `DEL file` (or `ERASE`) | delete a file |
| `RUN file [args]` | run a program: a `.TASM` source is assembled first, an `.EXE` is loaded as it is |
| `ASM file [out]` | assemble a `.TASM` file into an `.EXE` file (by default the same name with `.EXE`) |
| `ECHO text` | print the text |
| `MEM` | memory and disk space |
| `CLS` | clear the screen |
| `VER` | the TriDOS version |
| `HELP` | the list of commands |

**Typing a program's name runs it**, like in DOS: `HELLO` runs `HELLO`,
`HELLO.EXE` or `HELLO.TASM`, the first that exists. Words after the name are
passed to the program: `ARGS one two`.

The disk comes with:

| File | What it is |
|---|---|
| `README.TXT` | a short introduction: `TYPE README.TXT` |
| `HELLO.TASM` | the smallest program |
| `ARGS.TASM` | prints the words typed after its name |
| `NOTE.TASM` | adds a line to `NOTES.TXT`: reads the file, adds to it, saves it |
| `COLORS.TASM` | fills the screen with 243 levels per colour channel; any key returns |

---

## 3. Writing a program

The quickest way, all inside TriDOS:

```text
T:\> write my.tasm
Type the text. A line with just . ends it.
        li   a0, msg
        jalr ra, zero, SYS_PUTS
        jalr zero, zero, SYS_EXIT
msg:    .string "Mine works!\n"
.
119 words saved to MY.TASM
T:\> my
Mine works!
```

For longer programs, write them in an editor on the host and copy them onto the
disk with `tridosfs.py` (section 6).

A program is ordinary TRISC assembly ([INSTRUCTIONS.md](INSTRUCTIONS.md)), with
these differences:

- It is **assembled to address 6561** (3⁸, `PROG_START`) and started there. No
  `.org` is needed.
- It **starts with** `a0` = the number of words on the command line and `a1` = the
  address of a list of their addresses. Word 0 is the program's name; each word
  is a string with one character per word, ending with 0.
- It **ends** with `jalr zero, zero, SYS_EXIT`, from anywhere, whatever is on the
  stack. Or with `ret`, if it kept `ra` (and `sp`). Do not use `halt`: that stops
  the whole machine.
- **Memory** from the end of the program up to `PROG_END` is free for its data.
  The stack is above that.
- **Names it knows**, besides its own labels and constants:

| Names | Values |
|---|---|
| `SYS_PUTC` ... `SYS_PUTT` | the system call addresses (section 4) |
| `PROG_START`, `PROG_END` | 6561, and the end of the free memory |
| `SCREEN`, `SCREEN_W`, `SCREEN_H`, `SCREEN_SIZE`, `SCREEN_CX`, `SCREEN_CY` | the screen (as in the app) |
| `KEY`, `CONSOLE`, `DISK_ADDR`, `DISK_DATA`, `CYCLES`, `VIDEO_W`, `VIDEO_H`, `MEM_SIZE`, `RANDOM`, `TIME` | the device ports |
| `RAM_WORDS` | the RAM size |
| `BLACK`, `WHITE`, `GRAY`, `RED`, `GREEN`, `BLUE`, `YELLOW`, `CYAN`, `MAGENTA`, `G_STEP`, `B_STEP` | colours |

`RUN` assembles every time it runs a `.TASM` file, which takes about a
millisecond for a 100-line program. `ASM` makes an `.EXE` once, which then loads
without assembling.

---

## 4. System calls

The kernel starts with a table of jumps at a fixed place. A program calls the
kernel with **one instruction**, because `jalr` can reach any address up to 9841
from `zero`:

```asm
        li   a0, 65                 ; 'A'
        jalr ra, zero, SYS_PUTC     ; = jalr ra, zero, 244
```

| Address | Name | Arguments | Result |
|---|---|---|---|
| 243 | (entry) | | the boot sector starts the kernel here |
| 244 | `SYS_PUTC` | `a0` = character | |
| 245 | `SYS_PUTS` | `a0` = address of a string (one character per word, ending with 0) | |
| 246 | `SYS_GETC` | | `a0` = next key; waits for one, showing the cursor |
| 247 | `SYS_READLINE` | `a0` = buffer, `a1` = most characters | `a0` = length; the buffer gets the line and a 0 |
| 248 | `SYS_CLS` | | screen cleared, cursor to the top left |
| 249 | `SYS_PUTN` | `a0` = number | printed in decimal (with `-` if negative) |
| 250 | `SYS_COLOR` | `a0` = text, `a1` = background, `a2` = half-tone colour | |
| 251 | `SYS_EXIT` | | back to the shell (does not return) |
| 252 | `SYS_LOAD` | `a0` = file name, `a1` = buffer, `a2` = most words | `a0` = the file's size, or -1 if there is no such file. A file bigger than `a2` is cut off at `a2` words. |
| 253 | `SYS_SAVE` | `a0` = file name, `a1` = buffer, `a2` = words | `a0` = 0; -1 bad name, -2 directory full, -3 disk full. Replaces a file of that name. |
| 254 | `SYS_DELETE` | `a0` = file name | `a0` = 0, or -1 if there is no such file |
| 255 | `SYS_DIV` | `a0` / `a1` | `a0` = quotient (rounded toward zero), `a1` = remainder (with the sign of `a0`) |
| 256 | `SYS_FSIZE` | `a0` = file name | `a0` = size in words, or -1 |
| 257 | `SYS_PUTT` | `a0` = address of a `.tstring` (3 characters per word) | |

File names are strings like any other: one character per word, ending with 0.

**Calling convention**, for the kernel and for programs: arguments in `a0` to
`a5`, the result in `a0`, the return address in `ra`. A routine may change `a0`
to `a5` and `t0` to `t6`, and must keep `s0` to `s10` and `sp`. A routine that
calls others saves `ra` (and any `s` register it uses) on the stack first.

The table never moves, so these addresses stay valid as the kernel grows.

---

## 5. The file system

Everything is counted in powers of 3. A sector is 3⁵ = 243 words, and the disk
has 3⁵ = 243 sectors (59,049 words):

| Sectors | Contents |
|---|---|
| 0 | the boot sector; its last word is the boot signature |
| 1 to 26 | the kernel (loaded at address 243; up to 6,318 words) |
| 27 | the **FAT** (file allocation table): one word per sector |
| 28 | the **directory**: 27 entries of 9 words |
| 29 to 242 | file data: 214 sectors, 52,002 words |

**The FAT** says, for each sector, what follows it: `0` free, `-1` the last
sector of a file, `-2` reserved (sectors 0 to 28), or the number of the file's
next sector. A file is a chain of sectors through the FAT, as in MS-DOS.

**A directory entry** (9 words):

| Words | Contents |
|---|---|
| 0 to 3 | the name, 1 to 12 characters, **packed one character per tryte**, 3 to a word (lowest tryte first). An unused entry has word 0 = 0. |
| 4 | the size in words |
| 5 | the first sector (0 for an empty file) |
| 6 to 8 | reserved, 0 |

A name may use any printable character except the space; letters are stored as
capitals. Saving a file takes the lowest free sectors.

**Text files** have one character per word, as `.string` stores text (without the
final 0). A file of words is just as possible: `SYS_SAVE` stores any words.

**`.EXE` files** start with the word -193,710,244 (all 18 trits `-`), then the
code for address 6561 onwards. `RUN` tells them from source files by that first
word, not by the name.

---

## 6. Files from the host

`tridosfs.py` reads and writes the file system of a disk image:

```text
python3 tridosfs.py list                         # the files on tridos.tdsk
python3 tridosfs.py put game.tasm                # copy a host file onto the disk
python3 tridosfs.py put notes.txt NOTES.TXT      #   (under another name)
python3 tridosfs.py get NOTES.TXT notes.txt      # copy a file to the host
python3 tridosfs.py get HELLO.TASM               #   (or print it)
python3 tridosfs.py del OLD.TXT
```

`-d other.tdsk` works on another image. The app saves the disk half a second
after TriDOS changes it; then press **Reset** after `put`, so TriDOS reads the
disk file again.

`mkdisk.py` puts the files of `tridos/files/` on a new disk, and on an existing
disk adds those that are missing. Files already on the disk are kept.

---

## 7. The assembler inside TriDOS

TriDOS's assembler is about 1,070 words of TRISC code in the kernel, plus 390
words of tables. It reads
the source from the disk a line at a time, makes two passes like `trisc.py`, and
writes the code straight into memory at 6561. It knows the whole language:
every instruction and pseudo-instruction, labels, `.equ`, `.word`, `.string`,
`.tstring`, `.space` and `.org`.

**It gives the same code as `trisc.py`.** This was tested word for word on the
sample programs, a 1,200-line program, and 1,100 random programs that use every
instruction and directive. A program that one of them rejects, the other rejects
too.

Errors name the line:

```text
T:\> bad
line 2: unknown instruction 'frob'
T:\> bad2
line 1: undefined name 'nowhere'
```

How it works, briefly:

- **Names** (labels and constants) go in a table that grows down from
  `PROG_END` while the code grows up from 6561, so a program can have many names
  or much code. Each entry is 7 words: the name packed 3 characters per word
  (at most 15 characters), the value, and its kind.
- **Pass 1** counts sizes and records labels; **pass 2** encodes. A `li` takes one
  word for a number or constant that fits in 9 trits, and two for anything else,
  exactly as in `trisc.py`, so both passes agree.
- **Encoding** places each field by multiplying it by its power of 3: in
  balanced ternary, fields added together never interfere.
- **The upper and lower 9 trits** of a big `li` value come from one rounding
  shift: `shri` by 9 gives the upper part exactly, because dropping balanced
  trits rounds to the nearest.

One difference from the host's assembler: `-NAME` works for any constant, also a
negative one. (`trisc.py` now accepts that too.)

---

## 8. How it boots, and the memory map

Like a PC, in three stages:

| Stage | Code | What it does |
|---|---|---|
| 1. ROM | `Machine.boot()` in `machine.py` | Checks that the last word of disk sector 0 is the boot signature (all 18 trits `+`), copies sector 0 to address 0 and starts the CPU there. |
| 2. Boot sector | `tridos/boot.tasm` (64 words) | Prints a line on the machine's console port, copies the kernel from the disk to address 243, and jumps to it. |
| 3. Kernel | `tridos/kernel.tasm` | Reads the screen and memory size, sets up the console, checks the file system, prints the banner, and runs the shell. |

`mkdisk.py` builds the image: it packs the font into words, appends it and the
table of predefined names to the kernel source, assembles the kernel and the boot
sector, formats the file system, puts the files on it, and writes `tridos.tdsk`
plus `tridos.sym`, a list of all labels for the debugger.

Memory at the default 19,683 words of RAM (486 KiT):

| Addresses | Contents |
|---|---|
| 0 to 242 | the boot sector. Not needed after booting. |
| 243 to 257 | the system call table (fixed) |
| 258 to about 5478 | kernel code, variables, text, buffers, predefined names, font |
| up to 6560 | free (room for the kernel to grow; 6560 holds an `.EXE` file's first word) |
| 6561 to 18953 | programs and their data (12,393 words); while assembling, also the name table, from the top down |
| 18954 to 19682 | the stack (729 words) |

All kernel addresses are below 9842, so every kernel variable can be read or
written in one instruction with `ld rd, name(zero)` / `st rs, name(zero)`.

**The kernel's own text is packed**: its messages and tables use `.tstring`, 3
characters per word, one per tryte. That makes them a third of the size: the
kernel would not fit below 6561 with one character per word.

---

## 9. The console and the ternary font

The screen is divided into **character cells of 6 × 10 pixels**: 8 rows for the
glyph and 2 rows of spacing between lines. The cursor is a 5-pixel underline in
the first spacing row.

| Character | Effect |
|---|---|
| 32 to 126 | drawn at the cursor, which moves right; at the end of a line it wraps |
| 10 (newline) | to the start of the next line; at the bottom the screen scrolls up one line |
| 13 (carriage return) | to the start of the current line |
| 8 (backspace) | one cell left and blank it (not past the start of the line) |
| 9 (tab) | spaces up to the next column that is a multiple of 8 |
| anything else | ignored |

Colours are three: text, background and a **half-tone** for the font's `-1`
pixels. The defaults are warm grey text on deep navy; the prompt is amber, the
title cyan and errors red. A program can change them with `SYS_COLOR`; the shell
sets them back when the program ends.

**The font.** `tridos/font.txt` holds characters 32 to 126, one line each: the
character, then 8 rows of 6 pixels, top row first.

```text
O +###+. #...#. #...#. #...#. #...#. #...#. +###+. ......
```

| Pixel | Trit | Drawn in |
|---|---|---|
| `#` | +1 | the text colour |
| `+` | -1 | the half-tone colour |
| `.` | 0 | the background |

The half-tone softens the corners of round letters (`O 0 C G Q o c e`), a small
use of the third trit value that a binary font does not have.

A row of 6 pixels is 6 trits, which is exactly **one tryte**; the leftmost pixel
is the lowest trit. One 18-trit word holds three rows (lowest tryte = top row),
so a glyph takes 3 words and the whole font 285 words. The kernel unpacks it with
the rounding shifts: `shri` by 6 splits off a tryte, `shri` by 1 a trit, and the
remainder is the pixel (-1, 0 or +1).

---

## 10. Changing and debugging TriDOS

1. Edit `tridos/kernel.tasm`, `boot.tasm` or `font.txt`.
2. Run `python3 mkdisk.py`. It reports assembler errors with the file and line,
   and keeps the files on the disk.
3. In the app press **Reset** (or pick **Boot from disk** again). Booting notices
   that the disk file was rebuilt and reads it again.

The kernel must end below 6561 (`mkdisk.py` checks this; at 5,236 words there is
room for about 1,080 more), and the system call table must stay at 243 to 257.

The app's **Debug** tab knows TriDOS's labels (from `tridos.sym`):

- **Break at** `putc`, then type a key: the machine stops at the first character
  drawn. **Step** walks through it, **Run** goes on.
- **Break at** `asm_line` and run a `.TASM` file: it stops at every source line.
  **Memory at** `aline` shows the line being assembled.
- **Memory at** `cur_x` shows the cursor position. Programs are at 6561.
- The *Next instruction* line names the routine, for example `gc_poll+4: wait`
  while TriDOS waits for a key.

---

## 11. Limits

- **27 files**, one directory (no folders), names up to 12 characters.
- **One word per character in text files**, so the disk holds about 52,000
  characters of text. (The kernel packs its own text 3 to a word, but files stay
  simple for programs.)
- **`WRITE` cannot edit**: it writes a whole file. Longer files are easier to
  write on the host and copy over with `tridosfs.py`.
- **A program runs until it exits.** There is no way to stop a program that
  loops forever, except **Reset**.
- **No memory protection**: a program can overwrite the kernel.
- `COPY` and `WRITE` go through the program area, so a file may be at most 12,393
  words there (the disk allows more).

---

## Roadmap

| Step | Status | What |
|---|---|---|
| 1 | done | assembler `.org` / `.space` / labels in memory operands, `wait`, boot from disk, `mkdisk.py`, breakpoints and memory viewer |
| 2 | done (0.1) | text console on the screen with the ternary font, keyboard line input |
| 3 | **done (0.2)** | the file system: FAT and directory in sectors of 243 words; load, save, delete, rename |
| 4 | **done (0.2)** | the shell (`DIR`, `TYPE`, `WRITE`, `COPY`, `REN`, `DEL`, `RUN`, `ASM`, `MEM`, ...), programs loaded at 6561 with arguments and an exit call, and the assembler inside TriDOS |
| 5 | next | more programs on the disk: a full-screen editor, a demo, a game |
