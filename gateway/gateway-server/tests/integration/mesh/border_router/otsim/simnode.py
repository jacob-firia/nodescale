# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Run one simulated Thread node inside the openthread simulation container.

    simnode.py <node-id> [child] [--dataset-file <path>]

Starts ``ot-cli-ftd <node-id>`` (OpenThread's simulated FTD; it shares the
simulated radio medium with the daemon's ``ot-rcp``) on a pseudo-terminal —
the CLI echoes and prompts only on a terminal — and joins it to the daemon's
network by copying the daemon's active dataset. ``child`` keeps it from
becoming a router. ``--dataset-file`` joins with the dataset in that file
instead, as a node does with the join string a person typed (the file is read
and deleted).

Lines written to ``/run/simnode/n<id>.in`` (a FIFO) are sent to the node's
CLI; the node's output is appended to ``/run/simnode/n<id>.log``.

The dataset carries the network key. It passes from ``ot-ctl`` to the node's
CLI and is never printed or logged: the terminal does not echo input, and any
output line that carries the dataset or the command that sets it (the CLI's
own echo) is dropped before it reaches the log.

Runs under the container's Python with the standard library only; the host
test copies it in with ``docker cp``.
"""

from __future__ import annotations

import os
import pty
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

WORK_DIR = Path("/run/simnode")
OT_CTL = "/usr/local/bin/ot-ctl"
OT_CLI_FTD = "/usr/local/bin/ot-cli-ftd"
_SECRET_COMMAND = b"dataset set active"


class SimNode:
    def __init__(self, node: str, *, child: bool, dataset: str) -> None:
        self.node = node
        self.child = child
        self._dataset = dataset
        self._secrets = (_SECRET_COMMAND, dataset.encode())
        self._controller, terminal = pty.openpty()
        attrs = termios.tcgetattr(terminal)
        attrs[3] &= ~termios.ECHO
        termios.tcsetattr(terminal, termios.TCSANOW, attrs)
        self.proc = subprocess.Popen([OT_CLI_FTD, node], stdin=terminal, stdout=terminal, stderr=terminal)  # noqa: S603 - fixed argv
        self._log = (WORK_DIR / f"n{node}.log").open("ab", buffering=0)
        self._pending = b""
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        while True:
            try:
                data = os.read(self._controller, 4096)
            except OSError:
                return
            self._record(data)

    def _record(self, data: bytes) -> None:
        # Whole lines only, so a line carrying a secret can be recognised and
        # dropped however the output was chunked. A trailing partial line (the
        # "> " prompt) waits for its newline.
        self._pending += data
        *lines, self._pending = self._pending.split(b"\n")
        for line in lines:
            if not any(secret in line for secret in self._secrets):
                self._log.write(line + b"\n")

    def send(self, command: str) -> None:
        os.write(self._controller, (command + "\r\n").encode())
        time.sleep(0.3)

    def join(self) -> None:
        self.send(f"dataset set active {self._dataset}")
        self.send("routerselectionjitter 1")
        if self.child:
            self.send("routereligible disable")
        self.send("ifconfig up")
        self.send("thread start")

    def serve(self) -> None:
        fifo = WORK_DIR / f"n{self.node}.in"
        if not fifo.exists():
            os.mkfifo(fifo)
        while self.proc.poll() is None:
            with fifo.open() as commands:
                for line in commands:
                    self.send(line.strip())


def main() -> None:
    WORK_DIR.mkdir(parents=True, exist_ok=True)
    args = sys.argv[1:]
    dataset_file = None
    if "--dataset-file" in args:
        at = args.index("--dataset-file")
        dataset_file = Path(args[at + 1])
        del args[at : at + 2]
    if dataset_file is not None:
        dataset = dataset_file.read_text().split()[0]
        dataset_file.unlink()
    else:
        dataset = subprocess.run(  # noqa: S603 - fixed argv
            [OT_CTL, "dataset", "active", "-x"], capture_output=True, text=True, check=True
        ).stdout.split()[0]
    node = SimNode(args[0], child=len(args) > 1 and args[1] == "child", dataset=dataset)
    node.join()
    node.serve()


if __name__ == "__main__":
    main()
