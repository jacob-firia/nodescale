# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""demo = the reference application's composition root.

The reference application boots the core baseline (``src.app``) and its own
packs, nothing else: ``create_app(packs=packs())`` mounts the core baseline
routers and the demo and Zigbee packs', so a route no composed pack serves returns 404 by
construction. It is the boot target a test uses to prove the framework stands
up cleanly with no product's packs:

* **Lifespan.** Every pack contribution (ORM models, exception handlers,
  seeds, routers, mock templates, telemetry emitters) rides a
  ``PackRegistration``, so this compose wires only its own packs'.
* **Service roster.** The services a clean boot starts are a fixed roster,
  pinned by the unit tests.

This module never imports a package outside the framework, which is what keeps
that proof honest.

**The demo pack.** The demo's own device kind — the environmental sensor
(``envsns``) — rides one ``PackRegistration`` (``demo_registration``, in the
pack's folder ``src/packs/demo/``): its ``EnvSensorNodeViewModel`` joins
the ``/api/v1/devices`` view-model union, so the demo serves a real sensor kind
rather than the generic variant, and its
``/api/v1/devices/{id}/environment-trends`` route (``src/packs/demo/routes.py``)
serves the sensor's temperature and humidity series. A product that does not
compose the pack serves an envsns node as the generic variant with no trend
route.

**The Zigbee pack.** ``zigbee_registration`` (``src/packs/zigbee/``) adds Zigbee
as a protocol the 2.4 GHz radio can run, with no platform mesh, and the
``/api/v1/zigbee`` routes over Zigbee2MQTT. It shows how a radio module plugs
in through the pack contract alone.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from src.app import create_app as _core_create_app
from src.composition.reference_catalog import BORDER_ROUTER_DEFAULT
from src.packs.demo.registration import demo_registration
from src.packs.zigbee.registration import zigbee_registration

if TYPE_CHECKING:
    from fastapi import FastAPI

    from src.composition.contract import PackRegistration


def packs() -> list[PackRegistration]:
    """The packs the reference application composes on top of the core: the demo pack and Zigbee.

    The Zigbee pack costs nothing until a radio runs it: with no broker named
    (``ZIGBEE_MQTT_URL``) nothing listens, its routes answer 503, and the
    console shows its page only while the 2.4 GHz radio runs Zigbee.

    A repository that builds the reference application with packs of its own
    composes them after these, from its own composition root.
    """
    return [demo_registration(), zigbee_registration()]


def create_app() -> FastAPI:
    """Build the demo FastAPI app: the core baseline and the reference application's packs."""
    # Compose the mock-template registry for the demo's packs. It registers the
    # core baseline and marks the registry composed, so a demo scenario naming
    # another pack's template fails loud at NodeFactory.create_node with the
    # verbatim "Unknown template" ValueError instead of silently building one.
    # The compose imports only the core node classes.
    #
    # The demo's own environmental-sensor node (envsensor / envsns) is part of
    # that core baseline: its feature set is demo-range (key 64), so
    # register_core_templates registers it and demo_default.yaml can name it.
    from src.simulation.mock.scenarios.factory import NodeFactory

    product_packs = packs()
    NodeFactory.compose(packs=product_packs)
    # The demo's mesh is the mock fleet unless the gateway's BORDER_ROUTER names
    # a radio, or it has radio files (RADIO_DIR, two radios) and names none — then
    # the same app polls real nodes.
    return _core_create_app(packs=product_packs, border_router_default=BORDER_ROUTER_DEFAULT)


# App instance for ASGI servers (``uvicorn "src.composition.demo:app"``), built on first
# attribute access through a PEP 562 module ``__getattr__``, as a product's
# composition root builds its own. Building the app composes the
# process-global NodeFactory registry and the whole FastAPI surface, so an
# eager instance would make every importer of this module (one that wants only
# ``demo_registration``, say) pay for, and be side-effected by, an app it never
# uses. uvicorn resolves the target with ``getattr``, so the lazy attribute
# serves it unchanged. Cached so the app builds once per process.
_app_instance: FastAPI | None = None


def __getattr__(name: str) -> Any:
    """PEP 562 lazy module attribute: build the demo ``app`` on first access."""
    if name == "app":
        global _app_instance
        if _app_instance is None:
            _app_instance = create_app()
        return _app_instance
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
