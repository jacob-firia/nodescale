# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The framework's own product catalog: the reference application, product id ``demo``.

Declared in the ``nodescale.products`` entry-point group (see
:mod:`src.infrastructure.config.products`), so the framework's command-line tools work when no
product is installed beside it. Light on purpose:
loading a catalog must not import the app, because reading the data model fixes it and a product's
packs register their fragments afterwards. It holds the reference application's facts (its product
id, border-router default and mock scenario), which its composition root and the image's entry
point read from here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.infrastructure.config.products import FRAMEWORK_DISTRIBUTION, UnknownProductError

if TYPE_CHECKING:
    from src.composition.contract import PackRegistration
    from src.mesh.border_router.contract import BorderRouterKind

#: The reference application's product id.
PRODUCT_ID = "demo"
#: Its mesh when the gateway's ``BORDER_ROUTER`` is unset: the in-memory mock fleet. A product
#: catalog that lists the reference application states the same default; a product-side test
#: holds the two equal.
BORDER_ROUTER_DEFAULT: BorderRouterKind = "mock"
#: The mock-fleet scenario it starts, the ``gateway.mockScenario`` of its pack's manifest
#: (``packs/demo/pack.yaml``); a test holds the two equal.
MOCK_SCENARIO = "demo"
#: The host command that prints a setup code on a gateway the framework's install set up.
SETUP_CODE_COMMAND = "nodescale-gateway setup-code"


class ReferenceCatalog:
    """The reference application alone, installed as the framework's distribution."""

    def product_ids(self) -> tuple[str, ...]:
        return (PRODUCT_ID,)

    def packs(self, product: str) -> list[PackRegistration]:
        if product != PRODUCT_ID:
            raise UnknownProductError(f"Unknown product: {product!r} (expected {PRODUCT_ID!r})")
        from src.composition.demo import packs

        return packs()

    def distribution(self, product: str) -> str | None:
        return FRAMEWORK_DISTRIBUTION if product == PRODUCT_ID else None

    def setup_code_command(self, product: str) -> str | None:
        # The framework's install puts its host command on the gateway (deploy/host).
        return SETUP_CODE_COMMAND if product == PRODUCT_ID else None


CATALOG = ReferenceCatalog()
