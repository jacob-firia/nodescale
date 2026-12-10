# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node core's data model: the core pack's sets compiled in, and no other.

``build_image_registry(sets=..., runtime_sets=True)`` (``--runtime-sets``) is
the node's main-SoC core (TheoryOfOps.md 5.3): it compiles in the named core
sets and knows no other. An application registers its own sets while the
image runs, each identified by the schema blob its bundle carries, so a new
application, in any pack, needs no core release (TheoryOfOps.md 5.3). The C output
leaves ``node.featSets`` to the engine, which fills it with the sets
present, and gives no role: roles are the gateway's.

``--generate-mpy`` writes the modules applications register sets from; the
schema blob in each is what firmware/core/dm_schema.c reads, and
firmware/core/tests runs the engine on the real blobs.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

from src.mesh import features_desc
from src.mesh.feature_codegen import FeatureCodegen
from src.mesh.features_desc import NODE_SET, build_image_registry

CORE = [NODE_SET, "pwr", "thrdnet"]
GEN = Path(__file__).resolve().parents[5] / "firmware" / "python" / "gen" / "nodescale_features"


def _core():
    return build_image_registry(sets=CORE, nv_layout="extended", runtime_sets=True)


def _code(c_text: str) -> str:
    return re.sub(r"/\*.*?\*/|//[^\n]*", "", c_text, flags=re.DOTALL)


class TestCoreImage:
    def test_only_the_named_sets_are_compiled(self) -> None:
        reg = _core()
        assert [fs.name for fs in reg.compiled_sets] == CORE
        code = _code(FeatureCodegen(reg).generate_header())
        assert "envsns_properties_t" not in code
        assert "FEATURE_SET_ENVSNS" not in code
        assert re.search(r"FEATURE_SET_COUNT\s*\n", code)

    def test_the_model_is_the_compiled_sets(self) -> None:
        names = {fs.name for fs in _core().feature_sets}
        assert names == set(CORE)
        assert not names & {"envsns", "tagctl"}, "an application's set is in the core's model"

    def test_compiled_sets_keep_their_identity(self) -> None:
        reg = _core()
        header = FeatureCodegen(reg).generate_header()
        source = FeatureCodegen(reg).generate_source()
        full = features_desc.get_registry()
        for fs in reg.feature_sets:
            assert f"#define FEATURE_KEY_{fs.name.upper()} {fs.key}" in header
            assert f"#define FEATURE_{fs.name.upper()}_ENABLED   (1UL << {full.position(fs.name)})" in header
            assert f'{{ "{fs.name}", FEATURE_KEY_{fs.name.upper()}, ' in source

    def test_no_application_set_or_role_is_named(self) -> None:
        core = FeatureCodegen(_core())
        code = _code(core.generate_header() + core.generate_source())
        assert "ENVSNS" not in code
        assert "TAGCTL" not in code
        assert '"envsensor"' not in code

    def test_featsets_is_left_to_the_engine(self) -> None:
        source = _code(FeatureCodegen(_core()).generate_source())
        assert "features_fill_feat_sets" not in source
        assert "node->featSets[i] = 0;" in source

    def test_the_wp2_core_compiles_the_core_pack_alone(self) -> None:
        """An application's set compiled into the core would tie it to a core release."""
        project = GEN.parents[3] / "ports" / "wp2" / "wp2_fg25_app"
        cmake = (project / "wp2_fg25_app_cmake" / "CMakeLists.txt").read_text()
        macro = (GEN.parents[2] / "cmake" / "nodescale_core.cmake").read_text()
        assert re.search(r"--sets \$\{_nc_dm_sets\} [^\n]*--runtime-sets", macro), (
            "the node core's CMake macro names no --runtime-sets generation"
        )
        # Its required sets and its default optional ones (firmware/cmake/nodescale_core.cmake,
        # firmware/cmake/optional_sets.cmake).
        match = re.search(r"nodescale_core\(wp2_fg25_app SETS (\S+)(?: OPTIONAL_SETS (\S+))?", cmake)
        assert match is not None, "the node core's CMakeLists names no image sets"
        sets = match.group(1).split(",") + (match.group(2) or "").split(",")
        sets = [s for s in sets if s]
        core = {fs.name for f in features_desc.FRAGMENTS if f.pack == "core" for fs in f.feature_sets}
        assert sets
        assert set(sets) <= core, f"the node core compiles {set(sets) - core}"

    def test_other_images_are_unchanged(self) -> None:
        """Without runtime sets nothing new is emitted: an image built without them is unchanged."""
        reg = build_image_registry(sets=[NODE_SET, "pwr", "envsns"], nv_layout="extended")
        assert "features_get_model" not in FeatureCodegen(reg).generate_header()
        assert "features_fill_feat_sets" in FeatureCodegen(reg).generate_source()


class TestSchemaBlob:
    def test_header_and_properties(self) -> None:
        reg = features_desc.get_registry()
        envsns = reg.features["envsns"]
        blob = reg.schema_blob(envsns)
        version, key, position, count, name_len = blob[:5]
        assert (version, key, position, count) == (1, 64, reg.position("envsns"), len(envsns.properties))
        assert blob[5 : 5 + name_len] == b"envsns"
        pos = 5 + name_len
        for prop in envsns.properties:
            pkey, ptype, access, change, array_count, count_index, plen = struct.unpack_from("<BBBBHBB", blob, pos)
            assert (pkey, ptype, access) == (prop.key, int(prop.prop_type), int(prop.access))
            assert blob[pos + 8 : pos + 8 + plen] == prop.name.encode()
            pos += 8 + plen + 8
        assert pos == len(blob)

    def test_init_values_resolve_enum_names(self) -> None:
        reg = features_desc.get_registry()
        envsns = reg.features["envsns"]
        alarm = envsns.get_prop_by_name("alarm")
        assert reg._resolve_init(alarm, envsns) == 0  # ALARM_STATE_NO_ALARM

    def test_a_count_property_is_referenced_by_index(self) -> None:
        reg = features_desc.get_registry()
        tagctl = reg.features["tagctl"]
        blob = reg.schema_blob(tagctl)
        names = [p.name for p in tagctl.properties]
        pos = 5 + blob[4]
        for prop in tagctl.properties:
            _, _, _, _, _, count_index, plen = struct.unpack_from("<BBBBHBB", blob, pos)
            if prop.count_field:
                assert names[count_index] == prop.count_field
            pos += 8 + plen + 8


class TestGeneratedModules:
    def test_committed_modules_match_a_fresh_generation(self, tmp_path: Path) -> None:
        """firmware/python/gen/nodescale_features is committed; CI fails on drift (5.4)."""
        features_desc.generate_mpy_files(str(tmp_path))
        fresh = {p.name: p.read_text() for p in tmp_path.glob("*.py")}
        committed = {p.name: p.read_text() for p in GEN.glob("*.py")}
        assert committed == fresh, (
            "firmware/python/gen/nodescale_features is stale against the data model. Regenerate it:\n"
            "  python3 shared/features_desc.py --generate-mpy --output-dir firmware/python/gen/nodescale_features\n"
            "  python3 firmware/python/tools/set_owners.py"
        )

    def test_a_module_carries_no_enable_bit(self) -> None:
        """The core ignores a registered set's position: the module does not offer one."""
        assert "BIT" not in (GEN / "envsns.py").read_text()

    def test_a_set_with_a_build_macro_init_has_no_schema(self) -> None:
        assert "SCHEMA = None" in (GEN / "node.py").read_text()
        assert "SCHEMA = b'" in (GEN / "envsns.py").read_text()
