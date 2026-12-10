# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay feature constants."""

# Allowed file extensions
ALLOWED_EXTENSIONS = (".png", ".jpg", ".jpeg", ".gif")

# Extension → MIME type for stored overlay images
CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
}

# Default overlay parameters
DEFAULT_OPACITY = 1.0
DEFAULT_ROTATION = 0.0
