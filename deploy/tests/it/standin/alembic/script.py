# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""``ScriptDirectory`` for the stand-in image: see __init__.py."""

import os


class _Revision:
    def __init__(self, revision: str) -> None:
        self.revision = revision


class ScriptDirectory:
    def __init__(self, directory: str) -> None:
        self.directory = directory
        self.head = "h9" if os.environ.get("STANDIN_BAD") == "1" else os.environ.get("STANDIN_HEAD", "h1")

    def get_heads(self) -> list[str]:
        return [self.head]

    def walk_revisions(self) -> list[_Revision]:
        # A head names its line and its place on it: h3 has h1..h3; b1, a line of its own, has b1.
        line, top = self.head[0], int(self.head[1:])
        return [_Revision(f"{line}{n}") for n in range(top, 0, -1)]
