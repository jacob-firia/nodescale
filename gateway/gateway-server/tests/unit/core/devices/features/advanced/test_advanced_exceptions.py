# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Unit tests for src.core.devices.features.advanced.exceptions — no HTTP dependence."""

import pytest

from src.core.devices.features.advanced.exceptions.advanced_exceptions import (
    InvalidPropertyValueError,
    PropertyNotWritableError,
    UnknownFeatureSetError,
    UnknownPropertyError,
)
from src.mesh.features_desc import NODE_SET


@pytest.mark.unit
class TestUnknownFeatureSetError:
    def test_is_plain_exception_subclass(self):
        from src.infrastructure.errors import ApiError

        exc = UnknownFeatureSetError(feature_set="bogus")
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_feature_set_preserved(self):
        exc = UnknownFeatureSetError(feature_set="bogus")
        assert exc.feature_set == "bogus"
        assert "bogus" in str(exc)


@pytest.mark.unit
class TestUnknownPropertyError:
    def test_is_plain_exception_subclass(self):
        from src.infrastructure.errors import ApiError

        exc = UnknownPropertyError(property_name="missing", feature_set="envsns")
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_fields_preserved(self):
        exc = UnknownPropertyError(property_name="missing", feature_set="envsns")
        assert exc.property_name == "missing"
        assert exc.feature_set == "envsns"
        assert "missing" in str(exc)
        assert "envsns" in str(exc)


@pytest.mark.unit
class TestPropertyNotWritableError:
    def test_is_plain_exception_subclass(self):
        from src.infrastructure.errors import ApiError

        exc = PropertyNotWritableError(property_name="ro_prop", feature_set=NODE_SET)
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_fields_preserved(self):
        exc = PropertyNotWritableError(property_name="ro_prop", feature_set=NODE_SET)
        assert exc.property_name == "ro_prop"
        assert exc.feature_set == NODE_SET


@pytest.mark.unit
class TestInvalidPropertyValueError:
    def test_is_plain_exception_subclass(self):
        from src.infrastructure.errors import ApiError

        exc = InvalidPropertyValueError(message="value out of range")
        assert isinstance(exc, Exception)
        assert not isinstance(exc, ApiError)

    def test_message_preserved(self):
        exc = InvalidPropertyValueError(message="value out of range")
        assert exc.message == "value out of range"
        assert "value out of range" in str(exc)
