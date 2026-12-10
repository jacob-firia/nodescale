# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Property-validation domain exceptions.

Plain ``Exception`` subclasses — NO HTTP awareness. HTTP translation
lives in ``infrastructure/errors/handler_registrations.py``, so domain
exceptions stay framework-pure.
"""

from __future__ import annotations


class InvalidPropertyValueError(Exception):
    """Raised when a property value fails validation/coercion.

    Carries the joined detail string so the HTTP handler can place it
    in the ProblemDetail ``detail`` field unchanged.

    Note: this is the *device-context* exception for validation/coercion
    failures. The advanced-editor has its own ``InvalidPropertyValueError``
    in ``src/core/devices/features/advanced/exceptions/``. Keep them
    distinct; they map to different ``type_uri`` values in the handler.
    """

    def __init__(self, detail: str) -> None:
        self.detail = detail
        super().__init__(detail)
