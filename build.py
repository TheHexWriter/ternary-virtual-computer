"""Compile _trisc_fast.c into a Python extension next to this file.

    python3 build.py

Needs a C compiler (gcc or clang on Linux/macOS). On Windows, or when
setuptools is installed, setuptools is used, which finds MSVC by itself.
Without the compiled module TRISC still works, using the slower Python loop.
"""
import os
import shlex
import subprocess
import sys
import sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "_trisc_fast.c")


def build_with_setuptools():
    from setuptools import Extension, setup
    setup(name="_trisc_fast", script_args=["build_ext", "--inplace"],
          ext_modules=[Extension("_trisc_fast", [SRC], extra_compile_args=
                                 ["/O2"] if os.name == "nt" else ["-O3"])])


def build_with_cc():
    out = os.path.join(HERE, "_trisc_fast" + sysconfig.get_config_var("EXT_SUFFIX"))
    cc = shlex.split(os.environ.get("CC") or sysconfig.get_config_var("CC") or "cc")[:1]
    cmd = cc + ["-O3", "-shared", "-fPIC", "-I" + sysconfig.get_paths()["include"],
                SRC, "-o", out]
    if sys.platform == "darwin":
        cmd += ["-undefined", "dynamic_lookup"]
    print(" ".join(cmd))
    subprocess.run(cmd, check=True)
    return out


def main():
    os.chdir(HERE)
    if os.name == "nt":
        build_with_setuptools()
    else:
        try:
            build_with_cc()
        except (OSError, subprocess.CalledProcessError) as e:
            print(f"direct compile failed ({e}), trying setuptools")
            build_with_setuptools()
    sys.path.insert(0, HERE)
    import trisc
    print(f"engine: {trisc.ENGINE}")
    if trisc._fast is None:
        sys.exit("the module was built but could not be loaded")


if __name__ == "__main__":
    main()
