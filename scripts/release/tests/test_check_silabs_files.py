# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
"""Tests of check_silabs_files.py on throwaway git repositories."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from check_silabs_files import check, has_notice, labels  # noqa: E402

NOTICE = """/***************************************************************************//**
 * # License
 * <b>Copyright 2024 Silicon Laboratories Inc. www.silabs.com</b>
 *******************************************************************************
 *
 * The {licensor} is Silicon Laboratories Inc.  Your use of this
 * software is governed by the terms of Silicon Labs {msla}
 * Agreement (MSLA) available at
 * www.silabs.com/about-us/legal/master-software-license-agreement.
 ******************************************************************************/
#define X 1
""".format(
    # Assembled at run time, so this test file does not itself carry the notice.
    licensor="licensor of " + "this software",
    msla="Master Software " + "License",
)
OURS = "// SPDX-" + "License-Identifier: Apache-2.0\n#define Y 1\n"  # split, so REUSE does not read it
# A Silicon Labs licence identifier and the SPDX tag, split so neither REUSE nor labels() reads
# this file as labelled.
SILABS = "LicenseRef-" + "SiliconLabs-Unstated"
TAG = "SPDX-" + "License-Identifier:"


class Repo(unittest.TestCase):
    """A throwaway git repository holding two firmware projects."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.add("ports/wp2/wp2_fg25_app/wp2_fg25_app.slcp", "project_name: wp2_fg25_app\n")
        self.add("ports/dk_mg24/dk_mg24_app/dk_mg24_app.slcp", "project_name: dk_mg24_app\n")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def add(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        subprocess.run(["git", "add", rel], cwd=self.root, check=True)

    def link(self, rel: str, target: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.symlink_to(target)
        subprocess.run(["git", "add", rel], cwd=self.root, check=True)



class CheckSilabsFiles(Repo):
    def failing(self) -> list[str]:
        return [rel for rel, _ in check(self.root)]

    def test_a_tree_of_inputs_and_our_code_passes(self) -> None:
        self.add("ports/dk_mg24/dk_mg24_app/config/btconf/gatt.btconf", "<xml/>\n")
        self.add("ports/wp2/wp2_fg25_app/slc_inputs.toml", "# ours\n")
        self.add("ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/CMakeLists.txt", "# ours\n")
        self.add("ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/CMakePresets.json", "{}\n")
        self.add("ports/wp2/wp2_fg25_app/main.c", OURS)
        self.add("ports/wp2/wp2_fg25_app/readme.md", "# ours\n")
        # A post-build profile not named after the project is not the one slc writes.
        self.add("ports/wp2/wp2_fg25_app/extra.slpb", "---\nsteps: []\n")
        # A folder named like a generated one outside a project is ours.
        self.add("firmware/core/config/thing.h", OURS)
        self.assertEqual(self.failing(), [])

    def test_slc_output_fails_even_without_a_notice(self) -> None:
        for rel in (
            "ports/wp2/wp2_fg25_app/autogen/sl_event_handler.c",
            "ports/wp2/wp2_fg25_app/config/sl_x_config.h",
            "ports/wp2/wp2_fg25_app/config/rail/sl_rail_util.restriction",
            "ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/wp2_fg25_app.cmake",
            "ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/toolchain.cmake",
            "ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/readme.md",
            "ports/dk_mg24/dk_mg24_app/linker_options/ot-rtos-wrapper-options",
            # The SDK's configurator files: slc copies them, or the build writes them from
            # slc_inputs.toml.
            "ports/wp2/wp2_fg25_app/config/rail/radio_settings.radioconf",
            "ports/wp2/wp2_fg25_app/config/wisun/wisun_settings.wisunconf",
            "ports/dk_mg24/dk_mg24_app/config/prioconf/priority_config.prioconf",
            # The post-build profile slc writes for a bootloader.
            "ports/wp2/wp2_fg25_app/wp2_fg25_app.slpb",
        ):
            self.add(rel, OURS)
        self.assertEqual(len(self.failing()), 11)

    def test_an_sdk_link_or_copy_fails(self) -> None:
        self.link("ports/wp2/wp2_fg25_app/simplicity_sdk_2026.6.1", "../simplicity_sdk_2026.6.1")
        self.link("firmware/simplicity_sdk_2026.6.1", "../../firmware/simplicity_sdk_2026.6.1")
        self.add("vendor/simplicity_sdk_2025.12.0/platform/x.h", OURS)
        self.assertEqual(len(self.failing()), 3)

    def test_a_notice_fails_anywhere(self) -> None:
        self.add("firmware/core/ota/thing.c", NOTICE)
        self.add("ports/wp2/wp2_mg24_boot_app/communication/btl_communication.h", NOTICE)
        self.add("gateway/gateway-server/src/x.py", NOTICE.replace(" *", "#"))
        self.assertEqual(self.failing(), [
            "firmware/core/ota/thing.c",
            "gateway/gateway-server/src/x.py",
            "ports/wp2/wp2_mg24_boot_app/communication/btl_communication.h",
        ])

    def test_mentions_of_the_licence_are_not_notices(self) -> None:
        self.assertFalse(has_notice("Files under the Silicon Labs Master Software License Agreement are removed."))
        zlib_header = "The licensor of " + "this software is Silicon Laboratories Inc. SPDX-" + "License-Identifier: Zlib"
        self.assertFalse(has_notice(zlib_header))
        self.assertTrue(has_notice(NOTICE))

    def test_a_hooks_git_dir_does_not_widen_the_scan(self) -> None:
        # The framework is a folder of a larger repository, and git hooks run with GIT_DIR
        # set; the scan must still cover only the framework's files.
        self.add("firmware/core/outside.c", NOTICE)
        self.add("core/ports/wp2/wp2_fg25_app/main.c", OURS)
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.root / ".git")}):
            self.assertEqual(check(self.root / "core"), [])


