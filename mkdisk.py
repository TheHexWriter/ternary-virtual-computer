"""Build a bootable TriDOS disk image.

    python3 mkdisk.py                     writes tridos.tdsk and tridos.sym
    python3 mkdisk.py -o other.tdsk       another file name
    python3 app.py --boot tridos.tdsk     boot it

    python3 mkdisk.py --fresh             start with an empty file system

Disk layout (a sector is 243 words; see tridosfs.py for the file system):
    sector 0       boot sector (tridos/boot.tasm), last word = boot signature
    sectors 1-26   kernel (tridos/kernel.tasm + names + font), loaded at address 243
    sectors 27-28  file allocation table and directory
    sectors 29-    files

Files already on the disk are kept when it is rebuilt. Files in tridos/files/
are added if the disk has no file of that name yet.

The .sym file next to the disk lists every label, for the debugger in the app.
"""
import argparse
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from machine import BOOT_MAGIC, SECTOR_WORDS, Storage, device_constants  # noqa: E402
from trisc import assemble, to_int  # noqa: E402
import tridosfs  # noqa: E402

KERNEL_ADDR = SECTOR_WORDS           # the kernel is loaded right after the boot sector
KERNEL_LIMIT = 6560                  # programs start at 6561; the word before is theirs too

# System calls: the kernel's jump table (checked against its labels).
SYSCALLS = {"SYS_PUTC": 244, "SYS_PUTS": 245, "SYS_GETC": 246, "SYS_READLINE": 247,
            "SYS_CLS": 248, "SYS_PUTN": 249, "SYS_COLOR": 250, "SYS_EXIT": 251,
            "SYS_LOAD": 252, "SYS_SAVE": 253, "SYS_DELETE": 254, "SYS_DIV": 255,
            "SYS_FSIZE": 256, "SYS_PUTT": 257}
PROGRAM_CONSTS = dict(SYSCALLS, PROG_START=6561)


def program_constants():
    """Names a TriDOS program can use that do not depend on the machine (the
    assembler in TriDOS also knows SCREEN_W/H/SIZE/CX/CY, RAM_WORDS, PROG_END)."""
    return dict(device_constants(), **PROGRAM_CONSTS)


def predef_source():
    """The kernel's table of predefined names: name address, value; then the names,
    packed 3 characters per word as the assembler's name table keeps them."""
    names = sorted(program_constants().items())
    table = "\n".join(f"        .word pd_{i}, {v}" for i, (_, v) in enumerate(names))
    strings = "\n".join(f'pd_{i}: .tstring "{n}"' for i, (n, _) in enumerate(names))
    return f"\npredef:\n{table}\n        .word 0\n{strings}\n"
GLYPH_W, GLYPH_H, ROWS_PER_WORD = 6, 8, 3
PIXEL_TRIT = {"#": 1, "+": -1, ".": 0}


def read_font(path):
    """font.txt -> list of 95 glyphs (characters 32..126), each a list of 8 rows."""
    row_re = re.compile(r"[.#+]{%d}" % GLYPH_W)
    glyphs = {}
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.rstrip("\n")
            parts = line[2:].split() if len(line) > 2 and line[1] == " " else []
            if len(parts) == GLYPH_H and all(row_re.fullmatch(p) for p in parts):
                if line[0] in glyphs:
                    sys.exit(f"{path}:{lineno}: character {line[0]!r} defined twice")
                glyphs[line[0]] = parts
            elif line.strip() and not line.startswith("#"):
                sys.exit(f"{path}:{lineno}: expected a character and {GLYPH_H} rows of "
                         f"{GLYPH_W} pixels from . # +")
    missing = [chr(c) for c in range(32, 127) if chr(c) not in glyphs]
    if missing:
        sys.exit(f"{path}: no glyph for {''.join(missing)!r}")
    return [glyphs[chr(c)] for c in range(32, 127)]


def font_words(glyphs):
    """Each row is one tryte (leftmost pixel = lowest trit); 3 rows per word."""
    words = []
    for rows in glyphs:
        trytes = [sum(PIXEL_TRIT[p] * 3**i for i, p in enumerate(row)) for row in rows]
        for i in range(0, GLYPH_H, ROWS_PER_WORD):
            words.append(sum(t * 729**j for j, t in enumerate(trytes[i:i + ROWS_PER_WORD])))
    return words


