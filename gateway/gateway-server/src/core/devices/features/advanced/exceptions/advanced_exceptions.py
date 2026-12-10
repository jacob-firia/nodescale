# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Domain exceptions for the Advanced Property Editor feature.

Plain Exception subclasses — no HTTP awareness. Translation to HTTP responses
lives in src/infrastructure/errors/handler_registrations.py.
"""


class UnknownFeatureSetError(Exception):
    """Raised when a feature set is not found in the registry."""

    def __init__(self, feature_set: str) -> None:
        self.feature_set = feature_set
        super().__init__(f"Feature set '{feature_set}' does not exist")


class UnknownPropertyError(Exception):
    """Raised when a property is not found in the given feature set."""

    def __init__(self, property_name: str, feature_set: str) -> None:
        self.property_name = property_name
        self.feature_set = feature_set
        super().__init__(f"Property '{property_name}' does not exist in feature set '{feature_set}'")


class PropertyNotWritableError(Exception):
    """Raised when attempting to write to a read-only property."""

    def __init__(self, property_name: str, feature_set: str) -> None:
        self.property_name = property_name
        self.feature_set = feature_set
        super().__init__(f"Property '{property_name}' in feature set '{feature_set}' is read-only")


class InvalidPropertyValueError(Exception):
    """Raised when a property value does not match the expected type or range."""

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)
