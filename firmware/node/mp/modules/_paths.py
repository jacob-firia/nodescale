# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Where an application's code is imported from, and the folder it starts in:
# pure functions of the build's profile and what the file system holds, so
# python/tests/test_boot_paths.py runs them under CPython (TheoryOfOps.md 8.2).
#
# A dev build imports /apps/dev first (files put there by hand over USB, which
# run as the application when no bundle is installed), then the folder it
# starts in, the bundle's lib, the loose /lib and the frozen modules. A secure
# build runs only what a signed bundle installed: the bundle's own folder and
# its lib, then the frozen modules; /apps/dev, /lib and the current folder are
# never on its path, so a file copied onto the node is never imported.

DEV_DIR = "/apps/dev"


def dev_dir(secure, present):
    """/apps/dev when it is there and the build is not secure, else None."""
    return DEV_DIR if present and not secure else None


def import_path(secure, app, dev):
    """sys.path, given the application folder and /apps/dev (each None if absent)."""
    if secure:
        path = [app, app + "/lib"] if app else []
        path.append(".frozen")
        return path
    path = [dev] if dev else []
    path.append("")
    if app:
        path.append(app + "/lib")
    path.extend(("/lib", ".frozen"))
    return path


def start_dir(app, dev):
    """The folder the application starts in."""
    return app or dev or "/"
