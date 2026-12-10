# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The products installed beside the framework, and the packs each composes.

A product built on the framework is a distribution of its own, with its own catalog of product
ids. The framework's command-line tools run outside any product's app and must still be told
which products exist and which packs one composes: the mock fleet (``gw-mocknet``), a pack's
own generators, the stamp utility, the migration environment run from the alembic command
line, and the version a gateway reports. They never import a product's modules by a name
of the framework's choosing. A distribution declares a catalog in the ``nodescale.products``
entry-point group instead:

.. code-block:: toml

    [project.entry-points."nodescale.products"]
    catalog = "products.packs:CATALOG"

The object it names answers :class:`ProductCatalog`. The framework declares one for its own
reference application (product id ``demo``), so its tools work with nothing else installed. A
catalog from any other distribution comes first, so a product repository that lists ``demo`` in
its own catalog answers for it.
"""

from __future__ import annotations

from importlib.metadata import EntryPoint, entry_points
from typing import TYPE_CHECKING, Any, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Sequence

# A pack registration (src.composition.contract.PackRegistration). Typed loosely on purpose:
# naming the contract here, even for the type checker only, would make every module that reads
# the settings depend on the whole contract and the bounded contexts it names.
PackRegistration = Any

#: The entry-point group a product's distribution declares its catalog in.
GROUP = "nodescale.products"
#: The framework's own distribution, whose catalog comes last.
FRAMEWORK_DISTRIBUTION = "nodescale-gateway"


@runtime_checkable
class ProductCatalog(Protocol):
    """What a distribution's catalog answers about the products it builds."""

    def product_ids(self) -> Sequence[str]:
        """Every product id this catalog knows, in its own order."""
        ...

    def packs(self, product: str) -> Sequence[PackRegistration]:
        """The packs ``product`` composes on top of the core, registered, in order."""
        ...

    def distribution(self, product: str) -> str | None:
        """The Python distribution ``product``'s gateway image installs (its version is the gateway's)."""
        ...

    def setup_code_command(self, product: str) -> str | None:
        """The command the person at ``product``'s gateway host runs for a setup code.

        It is the host's command, as that person types it in the host's shell: the gateway logs
        it at each start while it has no owner, and the host is where the product's install puts
        it.
        """
        ...


class UnknownProductError(ValueError):
    """A product id no installed catalog knows."""


def _is_framework(entry: EntryPoint) -> bool:
    dist = getattr(entry, "dist", None)
    return dist is not None and dist.name == FRAMEWORK_DISTRIBUTION


def catalogs() -> list[ProductCatalog]:
    """Every installed catalog: other distributions' first (by entry-point name), the framework's last."""
    found = sorted(entry_points(group=GROUP), key=lambda e: (_is_framework(e), e.name, e.value))
    loaded: list[ProductCatalog] = []
    for entry in found:
        catalog = entry.load()
        if not isinstance(catalog, ProductCatalog):
            raise TypeError(f"{GROUP} entry point {entry.name} ({entry.value}) is not a ProductCatalog")
        loaded.append(catalog)
    return loaded


def _owner(product: str) -> ProductCatalog:
    for catalog in catalogs():
        if product in catalog.product_ids():
            return catalog
    known = " or ".join(repr(p) for p in product_ids()) or "none installed"
    raise UnknownProductError(f"Unknown product: {product!r} (expected {known})")


def product_ids() -> tuple[str, ...]:
    """Every installed product id, each once, in catalog order."""
    return tuple(dict.fromkeys(p for catalog in catalogs() for p in catalog.product_ids()))


def product_packs(product: str) -> list[PackRegistration]:
    """The packs ``product`` composes, from the first catalog that knows it.

    Raises:
        UnknownProductError: no installed catalog knows ``product``.
    """
    return list(_owner(product).packs(product))


def product_distribution(product: str) -> str | None:
    """The distribution ``product``'s image installs, or None for a product no catalog knows."""
    try:
        return _owner(product).distribution(product)
    except UnknownProductError:
        return None


def product_setup_code_command(product: str | None = None) -> str | None:
    """The command for a setup code at the running product's gateway host, or None.

    ``product`` defaults to ``GATEWAY_PRODUCT``. With no product named, it is the command every
    installed product shares. None for a product no catalog knows, and for products whose hosts
    differ, so a caller names no command rather than a wrong one.
    """
    import os

    named = product or os.environ.get("GATEWAY_PRODUCT") or None
    if named is not None:
        try:
            return _owner(named).setup_code_command(named)
        except UnknownProductError:
            return None
    shared = {_owner(p).setup_code_command(p) for p in product_ids()}
    return shared.pop() if len(shared) == 1 else None
