# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

import ipaddress
from typing import Any

import pydantic
import pytest
from pydantic_settings import SettingsConfigDict

from src.infrastructure.config import Settings, get_settings


class _SettingsWithoutDotenv(Settings):
    """Settings read from the process environment only, never from a ``.env``.

    Passing ``_env_file=None`` does the same at runtime, but the type checker
    builds ``Settings.__init__`` from the declared fields and does not know
    that keyword.
    """

    model_config = SettingsConfigDict(env_file=None)


class TestSettings:
    def test_mesh_settings_defaults(self, monkeypatch: Any) -> None:
        monkeypatch.delenv("MESH_COAP_PORT", raising=False)
        monkeypatch.delenv("MESH_UDP_PORT", raising=False)
        settings = _SettingsWithoutDotenv()
        assert settings.MESH_COAP_PORT == 5683
        assert settings.MESH_UDP_PORT == 2113
        assert settings.MESH_OFFLINE_TIMEOUT == 180

    def test_database_settings_defaults(self) -> None:
        settings = Settings()
        assert "sqlite" in settings.DB_URL

    def test_api_settings_defaults(self, monkeypatch: Any) -> None:
        monkeypatch.delenv("API_PORT", raising=False)
        monkeypatch.delenv("API_HOST", raising=False)
        settings = _SettingsWithoutDotenv()
        assert settings.API_HOST == "127.0.0.1"
        assert settings.API_PORT == 8000

    def test_development_settings_defaults(self) -> None:
        settings = Settings()
        # DEV_LOG_LEVEL may be set in .env, so check it exists and is a valid level
        assert settings.DEV_LOG_LEVEL in ["DEBUG", "INFO", "WARNING", "ERROR"]

    def test_get_settings_singleton(self) -> None:
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2

    def test_cors_origins_parsing(self) -> None:
        settings = Settings(API_CORS_ORIGINS="http://localhost:3000,http://localhost:5173")
        origins = settings.get_cors_origins_list()
        assert len(origins) == 2
        assert "http://localhost:3000" in origins


class TestBorderRouterSetting:
    """BORDER_ROUTER picks the mesh border router; unset defers to the product."""

    def test_unset_by_default(self, monkeypatch: Any) -> None:
        monkeypatch.delenv("BORDER_ROUTER", raising=False)
        assert _SettingsWithoutDotenv().BORDER_ROUTER is None

    def test_accepts_each_border_router(self, monkeypatch: Any) -> None:
        for kind in ("wsbrd", "openthread", "mock"):
            monkeypatch.setenv("BORDER_ROUTER", kind)
            assert kind == _SettingsWithoutDotenv().BORDER_ROUTER

    def test_an_empty_value_is_unset(self, monkeypatch: Any) -> None:
        """Compose interpolates an unset ${BORDER_ROUTER} to an empty string;
        that must read as "use the product default", not as a bad value."""
        monkeypatch.setenv("BORDER_ROUTER", "")
        assert _SettingsWithoutDotenv().BORDER_ROUTER is None

    def test_refuses_an_unknown_border_router_at_load(self, monkeypatch: Any) -> None:
        """A typo must stop the gateway at settings load, not quietly pick a default."""
        monkeypatch.setenv("BORDER_ROUTER", "otbr")
        with pytest.raises(pydantic.ValidationError, match="BORDER_ROUTER"):
            _SettingsWithoutDotenv()


