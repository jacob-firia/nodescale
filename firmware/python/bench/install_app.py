# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Install an application on a USB-attached node as source in /apps/dev, for
development; a node in service takes a bundle instead
(firmware/python/tools/bundle.py, TheoryOfOps.md 6.3). /apps/dev is found
first on sys.path, so remove it before installing a bundle on the same board.
--apps names the folder that holds the application, as bundle.py's does; the
reference application is in the demo pack's:

    python3 firmware/python/bench/install_app.py envsensor --apps packs/demo/apps --port PORT

--port names the node's console (a serial device such as /dev/ttyACM0). On a
board without the sensor, give the application the simulated one in place of
the real one:

    python3 firmware/python/bench/install_app.py envsensor --apps packs/demo/apps \
        --port PORT --substitute sht4x.py=sht4x_sim.py

Copies the application's files and its app.json (the node reads its pack and
core sets there) to /apps/dev, the libraries its app.json names from
firmware/python/lib to /lib, and the nodescale_features modules to
/lib/nodescale_features: the committed ones, and any of its own pack's generated
here; then restarts the VM on it. The application's own sets need no mask: a
registered set is reported (TheoryOfOps.md 5.3), and the core sets it needs come from
app.json's "core".
"""

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools"))
import bundle  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.normpath(os.path.join(HERE, ".."))
GEN = os.path.join(PYTHON, "gen", "nodescale_features")
MPREMOTE = os.path.join(PYTHON, "..", "micropython", "tools", "mpremote", "mpremote.py")


def mpremote(port, *args):
    subprocess.run([sys.executable, MPREMOTE, "connect", port, *args], check=True,
                   capture_output=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("app")
    ap.add_argument("--apps", default=bundle.APPS,
                    help="where the application directories are (default: python/apps)")
    ap.add_argument("--port", required=True, help="the node's console serial port, e.g. /dev/ttyACM0")
    ap.add_argument("--substitute", action="append", default=[], metavar="LIB=REPLACEMENT",
                    help="install python/lib/REPLACEMENT as /lib/LIB, e.g. sht4x.py=sht4x_sim.py")
    args = ap.parse_args()
    substitutes = dict(sub.split("=", 1) for sub in args.substitute)

    app_dir = os.path.join(args.apps, args.app)
    with open(os.path.join(app_dir, "app.json")) as f:
        meta = json.load(f)
    port = args.port

    # mkdir fails on a directory that exists; that is fine.
    for d in (":/apps", ":/apps/dev", ":/lib", ":/lib/nodescale_features"):
        subprocess.run([sys.executable, MPREMOTE, "connect", port, "fs", "mkdir", d],
                       capture_output=True)
    cp = ["fs", "cp"]
    cp += sorted(glob.glob(os.path.join(GEN, "*.py"))) + [":/lib/nodescale_features/"]
    for lib in meta.get("lib", []):
        src = os.path.join(PYTHON, "lib", substitutes.get(lib, lib))
        cp += ["+", "fs", "cp", src, ":/lib/" + lib]
    for path in sorted(glob.glob(os.path.join(app_dir, "*.py"))):
        cp += ["+", "fs", "cp", path, ":/apps/dev/"]
    cp += ["+", "fs", "cp", os.path.join(app_dir, "app.json"), ":/apps/dev/"]
    tmp = tempfile.TemporaryDirectory()
    _, files = bundle.collect(args.app, substitutes, args.apps)
    for path, src in files:
        if path.startswith("lib/nodescale_features/") and isinstance(src, bytes):
            local = os.path.join(tmp.name, os.path.basename(path))
            with open(local, "wb") as f:
                f.write(src)
            cp += ["+", "fs", "cp", local, ":/" + path]
    mpremote(port, *cp)
    tmp.cleanup()
    print("installed %s %s" % (meta["name"], meta["version"]))

    print(console(port, ["app restart", "app"]))


def console(port, lines):
    """Run CLI commands on the node's console and return what it printed."""
    sys.path.insert(0, os.path.dirname(MPREMOTE))
    from mpremote.transport_serial import SerialTransport
    t = SerialTransport(port, baudrate=115200)
    s = t.serial
    try:
        s.write(b"\x03\x02")      # Ctrl-C, Ctrl-B: leave the raw REPL if there
        time.sleep(0.3)
        s.write(b"\x18\r")        # Ctrl-X returns to the CLI
        time.sleep(0.5)
        s.reset_input_buffer()
        for line in lines:
            s.write(line.encode() + b"\r")
            time.sleep(3.0)
        return s.read(s.in_waiting).decode(errors="replace").replace("\r", "")
    finally:
        t.close()


if __name__ == "__main__":
    main()
