# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Architecture invariant: firmware never writes an RW_NV property.

RW_NV properties are the gateway's *persistent goals* — the gateway stores them
in ``config.nv_config``, re-enforces them through Twin Wins
(``drift_detection_policy.policy_for`` → ``FULL_VERIFY``), and replays them to a
replaced device. The firmware's ``commit_nv()`` runs unconditionally on every
``sys_mon`` tick with no dirty flag, so *any* firmware write to an NV-flagged
field lands in NVM3 within one tick and permanently diverges the twin — and
``nv_config_handler`` then merges the corrupted reported value back into the
gateway's own stored copy.

This is the breadth guard. It is deliberately static and grep-shaped because it
must cover the firmware a software-in-the-loop build never compiles: a SIL
translation set covers one application's modules, so the monitors, the TFTP
modules and the whole coprocessor firmware are invisible to it. The companion depth guard
is a runtime NV-snapshot invariant in that application's SIL tests.

To keep it precise rather than noisy, a write only counts when the assignment
target is reached through a *feature-set pointer* — either ``features_get_X()``
directly or a local bound to it. That distinguishes ``pwr->iChgSet = …`` (a real
NV write) from ``s_last_pget_state.iChgSet = …`` or ``params.iChgSet = …``,
which merely share a field name with a feature struct. Besides plain
assignments, ``memcpy``/``memset`` into an NV field (or into a whole feature
struct) through such a pointer also counts.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

# tests/unit/architecture → tests/unit → tests → gateway-server → gateway → root
_MONOREPO_ROOT = Path(__file__).resolve().parents[5]
_FIRMWARE_DIR = _MONOREPO_ROOT / "firmware"

# Directories that hold vendor or generated code, not hand-written firmware.
_SKIP_PATH_MARKERS = ("simplicity_sdk", "autogen", "_cmake")

# The only sanctioned firmware→RW_NV writes. Keyed by repo-relative path; the
# value explains *why* the exception is legitimate. Adding an entry here is a
# design decision — it means the gateway is not the authority for that property
# on that path, and the reason must say so.
#
# Empty: firmware reports state through fw*sta properties, calibration only
# prints, and power settings take their seed from features.c init_value. Prefer a line-level
# `/* NV-WRITE-OK: <reason> */` marker over a new file-wide entry — a file
# entry licenses every future NV write in that file.
_ALLOWLIST: dict[str, str] = {}

# Line-level escape hatch: a line whose NV write is genuinely sanctioned must
# carry an inline `/* NV-WRITE-OK: <reason> */` marker. Self-documenting at
# the site and impossible to over-apply. Bare markers (no reason) still fail.
_LINE_MARKER = re.compile(r"/\*\s*NV-WRITE-OK:\s*\S.*?\*/")


def _nv_fields_by_feature() -> dict[str, set[str]]:
    """Map feature-set name → C field names of its NV-flagged properties.

    ``src/mesh/features_desc.py`` is a symlink to ``shared/features_desc.py`` —
    the same file the firmware generates ``features.{c,h}`` from — so this reads
    the single source of truth, not a copy that could drift.
    """
    from src.mesh import features_desc
    from src.mesh.feature_encoder import PropAccess

    out: dict[str, set[str]] = {}
    for feature_set in features_desc.FEATURE_SETS:
        fields = {prop.c_field_name or prop.name for prop in feature_set.properties if prop.access & PropAccess.NV}
        if fields:
            out[feature_set.name] = fields
    return out


def _firmware_sources() -> list[Path]:
    return [
        path
        for path in sorted(_FIRMWARE_DIR.rglob("*.c"))
        if not any(marker in str(path) for marker in _SKIP_PATH_MARKERS) and path.name != "features.c"
    ]


# An assignment through a pointer: `<ptr>-><field>[opt index] <op>` where op is
# `=` (not `==`), a compound assignment, or ++/--.
_ASSIGN_SUFFIX = r"\s*->\s*(\w+)\s*(?:\[[^\]]*\])?\s*(?:=[^=]|\+\+|--|[-+*/|&^]=)"

# A memcpy/memset whose destination is a field reached through the pointer:
# `memcpy(<ptr>->field, ...` / `memset(&<ptr>->field, ...`.
_MEM_FIELD_SUFFIX_FMT = r"mem(?:cpy|set)\s*\(\s*&?\s*{ptr}\s*->\s*(\w+)"

# A memcpy/memset whose destination is the feature struct itself:
# `memcpy(<ptr>, ...` — clobbers every NV field in the set at once.
_MEM_STRUCT_FMT = r"mem(?:cpy|set)\s*\(\s*&?\s*{ptr}\s*,"


