# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The alarm detail model the product serves, and the alarm history response built on it.

A pack whose alarm threshold source adds fields to an alarm's detail
(``AlarmThresholdRules.alarm_detail``, ``alarm_record``) declares them on a
subclass of :class:`AlarmDetail` under the ``alarm_detail`` response model slot.
Composition installs it here; the alarm list and a device's alarm history are
built from it, and :func:`build_alarm_detail` fills it. A product whose packs
add none serves :class:`AlarmDetail` itself.

The history response declares its rows' model, so a product with its own
detail model gets a history response of its own too, under the same name.
"""

from __future__ import annotations

from functools import cache

from pydantic import Field, create_model

from src.core.alarms.use_cases.schemas.alarm_responses import AlarmDetail, AlarmHistoryResponse

__all__ = [
    "alarm_detail_model",
    "alarm_history_response_model",
    "install_alarm_detail_model",
    "reset_alarm_detail_model",
]

_served: list[type[AlarmDetail]] = [AlarmDetail]


def install_alarm_detail_model(model: type[AlarmDetail]) -> None:
    """Serve ``model`` for every alarm detail, replacing any installed before."""
    _served[0] = model


def reset_alarm_detail_model() -> None:
    """Serve the core's :class:`AlarmDetail` again."""
    _served[0] = AlarmDetail


def alarm_detail_model() -> type[AlarmDetail]:
    """The alarm detail model the product serves."""
    return _served[0]


def alarm_history_response_model() -> type[AlarmHistoryResponse]:
    """The alarm history response whose rows are the served alarm detail model."""
    return _history_response(_served[0])


@cache
def _history_response(model: type[AlarmDetail]) -> type[AlarmHistoryResponse]:
    if model is AlarmDetail:
        return AlarmHistoryResponse
    alarms = AlarmHistoryResponse.model_fields["alarms"]
    return create_model(
        AlarmHistoryResponse.__name__,
        __base__=AlarmHistoryResponse,
        __doc__=AlarmHistoryResponse.__doc__,
        __module__=model.__module__,
        alarms=(list[model], Field(description=alarms.description)),  # type: ignore[valid-type]
    )
