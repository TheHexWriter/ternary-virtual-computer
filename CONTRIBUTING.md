# Contributing

TRISC has two CPU engines and two assemblers, and they must agree.

## Changing the CPU

Any change to instruction behaviour goes in **both** engines:

1. `CPU._run_py` in `trisc.py`
2. the `switch` in `_trisc_fast.c`
3. new `SYS` codes need the allowlist updated in both engines and a line in `tests/test_sys_fault.py`.

Then raise the engine version by one in **both** places, so a stale build is
refused:

- `trisc.py`: `getattr(_fast, "VERSION", None) != N`
- `_trisc_fast.c`: `PyModule_AddIntConstant(m, "VERSION", N)`

Rebuild with `python3 build.py`. Check that the engines agree by running the
same programs with and without the compiled module and comparing registers,
pc, cycles and RAM.

## Changing the assembly language

Update all of these:

- `trisc.py`: tables, `assemble`, `disasm`
- `INSTRUCTIONS.md` and the README summary
- the assembler in `tridos/kernel.tasm` (`itab` and the handlers), which must
  produce the same words as `trisc.py`

## Changing TriDOS

Edit `tridos/`, run `python3 mkdisk.py`, then press Reset in the app. The
kernel must end below address 6561 and the system call table must stay at
243 to 257.

## Devices

Add the port in `machine.py` (`Bus.read_io` / `write_io`) and its name in
`device_constants()`.

## Tests

1. `pip install -r requirements-dev.txt`
2. `python3 build.py`
3. `python -m pytest`

`run.py` and `tests/test_run.py` must be kept in step with any new device or exit behaviour.