# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Pure-unit checks for the golden normalizer and diff readout.

Deliberately UNMARKED (no ``golden`` marker): these need no harness, no app
boot, and run in the default ``uv run pytest`` suite. The capture/compare gate
itself is each product's ``golden``-marked golden-master test.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest

from tests.golden._diff import (
    GOLDEN_DIR,
    clear_last_run,
    drift_report,
    git_diff_hint,
    last_run_dir_for,
    require_last_run,
    summarize_section,
)
from tests.golden._normalize import (
    SEQ_SENTINEL,
    TS_SENTINEL,
    GoldenNormalizer,
    ProductKeys,
    normalize_artifacts,
    renumber_autoincrement_pks,
)
from tests.snapshots._helpers import VOLATILE_SENTINEL

if TYPE_CHECKING:
    from pathlib import Path

# Any master folder serves the diff readout; the reference application's is the one here.
_MASTER = GOLDEN_DIR / "master-demo"

UUID_A = "aaaaaaaa-1111-2222-3333-444444444444"
UUID_B = "bbbbbbbb-5555-6666-7777-888888888888"

_ALIAS_RE = re.compile(r"^«id-\d+»$")


# ── UUID aliaser ─────────────────────────────────────────────────────────────


def test_same_uuid_aliases_identically_across_payloads() -> None:
    """Referential integrity: one aliaser spans every artifact of a run."""
    normalizer = GoldenNormalizer()
    corpus = normalizer.normalize({"commandId": UUID_A, "requestId": UUID_B})
    transcript = normalizer.normalize([{"event_type": "command_completed", "payload": {"command_id": UUID_A}}])

    assert _ALIAS_RE.match(corpus["commandId"])
    assert _ALIAS_RE.match(corpus["requestId"])
    assert corpus["commandId"] != corpus["requestId"]
    assert transcript[0]["payload"]["command_id"] == corpus["commandId"]


def test_uuid_shaped_values_alias_under_any_key() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"unanticipated": UUID_A, "plain": "not-a-uuid"})
    assert _ALIAS_RE.match(out["unanticipated"])
    assert out["plain"] == "not-a-uuid"


def test_id_alias_keys_alias_non_uuid_values_too() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"boot_id": "boot-7", "commandId": "cmd-42"})
    assert _ALIAS_RE.match(out["boot_id"])
    assert _ALIAS_RE.match(out["commandId"])


def test_event_sequence_ids_hit_the_seq_sentinel_not_the_aliaser() -> None:
    """Bus event ids are ordinals that count wall-coalesced publishes too;
    aliasing them would let one suppressed publish shift every later token."""
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"event_id": 42, "eventId": 43})
    assert out == {"event_id": SEQ_SENTINEL, "eventId": SEQ_SENTINEL}


def test_alias_numbering_is_stable_between_identical_captures() -> None:
    """Two runs over behaviorally-identical payloads yield identical tokens."""
    payload_run1 = {"api": {"commandId": UUID_A}, "transcript": [{"event_type": "x", "event_id": UUID_B}]}
    payload_run2 = {"api": {"commandId": UUID_B}, "transcript": [{"event_type": "x", "event_id": UUID_A}]}
    assert normalize_artifacts(payload_run1) == normalize_artifacts(payload_run2)


def test_drift_alarms_are_sentineled() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"driftAlarms": [{"propKey": "node.lat"}]})
    assert out == {"driftAlarms": VOLATILE_SENTINEL}


def test_a_generated_site_key_is_sentineled() -> None:
    """The site key is made fresh each run, so its point, fingerprint and console line vary."""
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"data": {"point": "ab" * 64, "fingerprint": "cd" * 32, "joinLine": "site key ab"}})
    assert out == {"data": dict.fromkeys(("fingerprint", "joinLine", "point"), VOLATILE_SENTINEL)}


