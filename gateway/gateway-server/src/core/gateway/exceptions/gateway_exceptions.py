# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Gateway feature exceptions.

These are business-layer exceptions. The API layer will catch these
and convert them to appropriate HTTP responses.
"""


class GatewayError(Exception):
    """Base exception for gateway operations."""


class GatewayConfigError(GatewayError):
    """Gateway configuration error."""

    def __init__(self, message: str):
        super().__init__(f"Gateway config error: {message}")


class GatewayConnectionError(GatewayError):
    """Error connecting to gateway or mesh network."""

    def __init__(self, message: str):
        super().__init__(f"Gateway connection error: {message}")


class InvalidTimezoneError(GatewayConfigError):
    """Invalid timezone specified."""

    def __init__(self, timezone: str):
        self.timezone = timezone
        super().__init__(f"Invalid timezone: {timezone}")


class InvalidCoordinatesError(GatewayConfigError):
    """Invalid geographic coordinates."""

    def __init__(self, lat: float, lng: float):
        self.lat = lat
        self.lng = lng
        super().__init__(f"Invalid coordinates: ({lat}, {lng})")


class MeshNotFoundError(GatewayError):
    """The gateway has no such radio."""

    def __init__(self, radio: str):
        self.radio = radio
        super().__init__(f"This gateway has no radio '{radio}'.")


class MeshNotConfigurableError(GatewayError):
    """The radio is configured at setup, not by the gateway."""

    def __init__(self, radio: str):
        self.radio = radio
        super().__init__(
            f"Radio '{radio}' is configured when the gateway is set up; only its tuning can be changed here."
        )


class MeshUpdateInvalidError(GatewayError):
    """A mesh change that cannot be applied as asked."""


class NewNetworkNeedsConfirmationError(GatewayError):
    """A change that forms a new network, asked for without confirming it.

    Attributes:
        changes: What forms the new network, as the operator would name it.
    """

    def __init__(self, radio: str, changes: list[str]):
        self.radio = radio
        self.changes = changes
        super().__init__(
            f"Changing the {' and '.join(changes)} forms a new network on radio '{radio}'. Its stored network is "
            "cleared, and every node on it stays off the mesh until it is pointed at the new one. "
            "Send confirmNewNetwork to go ahead."
        )


class RadioServiceRestartError(GatewayError):
    """A radio service did not come back after a restart."""


class WsbrdBusyError(GatewayError):
    """Another operation on wsbrd, the mesh radio, is already running.

    Every operation that stops, starts or rewrites wsbrd passes one gate, and
    a second one is refused rather than queued: two at once leave the radio
    in a state neither expected, and an operator who pressed a button wants
    to hear now that it cannot run, not minutes later.

    Attributes:
        holder: What holds the gate, as a phrase ("a network size change").
    """

    def __init__(self, holder: str):
        self.holder = holder
        super().__init__(f"The mesh radio is busy with {holder}. Try again when it has finished.")


class RadioControlError(GatewayError):
    """wsbrd's container could not be stopped, started or restarted.

    The message is a sentence an operator can read: what was asked, and what
    Docker or the docker-socket proxy said.
    """


class WsbrdWriteError(GatewayError):
    """wsbrd.conf, or a backup of it, could not be written.

    The message says which file and what the operating system said.
    """


class WisunPreconditionError(GatewayError):
    """A Wi-SUN operation was refused before it changed anything.

    The message is server-written text for the operator: what stands in the
    way, and what to do about it.
    """


class NetworkRenameActiveError(GatewayError):
    """A job that sends to many nodes was refused because a network rename is running.

    From the first ``wisun name`` sent until the switch or a cancel, nodes
    hold or are being sent a name the gateway does not use yet. A firmware
    rollout or multicast FOTA campaign started then would reboot nodes onto
    whichever name they hold, and compete with the rename for the mesh, so
    it is refused until the rename ends.

    Attributes:
        what: What was refused, as a phrase ("a firmware rollout").
    """

    def __init__(self, what: str):
        self.what = what
        super().__init__(
            f"A network rename is running, so {what} cannot start. Switch the network or cancel the rename "
            "first: both are on the Wi-SUN card in Settings."
        )
