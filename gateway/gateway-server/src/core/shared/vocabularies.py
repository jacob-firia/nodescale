# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Open vocabularies: the enums whose values come from the packs as well as the core.

A command's kind, an event's kind, the subsystem a write came from and an
alarm's type are each one enum, so the gateway parses, stores and serves each
as one type whatever product it runs. The core's own values are the enum's
members. A pack adds its values by the enum's name, in
``PackRegistration.vocabularies``, and ``create_app`` registers them. A
registered value then parses through the enum, ``CommandKind("x")``, and
serves like a member; a value no composed pack registered does not parse, so a
product never accepts a kind it has no code for.

A vocabulary may have no members at all, when every value is a pack's: the
asset tag types are one. Pydantic would accept only an instance of such an
enum and describe it with no type, so it parses and describes it here: a
string, parsed by value, listing no values (the API description adds the
values the product's packs register). It has no ``enum`` until then: an
empty one would admit no string at all, and a client generated from it
would have a type no value has.

A pack value is made on its first parse and kept in the enum's value map, so
it is one object from then on: it compares, hashes and keys a dict as a member
does. A member hashes by its name, never as its string, so a dict keyed by
members is read with a member, never with the bare string. Parse a pack value
at call time, never at import: the values are registered when the app is
created, after every module is imported.
"""

from __future__ import annotations

import inspect
from enum import Enum, EnumMeta
from typing import TYPE_CHECKING, Any

from pydantic_core import core_schema

if TYPE_CHECKING:
    from collections.abc import Iterable

    from pydantic import GetCoreSchemaHandler, GetJsonSchemaHandler
    from pydantic.json_schema import JsonSchemaValue

# The values the packs registered for each open vocabulary, by class, in
# registration order. A dict keeps the order and drops a repeat.
_REGISTERED: dict[type[Any], dict[str, None]] = {}


class _OpenVocabularyType(EnumMeta):
    """Parses a value of a vocabulary that has no members.

    Python refuses to look up a value in an enum with no members before it asks
    the enum's ``_missing_``, so a pack value of such a vocabulary is looked up
    here instead. A vocabulary with members is parsed as any enum is.
    """

    def __call__(cls, value: Any, *args: Any, **kwargs: Any) -> Any:
        if args or kwargs or cls._member_map_:
            return super().__call__(value, *args, **kwargs)
        member = cls._value2member_map_.get(value) if isinstance(value, str) else None
        if member is None:
            member = cls._missing_(value)  # type: ignore[attr-defined]  # cls is an enum class; EnumMeta does not declare it
        if member is None:
            raise ValueError(f"{value!r} is not a valid {cls.__qualname__}")
        return member


class OpenVocabulary(str, Enum, metaclass=_OpenVocabularyType):
    """An enum whose members are the core's values, and which also parses the values packs register."""

    @classmethod
    def _missing_(cls, value: object) -> Any:
        """A registered pack value reads as a member of its own, made once and kept."""
        if not isinstance(value, str) or value not in _REGISTERED.get(cls, {}):
            return None
        member = str.__new__(cls, value)
        member._name_ = value.upper()
        member._value_ = value
        return cls._value2member_map_.setdefault(value, member)

    @classmethod
    def register(cls, values: Iterable[str]) -> None:
        """Accept *values* beyond the members; a value a member already has is skipped."""
        registered = _REGISTERED.setdefault(cls, {})
        members = {member.value for member in cls}
        for value in values:
            if value not in members:
                registered[value] = None

    @classmethod
    def registered(cls) -> tuple[str, ...]:
        """The values registered beyond the members, in registration order."""
        return tuple(_REGISTERED.get(cls, ()))

    @classmethod
    def __get_pydantic_core_schema__(cls, source: Any, handler: GetCoreSchemaHandler) -> core_schema.CoreSchema:
        """A vocabulary with members validates as any enum does; one with none parses each value by value."""
        if cls.__members__:
            return handler(source)

        def parse(value: Any) -> Any:
            return value if isinstance(value, cls) else cls(value)

        def describe(schema: core_schema.CoreSchema, json_handler: GetJsonSchemaHandler) -> JsonSchemaValue:
            json_schema = json_handler(schema)
            described = json_handler.resolve_ref_schema(json_schema)
            described.update(title=cls.__name__)
            if cls.__doc__:
                described["description"] = inspect.cleandoc(cls.__doc__)
            return json_schema

        return core_schema.no_info_plain_validator_function(
            parse,
            # Pydantic's own reference for the class, so the description has one
            # component of the enum's name, as it has for an enum with members.
            ref=f"{cls.__module__}.{cls.__qualname__}:{id(cls)}",
            json_schema_input_schema=core_schema.str_schema(),
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda member: member.value, return_schema=core_schema.str_schema(), when_used="json"
            ),
            metadata={"pydantic_js_functions": [describe]},
        )

    @classmethod
    def reset(cls) -> None:
        """Forget every registered value, and the member made for each, as a fresh process has."""
        members = {member.value for member in cls}
        for value in [value for value in cls._value2member_map_ if value not in members]:
            del cls._value2member_map_[value]
        _REGISTERED.pop(cls, None)