class TestMockMeshTechnologySetting:
    """MOCK_MESH_TECHNOLOGY picks the shape the mock mesh draws; it defaults to Wi-SUN."""

    def test_wisun_by_default(self, monkeypatch: Any) -> None:
        monkeypatch.delenv("MOCK_MESH_TECHNOLOGY", raising=False)
        assert _SettingsWithoutDotenv().MOCK_MESH_TECHNOLOGY == "wisun"

    def test_thread_is_accepted_and_empty_is_the_default(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("MOCK_MESH_TECHNOLOGY", "thread")
        assert _SettingsWithoutDotenv().MOCK_MESH_TECHNOLOGY == "thread"
        monkeypatch.setenv("MOCK_MESH_TECHNOLOGY", "")
        assert _SettingsWithoutDotenv().MOCK_MESH_TECHNOLOGY == "wisun"

    def test_refuses_an_unknown_shape_at_load(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("MOCK_MESH_TECHNOLOGY", "zigbee")
        with pytest.raises(pydantic.ValidationError, match="MOCK_MESH_TECHNOLOGY"):
            _SettingsWithoutDotenv()


class TestAdvertisementSettings:
    """Where the 2112 advertisement goes and where the Thread mesh's comes from.

    The group is what a wsbrd gateway has always sent to, ff03::1. Each mesh
    sends its own by its own interface; the Thread mesh's leaves from the fixed
    address the radio service pins on wpan0, because nodes register back to the
    advertisement's source and the kernel's choice among wpan0's addresses moves.
    """

    def test_defaults_are_the_wisun_group_and_the_pinned_thread_address(self, monkeypatch: Any) -> None:
        for name in ("MESH_ADVERTISE_GROUP", "OPENTHREAD_GATEWAY_ADDRESS"):
            monkeypatch.delenv(name, raising=False)
        settings = _SettingsWithoutDotenv()
        assert settings.MESH_ADVERTISE_GROUP == "ff03::1"
        assert ipaddress.IPv6Address(settings.OPENTHREAD_GATEWAY_ADDRESS) == ipaddress.IPv6Address("fdde:ad00:beef::1")

    def test_a_gateway_address_is_taken_in_canonical_form(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("OPENTHREAD_GATEWAY_ADDRESS", "fdde:ad00:beef:0::2")
        assert _SettingsWithoutDotenv().OPENTHREAD_GATEWAY_ADDRESS == "fdde:ad00:beef::2"

    def test_empty_values_are_the_defaults(self, monkeypatch: Any) -> None:
        """Compose interpolates an unset variable to "" — that means the default."""
        monkeypatch.setenv("MESH_ADVERTISE_GROUP", "")
        monkeypatch.setenv("OPENTHREAD_GATEWAY_ADDRESS", "")
        settings = _SettingsWithoutDotenv()
        assert settings.MESH_ADVERTISE_GROUP == "ff03::1"
        assert ipaddress.IPv6Address(settings.OPENTHREAD_GATEWAY_ADDRESS) == ipaddress.IPv6Address("fdde:ad00:beef::1")

    def test_the_group_must_be_ipv6_multicast(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("MESH_ADVERTISE_GROUP", "fd00::1")
        with pytest.raises(pydantic.ValidationError, match="MESH_ADVERTISE_GROUP"):
            _SettingsWithoutDotenv()

    def test_the_gateway_address_must_be_an_ipv6_unicast_address(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("OPENTHREAD_GATEWAY_ADDRESS", "ff03::1")
        with pytest.raises(pydantic.ValidationError, match="OPENTHREAD_GATEWAY_ADDRESS"):
            _SettingsWithoutDotenv()
        monkeypatch.setenv("OPENTHREAD_GATEWAY_ADDRESS", "not-an-address")
        with pytest.raises(pydantic.ValidationError, match="OPENTHREAD_GATEWAY_ADDRESS"):
            _SettingsWithoutDotenv()


class TestRadioDir:
    """A two-radio gateway's radio files: set, a mesh per radio; unset, the one BORDER_ROUTER names."""

    def test_unset_by_default(self, monkeypatch: Any) -> None:
        monkeypatch.delenv("RADIO_DIR", raising=False)
        assert _SettingsWithoutDotenv().RADIO_DIR is None

    def test_empty_is_unset(self, monkeypatch: Any) -> None:
        """Compose interpolates an unset variable to "" — that means no radio files."""
        monkeypatch.setenv("RADIO_DIR", "")
        assert _SettingsWithoutDotenv().RADIO_DIR is None

    def test_a_directory_is_taken_as_given(self, monkeypatch: Any) -> None:
        monkeypatch.setenv("RADIO_DIR", "/etc/nodescale/radio")
        assert _SettingsWithoutDotenv().RADIO_DIR == "/etc/nodescale/radio"


class TestAgentServerPrefix:
    """The first part of the name an agent's host keeps this gateway under: the product's, ``nodescale`` by default."""

    def test_nodescale_by_default_and_when_empty(self, monkeypatch: Any) -> None:
        monkeypatch.delenv("AGENT_SERVER_PREFIX", raising=False)
        assert _SettingsWithoutDotenv().AGENT_SERVER_PREFIX == "nodescale"
        monkeypatch.setenv("AGENT_SERVER_PREFIX", "")
        assert _SettingsWithoutDotenv().AGENT_SERVER_PREFIX == "nodescale"

    @pytest.mark.parametrize("prefix", ["orchard", "a", "my-product-2", "abcdefghijklmnop"])
    def test_a_lower_case_name_of_up_to_16_characters_is_taken(self, monkeypatch: Any, prefix: str) -> None:
        monkeypatch.setenv("AGENT_SERVER_PREFIX", prefix)
        assert prefix == _SettingsWithoutDotenv().AGENT_SERVER_PREFIX

    @pytest.mark.parametrize(
        "prefix", ["NodeScale", "1nodescale", "-nodescale", "node scale", "node_scale", "nodé", "abcdefghijklmnopq"]
    )
    def test_any_other_prefix_stops_the_server_at_load(self, monkeypatch: Any, prefix: str) -> None:
        monkeypatch.setenv("AGENT_SERVER_PREFIX", prefix)
        with pytest.raises(pydantic.ValidationError, match="AGENT_SERVER_PREFIX"):
            _SettingsWithoutDotenv()
