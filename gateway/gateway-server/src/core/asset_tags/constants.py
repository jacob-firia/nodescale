# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Asset-tag freshness constants and classification rule.

The thresholds are the gateway's responsibility, not the console's: the
gateway owns the canonical clock and emits a single classification that
every viewer reads identically.

Thresholds are hardcoded by design (operators do not tune freshness
boundaries):

* ``STALE_THRESHOLD_MIN = 5`` — observed every 5 s in normal operation;
  5 min of silence is the "watch" signal.
* ``LOST_THRESHOLD_MIN = 60`` — long enough that a lunch break doesn't
  trip the alert; short enough that 1 h means the tag needs investigation.
"""

from __future__ import annotations

from enum import Enum

from src.core.shared.vocabularies import OpenVocabulary

STALE_THRESHOLD_MIN = 5
LOST_THRESHOLD_MIN = 60


class AssetTagFreshness(str, Enum):
    """Coarse classification of how recently an asset-tag was observed.

    Boundary semantics (age = ``gateway_now - tag.last_seen_at``):
        * ``LIVE``   — age < 1 min
        * ``RECENT`` — 1 min ≤ age < STALE_THRESHOLD_MIN
        * ``STALE``  — STALE_THRESHOLD_MIN ≤ age < LOST_THRESHOLD_MIN
        * ``LOST``   — age ≥ LOST_THRESHOLD_MIN
    """

    LIVE = "live"
    RECENT = "recent"
    STALE = "stale"
    LOST = "lost"


_LIVE_MAX_SECONDS = 60
_STALE_MIN_SECONDS = STALE_THRESHOLD_MIN * 60
_LOST_MIN_SECONDS = LOST_THRESHOLD_MIN * 60


def compute_freshness(age_seconds: float) -> AssetTagFreshness:
    """Classify an asset-tag's age into the four-bucket freshness enum.

    Args:
        age_seconds: ``gateway_now - tag.last_seen_at`` in seconds.
            Negative inputs treated as ``LIVE`` (clock skew tolerance).
    """
    if age_seconds < _LIVE_MAX_SECONDS:
        return AssetTagFreshness.LIVE
    if age_seconds < _STALE_MIN_SECONDS:
        return AssetTagFreshness.RECENT
    if age_seconds < _LOST_MIN_SECONDS:
        return AssetTagFreshness.STALE
    return AssetTagFreshness.LOST


# ── Commissioning types ─────────────────────────────────────────────────────


# The packs declare the values (``PackRegistration.tag_types``), and what each
# does, in ``src.core.asset_tags.tag_types``. The docstring is the published
# API's description of the vocabulary, so it says only what holds for every
# pack's types.
class AssetTagType(OpenVocabulary):
    """Hard-coded catalog of asset-tag types.

    Each value maps to a firmware action on the device. Types are not
    operator-editable; each pack binds its types to firmware behaviour.
    """
