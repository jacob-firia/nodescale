# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class WorldTag:
    """A tag in the simulation world: a MAC address with an optional human handle."""

    mac: int
    name: str | None = None


def _coerce_mac(value: int | str) -> int:
    """Accept int or hex string ('0xABC...') and return int. Raises ValueError otherwise."""
    if isinstance(value, int):
        return value
    try:
        return int(value, 16) if value.lower().startswith("0x") else int(value)
    except ValueError as exc:
        raise ValueError(f"mac '{value}' is not valid") from exc


class WorldTagRegistry:
    """Scenario-level pool of tags. Owned by MockNetwork (production) or
    E2EHarness (tests). Decoupled from TagScanner; callers cascade
    side-effects to scanners themselves."""

    def __init__(self) -> None:
        self._tags_by_mac: dict[int, WorldTag] = {}
        self._tags_by_name: dict[str, WorldTag] = {}
        self._observers: dict[int, set[str]] = {}

    def register(self, mac: int, name: str | None = None) -> WorldTag:
        existing = self._tags_by_mac.get(mac)
        if existing is not None:
            if name is not None and existing.name != name:
                if existing.name is not None:
                    self._tags_by_name.pop(existing.name, None)
                existing.name = name
                self._tags_by_name[name] = existing
            return existing
        tag = WorldTag(mac=mac, name=name)
        self._tags_by_mac[mac] = tag
        if name is not None:
            self._tags_by_name[name] = tag
        return tag

    def resolve(self, name_or_mac: str | int) -> WorldTag:
        """Look up by name or MAC.

        Raises:
            KeyError: tag is not registered.
            ValueError: name_or_mac is a malformed hex string.
        """
        if isinstance(name_or_mac, int):
            tag = self._tags_by_mac.get(name_or_mac)
            if tag is None:
                raise KeyError(f"tag with mac 0x{name_or_mac:X} not registered")
            return tag
        if name_or_mac.lower().startswith("0x") or name_or_mac.isdigit():
            return self.resolve(_coerce_mac(name_or_mac))
        tag = self._tags_by_name.get(name_or_mac)
        if tag is None:
            raise KeyError(f"tag named '{name_or_mac}' not registered")
        return tag

    def get_by_mac(self, mac: int) -> WorldTag | None:
        return self._tags_by_mac.get(mac)

    def get_by_name(self, name: str) -> WorldTag | None:
        return self._tags_by_name.get(name)

    def all_tags(self) -> list[WorldTag]:
        return list(self._tags_by_mac.values())

    def record_observation(self, mac: int, device_id: str) -> None:
        """Mark `device_id` as currently observing this tag.
        Idempotent. Caller is responsible for adding it to the scanner's table.

        Raises:
            KeyError: tag at `mac` is not registered. Callers that want
                auto-registration should call `register(mac)` first.
        """
        if mac not in self._tags_by_mac:
            raise KeyError(f"tag with mac 0x{mac:X} not registered")
        self._observers.setdefault(mac, set()).add(device_id)

    def drop_observation(self, mac: int, device_id: str) -> None:
        """Mark `device_id` as no longer observing. Noop if not currently recorded.
        Cleans up the observers entry entirely when the last observer is dropped,
        so dict-key presence in _observers always means 'has at least one observer'."""
        observers = self._observers.get(mac)
        if observers is None:
            return
        observers.discard(device_id)
        if not observers:
            del self._observers[mac]

    def observers(self, mac: int) -> list[str]:
        return list(self._observers.get(mac, set()))

    def unregister(self, mac: int) -> list[str]:
        """Remove a tag from the registry. Returns the node IDs that had
        observed it, so the caller can cascade-remove from each TagScanner."""
        affected = list(self._observers.pop(mac, set()))
        tag = self._tags_by_mac.pop(mac, None)
        if tag is not None and tag.name is not None:
            self._tags_by_name.pop(tag.name, None)
        return affected
