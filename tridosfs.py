"""The TriDOS file system, from the host side.

    python3 tridosfs.py list [DISK]                   list the files
    python3 tridosfs.py get NAME [HOSTFILE] [-d DISK] copy a file out (text)
    python3 tridosfs.py put HOSTFILE [NAME] [-d DISK] copy a text file in
    python3 tridosfs.py del NAME [-d DISK]            delete a file

DISK defaults to tridos.tdsk next to this script. Close the TRISC window (or
press Save disk) first, so files written inside TriDOS are in the disk file.

Layout (a sector is 243 words; the default disk has 243 sectors):
    sector 0        boot sector
    sectors 1-26    kernel (up to 6,318 words, loaded at address 243)
    sector 27       FAT: one word per sector. 0 free, -1 last sector of a file,
                    -2 reserved, n = the file goes on in sector n
    sector 28       directory: 27 entries of 9 words
                        words 0-3  name, 3 characters per word, one per tryte
                                   (character = lowest tryte first), 0 = unused
                        word 4     size in words
                        word 5     first sector (0 for an empty file)
                        words 6-8  reserved, 0
    sectors 29-242  file data

A text file holds one character code per word, like a .string without the 0.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from machine import SECTOR_WORDS, Storage  # noqa: E402

KERNEL_FIRST, KERNEL_SECTORS = 1, 26
FAT_SECTOR, DIR_SECTOR, FIRST_DATA = 27, 28, 29
FAT_ENTRIES = 243
DIR_ENTRIES, ENTRY_WORDS, NAME_WORDS, NAME_CHARS = 27, 9, 4, 12
FREE, END, RESERVED = 0, -1, -2
DEFAULT_DISK = os.path.join(HERE, "tridos.tdsk")


class FSError(Exception):
    pass


def check_name(name):
    name = name.upper()
    if not 1 <= len(name) <= NAME_CHARS:
        raise FSError(f"file name '{name}' must be 1 to {NAME_CHARS} characters")
    if any(not 33 <= ord(c) <= 126 for c in name):
        raise FSError(f"file name '{name}' may only use printable characters, no spaces")
    return name


def pack_name(name):
    name = check_name(name)
    words = [0] * NAME_WORDS
    for i, c in enumerate(name):
        words[i // 3] += ord(c) * 729 ** (i % 3)
    return words


def unpack_name(words):
    out = []
    for w in words:
        for _ in range(3):
            c = (w + 364) % 729 - 364        # lowest tryte, balanced
            w = (w - c) // 729
            if c:
                out.append(chr(c))
    return "".join(out)


class TriFS:
    def __init__(self, disk):
        self.disk = disk

    # ---- raw sectors
    def _get(self, sector, i):
        return self.disk.data.get(sector * SECTOR_WORDS + i, 0)

    def _put(self, sector, i, value):
        pos = sector * SECTOR_WORDS + i
        if value:
            self.disk.data[pos] = value
        else:
            self.disk.data.pop(pos, None)
        self.disk.dirty = True

    @property
    def sectors(self):
        return min(FAT_ENTRIES, self.disk.capacity // SECTOR_WORDS)

    def fat(self, s):
        return self._get(FAT_SECTOR, s)

    def set_fat(self, s, v):
        self._put(FAT_SECTOR, s, v)

    def entry(self, i):
        return [self._get(DIR_SECTOR, i * ENTRY_WORDS + k) for k in range(ENTRY_WORDS)]

    def set_entry(self, i, words):
        for k, w in enumerate(words):
            self._put(DIR_SECTOR, i * ENTRY_WORDS + k, w)

    # ---- whole disk
    def is_formatted(self):
        return self.fat(0) == RESERVED and self.fat(DIR_SECTOR) == RESERVED

    def format(self):
        for s in range(FAT_ENTRIES):
            self.set_fat(s, RESERVED if s < FIRST_DATA or s >= self.sectors else FREE)
        for i in range(DIR_ENTRIES):
            self.set_entry(i, [0] * ENTRY_WORDS)

    def free_sectors(self):
        return sum(1 for s in range(FIRST_DATA, FAT_ENTRIES) if self.fat(s) == FREE)

    # ---- files
    def list(self):
        """[(name, size in words)] in directory order."""
        out = []
        for i in range(DIR_ENTRIES):
            e = self.entry(i)
            if e[0]:
                out.append((unpack_name(e[:NAME_WORDS]), e[4]))
        return out

    def _find(self, name):
        packed = pack_name(name)
        for i in range(DIR_ENTRIES):
            if self.entry(i)[:NAME_WORDS] == packed:
                return i
        return None

    def _chain(self, first):
        chain, s = [], first
        while s > 0:
            if s in chain or not FIRST_DATA <= s < FAT_ENTRIES:
                raise FSError(f"broken sector chain at sector {s}")
            chain.append(s)
            s = self.fat(s)
        return chain

    def read(self, name):
        i = self._find(name)
        if i is None:
            raise FSError(f"file not found: {name.upper()}")
        e = self.entry(i)
        words = []
        for s in self._chain(e[5]):
            words.extend(self._get(s, k) for k in range(SECTOR_WORDS))
        return words[:e[4]]

    def write(self, name, words):
        packed = pack_name(name)
        i = self._find(name)
        old = self._chain(self.entry(i)[5]) if i is not None else []
        if i is None:
            i = next((k for k in range(DIR_ENTRIES) if not self.entry(k)[0]), None)
            if i is None:
                raise FSError("the directory is full (27 files)")
        need = -(-len(words) // SECTOR_WORDS)
        if need > self.free_sectors() + len(old):
            raise FSError("the disk is full")
        for s in old:
            self.set_fat(s, FREE)
        chain = [s for s in range(FIRST_DATA, FAT_ENTRIES) if self.fat(s) == FREE][:need]
        for a, b in zip(chain, chain[1:] + [END]):
            self.set_fat(a, b)
        for n, s in enumerate(chain):
            for k in range(SECTOR_WORDS):
                pos = n * SECTOR_WORDS + k
                self._put(s, k, words[pos] if pos < len(words) else 0)
        self.set_entry(i, packed + [len(words), chain[0] if chain else 0, 0, 0, 0])

    def delete(self, name):
        i = self._find(name)
        if i is None:
            raise FSError(f"file not found: {name.upper()}")
        for s in self._chain(self.entry(i)[5]):
            self.set_fat(s, FREE)
        self.set_entry(i, [0] * ENTRY_WORDS)

    def read_text(self, name):
        return "".join(chr(c) for c in self.read(name) if 0 < c < 0x110000)

    def write_text(self, name, text):
        self.write(name, [ord(c) for c in text.replace("\r\n", "\n")])


def open_disk(path):
    with open(path) as f:
        capacity = json.load(f).get("capacity", 3**10)
    disk = Storage(capacity)
    disk.load(path)
    fs = TriFS(disk)
    if not fs.is_formatted():
        raise FSError(f"{path} has no TriDOS file system (build it with mkdisk.py)")
    return fs


def main():
    ap = argparse.ArgumentParser(description="Copy files to and from a TriDOS disk image")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list"); p.add_argument("disk", nargs="?", default=DEFAULT_DISK)
    p = sub.add_parser("get"); p.add_argument("name"); p.add_argument("hostfile", nargs="?")
    p.add_argument("-d", "--disk", default=DEFAULT_DISK)
    p = sub.add_parser("put"); p.add_argument("hostfile"); p.add_argument("name", nargs="?")
    p.add_argument("-d", "--disk", default=DEFAULT_DISK)
    p = sub.add_parser("del"); p.add_argument("name"); p.add_argument("-d", "--disk", default=DEFAULT_DISK)
    args = ap.parse_args()
    try:
        fs = open_disk(args.disk)
        if args.cmd == "list":
            files = fs.list()
            for name, size in files:
                print(f"{name:<13}{size:>7} words")
            print(f"{len(files)} files, {fs.free_sectors() * SECTOR_WORDS:,} words free")
        elif args.cmd == "get":
            text = fs.read_text(args.name)
            if args.hostfile:
                with open(args.hostfile, "w", encoding="utf-8") as f:
                    f.write(text)
            else:
                sys.stdout.write(text)
        elif args.cmd == "put":
            with open(args.hostfile, encoding="utf-8") as f:
                fs.write_text(args.name or os.path.basename(args.hostfile), f.read())
            fs.disk.save(args.disk)
        elif args.cmd == "del":
            fs.delete(args.name)
            fs.disk.save(args.disk)
    except (FSError, OSError, ValueError) as e:
        sys.exit(f"tridosfs: {e}")


if __name__ == "__main__":
    main()
