# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The installed product catalogs, found through the ``nodescale.products`` entry-point group."""

from __future__ import annotations

from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from src.composition.reference_catalog import CATALOG as REFERENCE
from src.infrastructure.config import products
from src.infrastructure.config.products import (
    FRAMEWORK_DISTRIBUTION,
    UnknownProductError,
    product_distribution,
    product_ids,
    product_packs,
    product_setup_code_command,
)


@dataclass
class _Catalog:
    ids: tuple[str, ...]
    dist: str
    packs_by_product: dict[str, list[Any]] = field(default_factory=dict)
    command: str = "acme-gateway setup-code"

    def product_ids(self) -> tuple[str, ...]:
        return self.ids

    def packs(self, product: str) -> list[Any]:
        return self.packs_by_product.get(product, [])

    def distribution(self, product: str) -> str | None:
        return self.dist if product in self.ids else None

    def setup_code_command(self, product: str) -> str | None:
        return self.command if product in self.ids else None


def _entry(name: str, obj: object, dist: str) -> SimpleNamespace:
    return SimpleNamespace(name=name, value=f"{dist}:{name}", dist=SimpleNamespace(name=dist), load=lambda: obj)


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch):
    """Install these entry points in the group, in this (discovery) order."""

    def install(*entries: SimpleNamespace) -> None:
        def fake_entry_points(*, group: str) -> list[SimpleNamespace]:
            assert group == products.GROUP
            return list(entries)

        monkeypatch.setattr(products, "entry_points", fake_entry_points)

    return install


@pytest.mark.unit
class TestInstalledCatalogs:
    def test_the_framework_alone_serves_the_reference_application(self, installed) -> None:
        installed(_entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION))
        assert product_ids() == ("demo",)
        assert product_distribution("demo") == FRAMEWORK_DISTRIBUTION
        assert [p.id for p in product_packs("demo")] == ["demo", "zigbee"]

    def test_a_product_catalog_comes_before_the_frameworks(self, installed) -> None:
        marker = object()
        product = _Catalog(("acme", "demo"), "acme-gateway", {"demo": [marker]})
        # Discovery order puts the framework's first; the lookup still asks the product's first.
        installed(
            _entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION),
            _entry("catalog", product, "acme-gateway"),
        )
        assert product_ids() == ("acme", "demo")
        assert product_distribution("demo") == "acme-gateway"
        assert product_packs("demo") == [marker]

    def test_an_unknown_product_is_refused_with_the_known_ones(self, installed) -> None:
        installed(_entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION))
        with pytest.raises(UnknownProductError, match=r"'nope' \(expected 'demo'\)"):
            product_packs("nope")
        assert product_distribution("nope") is None

    def test_the_setup_code_command_is_the_named_products_host_command(
        self, installed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        installed(
            _entry("catalog", _Catalog(("acme",), "acme-gateway"), "acme-gateway"),
            _entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION),
        )
        monkeypatch.setenv("GATEWAY_PRODUCT", "demo")
        assert product_setup_code_command() == "nodescale-gateway setup-code"
        assert product_setup_code_command("acme") == "acme-gateway setup-code"
        monkeypatch.setenv("GATEWAY_PRODUCT", "nope")
        assert product_setup_code_command() is None

    def test_with_no_product_named_the_command_is_the_one_every_product_shares(
        self, installed, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("GATEWAY_PRODUCT", raising=False)
        installed(_entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION))
        assert product_setup_code_command() == "nodescale-gateway setup-code"
        # A product repository's catalog answering for demo too: its products share its host.
        installed(
            _entry("catalog", _Catalog(("acme", "demo"), "acme-gateway"), "acme-gateway"),
            _entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION),
        )
        assert product_setup_code_command() == "acme-gateway setup-code"
        # Products that run on different hosts leave no one command to name.
        installed(
            _entry("catalog", _Catalog(("acme",), "acme-gateway"), "acme-gateway"),
            _entry("reference", REFERENCE, FRAMEWORK_DISTRIBUTION),
        )
        assert product_setup_code_command() is None

    def test_no_catalog_installed_knows_no_product(self, installed) -> None:
        installed()
        assert product_ids() == ()
        with pytest.raises(UnknownProductError, match="none installed"):
            product_packs("demo")

    def test_an_entry_point_that_is_not_a_catalog_is_refused(self, installed) -> None:
        installed(_entry("broken", object(), "acme-gateway"))
        with pytest.raises(TypeError, match="is not a ProductCatalog"):
            product_ids()

    def test_the_framework_declares_its_catalog_in_its_project(self) -> None:
        import tomllib
        from pathlib import Path

        pyproject = Path(__file__).resolve().parents[4] / "pyproject.toml"
        declared = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["entry-points"]
        assert declared[products.GROUP] == {"reference": "src.composition.reference_catalog:CATALOG"}
