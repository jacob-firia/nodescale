# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Address-search primitive — the punctuation table every device search shares."""

import pytest

from src.core.shared.search import matches_address_search

MAC = "AA:BB:CC:DD:EE:01"
NAME = "Row 12 North"
NODE_ID = "node-AA:BB:CC:DD:EE:01"


@pytest.mark.parametrize(
    "needle",
    [
        pytest.param("AA:BB:CC:DD:EE:01", id="exact"),
        pytest.param("aa:bb:cc:dd:ee:01", id="lowercase"),
        pytest.param("AABBCCDDEE01", id="bare"),
        pytest.param("aabbccddee01", id="bare-lowercase"),
        pytest.param("AA-BB-CC-DD-EE-01", id="dashes"),
        pytest.param("AA.BB.CC.DD.EE.01", id="dots"),
        pytest.param("AA BB CC DD EE 01", id="spaces"),
        pytest.param("DDEE01", id="bare-suffix"),
        pytest.param("DD:EE:01", id="punctuated-suffix"),
    ],
)
def test_address_forms_all_find_the_same_device(needle: str) -> None:
    """Every way a tech might write the address finds the unit."""
    assert matches_address_search(needle, NAME, NODE_ID, MAC)


@pytest.mark.parametrize(
    "needle",
    [
        pytest.param(":::", id="separators"),
        pytest.param(" - . ", id="mixed-separators"),
    ],
)
def test_separators_only_matches_nothing(needle: str) -> None:
    """An all-punctuation needle would match every device — treat it as no match.

    Stripping both sides turns such a needle into the empty string, which is a
    substring of everything; the guard suppresses that pass entirely.
    """
    assert not matches_address_search(needle, NAME, NODE_ID, MAC)


def test_a_lone_separator_still_matches_raw() -> None:
    """The guard covers the stripped pass only — the raw pass is untouched.

    A single ``:`` is literally present in a punctuated address, so it matches
    the way any other substring would. Suppressing that would mean special-casing
    the raw pass, which is what keeps ordinary name search predictable.
    """
    assert matches_address_search(":", MAC)
    assert not matches_address_search(":", NAME)


def test_plain_name_search_is_unchanged() -> None:
    assert matches_address_search("north", NAME, NODE_ID, MAC)
    assert matches_address_search("Row 12", NAME, NODE_ID, MAC)


def test_name_match_survives_separator_stripping() -> None:
    """A name containing a separator is still found by its punctuated form.

    "Row 12" strips to "Row12", so the raw pass must run first — otherwise a
    hyphenated or spaced name would only match with its punctuation removed.
    """
    assert matches_address_search("Row 12 North", NAME, NODE_ID, MAC)


def test_non_matching_needle() -> None:
    assert not matches_address_search("FF:FF:FF", NAME, NODE_ID, MAC)
    assert not matches_address_search("south", NAME, NODE_ID, MAC)


def test_none_and_empty_haystacks_are_skipped() -> None:
    """Callers pass optional fields straight through; absence is not a match."""
    assert not matches_address_search("aa", None, "")
    assert matches_address_search("aa", None, "", MAC)


def test_empty_needle_matches_any_present_haystack() -> None:
    """Callers guard on a falsy search term; an empty needle is a no-op filter."""
    assert matches_address_search("", NAME)
