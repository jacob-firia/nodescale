# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The golden-master kit every product's golden uses.

The reference application's golden (``test_golden_master_demo.py``) and the
golden of any other product built on the framework capture, pin and record the
same way; this module is what they share: the packs classifier that tags every
corpus entry with the packs its route needs, the pins of the mock fleet's wall
clocks, and the provenance helpers of the manifest. A product passes its own
pack rules and its packs' mock-node modules.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import types
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator

_GATEWAY_SERVER_ROOT = Path(__file__).resolve().parents[2]
MESH_DIR = _GATEWAY_SERVER_ROOT / "src" / "mesh"


def _packages_dir() -> Path:
    """The installed packs' folder: the ``packages`` package's, wherever the product that
    composes this tree installs it from, or this tree's own ``packages/`` when none is."""
    spec = importlib.util.find_spec("packages")
    if spec is not None and spec.submodule_search_locations:
        return Path(next(iter(spec.submodule_search_locations)))
    return _GATEWAY_SERVER_ROOT / "packages"


PACKAGES_DIR = _packages_dir()


# ── Packs classifier ─────────────────────────────────────────────────────────
#
# Every api_corpus entry carries ``packs: [...]``: which packs must be
# installed for the entry's ROUTE to exist. A product's golden tags its corpus
# with its own rules, a flat table of ``(route prefix, packs)``, so that a test
# which strips a pack can pick the entries that survive (packs exactly
# ["core"]) and the paths that must be gone (``derive_pack_paths``).
#
# First match wins; ``{id}`` matches one path segment; unmatched paths are
# pure core. Query strings and #suffix corpus-key disambiguators are ignored.
# The reference application serves core routes only, so it passes no rules and
# every entry of its corpus is ["core"].
PACKS_CORE: tuple[str, ...] = ("core",)

PackRule = tuple[str, tuple[str, ...]]


def _compile(rules: tuple[PackRule, ...]) -> tuple[tuple[re.Pattern[str], tuple[str, ...]], ...]:
    return tuple(
        (re.compile("^" + re.escape(pattern).replace(re.escape("{id}"), "[^/]+")), packs) for pattern, packs in rules
    )


def _route_of(path: str) -> str:
    """Corpus entry path → matchable route (drop query + #suffix)."""
    return path.split("?", 1)[0].split("#", 1)[0]


def _classify(path: str, compiled: tuple[tuple[re.Pattern[str], tuple[str, ...]], ...]) -> list[str]:
    route = _route_of(path)
    for regex, packs in compiled:
        if regex.match(route):
            return list(packs)
    return list(PACKS_CORE)


def classify_packs(path: str, rules: tuple[PackRule, ...] = ()) -> list[str]:
    return _classify(path, _compile(rules))


def tag_packs(api_corpus: dict[str, Any], rules: tuple[PackRule, ...] = ()) -> None:
    """Tag every corpus entry in place (both master and actual sides pass
    through here, so the compare stays exact)."""
    compiled = _compile(rules)
    for entry in api_corpus.values():
        entry["packs"] = _classify(entry["path"], compiled)


def derive_pack_paths(api_corpus: dict[str, Any], pack: str) -> list[dict[str, str]]:
    """Every concrete ``{method, path}`` from entries tagged with ``pack``,
    deduplicated: the routes a product without that pack must not serve. The
    #suffix is corpus-key bookkeeping, not URL, and is stripped; query strings
    and instantiated node ids are kept (the entries are requestable as-is).
    """
    routes = {
        (entry["path"].split("#", 1)[0], key.split(" ", 2)[1])
        for key, entry in api_corpus.items()
        if pack in entry["packs"]
    }
    return [{"method": method, "path": path} for path, method in sorted(routes)]


# ── Capture ──────────────────────────────────────────────────────────────────

# Virtual epoch for MOCK-internal wall-clock reads (matches the TestClock
# epoch, src/core/shared/clock.py, purely for readability of dumped values).
_MOCK_TIME_EPOCH = 1_700_000_000.0


