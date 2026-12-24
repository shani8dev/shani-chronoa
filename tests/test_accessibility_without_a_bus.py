"""With no accessibility bus the sense refuses; it does not abort the process.

libatspi answers a missing bus with g_error, which kills the interpreter
(CI, 2026-12-24: "Fatal Python error: Aborted" in Atspi.get_desktop, 23% into
the suite). Run it in a child with no session bus and no way to autolaunch one.
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

LIB = Path(__file__).resolve().parents[1] / "usr/lib/shani-chronoa"


@pytest.mark.parametrize("reader", ["read_window_titles", "read_applications"])
def test_no_bus_is_a_refusal_not_a_crash(tmp_path, reader):
    pytest.importorskip("gi")
    env = {k: v for k, v in os.environ.items()
           if k not in ("DBUS_SESSION_BUS_ADDRESS", "AT_SPI_BUS_ADDRESS", "DISPLAY", "WAYLAND_DISPLAY")}
    env["XDG_RUNTIME_DIR"] = str(tmp_path)
    env["PATH"] = str(tmp_path)          # no dbus-launch to autolaunch a bus with
    code = (
        "from shani_chronoa.senses import accessibility as a\n"
        "try:\n"
        f"    a.{reader}()\n"
        "    print('READ')\n"
        "except a._Unavailable as e:\n"
        "    print('REFUSED', e)\n"
    )
    r = subprocess.run([sys.executable, "-c", code], cwd=LIB, env=env,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, f"the process died ({r.returncode}): {r.stderr[-400:]}"
    assert r.stdout.startswith("REFUSED"), r.stdout + r.stderr[-300:]
    assert "accessibility bus" in r.stdout
