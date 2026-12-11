"""run.py, the headless runner: exit codes, output, keys, disk handling, TriDOS boot."""
import io
import os
import subprocess
import sys

import pytest

import mkdisk
import run
import trisc
from machine import Machine
from samples import SAMPLES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PRINT_42 = "li a0, 40\naddi a0, a0, 2\nprint a0\nhalt\n"
SPIN = "loop: j loop\n"
# echo keys to the console; halt after '.' (46)
ECHO_UNTIL_DOT = """
        li   a0, KEY
        li   a1, CONSOLE
next:   ld   t0, 0(a0)
        bnez t0, got
        wait
        j    next
got:    st   t0, 0(a1)
        li   t1, 46
        bne  t0, t1, next
        halt
"""


def cli(tmp_path, source, *args):
    """Run main() on `source` (written to a file). Returns (exit code, stdout, stderr)."""
    path = tmp_path / "prog.tasm"
    path.write_text(source)
    return cli_args(str(path), *args)


def cli_args(*args):
    out, err = io.StringIO(), io.StringIO()
    old = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out, err
    try:
        code = run.main(list(args))
    finally:
        sys.stdout, sys.stderr = old
    return code, out.getvalue(), err.getvalue()


# ---------------------------------------------------------------- exit codes

def test_halt_prints_and_exits_0(tmp_path):
    code, out, err = cli(tmp_path, PRINT_42)
    assert (code, out, err) == (0, "42\n", "")


def test_console_port_text(tmp_path):
    code, out, _ = cli(tmp_path, SAMPLES["Hello (console)"])
    assert code == 0 and out == "Hello from a ternary machine!\n"


def test_fault_exits_1(tmp_path):
    code, out, err = cli(tmp_path, "li t0, -1\nld a0, 0(t0)\n")
    assert code == 1
    assert "FAULT" in err and "unmapped address -1" in err


def test_output_before_fault_is_kept(tmp_path):
    code, out, _ = cli(tmp_path, "li a0, 7\nprint a0\nli t0, -1\nld a0, 0(t0)\n")
    assert code == 1 and out == "7\n"


def test_timeout_exits_3(tmp_path):
    code, _, err = cli(tmp_path, SPIN, "--max-cycles", "1000")
    assert code == 3
    assert "1,000 cycles" in err and "--max-cycles" in err


def test_halt_on_the_last_allowed_cycle_is_not_a_timeout(tmp_path):
    code, _, _ = cli(tmp_path, PRINT_42, "--max-cycles", "4")    # exactly 4 instructions
    assert code == 0


def test_max_cycles_is_exact(tmp_path):
    code, _, err = cli(tmp_path, SPIN, "--max-cycles", "12345", "--stats")
    assert code == 3 and "12,345 cycles" in err


def test_assembly_error_exits_2_with_line_number(tmp_path):
    code, out, err = cli(tmp_path, "li a0, 1\nfrob a0\n")
    assert code == 2 and out == ""
    assert "line 2" in err and "frob" in err


def test_missing_file_exits_2(tmp_path):
    code, _, err = cli_args(str(tmp_path / "nope.tasm"))
    assert code == 2 and "cannot read" in err


def test_program_too_big_for_ram_exits_2(tmp_path):
    code, _, err = cli(tmp_path, ".space 100\n", "--ram", "64")
    assert code == 2 and "does not fit" in err


def test_stdin_source(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO(PRINT_42))
    code, out, _ = cli_args("-")
    assert (code, out) == (0, "42\n")


@pytest.mark.parametrize("args", [[], ["a.tasm", "--boot"], ["a.tasm", "--max-cycles", "0"],
                                  ["a.tasm", "--res", "10x10"], ["a.tasm", "--res", "wide"]])
def test_bad_options_exit_2(args):
    with pytest.raises(SystemExit) as e:
        cli_args(*args)
    assert e.value.code == 2


def test_save_disk_without_a_disk_file_exits_2(tmp_path):
    code, _, err = cli(tmp_path, PRINT_42, "--save-disk")
    assert code == 2 and "--disk-file" in err


# ---------------------------------------------------------------- keys

def test_keys_reach_the_program(tmp_path):
    code, out, _ = cli(tmp_path, ECHO_UNTIL_DOT, "--keys", "hi.")
    assert (code, out) == (0, "hi.")


