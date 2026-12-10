# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The data model assembles the same under any package name.

features_desc.py and the framework's fragments pick their encoder by whether they sit in a
package, never by the package's name. Keyed on a name (they once tested for ``"src.mesh."``),
moving or renaming the gateway's ``src/`` would send them, silently, to a top-level
``feature_encoder`` or to none: a string is the one thing a re-path that rewrites imports
does not rewrite. The registry digest cannot catch it, since the composition dump imports the
model top-level.

This copies the model's files into a package named otherwise, beside a pack fragment of the
test's own that imports the encoder by the new name, as a re-path would rewrite a pack's import,
and assembles it in a fresh interpreter that has neither ``src`` nor ``shared/`` on its path.
The model's files are found through the framework's package (``src.__file__``), never by
climbing folders, so the test reads the same files wherever the framework is checked out.
"""

from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import src

MESH = Path(src.__file__).parent / "mesh"
MODEL = ("features_desc.py", "feature_encoder.py", "feature_codegen.py", "features_core.py", "features_demo.py")
# A pack's fragment, importing the encoder by the renamed package's name.
PROBE_FRAGMENT = textwrap.dedent(
    """
    from renamed_gw.mesh.feature_encoder import (
        ChangeDetect, FeatureSet, Fragment, PropAccess, PropDescriptor, PropType,
    )

    PROBE = FeatureSet(
        name="probe",
        key=120,
        description="A pack's set, for the renamed-package test",
        properties=[
            PropDescriptor("reading", 1, PropType.FLOAT, PropAccess.READ,
                           description="A reading", change_detect=ChangeDetect.DEADBAND_1_0),
        ],
    )
    PROBE_FRAGMENT = Fragment(pack="probe", feature_sets=[PROBE])
    """
)


def test_the_model_assembles_under_a_renamed_package(tmp_path: Path) -> None:
    mesh = tmp_path / "renamed_gw" / "mesh"
    pack = tmp_path / "renamed_gw" / "probe_pack"
    for d in (tmp_path / "renamed_gw", mesh, pack):
        d.mkdir(exist_ok=True)
        (d / "__init__.py").write_text("")
    for name in MODEL:
        (mesh / name).write_text((MESH / name).read_text())
    (pack / "features_probe.py").write_text(PROBE_FRAGMENT)
    script = textwrap.dedent(
        """
        import sys
        sys.path.insert(0, ROOT)
        assert not any(p.endswith("shared") for p in sys.path)
        from renamed_gw.mesh import features_desc, feature_encoder
        from renamed_gw.probe_pack import features_probe
        features_desc.register_fragment(features_probe)
        registry = features_desc.get_registry()
        assert "probe" in features_desc.LOADED_PACKS, features_desc.LOADED_PACKS
        assert {"node", "envsns", "probe"} <= set(registry.features)
        # One encoder: every fragment's sets are built with the package's own classes.
        assert all(isinstance(fs, feature_encoder.FeatureSet) for fs in registry.features.values())
        # The gateway decodes with the model alone: assembling it loads no generator.
        assert "renamed_gw.mesh.feature_codegen" not in sys.modules
        from renamed_gw.mesh import feature_codegen
        assert feature_codegen.PropType is feature_encoder.PropType
        module = feature_codegen.FeatureCodegen(registry).generate_mpy_module(registry.features["probe"])
        assert 'NAME = "probe"' in module
        assert "feature_encoder" not in sys.modules
        print("ok")
        """
    )
    script = script.replace("ROOT", repr(str(tmp_path)))
    # -I: neither this repository's src nor shared/ is importable, only the copy.
    r = subprocess.run(  # noqa: S603 - the interpreter running this test, on a script it wrote
        [sys.executable, "-I", "-c", script], cwd=tmp_path, capture_output=True, text=True, check=False
    )
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "ok"