def test_battery_seed_fields_are_sentineled() -> None:
    """Mock battery state is seeded from the shared RNG at node construction.

    Which node draws first decides its battery, and node construction is
    async-scheduled — so the capture-point value is not reproducible even
    within one process. It survived three golden refreshes as a baked-in
    baseline value before it was diagnosed (evidence: the demo master's
    node-1 `batterySoc` moved 49 -> 84 on a docstring-only commit).
    """
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"batterySoc": 84, "batteryLevel": 25.71, "vBat": 26.4})
    assert out == {
        "batterySoc": VOLATILE_SENTINEL,
        "batteryLevel": VOLATILE_SENTINEL,
        "vBat": VOLATILE_SENTINEL,
    }


def test_battery_twin_envelope_keeps_its_sync_state() -> None:
    """Under `advanced/values` a battery key names an envelope, not a scalar.

    Only the value members are RNG-seeded; `syncStatus` and the queued/sent
    timestamps are twin-sync state that acts do assert on. Masking the whole
    envelope would silently delete that coverage — it collapsed seven members
    to one scalar across five `pwr` props before this was caught.
    """
    normalizer = GoldenNormalizer()
    out = normalizer.normalize(
        {
            "batSoc": {
                "reported": 75,
                "desired": 80,
                "syncStatus": "SYNCED",
                "errorMessage": None,
                "pollsSinceSent": 2,
            }
        }
    )
    assert out["batSoc"]["reported"] == VOLATILE_SENTINEL
    assert out["batSoc"]["desired"] == VOLATILE_SENTINEL
    assert out["batSoc"]["syncStatus"] == "SYNCED"
    assert out["batSoc"]["pollsSinceSent"] == 2
    assert out["batSoc"]["errorMessage"] is None


def test_battery_absence_is_still_visible() -> None:
    """A null battery stays null rather than becoming the sentinel.

    Presence/absence is the part that carries parity signal — a device that
    reports no battery is different from one that reports a random level —
    and the None-passthrough is what preserves it.
    """
    normalizer = GoldenNormalizer()
    assert normalizer.normalize({"batterySoc": None}) == {"batterySoc": None}


# ── Time sentinels ───────────────────────────────────────────────────────────


def test_uptime_and_uptime_seconds_hit_the_sentinel() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize(
        {"uptime": 12345, "uptimeSeconds": 12345, "secondsSinceLastHeard": 3, "status": "online"}
    )
    assert out["uptime"] == TS_SENTINEL
    assert out["uptimeSeconds"] == TS_SENTINEL
    assert out["secondsSinceLastHeard"] == TS_SENTINEL
    assert out["status"] == "online"


def test_uptime_is_not_covered_by_the_vm_diff_gate() -> None:
    """The VM cache never strips uptime, so the
    normalizer must. If this ever starts failing, re-evaluate the DURATION
    class against view_model_cache.time_volatile_fields() instead of deleting
    the assertion."""
    from src.core.devices.aggregate.view_model_cache import time_volatile_fields

    stripped = time_volatile_fields()
    assert "uptime" not in stripped
    assert "uptimeSeconds" not in stripped


def test_wall_timestamps_masked_in_both_spellings() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize(
        {"timestamp": "2026-07-22T00:00:00Z", "createdAt": "x", "last_seen_at": "y", "lastSeen": "z"}
    )
    assert set(out.values()) == {TS_SENTINEL}


def test_sentinel_classes_preserve_none() -> None:
    """A field flipping None ↔ populated is drift the oracle must see."""
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"lastSeen": None, "uptime": None, "cpuUsage": None})
    assert out == {"lastSeen": None, "uptime": None, "cpuUsage": None}


# ── Remaining field classes ──────────────────────────────────────────────────


def test_host_metrics_and_tempfile_reuse_volatile_sentinel() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"cpuUsage": 12.5, "diskUsage": 40.0, "filename": "fw-abc123.bin"})
    assert set(out.values()) == {VOLATILE_SENTINEL}


def test_vpn_status_is_a_host_fact() -> None:
    """The gateway reads it from the machine's own Tailscale, so the same
    scenario reads `active` on a laptop that runs Tailscale and `unavailable`
    on CI."""
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"networkStatus": {"vpn": "active"}, "network": {"vpn": "unavailable"}})
    assert out == {"networkStatus": {"vpn": VOLATILE_SENTINEL}, "network": {"vpn": VOLATILE_SENTINEL}}


