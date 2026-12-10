# SPDX-License-Identifier: Apache-2.0
# Copyright Firia, Inc. and NodeScale contributors
#
# slc_generate.sh: the EFR32 port's toolchain step that makes a firmware
# project's generated output when it builds.
# Sourced by build.sh after sdk_fetch.sh; runs on bash 3.2.
#
#   slc_generate <project dir> <sdk dir>
#
# A project folder keeps only what a person writes: <project>.slcp (the SDK
# components, and every setting changed from the SDK's defaults),
# slc_inputs.toml (what the project changes in the SDK's Wi-SUN and radio
# configurator files, which tools/slc_inputs.py writes into config/ before slc
# runs), its own Bluetooth GATT database in config/ (the SLC_GENERATE_INPUTS
# below), its code, and <project>_cmake/ with its CMakeLists.txt and
# CMakePresets.json. `slc generate` writes everything else from those and the
# SDK: autogen/, the rest of config/ (the SDK's configurator files and headers
# a project does not change are copied from the SDK), linker_options/, a
# bootloader's <project>.slpb (over the SDK profile slc_inputs.py puts there,
# since slc writes it only over a file), <project>_cmake/<project>.cmake and
# toolchain.cmake. That output is under the SDK's licence, which does not
# let it be published, so it is never committed (.gitignore) and this makes
# it.
#
# slc runs with the SDK copied into the project (-cpsdk), which names every SDK
# file "../simplicity_sdk_<version>/..."; the copy is then replaced by a link
# to <sdk dir>, so the compiler is given the same paths whichever SDK it builds
# with. Before slc runs, the configurator files slc_inputs.toml lists are
# written (tools/slc_inputs.py). After generating, the pin settings are filled
# in and checked (tools/slc_pins.py), and a node bootloader's security
# settings are held to their table (tools/check_secure_profile.py). A stamp of
# everything the output depends on (the inputs, the SDK, slc and these tools)
# skips the whole step when nothing changed; when anything did, the output is
# made again from nothing.

SLC_GENERATE_INPUTS="*.btconf"

# _slc_stamp <project dir> <sdk dir>: a checksum of what the output depends on.
_slc_stamp() {
    local dir=$1 sdk=$2 tools="$SDK_FETCH_DIR/tools" f
    {
        echo "sdk=$sdk slc=$SLC_CLI"
        cat "$tools/slc_generate.sh" "$tools/slc_inputs.py" "$tools/slc_pins.py" \
            "$tools/check_secure_profile.py"
        # Every .slcp and input, by name and content, in a fixed order.
        (cd "$dir" && find . -maxdepth 1 \( -name '*.slcp' -o -name slc_inputs.toml \)
            # A bootloader has no config/; a bare `[[ ]] &&` would end the list
            # with status 1 and fail the stamp under build.sh's pipefail.
            set -f; if [[ -d config ]]; then for f in $SLC_GENERATE_INPUTS; do find config -name "$f"; done; fi
        ) | LC_ALL=C sort | while IFS= read -r f; do echo "== $f"; cat "$dir/$f"; done
    } | cksum
}

# _slc_clean <project dir> <name>: remove every file slc and slc_inputs.py
# write, keeping the inputs.
_slc_clean() {
    local dir=$1 name=$2 keep=() f
    rm -rf "$dir/autogen" "$dir/linker_options" "$dir"/cmake_gcc "$dir"/cmake_iar "$dir"/cmake_llvm \
        "$dir"/simplicity_sdk_*
    rm -f "$dir/${name}_cmake/$name.cmake" "$dir/${name}_cmake/toolchain.cmake" \
        "$dir/${name}_cmake/autogen_toolchain.cmake" "$dir/$name.slpb"
    [[ -d "$dir/config" ]] || return 0
    set -f
    for f in $SLC_GENERATE_INPUTS; do keep+=(! -name "$f"); done
    set +f
    find "$dir/config" -type f "${keep[@]}" -exec rm -f {} +
    find "$dir/config" -depth -type d -empty -exec rmdir {} \;
}

# _slc_run <project dir> <name> <sdk dir>: the one `slc generate` call. slc
# gives each generation cycle 30 s by default, and on a loaded machine (a build
# beside other builds) the radio configurator's cycle runs past it, failing the
# project with "Generation did not complete"; SLC_GENERATOR_TIMEOUT sets it.
# The limit never changes what slc writes, only how long it may take.
_slc_run() {
    (cd "$1" && "$SLC_CLI" generate -p "$2.slcp" -s "$3" -o cmake -cpsdk \
        --generator-timeout "${SLC_GENERATOR_TIMEOUT:-300}")
}

slc_generate() {
    local dir=$1 sdk=$2 name ver stamp log
    name=$(basename "$dir")
    slc_resolve && sdk_trust_fetched || return 1
    [[ -f "$dir/$name.slcp" ]] || { echo "slc_generate: no $name.slcp in $dir" >&2; return 1; }
    ver=$(sdk_pin simplicity-sdk) || return 1
    stamp=$(_slc_stamp "$dir" "$sdk") || return 1
    if [[ "$(cat "$dir/autogen/.slc_generate.stamp" 2>/dev/null)" == "$stamp" &&
          -f "$dir/${name}_cmake/$name.cmake" ]] && sdk_is_root "$dir/simplicity_sdk_$ver"; then
        return 0
    fi
    echo "slc: generating $name"
    _slc_clean "$dir" "$name"
    python3 -I "$SDK_FETCH_DIR/tools/slc_inputs.py" write "$dir" "$sdk" || return 1
    if ! log=$(_slc_run "$dir" "$name" "$sdk" 2>&1 </dev/null); then
        echo "slc_generate: slc generate failed for $name:" >&2
        echo "$log" >&2
        return 1
    fi
    # slc also leaves instructions for a coding agent that edits its output by
    # hand, which this build never does.
    if [[ "$(head -1 "$dir/AGENTS.md" 2>/dev/null)" == "# Autogenerated Silicon Labs"* ]]; then
        rm -f "$dir/AGENTS.md"
    fi
    rm -rf "$dir/simplicity_sdk_$ver" "$dir/autogen/AGENTS-SLAB.md" &&
        ln -s "$sdk" "$dir/simplicity_sdk_$ver" &&
        cp "$dir/cmake_gcc/$name.cmake" "$dir/cmake_gcc/toolchain.cmake" \
            "$dir/cmake_gcc/autogen_toolchain.cmake" "$dir/${name}_cmake/" &&
        rm -rf "$dir"/cmake_gcc "$dir"/cmake_iar "$dir"/cmake_llvm || return 1
    python3 "$SDK_FETCH_DIR/tools/slc_pins.py" apply "$dir" >/dev/null &&
        python3 "$SDK_FETCH_DIR/tools/slc_pins.py" check "$dir" || return 1
    case "$name" in
        wp2_*_boot_*) python3 "$SDK_FETCH_DIR/tools/check_secure_profile.py" --project "$name" || return 1 ;;
    esac
    echo "$stamp" > "$dir/autogen/.slc_generate.stamp"
}
