"""Headless TriDOS: build the disk with mkdisk.py, boot it, type commands, and read
the answer back off the pixel screen by matching glyphs against tridos/font.txt."""
import os
import shutil

import pytest

import mkdisk
import tridosfs
from machine import Machine
from trisc import assemble, to_int

pytestmark = pytest.mark.usefixtures("need_c")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GLYPHS = {tuple(g): chr(32 + i)
          for i, g in enumerate(mkdisk.read_font(os.path.join(ROOT, "tridos", "font.txt")))}
# the kernel's colours: text '#', half-tone '+', background '.'
INK = {4449415, -4706789, 7170414, -2371559}
DIM = {-2930, -4610434, 1357570, -3383770}
BG = -4455031
EXE_MAGIC = -193710244


def pixch(v):
    return "#" if v in INK else "+" if v in DIM else "." if v == BG else "?"


def screen_lines(m):
    scr, w = m.screen, m.screen.w
    lines = []
    for cy in range(scr.h // 10):
        row = []
        for cx in range(w // 6):
            g = tuple("".join(pixch(scr.pix[(cy * 10 + r) * w + cx * 6 + c]) for c in range(6))
                      for r in range(8))
            row.append(GLYPHS.get(g, "?"))
        lines.append("".join(row).rstrip())
    return lines


class Dos:
    def __init__(self, path):
        self.m = Machine(disk_path=str(path), resolution=(320, 240))
        self.m.boot()
        self.settle()
        self.boot_console = self.m.console.take()

    def settle(self):
        m = self.m
        for _ in range(100):
            m.run_cycles(5_000_000, float("inf"))
            assert not m.fault, m.fault
            if m.cpu.waiting and not m.keys:
                return
        raise AssertionError("TriDOS never went back to waiting for a key")

    def type(self, text):
        keys = [10 if c == "\n" else ord(c) for c in text + "\n"]
        for i in range(0, len(keys), 32):       # the key queue holds 64
            for k in keys[i:i + 32]:
                self.m.push_key(k)
            self.settle()

    def lines(self):
        return screen_lines(self.m)

    def fs(self):
        return tridosfs.TriFS(self.m.disk)


@pytest.fixture(scope="session")
def image(tmp_path_factory):
    path = tmp_path_factory.mktemp("tridos") / "t.tdsk"
    mkdisk.build(str(path), 3**10, fresh=True)
    return path


@pytest.fixture
def make_dos(image, tmp_path):
    def make(files=None):
        dest = tmp_path / "t.tdsk"
        shutil.copy(image, dest)
        shutil.copy(str(image)[:-5] + ".sym", tmp_path / "t.sym")
        if files:
            fs = tridosfs.open_disk(str(dest))
            for name, text in files.items():
                fs.write_text(name, text)
            fs.disk.save(str(dest))
        return Dos(dest)
    return make


def test_boot_banner(make_dos):
    d = make_dos()
    assert d.boot_console == "TriDOS boot sector: loading the kernel\n"
    lines = d.lines()
    assert lines[0].startswith("TriDOS 0.2 - a balanced ternary operating system"), lines
    assert any("Type HELP" in l for l in lines), lines
    assert lines[-1] == "" or lines[-1].startswith("T:\\>") or any(l.startswith("T:\\>") for l in lines)


def test_dir_lists_every_file(make_dos):
    d = make_dos()
    expected = d.fs().list()
    d.type("DIR")
    text = "\n".join(d.lines())
    for name, size in expected:
        assert name in text and str(size) in text, (name, d.lines())
    assert f"{len(expected)} files," in text


def test_unknown_command(make_dos):
    d = make_dos()
    d.type("FROB")
    assert "Bad command or file name" in d.lines()


def test_echo(make_dos):
    d = make_dos()
    d.type("echo hi there")
    assert "hi there" in d.lines()      # the output line, not the typed line (which has the prompt)


def test_run_hello_assembles_and_runs(make_dos):
    d = make_dos()
    d.type("HELLO")
    assert "Hello from a program TriDOS assembled itself!" in d.lines()


def test_write_then_type(make_dos):
    d = make_dos()
    d.type("WRITE T.TXT")
    d.type("hello world")
    d.type("second")
    d.type(".")
    assert d.fs().read_text("T.TXT") == "hello world\nsecond\n"
    d.type("TYPE T.TXT")
    lines = d.lines()
    assert "hello world" in lines and "second" in lines


def test_del(make_dos):
    d = make_dos()
    d.type("DEL README.TXT")
    assert "README.TXT" not in [n for n, _ in d.fs().list()]


def test_assembler_error_names_the_line(make_dos):
    d = make_dos(files={"BAD.TASM": "nop\nfrob a0\n"})
    d.type("BAD")
    assert "line 2: unknown instruction 'frob'" in d.lines()


def test_tridos_assembler_matches_host_assembler(make_dos):
    """TRIDOS.md claims the in-OS assembler gives the same code as trisc.py."""
    d = make_dos()
    fs = d.fs()
    sources = [n for n, _ in fs.list() if n.endswith(".TASM")]
    assert sources
    consts = d.m.constants()
    consts.update(mkdisk.program_constants())
    consts["PROG_END"] = d.m.ram_words - 729          # kernel's prog_end
    for name in sources:
        text = fs.read_text(name)
        host = [to_int(w) for w in assemble(".org 6561\n" + text, consts)[6561:]]
        d.type(f"ASM {name}")
        exe = d.fs().read(name[:-5] + ".EXE")
        assert exe[0] == EXE_MAGIC, name
        assert exe[1:] == host, name
