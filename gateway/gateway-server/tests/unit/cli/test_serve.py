# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway image's entry point serves the reference application and sets up its mesh.

The entry point reads its app's defaults as plain values, because importing the app builds it
and the mock transport must be patched in first. These tests hold those values equal to the
app's own declarations, and check the product and mesh choices the image depends on.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from src.cli.serve import run
from src.composition import demo, reference_catalog

PACK_MANIFEST = Path(__file__).resolve().parents[5] / "packs" / "demo" / "pack.yaml"


@pytest.fixture(autouse=True)
def transport_patches(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    patched: list[bool] = []
    monkeypatch.setattr(run, "_install_mock_mesh_transport", lambda: patched.append(True))
    return patched


def test_profile_matches_the_reference_application() -> None:
    manifest = yaml.safe_load(PACK_MANIFEST.read_text(encoding="utf-8"))
    assert run.REFERENCE_APP.product == reference_catalog.PRODUCT_ID
    assert run.REFERENCE_APP.border_router_default == reference_catalog.BORDER_ROUTER_DEFAULT
    assert manifest["spec"]["gateway"]["mockScenario"] == reference_catalog.MOCK_SCENARIO
    assert run.REFERENCE_APP.mock_scenario == reference_catalog.MOCK_SCENARIO
    module, _, attr = run.REFERENCE_APP.target.partition(":")
    assert module == demo.__name__
    assert attr == "app"


def test_unset_product_serves_the_reference_application_on_its_mock_fleet(transport_patches: list[bool]) -> None:
    environ: dict[str, str] = {}
    assert run.prepare(environ) == "src.composition.demo:app"
    assert environ["GATEWAY_PRODUCT"] == "demo"
    assert environ["DEV_MOCKNET_DEFAULT_SCENARIO"] == "demo"
    for name, value in run.MOCK_MESH_ENV_DEFAULTS.items():
        assert environ[name] == value
    assert transport_patches == [True]


def test_deployment_settings_win_over_the_mock_defaults() -> None:
    environ = {"GATEWAY_PRODUCT": "demo", "DEV_ENABLE_DEV_ENDPOINTS": "false", "DEV_MOCKNET_DEFAULT_SCENARIO": "x"}
    run.prepare(environ)
    assert environ["DEV_ENABLE_DEV_ENDPOINTS"] == "false"
    assert environ["DEV_MOCKNET_DEFAULT_SCENARIO"] == "x"


def test_another_product_is_refused() -> None:
    with pytest.raises(SystemExit, match="acme"):
        run.prepare({"GATEWAY_PRODUCT": "acme"})


def test_unknown_border_router_is_refused() -> None:
    with pytest.raises(SystemExit):
        run.prepare({"BORDER_ROUTER": "zigbee"})


def test_radio_files_never_give_the_mock_fleet(transport_patches: list[bool]) -> None:
    environ = {"RADIO_DIR": "/radio"}
    run.prepare(environ)
    assert "DEV_MOCKNET_AUTOSTART" not in environ
    assert transport_patches == []


def test_a_named_radio_skips_the_mock_setup(transport_patches: list[bool]) -> None:
    environ = {"BORDER_ROUTER": "wsbrd"}
    run.prepare(environ)
    assert "DEV_USE_MOCK_FIRMWARE" not in environ
    assert transport_patches == []


def test_proxy_headers_stay_on() -> None:
    settings = SimpleNamespace(API_HOST="0.0.0.0", API_PORT=8000, DEV_ENABLE_RELOAD=False)  # noqa: S104
    kwargs = run.uvicorn_kwargs(settings, {})
    assert kwargs["proxy_headers"] is True
    assert kwargs["port"] == 8000


def test_log_config_writes_everything_to_stdout() -> None:
    config = run.log_config("INFO")
    assert config["root"] == {"level": "INFO", "handlers": ["app"]}
    assert config["loggers"]["telemetry"]["propagate"] is False
    streams = {h.get("stream") for h in config["handlers"].values() if "stream" in h}
    assert streams == {"ext://sys.stdout"}
