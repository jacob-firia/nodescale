# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The connector's settings: where to send, the bearer token, and how often to beat.

Stored in one JSON file on the gateway's data volume, mode 0600, because it holds the token. The
token never leaves the gateway through this module: ``public_view`` gives ``token_set`` instead.
The save never creates the file's folder, for the reason the firmware settings give: on a gateway
that folder is the volume's mount point, and creating it would hide a missing mount.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MIN_INTERVAL_S = 10
MAX_INTERVAL_S = 3600
DEFAULT_INTERVAL_S = 60
MAX_URL_LENGTH = 2048
MAX_TOKEN_LENGTH = 4096


class ConnectorSettingsError(ValueError):
    """Settings that cannot be used, with the reason an owner can act on."""


class ConnectorStorageError(OSError):
    """The settings file could not be written; the settings in force are unchanged."""


@dataclass(frozen=True)
class ConnectorSettings:
    enabled: bool = False
    url: str = ""
    token: str = ""
    heartbeat_interval_s: int = DEFAULT_INTERVAL_S

    def public_view(self) -> dict[str, Any]:
        """Everything but the token, which becomes ``token_set``."""
        return {
            "enabled": self.enabled,
            "url": self.url,
            "token_set": bool(self.token),
            "heartbeat_interval_s": self.heartbeat_interval_s,
        }


def check_url(url: str, *, allow_http: bool) -> None:
    """Raise ConnectorSettingsError unless ``url`` is one the connector may send to.

    https://, or http:// only where the gateway allows it (a development receiver): every request
    carries the bearer token in its header, and plain HTTP would hand it to the network. No
    user:password part, because a credential in the URL would surface wherever the URL does.
    """
    if len(url) > MAX_URL_LENGTH:
        raise ConnectorSettingsError(f"the URL is longer than {MAX_URL_LENGTH} characters")
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises on a bad port
    except ValueError as e:
        raise ConnectorSettingsError(f"not a URL: {e}") from None
    if parts.scheme == "http" and not allow_http:
        raise ConnectorSettingsError("the URL must be https:// (this gateway does not allow http://)")
    if parts.scheme not in ("https", "http"):
        raise ConnectorSettingsError("the URL must be https://")
    if not parts.hostname:
        raise ConnectorSettingsError("the URL names no host")
    if parts.username is not None or parts.password is not None:
        raise ConnectorSettingsError("the URL must not carry a user name or password; set the token instead")
    if parts.fragment:
        raise ConnectorSettingsError("the URL must not carry a #fragment")


def validate(settings: ConnectorSettings, *, allow_http: bool) -> ConnectorSettings:
    """Return ``settings`` if usable, else raise ConnectorSettingsError."""
    if not MIN_INTERVAL_S <= settings.heartbeat_interval_s <= MAX_INTERVAL_S:
        raise ConnectorSettingsError(
            f"heartbeat_interval_s must be between {MIN_INTERVAL_S} and {MAX_INTERVAL_S} seconds"
        )
    if len(settings.token) > MAX_TOKEN_LENGTH or any(c in settings.token for c in "\r\n"):
        raise ConnectorSettingsError(f"the token must be one line of at most {MAX_TOKEN_LENGTH} characters")
    if settings.url:
        check_url(settings.url, allow_http=allow_http)
    if settings.enabled and not settings.url:
        raise ConnectorSettingsError("set a URL before turning the connector on")
    return settings


def merge(
    current: ConnectorSettings,
    *,
    enabled: bool | None = None,
    url: str | None = None,
    token: str | None = None,
    clear_token: bool = False,
    heartbeat_interval_s: int | None = None,
) -> ConnectorSettings:
    """The settings after an owner's change: fields not given keep their value.

    An absent or empty ``token`` keeps the stored one, so a form that shows only ``token_set``
    can be saved without retyping it; ``clear_token`` removes it.
    """
    changes: dict[str, Any] = {}
    if enabled is not None:
        changes["enabled"] = enabled
    if url is not None:
        changes["url"] = url.strip()
    if clear_token:
        changes["token"] = ""
    elif token:
        changes["token"] = token
    if heartbeat_interval_s is not None:
        changes["heartbeat_interval_s"] = heartbeat_interval_s
    return replace(current, **changes)


class SettingsFile:
    """The settings file: read on start, written atomically (mode 0600) on each change."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> ConnectorSettings:
        """The stored settings, or the defaults (off) when there is no usable file."""
        try:
            raw = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return ConnectorSettings()
        if not isinstance(raw, dict):
            return ConnectorSettings()
        try:
            return ConnectorSettings(
                enabled=bool(raw.get("enabled", False)),
                url=str(raw.get("url", "")),
                token=str(raw.get("token", "")),
                heartbeat_interval_s=int(raw.get("heartbeat_interval_s", DEFAULT_INTERVAL_S)),
            )
        except (TypeError, ValueError):
            return ConnectorSettings()

    def save(self, settings: ConnectorSettings) -> None:
        folder = self.path.parent
        if not folder.is_dir():
            raise ConnectorStorageError(f"the folder {folder} does not exist")
        fd = -1
        tmp = ""
        try:
            fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{self.path.name}.", suffix=".tmp")
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as f:
                fd = -1
                json.dump(asdict(settings), f, indent=2)
                f.write("\n")
                f.flush()
                os.fsync(f.fileno())
            Path(tmp).replace(self.path)
            tmp = ""
        except OSError as e:
            raise ConnectorStorageError(e.strerror or type(e).__name__) from e
        finally:
            if fd >= 0:
                os.close(fd)
            if tmp:
                with contextlib.suppress(OSError):
                    Path(tmp).unlink()
