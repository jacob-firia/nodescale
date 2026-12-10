# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Registry tag client: proxies the updater sidecar's /v1/tags endpoint.

The updater sidecar holds the registry credentials. This client only forwards
the request, so the server image needs no cloud SDK.
"""

import json
import logging
import time
from typing import Optional, cast
from urllib.request import Request, urlopen

from src.core.system.constants import (
    UPDATER_DEFAULT_URL,
    UPDATER_TAGS_PATH,
    UPDATER_TIMEOUT,
    VERSION_CACHE_TTL,
)

log = logging.getLogger(__name__)


class RegistryClient:
    """Queries available image tags via the updater sidecar."""

    def __init__(
        self,
        updater_url: str = UPDATER_DEFAULT_URL,
        token: Optional[str] = None,
        cache_ttl: int = VERSION_CACHE_TTL,
    ):
        self._url = updater_url
        self._token = token
        self._cache_ttl = cache_ttl

        self._cached_tags: Optional[list[str]] = None
        self._cache_expiry: float = 0

    def list_tags(self) -> list[str]:
        """List all image tags from the registry via updater proxy.

        Returns cached result if within TTL. Returns empty list on error
        (non-fatal -- the UI will show "unable to check for updates").
        """
        now = time.time()
        if self._cached_tags is not None and now < self._cache_expiry:
            return self._cached_tags

        try:
            tags = self._fetch_tags()
        except Exception as e:  # noqa: BLE001
            log.warning("Failed to fetch registry tags: %s", e)
            return self._cached_tags or []
        self._cached_tags = tags
        self._cache_expiry = time.time() + self._cache_ttl
        return tags

    def _fetch_tags(self) -> list[str]:
        """Fetch tags from updater's /v1/tags endpoint."""
        url = f"{self._url}{UPDATER_TAGS_PATH}"

        req = Request(url)  # noqa: S310
        if self._token:
            req.add_header("Authorization", f"Bearer {self._token}")

        with urlopen(req, timeout=UPDATER_TIMEOUT) as resp:  # noqa: S310
            data = json.loads(resp.read().decode("utf-8"))
            return cast(list[str], data.get("tags", []))