# A product's own fields: what a probe-sampling product's golden would name.
_PROBE_KEYS = ProductKeys(volatile=frozenset({"windowLabel"}), noisy_analog=frozenset({"probeLevel"}))


def test_a_product_volatile_field_masks_wherever_it_appears() -> None:
    """A field a product computes from the wall clock is not the core's to
    know; the product's golden names it and it masks like a host metric."""
    out = GoldenNormalizer(_PROBE_KEYS).normalize({"windowLabel": "since 14:00", "nested": {"windowLabel": "x"}})
    assert out == {"windowLabel": VOLATILE_SENTINEL, "nested": {"windowLabel": VOLATILE_SENTINEL}}


def test_a_product_field_is_untouched_without_its_keys() -> None:
    assert GoldenNormalizer().normalize({"windowLabel": "since 14:00", "probeLevel": 1.5}) == {
        "windowLabel": "since 14:00",
        "probeLevel": 1.5,
    }


def test_noisy_analog_masks_to_sentinel() -> None:
    """Found by the repro gate: round(x, 1) leaked wall-raced offsets and the
    sign of a rounded near-zero, so a noisy reading, the core's battery and a
    product's own alike, masks to the sentinel; clean floats stay."""
    out = GoldenNormalizer(_PROBE_KEYS).normalize({"probeLevel": -0.04, "vBat": 3.71, "cleanFloat": 2.1})
    assert out["probeLevel"] == VOLATILE_SENTINEL
    assert out["vBat"] == VOLATILE_SENTINEL
    assert out["cleanFloat"] == 2.1  # clean floats untouched


def test_noisy_analog_masks_nested_value_members() -> None:
    """The advanced/values corpus nests the analog under its prop key
    (``<prop>: {reported, desired, sync-state…}``): the value members mask,
    None passes through, and sync-state members keep their normal dispatch."""
    normalizer = GoldenNormalizer(_PROBE_KEYS)
    out = normalizer.normalize(
        {"probeLevel": {"reported": 13.50125, "desired": None, "syncStatus": "SYNCED", "lastSyncedAt": "2026-01-01"}}
    )
    assert out["probeLevel"] == {
        "reported": VOLATILE_SENTINEL,
        "desired": None,
        "syncStatus": "SYNCED",
        "lastSyncedAt": TS_SENTINEL,
    }


def test_normalize_artifacts_applies_the_product_keys() -> None:
    out = normalize_artifacts({"api_corpus": {"windowLabel": "since 14:00"}}, _PROBE_KEYS)
    assert out == {"api_corpus": {"windowLabel": VOLATILE_SENTINEL}}


def test_entity_lists_sort_by_natural_key() -> None:
    normalizer = GoldenNormalizer()
    out = normalizer.normalize({"items": [{"mac": "cc"}, {"mac": "aa"}, {"mac": "bb"}]})
    assert [item["mac"] for item in out["items"]] == ["aa", "bb", "cc"]


def test_semantically_ordered_lists_keep_order() -> None:
    normalizer = GoldenNormalizer()
    chain = [{"state": "PARKED"}, {"state": "RECOVERING"}, {"state": "AUTO"}]
    out = normalizer.normalize({"stateChain": list(chain)})
    assert out["stateChain"] == chain


# ── Dormant PK renumbering helper ────────────────────────────────────────────


def test_renumber_pks_is_dense_and_returns_the_mapping() -> None:
    rows = [{"id": 17, "v": "b"}, {"id": 4, "v": "a"}]
    renumbered, mapping = renumber_autoincrement_pks(rows)
    assert renumbered == [{"id": 1, "v": "a"}, {"id": 2, "v": "b"}]
    assert mapping == {4: 1, 17: 2}


# ── Diff readout ─────────────────────────────────────────────────────────────


def test_drift_report_none_when_identical(tmp_path: Path) -> None:
    artifacts = {"api_corpus": {"A0 GET /api/health": {"status": 200}}}
    assert drift_report(artifacts, dict(artifacts), last_run_dir=tmp_path / ".last_run", master_dir=_MASTER) is None
    assert not (tmp_path / ".last_run").exists()