def build(out_path, disk_words, fresh=False):
    consts = device_constants()
    src_dir = os.path.join(HERE, "tridos")

    glyphs = read_font(os.path.join(src_dir, "font.txt"))
    font = "\nfont:\n" + "\n".join(f"        .word {w}" for w in font_words(glyphs)) + "\nkernel_end:\n"
    with open(os.path.join(src_dir, "kernel.tasm"), encoding="utf-8") as f:
        kernel_src = f.read() + predef_source() + font
    kernel_syms = {}
    try:
        image = assemble(kernel_src, consts, kernel_syms)
    except SyntaxError as e:
        sys.exit(f"kernel.tasm: {e}")
    if any(to_int(w) for w in image[:KERNEL_ADDR]):
        sys.exit(f"kernel.tasm must start with .org {KERNEL_ADDR}")
    kernel = [to_int(w) for w in image[KERNEL_ADDR:]]
    if KERNEL_ADDR + len(kernel) > KERNEL_LIMIT:
        sys.exit(f"the kernel is {len(kernel)} words; it must end below {KERNEL_LIMIT}")
    for name, addr in SYSCALLS.items():
        label = "sys_" + name[4:].lower()
        if kernel_syms.get(label) != addr:
            sys.exit(f"kernel.tasm: {label} must be at {addr}")

    boot_consts = dict(consts, KERNEL_ADDR=KERNEL_ADDR, KERNEL_DISK=SECTOR_WORDS,
                       KERNEL_WORDS=len(kernel))
    boot_syms = {}
    with open(os.path.join(src_dir, "boot.tasm"), encoding="utf-8") as f:
        try:
            boot = [to_int(w) for w in assemble(f.read(), boot_consts, boot_syms)]
        except SyntaxError as e:
            sys.exit(f"boot.tasm: {e}")
    if len(boot) > SECTOR_WORDS - 1:
        sys.exit(f"boot sector is {len(boot)} words; at most {SECTOR_WORDS - 1} fit")

    end = SECTOR_WORDS + len(kernel)
    if disk_words < (tridosfs.FIRST_DATA + 1) * SECTOR_WORDS:
        sys.exit(f"the disk needs at least {(tridosfs.FIRST_DATA + 1) * SECTOR_WORDS} words")
    disk = Storage(disk_words)
    fs = tridosfs.TriFS(disk)
    fs.format()
    kept = []
    if not fresh and os.path.exists(out_path):
        try:
            old = tridosfs.open_disk(out_path)
        except (tridosfs.FSError, OSError, ValueError, KeyError):
            old = None
        if old is not None:
            for name, _ in old.list():
                try:
                    fs.write(name, old.read(name))
                    kept.append(name)
                except tridosfs.FSError as e:
                    print(f"warning: {name} not kept: {e}")
    added = []
    files_dir = os.path.join(src_dir, "files")
    if os.path.isdir(files_dir):
        for fn in sorted(os.listdir(files_dir)):
            path = os.path.join(files_dir, fn)
            if not os.path.isfile(path) or fn.upper() in kept:
                continue
            with open(path, encoding="utf-8") as f:
                fs.write_text(fn, f.read())
            added.append(fn.upper())
    for i, w in enumerate(boot):
        if w:
            disk.data[i] = w
    disk.data[SECTOR_WORDS - 1] = BOOT_MAGIC
    for i, w in enumerate(kernel):
        if w:
            disk.data[SECTOR_WORDS + i] = w
    disk.save(out_path)

    symbols = {f"boot.{k}": v for k, v in boot_syms.items()}
    symbols.update(kernel_syms)
    sym_path = os.path.splitext(out_path)[0] + ".sym"
    with open(sym_path, "w") as f:
        json.dump(symbols, f, indent=0, sort_keys=True)

    print(f"boot sector  {len(boot)} words (+ signature)")
    print(f"kernel       {len(kernel)} words at {KERNEL_ADDR}..{KERNEL_ADDR + len(kernel) - 1}"
          f" (font: {len(glyphs)} glyphs, {len(glyphs) * 3} words)")
    print(f"files        {len(kept)} kept, {len(added)} added"
          + (f" ({', '.join(added)})" if added else "")
          + f"; {fs.free_sectors() * SECTOR_WORDS:,} words free")
    print(f"disk         {out_path}")
    print(f"symbols      {sym_path}: {len(symbols)} labels")


def main():
    ap = argparse.ArgumentParser(description="Build a bootable TriDOS disk image")
    ap.add_argument("-o", "--output", default=os.path.join(HERE, "tridos.tdsk"),
                    help="disk image to write (default tridos.tdsk)")
    ap.add_argument("--disk", type=int, default=3**10, help="disk size in words (default 59049)")
    ap.add_argument("--fresh", action="store_true",
                    help="do not keep the files of an existing disk image")
    args = ap.parse_args()
    build(args.output, args.disk, args.fresh)


if __name__ == "__main__":
    main()