def _nv_writes(
    path: Path,
    nv_by_feature: dict[str, set[str]],
    *,
    honor_markers: bool = True,
) -> list[str]:
    """Return 'line: feature.field — source' for each NV write in one file.

    Lines carrying an inline ``/* NV-WRITE-OK: <reason> */`` marker are the
    sanctioned exceptions and are skipped unless ``honor_markers`` is False
    (the marker-staleness audit re-runs detection with markers ignored).
    """
    text = path.read_text(errors="ignore")

    # Bind local pointer names to their feature set, plus the direct-call form.
    pointers: dict[str, str] = {f"features_get_{name}()": name for name in nv_by_feature}
    for match in re.finditer(r"(\w+)\s*=\s*features_get_(\w+)\s*\(", text):
        if match.group(2) in nv_by_feature:
            pointers[match.group(1)] = match.group(2)

    findings: list[str] = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.lstrip()
        if stripped.startswith(("//", "*", "/*")):
            continue
        if honor_markers and _LINE_MARKER.search(line):
            continue
        for pointer, feature in pointers.items():
            escaped = re.escape(pointer)
            for match in re.finditer(escaped + _ASSIGN_SUFFIX, line):
                field = match.group(1)
                if field in nv_by_feature[feature]:
                    findings.append(f"{lineno}: {feature}.{field} — {stripped[:88]}")
            for match in re.finditer(_MEM_FIELD_SUFFIX_FMT.format(ptr=escaped), line):
                field = match.group(1)
                if field in nv_by_feature[feature]:
                    findings.append(f"{lineno}: {feature}.{field} — {stripped[:88]}")
            if re.search(_MEM_STRUCT_FMT.format(ptr=escaped), line):
                findings.append(f"{lineno}: {feature}.* — {stripped[:88]}")
    return sorted(set(findings))


def _marked_lines(path: Path) -> list[str]:
    """Return every NV-WRITE-OK-marked line in a file for the marker audit."""
    text = path.read_text(errors="ignore")
    return [
        f"{lineno}: {line.strip()[:100]}"
        for lineno, line in enumerate(text.splitlines(), 1)
        if _LINE_MARKER.search(line)
    ]


def test_firmware_never_writes_an_nv_property() -> None:
    nv_by_feature = _nv_fields_by_feature()
    assert nv_by_feature, "expected features_desc.py to declare NV properties"

    sources = _firmware_sources()
    assert sources, f"no firmware sources found under {_FIRMWARE_DIR}"

    offenders: dict[str, list[str]] = {}
    for path in sources:
        rel = str(path.relative_to(_MONOREPO_ROOT))
        if rel in _ALLOWLIST:
            continue
        writes = _nv_writes(path, nv_by_feature)
        if writes:
            offenders[rel] = writes

    assert not offenders, (
        "Firmware must never write an RW_NV property — those are the gateway's "
        "persistent goals, and commit_nv() persists any write within one tick. "
        "Either route the change through a volatile RW property (or "
        "a READ report property the firmware owns), or — if the gateway is "
        "genuinely not the authority on this path — mark the line with an "
        "inline /* NV-WRITE-OK: <reason> */ stating why.\n\n"
        + "\n".join(f"{path}\n  " + "\n  ".join(writes) for path, writes in offenders.items())
    )


def test_allowlist_entries_are_still_needed() -> None:
    """An allowlisted file that no longer writes NV must leave the allowlist.

    Keeps the exception list honest: a stale entry would silently license a
    future NV write in a file that had stopped making them.
    """
    nv_by_feature = _nv_fields_by_feature()
    stale = [rel for rel in _ALLOWLIST if not _nv_writes(_MONOREPO_ROOT / rel, nv_by_feature)]
    assert not stale, "These files no longer write an RW_NV property — remove them from " f"_ALLOWLIST: {stale}"


def test_nv_write_ok_markers_are_still_needed() -> None:
    """Every NV-WRITE-OK marker must sit on a line that actually writes NV.

    A stale marker (the write was removed, the marker stayed) would silently
    license a future NV write on that line. Re-runs detection with markers
    ignored and requires each marked line number to appear in the findings.
    """
    nv_by_feature = _nv_fields_by_feature()
    stale: dict[str, list[str]] = {}
    for path in _firmware_sources():
        marked = _marked_lines(path)
        if not marked:
            continue
        flagged_linenos = {
            int(finding.split(":", 1)[0]) for finding in _nv_writes(path, nv_by_feature, honor_markers=False)
        }
        stale_here = [m for m in marked if int(m.split(":", 1)[0]) not in flagged_linenos]
        if stale_here:
            stale[str(path.relative_to(_MONOREPO_ROOT))] = stale_here

    assert not stale, (
        "NV-WRITE-OK markers on lines that no longer write an RW_NV property — "
        "remove the stale markers:\n" + "\n".join(f"{path}\n  " + "\n  ".join(lines) for path, lines in stale.items())
    )