class _SteppingClock:
    """Deterministic substitute for mock-internal wall-clock reads.

    The harness pins the SERVER's clocks (TestClock, SIL virtual time), but a
    mock fleet keeps wall-clock reads of its own that leak into captured data:
    ``base_node._get_loop_time`` (event-loop time) drives a mock's simulated
    readings, and a mock that reads ``time.time()`` puts it in its payloads.
    Left real, the readings, and any alarm state derived from them, vary run
    to run.

    Every read returns the previous value + 1 s from a fixed epoch. All call
    sites live on the serialized poll/registration path (auto-loops are off
    and mock timer loops are disarmed by ``_capture``), so the call COUNT —
    and therefore every returned value — is run-invariant.
    """

    def __init__(self) -> None:
        self._now = _MOCK_TIME_EPOCH

    def time(self) -> float:
        self._now += 1.0
        return self._now

    def monotonic(self) -> float:
        return self.time()


def _frozen_now_datetime(instant: datetime) -> type[datetime]:
    """A ``datetime`` drop-in whose ``now(tz)`` returns a fixed ``instant``.

    Patched over a module's ``datetime`` binding to pin that module's calendar
    wall-clock reads to the golden capture day, while every other ``datetime``
    classmethod (``fromtimestamp``, ``fromisoformat``, …) is inherited
    unchanged. ``now`` yields the closured plain ``datetime`` (never a
    subclass instance) so downstream ``.replace()`` / arithmetic stay on the
    stdlib type.
    """

    class _FrozenNow(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            # instant is UTC-aware; mirror datetime.now(tz) semantics.
            return instant.astimezone(tz) if tz is not None else instant.replace(tzinfo=None)

    return _FrozenNow


@contextlib.contextmanager
def _pin_mock_wallclocks(
    wall_now: datetime | None = None,
    *,
    loop_time_modules: tuple[types.ModuleType, ...] = (),
    time_modules: tuple[types.ModuleType, ...] = (),
    datetime_modules: tuple[types.ModuleType, ...] = (),
) -> Iterator[None]:
    """Pin the remaining wall-clock couplings for the duration of a capture.

    Mock-layer clock reads are patched at each importing module and restored
    on exit, so the e2e suite and the golden smoke test see the real
    functions. The framework's own are ``base_node._get_loop_time`` and the
    firmware mock's copy of it; a product adds its packs' mock-node modules:
    ``loop_time_modules`` import ``_get_loop_time`` by NAME, ``time_modules``
    read ``time.time``/``time.monotonic`` through a module-level ``time``
    binding. The server-side freshness sweep is idled via
    ``FRESHNESS_SWEEP_SEC`` — rationale inline below.

    When ``wall_now`` is given, it ALSO pins the calendar ``datetime.now``
    reads of a product's ``datetime_modules`` to that instant (the master
    manifest's ``captured_at``): a mock provider that anchors its day dates on
    ``datetime.now(UTC)``, say. Left real, those reads resolve to the
    machine's "today", so the corpus red-lines the oracle at every UTC
    midnight after the capture day. Pinning them keeps the values as real
    data frozen to the capture day (never a VOLATILE mask — the clock is the
    variable, not the data). ``None`` (the default) leaves these reads live
    for callers that don't own a frozen capture day. The framework's own
    time-series windows need no pin: they are laid out on the core clock,
    which a capture runs as the test clock.
    """
    import src.app as app_module
    from src.simulation.mock.core import base_node
    from src.simulation.mock.nodes import firmware

    clock = _SteppingClock()
    time_shim = types.SimpleNamespace(time=clock.time, monotonic=clock.monotonic)
    patches: list[tuple[Any, str, Any]] = [(base_node, "_get_loop_time", base_node._get_loop_time)]
    base_node._get_loop_time = clock.time
    # Every read returns the previous value + 1 s whichever module makes it,
    # so the values depend only on the call count, not on the patch order.
    for _mod in (*loop_time_modules, firmware):
        patches.append((_mod, "_get_loop_time", _mod._get_loop_time))
        _mod._get_loop_time = clock.time  # type: ignore[attr-defined]
    # setattr: mypy types the binding as a Module. A wall read here leaks into
    # firmware TRAJECTORY: a warm second in-process capture reaches its first
    # poll seconds faster than a cold first one, and the SIL firmware sees a
    # different elapsed time.
    for _mod in time_modules:
        patches.append((_mod, "time", _mod.time))  # type: ignore[attr-defined]
        setattr(_mod, "time", time_shim)  # noqa: B010
    patches.append((app_module, "FRESHNESS_SWEEP_SEC", app_module.FRESHNESS_SWEEP_SEC))
    # The server-side freshness sweep is NOT gated by MESH_AUTO_START_LOOPS, and
    # its injectable clock.sleep(20) fires ~90 queued iterations during a long
    # advance_time — racing the act's own polls (observed as a ±1
    # device_view_model_updated flake). Every quality transition the capture
    # exercises arrives via the deterministic poll/ingest context-change path,
    # so the sweep is idled for the capture. Read at each boot's closure from
    # the module global, so this covers a gateway-restart act too.
    app_module.FRESHNESS_SWEEP_SEC = 10**9
    # Calendar date pin (scoped to capture), for the product modules that read
    # datetime.now(UTC) for a day's dates.
    if wall_now is not None:
        frozen = _frozen_now_datetime(wall_now)
        for _dt_module in datetime_modules:
            patches.append((_dt_module, "datetime", _dt_module.datetime))  # type: ignore[attr-defined]
            setattr(_dt_module, "datetime", frozen)  # noqa: B010
    try:
        yield
    finally:
        for module, attr, original in patches:
            setattr(module, attr, original)


# ── Provenance ───────────────────────────────────────────────────────────────


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _data_model_sha256(*, pack_fragments: bool = True) -> str:
    """One digest over the data model a product actually consumes.

    ``features_desc.py`` assembles the data model from the framework's
    fragments beside it (``features_core.py``, ``features_demo.py``) and the
    ones a pack registers (``packages/<pack>/features_<pack>.py``), so a
    change to any fragment is a data-model change even when
    ``features_desc.py`` itself is untouched. Each file contributes its name
    and its own digest, in name order, so adding or removing a fragment also
    moves the result. ``pack_fragments=False`` leaves out every pack's
    fragment, for a product that carries none (the reference application).
    """
    outer = hashlib.sha256()
    fragments = [*MESH_DIR.glob("features_*.py")]
    if pack_fragments:
        fragments += PACKAGES_DIR.glob("*/features_*.py")
    for path in sorted(fragments, key=lambda p: p.name):
        outer.update(f"{path.name}\0{_sha256(path)}\n".encode())
    return outer.hexdigest()


def _first_output_line(*argv: str) -> str | None:
    try:
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=15, check=False)  # noqa: S603
    except OSError:
        return None
    out = (proc.stdout or proc.stderr).strip()
    return out.splitlines()[0] if proc.returncode == 0 and out else None


def _capture_now(manifest_path: Path) -> datetime:
    """The golden run's frozen wall clock: the capture instant recorded in the
    master manifest's ``captured_at`` (falls back to real now when no master
    exists yet — a first-ever capture, which then records its own instant).

    Reading the pin from the manifest — rather than hardcoding a date — is what
    keeps a future ``UPDATE_GOLDEN`` refresh self-consistent: the refresh writes
    the same instant it pinned the capture to (see each product's golden), so
    the next compare re-anchors the forecast to a value the master already
    encodes.
    """
    if manifest_path.exists():
        recorded = json.loads(manifest_path.read_text(encoding="utf-8")).get("captured_at")
        if recorded:
            return datetime.fromisoformat(recorded)
    return datetime.now(UTC)


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "") not in ("", "0")