def test_backslash_escapes_in_keys(tmp_path):
    code, out, _ = cli(tmp_path, ECHO_UNTIL_DOT, "--keys", r"a\nb\\.")
    assert (code, out) == (0, "a\nb\\.")


def test_parse_keys():
    assert run.parse_keys(r"a\n\b\\z\q") == [97, 10, 8, 92, 122, 92, 113]


def test_more_keys_than_the_queue_holds(tmp_path):
    text = "a" * 200 + "."
    code, out, _ = cli(tmp_path, ECHO_UNTIL_DOT, "--keys", text)
    assert code == 0 and out == text


def test_waiting_with_no_keys_left_exits_4(tmp_path):
    code, _, err = cli(tmp_path, ECHO_UNTIL_DOT)
    assert code == 4 and "waiting for a key" in err


def test_keys_run_out_exits_4(tmp_path):
    code, out, _ = cli(tmp_path, ECHO_UNTIL_DOT, "--keys", "ab")
    assert code == 4 and out == "ab"


# ---------------------------------------------------------------- machine options

def test_resolution_and_ram_are_visible_to_the_program(tmp_path):
    src = "li t0, SCREEN_W\nprint t0\nli t0, SCREEN_H\nprint t0\nli t0, RAM_WORDS\nprint t0\nhalt\n"
    code, out, _ = cli(tmp_path, src, "--res", "200x100", "--ram", "5000")
    assert code == 0 and out == "200\n100\n5000\n"


RANDOM3 = ("li t0, RANDOM\nld a0, 0(t0)\nprint a0\nld a0, 0(t0)\nprint a0\n"
           "ld a0, 0(t0)\nprint a0\nhalt\n")


def test_seed_makes_random_repeatable(tmp_path):
    a = cli(tmp_path, RANDOM3, "--seed", "5")[1]
    b = cli(tmp_path, RANDOM3, "--seed", "5")[1]
    c = cli(tmp_path, RANDOM3, "--seed", "6")[1]
    d = cli(tmp_path, RANDOM3)[1]
    e = cli(tmp_path, RANDOM3)[1]
    assert a == b and a != c
    assert d == e                         # the default seed is fixed too


def test_screenshot_is_a_ppm_of_the_screen(tmp_path):
    shot = tmp_path / "s.ppm"
    src = "li a0, SCREEN\nli t0, WHITE\nst t0, 0(a0)\nhalt\n"
    assert cli(tmp_path, src, "--screenshot", str(shot))[0] == 0
    data = shot.read_bytes()
    header = b"P6 160 120 255\n"
    assert data.startswith(header) and len(data) == len(header) + 160 * 120 * 3
    assert data[len(header):len(header) + 3] == b"\xff\xff\xff"      # pixel 0 is white
    assert data[len(header) + 3:len(header) + 6] == b"\x00\x00\x00"  # pixel 1 is black


def test_stats_go_to_stderr(tmp_path):
    code, out, err = cli(tmp_path, PRINT_42, "--stats")
    assert out == "42\n" and "HALTED" in err and "4 cycles" in err


def test_python_engine_gives_the_same_answer_and_restores_the_engine(tmp_path):
    before = trisc._fast
    code, out, err = cli(tmp_path, SAMPLES["Factorial (recursive)"], "--engine", "python",
                         "--stats")
    assert (code, out) == (0, "40320\n") and "Python engine" in err
    assert trisc._fast is before


# ---------------------------------------------------------------- disk

