# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""firmware/build.sh runs on macOS's bash 3.2 and refuses what it cannot build.

macOS ships bash 3.2 as /bin/bash, where a construct such as `declare -A` dies
before printing anything useful. These checks keep
the script, and the optional extension registry it sources (product-projects.sh), inside
what 3.2 understands, and run it under /bin/bash wherever that is a 3.x (every
Mac) to prove it.

The script lists the framework's images itself, and any projects a build adds
through that registry; the registry tests below use a made-up registry of
their own, so they hold in a tree that has none.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

FIRMWARE = Path(__file__).resolve().parents[5] / "firmware"
SCRIPT = FIRMWARE / "build.sh"
# Every shell file the script runs: itself and, when the tree has one, the
# extension registry it sources.
SHELL_FILES = [path for path in (SCRIPT, FIRMWARE / "product-projects.sh") if path.exists()]

# Constructs bash 3.2 lacks, and GNU-only flags macOS's userland lacks.
BASH4_ONLY = {
    r"\bdeclare\s+-A\b": "associative arrays (declare -A)",
    r"\blocal\s+-A\b": "associative arrays (local -A)",
    r"\b(mapfile|readarray)\b": "mapfile/readarray",
    r"\$\{[A-Za-z_][a-z0-9_]*(\^\^|,,)": "case modification (${x^^} / ${x,,})",
    r"\brealpath\s+-m\b": "GNU realpath -m",
    # The coproc keyword in command position; the word inside a string or an
    # argument is not the keyword.
    r"(?:^|[;&|(]|\b(?:then|do|else)\b)\s*coproc\b": "coproc",
}


def _code_lines(path: Path) -> list[tuple[int, str]]:
    return [(n, line) for n, line in enumerate(path.read_text().splitlines(), 1) if not line.lstrip().startswith("#")]


@pytest.mark.parametrize("path", SHELL_FILES, ids=lambda path: path.name)
@pytest.mark.parametrize("pattern", sorted(BASH4_ONLY))
def test_no_construct_bash_3_2_lacks(pattern: str, path: Path) -> None:
    hits = [f"{n}: {line.strip()}" for n, line in _code_lines(path) if re.search(pattern, line)]
    assert hits == [], f"{BASH4_ONLY[pattern]} in firmware/{path.name}:\n" + "\n".join(hits)


def _bash3() -> str:
    bash = shutil.which("bash", path="/bin")
    if bash is None:
        pytest.skip("no /bin/bash")
    version = subprocess.run([bash, "-c", "echo ${BASH_VERSINFO[0]}"], capture_output=True, text=True, check=True)  # noqa: S603
    if version.stdout.strip() != "3":
        pytest.skip("/bin/bash is not bash 3 here")
    return bash


def _bash() -> str:
    """Any bash: the refusals below are the script's behaviour, not a 3.2 question."""
    bash = shutil.which("bash")
    assert bash is not None
    return bash


# A registry that adds one application, in a folder of its own.
REGISTRY = """\
PRODUCT_PROJECT_NAMES=(widget_app)
PRODUCT_BUILD_ORDER=(widget_app)
product_project_dir() {
    case "$1" in
        widget_app) echo "widget_app/widget_app_cmake" ;;
        *) return 1 ;;
    esac
}
"""


def _run(
    bash: str, *args: str, registry: Path | None = None, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    full_env = dict(env) if env is not None else dict(os.environ)
    # Without a registry argument, name a file that does not exist, so the run
    # sees the framework's projects alone whatever registry this tree carries.
    full_env["FIRMWARE_PRODUCT_PROJECTS"] = str(registry) if registry else "/nonexistent/product-projects.sh"
    return subprocess.run([bash, str(SCRIPT), *args], capture_output=True, text=True, check=False, env=full_env)  # noqa: S603


def _registry(tmp_path: Path) -> Path:
    path = tmp_path / "product" / "product-projects.sh"
    path.parent.mkdir()
    path.write_text(REGISTRY)
    return path


def test_help_runs_under_bash_3_and_lists_projects() -> None:
    result = _run(_bash3(), "--help")
    assert result.returncode == 0, result.stderr
    assert "wp2_fg25_app" in result.stdout
    assert "dk_mg24_app" in result.stdout


def test_a_product_registry_adds_its_projects(tmp_path: Path) -> None:
    result = _run(_bash(), "--help", registry=_registry(tmp_path))
    assert result.returncode == 0, result.stderr
    projects = next(line for line in result.stdout.splitlines() if line.startswith("Projects: "))
    assert projects.split()[1:3] == ["widget_app", "wp2_mg24_rcp_ot"]


def test_an_unknown_target_is_refused_by_name() -> None:
    result = _run(_bash(), "nonesuch")
    assert result.returncode == 1
    assert "Unknown project: nonesuch" in result.stderr


def test_a_project_the_tree_does_not_have_is_refused_by_its_directory(tmp_path: Path) -> None:
    """A registered project whose folder is missing names the folder.

    The refusal comes before the toolchain check, so it holds on a machine
    with no ARM toolchain.
    """
    result = _run(
        _bash(),
        "widget_app",
        registry=_registry(tmp_path),
        env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "ARM_GCC_DIR": str(tmp_path / "none")},
    )
    assert result.returncode == 1
    assert "Project widget_app is not in this tree: firmware/widget_app/ is absent" in result.stderr
    assert "arm-none-eabi-gcc" not in result.stdout + result.stderr
