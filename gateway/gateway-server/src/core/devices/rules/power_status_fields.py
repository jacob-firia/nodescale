# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""A device's power status: the model the product serves and the builder that fills it.

The core's ``pwr`` set reports a battery generically, and the core fills the
power status from those generic readings alone: voltages, currents, the
battery's temperature and state of charge, and the power they make
(``PowerStatus``). What a device's charging electronics report beyond that
(its charging phase, its fault and decision words, its charge temperature
window, why charging is limited) means what the device's own hardware says it
means. A pack that knows the hardware serves its own power status model
(``PackRegistration.response_models["power_status"]``, which declares the
core's fields and its own) and gives a builder
(``PackRegistration.power_status_fields``). The builder is called with the raw
``pwr`` readings and returns the model's fields by name, which the core lays
over its own. Without one, the core's model and fields are the answer.

The product's device detail model (the ``node_detail`` slot) must nest the
power status model at ``status.power``, so the response serves what the
builder fills; installing checks it. One builder per product: two packs giving
one stop startup.
"""

from __future__ import annotations

import types
from collections.abc import Callable, Mapping
from typing import Any, Union, get_args, get_origin

from src.core.devices.schemas.base import PowerStatus

__all__ = ["POWER_STATUS_FIELDS", "PowerStatusFields", "PowerStatusFieldsRegistry", "nested_power_model"]

#: The raw ``pwr`` readings -> power status fields by name.
PowerStatusFields = Callable[[Mapping[str, Any]], Mapping[str, Any]]

_NONE: Mapping[str, Any] = types.MappingProxyType({})


def _model_in(annotation: Any) -> Any:
    """The model an ``X``, ``Optional[X]`` or ``X | None`` annotation names, or None."""
    if get_origin(annotation) in (Union, types.UnionType):
        found = [arg for arg in get_args(annotation) if arg is not type(None)]
        return found[0] if len(found) == 1 else None
    return annotation


def _field_model(model: Any, name: str) -> Any:
    """The model a pydantic model's field ``name`` holds, or None."""
    field = getattr(model, "model_fields", {}).get(name)
    return None if field is None else _model_in(field.annotation)


def nested_power_model(detail_model: Any) -> Any:
    """The power status model a device detail model serves at ``status.power``, or None."""
    return _field_model(_field_model(detail_model, "status"), "power")


class PowerStatusFieldsRegistry:
    """The composed product's power status model and builder, installed once per composed app."""

    def __init__(self) -> None:
        self._model: type[Any] = PowerStatus
        self._builder: PowerStatusFields | None = None

    def install(
        self,
        builders: Mapping[str, PowerStatusFields],
        *,
        model: type[Any] | None = None,
        detail_model: type[Any] | None = None,
    ) -> None:
        """Make this pack's builder and model the product's, replacing any installed before.

        ``builders`` maps each pack that gives a builder to it; ``model`` is the
        power status model the product serves (the core's when None), and
        ``detail_model`` the device detail model it serves, which must nest
        ``model`` at ``status.power``. Raises ``ValueError`` naming the packs
        when more than one gives a builder, or naming the model the detail
        model nests instead, and then leaves the installed ones as they were.
        """
        if len(builders) > 1:
            raise ValueError(f"more than one pack gives a power status builder: {sorted(builders)}")
        model = model or PowerStatus
        if detail_model is not None:
            nested = nested_power_model(detail_model)
            # Exactly the model: a detail model nesting a base of it would serve
            # only the base's fields, and one nesting a subclass would refuse it.
            if nested is not model:
                raise ValueError(
                    f"the device detail model {detail_model.__name__} serves {getattr(nested, '__name__', None)} "
                    f"at status.power, not the power status model {model.__name__}"
                )
        self._builder = next(iter(builders.values()), None)
        self._model = model

    def reset(self) -> None:
        self.install({})

    @property
    def model(self) -> type[Any]:
        """The power status model the product serves."""
        return self._model

    def fields(self, pwr: Mapping[str, Any]) -> Mapping[str, Any]:
        """The installed builder's fields for these readings, or none without one."""
        if self._builder is None:
            return _NONE
        return self._builder(pwr)


#: The power status model and builder of the product the process composed.
POWER_STATUS_FIELDS = PowerStatusFieldsRegistry()
