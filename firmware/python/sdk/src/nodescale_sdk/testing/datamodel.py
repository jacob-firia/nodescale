# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The node's data model, in memory: what ``nodescale.dm`` reads and writes, and what the gateway sees.

Each set is built from its module's ``SCHEMA`` blob, as the node builds it. The rules are the
node's: an application writes only properties the gateway does not write, only in sets it
registered; the gateway writes only the others; the alarm quartet is kept consistent.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from types import ModuleType
from typing import Any

from . import schema as sch

#: The sets the node's core image compiles in. Every other set, a core pack's included, is
#: registered by the application that uses it.
COMPILED = ("node", "pwr", "thrdnet", "app")


def _max_app_sets() -> int:
    """The most sets an application may register: ``bundle_limits.MAX_LEARNED_SETS``."""
    from ..check import codecs
    from ..cli import bundle_tool

    return codecs(bundle_tool()).limits.MAX_LEARNED_SETS


@dataclass
class SetState:
    schema: sch.Schema | None
    values: dict[int, Any]
    app_owned: bool
    on_written: Callable[[ModuleType], Any] | None = None
    module: ModuleType | None = None
    writes: list[tuple[int, Any]] = field(default_factory=list)


def _name(module: Any) -> str:
    name = getattr(module, "NAME", None)
    if not isinstance(name, str):
        raise TypeError("not a feature set's module: %r" % (module,))
    return name


def coerce(name: str, prop: sch.Prop, value: Any) -> Any:
    """*value* as the node stores it in *prop*, or the node's error."""
    kind = prop.type
    if kind == "bool":
        return bool(value)
    if kind in sch.RANGES:
        if not isinstance(value, int):
            raise TypeError("can't convert %s to int" % type(value).__name__)
        value = int(value)
        if value >= 1 << 64 or value < -(1 << 63):
            raise OverflowError("overflow converting long int to machine word")
        if kind == "uint64":
            return value & ((1 << 64) - 1)
        low, high = sch.RANGES[kind]
        if not low <= value <= high:
            raise ValueError("%s.%s: %d is out of range for %s" % (name, prop.name, value, kind))
        return value
    if kind == "float":
        if not isinstance(value, (int, float)):
            raise TypeError("can't convert %s to float" % type(value).__name__)
        return sch.single(float(value))
    if kind in sch.ARRAYS:
        items = list(value)
        if len(items) > prop.count:
            raise ValueError("longer than the property")
        element = sch.Prop(prop.key, prop.name, {"float_array": "float", "uint8_array": "uint8",
                                                 "uint64_array": "uint64"}[kind], prop.access, 0, None)
        return [coerce(name, element, v) for v in items]
    if kind == "byte_string":
        data = bytes(memoryview(value))
        if len(data) > prop.count:
            raise ValueError("longer than the property")
        return data
    if not isinstance(value, str):
        raise TypeError("can't convert %s to str" % type(value).__name__)
    if len(value.encode()) >= prop.count or "\0" in value:
        raise ValueError("longer than the property")
    return value


