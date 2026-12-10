# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for version resolution.

A product's catalog names the distribution its gateway image installs, and the
version a gateway reports is that distribution's. With no product installed
beside it, the only product is the reference application, which reports the
framework's own distribution, ``nodescale-gateway``.
"""

import re
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version

import pytest

from src.composition.reference_catalog import CATALOG as REFERENCE
from src.infrastructure.config import products
from src.infrastructure.config.settings import get_version


def _version_or_unknown(distribution: str) -> str:
    """A distribution's installed version; a bare source copy has no metadata."""
    try:
        return pkg_version(distribution)
    except PackageNotFoundError:
        return "unknown"


@pytest.fixture
def no_product(monkeypatch: pytest.MonkeyPatch) -> None:
    """The framework run alone: its own catalog is the only one installed."""
    monkeypatch.setattr(products, "catalogs", lambda: [REFERENCE])


@pytest.mark.unit
class TestGetVersion:
    def test_returns_valid_version_or_unknown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """get_version() returns a PEP 440 version when installed, else 'unknown'."""
        monkeypatch.delenv("GATEWAY_PRODUCT", raising=False)
        v = get_version()
        assert v == "unknown" or re.match(r"^\d+\.\d+\.\d+", v), f"Expected version (x.y.z[...]), got {v!r}"

    @pytest.mark.usefixtures("no_product")
    def test_matches_package_metadata(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Without a product, get_version() is the framework distribution's metadata."""
        monkeypatch.delenv("GATEWAY_PRODUCT", raising=False)
        assert get_version() == _version_or_unknown("nodescale-gateway")

    @pytest.mark.usefixtures("no_product")
    def test_the_reference_application_reports_the_frameworks_version(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GATEWAY_PRODUCT", "demo")
        assert get_version() == _version_or_unknown("nodescale-gateway")

    @pytest.mark.usefixtures("no_product")
    def test_a_product_no_catalog_knows_reports_unknown(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("GATEWAY_PRODUCT", "no-such-product")
        assert get_version() == "unknown"