def test_default_disk_is_fresh_and_nothing_is_written(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = SAMPLES["Disk run counter"]
    for _ in range(2):
        code, out, _ = cli(tmp_path, src)
        assert code == 0 and out.endswith("times: 1\n")          # never 2
    assert not (tmp_path / "disk.tdsk").exists()


def test_save_disk_keeps_state_between_runs(tmp_path):
    disk = tmp_path / "d.tdsk"
    src = SAMPLES["Disk run counter"]
    for n in (1, 2, 3):
        code, out, _ = cli(tmp_path, src, "--disk-file", str(disk), "--save-disk")
        assert code == 0 and out.endswith(f"times: {n}\n")


def test_disk_file_is_not_written_without_save_disk(tmp_path):
    disk = tmp_path / "d.tdsk"
    src = SAMPLES["Disk run counter"]
    cli(tmp_path, src, "--disk-file", str(disk), "--save-disk")
    before = disk.read_bytes()
    code, out, _ = cli(tmp_path, src, "--disk-file", str(disk))
    assert out.endswith("times: 2\n")                            # it read the saved disk
    assert disk.read_bytes() == before                           # and left it alone


# ---------------------------------------------------------------- the command line itself

def test_script_runs_as_a_command(tmp_path):
    path = tmp_path / "p.tasm"
    path.write_text(PRINT_42)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), str(path)],
                       capture_output=True, text=True, cwd=tmp_path)
    assert (r.returncode, r.stdout, r.stderr) == (0, "42\n", "")
    path.write_text(SPIN)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "run.py"), str(path),
                        "--max-cycles", "100"], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 3


PRINT_MANY = """
        li   s0, 5000
loop:   print s0
        addi s0, s0, -1
        bnez s0, loop
        halt
"""


class ClosedPipe(io.StringIO):
    """stdout whose reader went away after the first write."""
    def write(self, text):
        if self.tell():
            raise BrokenPipeError(32, "Broken pipe")
        return super().write(text)


def test_closed_stdout_drops_output_and_keeps_the_exit_code(tmp_path):
    m = Machine(disk_path=str(tmp_path / "d.tdsk"))
    m.load(PRINT_MANY)
    out = ClosedPipe()
    out.write("x")
    code, message = run.drive(m, 10**7, out=out)
    assert (code, message) == (0, None) and m.cpu.halted


@pytest.mark.skipif(os.name == "nt", reason="needs a POSIX shell pipe")
def test_script_piped_into_head(tmp_path):
    path = tmp_path / "p.tasm"
    path.write_text(PRINT_MANY.replace("5000", "200000"))    # more than a pipe buffer
    cmd = (f'"{sys.executable}" "{os.path.join(ROOT, "run.py")}" "{path}" | head -n 2; '
           'echo "status=${PIPESTATUS[0]}"')
    r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, cwd=tmp_path)
    assert r.stdout == "200000\n199999\nstatus=0\n"
    assert r.stderr == ""


# ---------------------------------------------------------------- TriDOS

@pytest.fixture(scope="module")
def tridos_disk(tmp_path_factory):
    path = tmp_path_factory.mktemp("disk") / "t.tdsk"
    mkdisk.build(str(path), 3**10, fresh=True)
    return str(path)


def test_boot_without_a_disk_image_exits_2(tmp_path):
    code, _, err = cli_args("--boot", str(tmp_path / "none.tdsk"))
    assert code == 2 and "mkdisk.py" in err


@pytest.mark.usefixtures("need_c")
def test_boot_tridos_and_type_a_command(tridos_disk, tmp_path):
    shot = tmp_path / "boot.ppm"
    code, out, err = cli_args("--boot", tridos_disk, "--keys", "ECHO hi\\n",
                              "--screenshot", str(shot))
    assert code == 4 and "waiting for a key" in err      # back at the prompt: normal
    assert "loading the kernel" in out                   # the boot sector's console line
    assert shot.read_bytes().startswith(b"P6 320 240 255\n")


@pytest.mark.usefixtures("need_c")
def test_drive_tridos_and_read_the_screen(tridos_disk, tmp_path):
    from test_tridos import screen_lines
    m = Machine(disk_path=tridos_disk, resolution=run.BOOT_RES)
    m.boot()
    code, _ = run.drive(m, 50_000_000, run.parse_keys("ECHO hello trits\\nHELLO\\n"),
                        out=io.StringIO())
    assert code == run.EXIT_NO_INPUT
    text = "\n".join(screen_lines(m))
    assert "ECHO hello trits" in text
    assert "Hello from a program TriDOS assembled itself!" in text


@pytest.mark.usefixtures("need_c")
def test_boot_does_not_change_the_disk_image(tridos_disk):
    before = open(tridos_disk, "rb").read()
    cli_args("--boot", tridos_disk, "--keys", "WRITE X.TXT\\nabc\\n.\\n")
    assert open(tridos_disk, "rb").read() == before