class DataModel:
    def __init__(self, on_callback: Callable[..., None]) -> None:
        self.sets: dict[str, SetState] = {}
        self._call = on_callback

    # ------------------------------------------------------------ the application's side

    def register(self, module: ModuleType, take_over: bool) -> str:
        name = _name(module)
        blob = getattr(module, "SCHEMA", None)
        if blob is None:
            raise ValueError("the core owns %s" % name)
        schema = sch.decode(bytes(blob))
        existing = self.sets.get(name)
        if name in COMPILED:
            if not take_over or name != "pwr":
                raise ValueError("%s: the core owns this set (only pwr may be taken over)" % name)
            state = self._compiled(module)
            result = "same" if state.app_owned else "taken"
            state.app_owned = True
            return result
        if take_over:
            raise ValueError("%s: take_over is for a core set" % name)
        if existing is not None and existing.schema == schema:
            existing.module = module
            return "same"
        if existing is None and sum(s.app_owned for s in self.sets.values()) >= _max_app_sets():
            raise ValueError("%s: too many sets registered" % name)
        values = {p.key: p.init for p in schema.props}
        if existing is not None and existing.schema is not None:
            for p in schema.props:
                old = existing.schema.prop(p.key)
                if old is not None and (old.type, old.count) == (p.type, p.count):
                    values[p.key] = existing.values[p.key]
        self.sets[name] = SetState(schema, values, True, None, module)
        return "updated" if existing is not None else "new"

    def _compiled(self, module: ModuleType) -> SetState:
        name = _name(module)
        state = self.sets.get(name)
        if state is None:
            blob = getattr(module, "SCHEMA", None)
            schema = sch.decode(bytes(blob)) if blob is not None else None
            values = {p.key: p.init for p in schema.props} if schema else {}
            state = self.sets[name] = SetState(schema, values, False, None, module)
        return state

    def state(self, module: ModuleType) -> SetState:
        name = _name(module)
        if name in COMPILED:
            return self._compiled(module)
        state = self.sets.get(name)
        if state is None:
            raise ValueError("%s is not registered" % name)
        return state

    @staticmethod
    def prop(name: str, state: SetState, key: Any) -> sch.Prop:
        prop = state.schema.prop(key) if state.schema is not None and isinstance(key, int) else None
        if prop is None:
            raise ValueError("%s has no property %r" % (name, key))
        return prop

    def get(self, module: ModuleType, key: int) -> Any:
        state = self.state(module)
        value = state.values[self.prop(_name(module), state, key).key]
        return list(value) if isinstance(value, list) else value

    def set(self, module: ModuleType, key: int, value: Any) -> None:
        name = _name(module)
        state = self.state(module)
        prop = self.prop(name, state, key)
        if not state.app_owned:
            raise ValueError("the core owns %s" % name)
        if prop.gateway_writes:
            raise ValueError("%s.%s is the gateway's to write" % (name, prop.name))
        state.values[prop.key] = coerce(name, prop, value)

    def _quartet(self, name: str, state: SetState) -> tuple[sch.Prop, sch.Prop, sch.Prop, sch.Prop | None]:
        schema = state.schema

        def named(n: str, kind: str) -> sch.Prop | None:
            p = schema.named(n) if schema is not None else None
            return p if p is not None and p.type == kind else None

        alarm, active, rtn = named("alarm", "uint8"), named("alarms_active", "uint64"), named("alarms_rtn", "uint64")
        if alarm is None or active is None or rtn is None:
            raise ValueError("%s has no alarm quartet" % name)
        return alarm, active, rtn, named("alarms_ack", "uint64")

    def _settle(self, state: SetState, alarm: sch.Prop, active: sch.Prop, rtn: sch.Prop) -> None:
        state.values[alarm.key] = 1 if state.values[active.key] else 3 if state.values[rtn.key] else 0

    def alarm_set(self, module: ModuleType, alarm_id: int, on: Any) -> None:
        name = _name(module)
        state = self.state(module)
        if not state.app_owned:
            raise ValueError("the core owns %s" % name)
        if not isinstance(alarm_id, int):
            raise TypeError("can't convert %s to int" % type(alarm_id).__name__)
        alarm, active, rtn, _ = self._quartet(name, state)
        if not 0 <= alarm_id < 64:
            raise ValueError("%s: alarm %d is out of range" % (name, alarm_id))
        bit = 1 << alarm_id
        if on:
            state.values[active.key] |= bit
            state.values[rtn.key] &= ~bit
        elif state.values[active.key] & bit:
            state.values[active.key] &= ~bit
            state.values[rtn.key] |= bit
        self._settle(state, alarm, active, rtn)

    def on_written(self, module: ModuleType, callback: Callable[[ModuleType], Any] | None) -> None:
        if callback is not None and not callable(callback):
            raise TypeError("the callback must be callable or None")
        self.state(module).on_written = callback

    # ------------------------------------------------------------ the gateway's side

    def by_name(self, name: str) -> SetState:
        state = self.sets.get(name)
        if state is None or state.schema is None:
            raise KeyError("%s is not a set on this node (registered: %s)" % (name, ", ".join(sorted(self.sets))))
        return state

    def resolve(self, name: str, prop: str | int) -> tuple[SetState, sch.Prop]:
        state = self.by_name(name)
        assert state.schema is not None
        p = state.schema.named(prop) if isinstance(prop, str) else state.schema.prop(prop)
        if p is None:
            raise KeyError("%s has no property %r" % (name, prop))
        return state, p

    def read(self, name: str, prop: str | int) -> Any:
        state, p = self.resolve(name, prop)
        value = state.values[p.key]
        return list(value) if isinstance(value, list) else value

    def write(self, name: str, prop: str | int, value: Any) -> None:
        """A gateway write: committed, then the set's ``on_written`` runs in the VM."""
        state, p = self.resolve(name, prop)
        if not p.gateway_writes:
            raise ValueError("%s.%s is the node's to write, not the gateway's" % (name, p.name))
        state.values[p.key] = coerce(name, p, value)
        state.writes.append((p.key, state.values[p.key]))
        if p.name == "alarms_ack":
            self._ack(name, state)
        if state.on_written is not None and state.module is not None:
            self._call(state.on_written, state.module)

    def _ack(self, name: str, state: SetState) -> None:
        alarm, active, rtn, ack = self._quartet(name, state)
        if ack is None or not state.values[ack.key]:
            return
        state.values[rtn.key] &= ~state.values[ack.key]
        state.values[ack.key] = 0
        self._settle(state, alarm, active, rtn)

    def alarms(self, name: str) -> tuple[set[int], set[int], int]:
        state = self.by_name(name)
        _, active, rtn, _ = self._quartet(name, state)
        alarm = self._quartet(name, state)[0]

        def bits(mask: int) -> set[int]:
            return {i for i in range(64) if mask >> i & 1}

        return bits(state.values[active.key]), bits(state.values[rtn.key]), state.values[alarm.key]


def is_nan(value: Any) -> bool:
    return isinstance(value, float) and math.isnan(value)


__all__: Sequence[str] = ("COMPILED", "DataModel", "SetState", "coerce", "is_nan")
