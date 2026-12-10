# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Overlay utility functions."""


def generate_overlay_url(overlay_id: int) -> str:
    """Generate the URL the frontend loads the overlay image from.

    The id is a cache-buster: every upload creates a new row (and id), so a
    replaced image gets a new URL and browsers never serve the old one from
    cache. The image endpoint itself ignores the query parameter.

    Args:
        overlay_id: Primary key of the overlay row

    Returns:
        URL path for the overlay image endpoint
    """
    return f"/api/v1/overlays/image?v={overlay_id}"
