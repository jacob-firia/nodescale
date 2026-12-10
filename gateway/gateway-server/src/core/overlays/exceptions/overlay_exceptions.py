# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay domain exceptions.

Plain Exception subclasses — no HTTP awareness. Translation to HTTP responses
lives in src/infrastructure/errors/handler_registrations.py.
"""


class OverlayNotFoundError(Exception):
    """Raised when overlay is not found."""

    DETAIL = "No overlay found"

    def __init__(self) -> None:
        super().__init__(self.DETAIL)


class InvalidFileTypeError(Exception):
    """Raised when file type is not allowed."""

    ALLOWED_TYPES_DESCRIPTION = "png, jpg, jpeg, gif"

    def __init__(self, filename: str) -> None:
        """Initialize exception with invalid filename.

        Args:
            filename: Name of the invalid file
        """
        self.filename = filename
        message = f"Invalid file type for '{filename}'. " f"Allowed types: {self.ALLOWED_TYPES_DESCRIPTION}"
        super().__init__(message)