class Labels(Repo):
    def labelled(self) -> list[str]:
        return [rel for rel, _ in labels(self.root)]

    def test_a_tree_with_no_silicon_labs_label_passes(self) -> None:
        self.add("REUSE.toml", 'version = 1\n[[annotations]]\npath = "**"\nSPDX-License-Identifier = "Apache-2.0"\n')
        self.add("LICENSES/Apache-2.0.txt", "text\n")
        self.add("ports/wp2/wp2_fg25_app/main.c", OURS)
        # Naming the identifier in prose is not a label.
        self.add("docs/licences.md", f"Nothing here is {SILABS}.\n")
        self.assertEqual(self.labelled(), [])

    def test_a_reuse_annotation_labels_every_file_it_names(self) -> None:
        self.add("ports/wp2/wp2_fg25_app/config/a.radioconf", "<xml/>\n")
        self.add("ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/CMakeLists.txt", "# ours\n")
        self.add("ports/wp2/wp2_fg25_app/main.c", OURS)
        self.add("REUSE.toml", 'version = 1\n[[annotations]]\npath = ["ports/**/config/**", "ports/**/*_cmake/**"]\n'
                 f'SPDX-License-Identifier = "{SILABS}"\n')
        self.assertEqual(self.labelled(), [
            "ports/wp2/wp2_fg25_app/config/a.radioconf",
            "ports/wp2/wp2_fg25_app/wp2_fg25_app_cmake/CMakeLists.txt",
        ])

    def test_an_annotation_naming_no_file_still_fails(self) -> None:
        self.add("REUSE.toml", f'version = 1\n[[annotations]]\npath = "gone/**"\nSPDX-License-Identifier = "MIT OR {SILABS}"\n')
        self.assertEqual(self.labelled(), ["REUSE.toml"])

    def test_a_header_or_a_licence_text_fails(self) -> None:
        self.add("ports/wp2/wp2_fg25_app/config/a.btconf", f"<!-- {TAG} {SILABS} -->\n<x/>\n")
        self.add("firmware/boot/x.h", f"/* {TAG} Zlib AND {SILABS} */\n")
        self.add(f"LICENSES/{SILABS}.txt", "terms\n")
        self.assertEqual(sorted(self.labelled()), [
            f"LICENSES/{SILABS}.txt",
            "firmware/boot/x.h",
            "ports/wp2/wp2_fg25_app/config/a.btconf",
        ])


if __name__ == "__main__":
    unittest.main()