def test_drift_report_tallies_new_drift_removed(tmp_path: Path) -> None:
    master = {
        "api_corpus": {"A0 GET /a": {"status": 200}, "A0 GET /gone": {"status": 200}},
        "db_end_state": {"events": [{"id": 1}]},
    }
    actual = {
        "api_corpus": {"A0 GET /a": {"status": 500}, "A0 GET /new": {"status": 200}},
        "db_end_state": {"events": [{"id": 1}]},
    }
    last_run = tmp_path / ".last_run"
    report = drift_report(master, actual, last_run_dir=last_run, master_dir=_MASTER)

    assert report is not None
    assert "api_corpus: 3 changed" in report
    assert "DRIFT: A0 GET /a" in report
    assert "NEW key not in master: A0 GET /new" in report
    assert "REMOVED key not in current run: A0 GET /gone" in report
    assert "db_end_state" not in report.split("Full view:")[0].split("—")[1].split("\n")[0]
    assert git_diff_hint(_MASTER, last_run) in report
    # Actuals dumped for git diff --no-index, one file per artifact.
    assert sorted(p.name for p in last_run.iterdir()) == ["api_corpus.json", "db_end_state.json"]


def test_each_product_has_its_own_last_run_folder() -> None:
    acme, demo = last_run_dir_for("acme"), last_run_dir_for("demo")

    assert acme != demo
    assert acme.parent == demo.parent
    assert git_diff_hint(_MASTER, demo) == "git diff --no-index tests/golden/master-demo tests/golden/.last_run/demo"


def test_always_write_dumps_actuals_without_drift(tmp_path: Path) -> None:
    artifacts = {"api_corpus": {"A0 GET /api/health": {"status": 200}}, "db_end_state": {}}
    last_run = tmp_path / "acme"

    assert drift_report(artifacts, dict(artifacts), last_run, master_dir=_MASTER, always_write=True) is None
    assert sorted(p.name for p in last_run.iterdir()) == ["api_corpus.json", "db_end_state.json"]
    require_last_run(last_run, artifacts, always_write=True)


def test_two_identical_runs_write_identical_folders(tmp_path: Path) -> None:
    artifacts = {"api_corpus": {"A0 GET /b": {"status": 200}, "A0 GET /a": {"status": 404}}}
    first, second = tmp_path / "first", tmp_path / "second"

    drift_report(artifacts, artifacts, first, master_dir=_MASTER, always_write=True)
    drift_report(artifacts, artifacts, second, master_dir=_MASTER, always_write=True)

    assert (first / "api_corpus.json").read_bytes() == (second / "api_corpus.json").read_bytes()


def test_clear_last_run_removes_an_earlier_runs_output(tmp_path: Path) -> None:
    last_run = tmp_path / "demo"
    last_run.mkdir()
    (last_run / "stale.json").write_text("{}", encoding="utf-8")

    clear_last_run(last_run)
    clear_last_run(last_run)  # a folder that is already gone is fine

    assert not last_run.exists()


def test_require_last_run_fails_when_an_always_write_run_left_nothing(tmp_path: Path) -> None:
    with pytest.raises(pytest.fail.Exception, match="must hold"):
        require_last_run(tmp_path / "acme", ["api_corpus"], always_write=True)


def test_require_last_run_fails_on_an_artifact_the_run_did_not_produce(tmp_path: Path) -> None:
    last_run = tmp_path / "acme"
    last_run.mkdir()
    (last_run / "api_corpus.json").write_text("{}", encoding="utf-8")
    (last_run / "vm_transcript.json").write_text("{}", encoding="utf-8")

    with pytest.raises(pytest.fail.Exception, match="must hold"):
        require_last_run(last_run, ["api_corpus"], always_write=True)


def test_require_last_run_checks_nothing_without_always_write(tmp_path: Path) -> None:
    require_last_run(tmp_path / "never-written", ["api_corpus"], always_write=False)


def test_summarize_section_degrades_to_whole_section_drift() -> None:
    assert summarize_section([1, 2], [1, 3]) == ["DRIFT: <whole section>"]
    assert summarize_section([1, 2], [1, 2]) == []
