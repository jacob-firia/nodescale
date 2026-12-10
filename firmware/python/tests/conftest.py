# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The Commander-driven tests run only when asked for, and then fail without Commander.

    python -m pytest firmware/python/tests --commander

Without --commander they are deselected, not skipped, so an ordinary run neither needs
the vendor's Commander nor reports them; with it, a missing Commander fails them.
"""

import pytest


def pytest_addoption(parser):
    parser.addoption("--commander", action="store_true", help="run the tests that drive Simplicity Commander")


def pytest_configure(config):
    config.addinivalue_line("markers", "commander: drives Simplicity Commander (run with --commander)")


def pytest_collection_modifyitems(config, items):
    if config.getoption("--commander"):
        return
    keep = [i for i in items if "commander" not in i.keywords]
    dropped = [i for i in items if "commander" in i.keywords]
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = keep


def pytest_unconfigure(config):
    """Name anything that would keep the process from exiting once the run is over.

    A non-daemon thread or a child process left by a test keeps the interpreter
    (or the CI step reading its output) alive after the summary line; listing
    them here, on stderr, names the culprit instead of leaving a silent hang.
    It never changes the run's result.
    """
    import os
    import sys
    import threading

    lingering = [t.name for t in threading.enumerate() if t is not threading.main_thread() and not t.daemon]
    children = []
    if os.path.isdir("/proc"):
        me = str(os.getpid())
        for pid in filter(str.isdigit, os.listdir("/proc")):
            try:
                with open(f"/proc/{pid}/stat") as f:
                    fields = f.read().rsplit(")", 1)[1].split()
                if fields[1] == me:
                    with open(f"/proc/{pid}/cmdline", "rb") as f:
                        cmd = f.read().replace(b"\0", b" ").decode(errors="replace").strip()
                    children.append(f"{pid} {cmd}")
            except OSError:
                continue
    if lingering or children:
        print(f"conftest: still running at exit: threads {lingering}, child processes {children}", file=sys.stderr)
