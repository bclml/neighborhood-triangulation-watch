"""Build and run the detector tests on this PC.

NOTE FOR CONTRIBUTORS: the detectors in firmware/src/dsp are plain C, so they
are tested with a normal desktop compiler, no ESP32 needed. Uses $CC if set,
otherwise gcc, clang, or zig's bundled clang (`pip install ziglang`).

    python firmware/test/host/run.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DSP = HERE.parent.parent / "src" / "dsp"
SOURCES = [HERE / "test_dsp.c", DSP / "impulse.c", DSP / "siren.c", DSP / "fft.c"]


def compiler() -> list[str]:
    if os.environ.get("CC"):
        return os.environ["CC"].split()
    for cc in ("gcc", "clang"):
        if shutil.which(cc):
            return [cc]
    try:
        import ziglang  # noqa: F401
        return [sys.executable, "-m", "ziglang", "cc"]
    except ImportError:
        sys.exit("No C compiler found. Install gcc/clang, or: pip install ziglang")


def main() -> int:
    exe = Path(tempfile.gettempdir()) / ("ntw_dsp_tests" + (".exe" if os.name == "nt" else ""))
    cmd = compiler() + ["-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-o", str(exe), *map(str, SOURCES), "-lm"]
    if os.name == "nt":
        cmd.remove("-lm")
    subprocess.run(cmd, check=True)
    return subprocess.run([str(exe)]).returncode


if __name__ == "__main__":
    sys.exit(main())
