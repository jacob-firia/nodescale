# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node factory for creating mock nodes from scenario configurations."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any, ClassVar, cast

from src.simulation.mock.core import secure_node
from src.simulation.mock.core.base_node import MockNode
from src.simulation.mock.scenarios.loader import set_pack_scenario_dirs

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from src.mesh.coap_rpc import CoAPRPC
    from src.mesh.udp6_rpc import UDP6RPC
    from src.simulation.mock.scenarios.schema import ScenarioNodeConfig

log = logging.getLogger(__name__)


class NodeFactory:
    """Factory for creating mock nodes from configuration."""

    # The mock-node template registry — the ONE source of truth for which
    # template names resolve to which node class (it collapses
    # the former three hand-synced declarations — this dict, schema.py's
    # NodeTemplateType Literal, and schema.py's NODE_TEMPLATES — into one).
    #
    # Empty at import: registration is the only path in (register_template), and
    # the factory carries NO eager node-class imports, so a tree without the
    # packs imports this module without pulling any pack's node classes. A
    # product's composition root calls ``compose(packs)`` to populate it (each
    # pack's templates through its mock_templates; none for the demo). Every
    # other caller that builds nodes (the standalone mock fleet, tests) composes
    # the product it means first; building a node before any composition is an
    # error, so no caller gets a product it did not name.
    _templates: ClassVar[dict[str, type]] = {}

    # True once a product's packs have composed the registry; cleared by
    # reset_templates.
    _composed: ClassVar[bool] = False

    @classmethod
    def create_node(
        cls,
        device_id: str,
        template: str,
        config: dict[str, Any],
        coap_rpc: CoAPRPC | None = None,
        udp_rpc: UDP6RPC | None = None,
    ) -> MockNode:
        """Create a single mock node.

        Args:
            device_id: Unique identifier for the node.
            template: Template name (e.g., "envsensor", "firmware_update").
            config: Template-specific configuration.
            coap_rpc: CoAP RPC instance (optional).
            udp_rpc: UDP RPC instance (optional).

        Returns:
            Created mock node.

        Raises:
            ValueError: If template is unknown.
        """
        cls._ensure_registered()
        if template not in cls._templates:
            raise ValueError(f"Unknown template '{template}'. Available: {list(cls._templates.keys())}")

        node_class = cls._templates[template]

        # Filter config to only valid kwargs for this node class
        valid_kwargs = cls._get_valid_kwargs(node_class, config)

        return cast(
            MockNode,
            node_class(
                device_id=device_id,
                coap_rpc=coap_rpc,
                udp_rpc=udp_rpc,
                **valid_kwargs,
            ),
        )

    @classmethod
    def create_nodes_from_config(
        cls,
        node_config: ScenarioNodeConfig,
        start_index: int = 0,
        coap_rpc_factory: Any = None,
        udp_rpc_factory: Any = None,
    ) -> list[MockNode]:
        """Create multiple nodes from a ScenarioNodeConfig.

        Args:
            node_config: Node configuration.
            start_index: Starting index for ID generation.
            coap_rpc_factory: Factory function (index) -> CoAPRPC.
            udp_rpc_factory: Factory function (index) -> UDP6RPC.

        Returns:
            List of created nodes.
        """
        nodes = []

        for i in range(node_config.count):
            idx = start_index + i

            # Generate the device ID
            if node_config.device_id and node_config.count == 1:
                device_id = node_config.device_id
            else:
                device_id = node_config.id_pattern.format(i=idx)

            # Create RPC instances if factories provided
            coap_rpc = coap_rpc_factory(idx) if coap_rpc_factory else None
            udp_rpc = udp_rpc_factory(idx) if udp_rpc_factory else None

            node = cls.create_node(
                device_id=device_id,
                template=node_config.template,
                config=node_config.config,
                coap_rpc=coap_rpc,
                udp_rpc=udp_rpc,
            )
            cls.apply_secure(node, node_config)
            cls.apply_emit_sparse(node, node_config)
            cls.apply_initial_alarm_bits(node, node_config)
            nodes.append(node)
            log.debug(f"Created node {device_id} from template {node_config.template}")

        return nodes

    @classmethod
    def apply_secure(cls, node: MockNode, node_config: ScenarioNodeConfig) -> None:
        """Make the node a secure firmware build when the scenario says ``secure: true``,
        holding the ``site_key`` the scenario gives it, if any."""
        if node_config.secure:
            secure_node.make_secure(node)
        if node_config.site_key:
            secure_node.give_site_key(node, bytes.fromhex(node_config.site_key))

    @classmethod
    def apply_emit_sparse(cls, node: MockNode, node_config: ScenarioNodeConfig) -> None:
        """Apply scenario-declared sparse-delta opt-ins to the node.

        Iterates `node_config.emit_sparse` and calls
        `MockNode.configure_emit_sparse` for each entry. No-op if the list
        is empty (the schema default).
        """
        for entry in node_config.emit_sparse:
            node.configure_emit_sparse(entry.feature_set, entry.prop_name, on=True)

    @classmethod
    def apply_initial_alarm_bits(cls, node: MockNode, node_config: ScenarioNodeConfig) -> None:
        """Inject initial alarm bit overrides declared in the scenario YAML.

        Reads ``node_config.config.get("initial_alarm_bits", [])`` and calls
        ``node.set_alarm_bit_override(1 << bit_num, active=True)`` for each
        bit number. No-op for a node kind without ``set_alarm_bit_override``
        (a pack's node kinds may have it).

        YAML usage::

            config:
              initial_alarm_bits: [7, 9]   # the bit numbers of the node's alarms
        """
        alarm_bits = node_config.config.get("initial_alarm_bits", [])
        if not alarm_bits:
            return
        if not hasattr(node, "set_alarm_bit_override"):
            log.warning(
                "Node %s has no set_alarm_bit_override; ignoring initial_alarm_bits",
                getattr(node, "device_id", "?"),
            )
            return
        for bit_num in alarm_bits:
            node.set_alarm_bit_override(1 << int(bit_num), active=True)  # type: ignore[attr-defined]
            log.debug("Applied initial alarm bit %d to %s", bit_num, getattr(node, "device_id", "?"))

    @classmethod
    def _get_valid_kwargs(cls, node_class: type, config: dict[str, Any]) -> dict[str, Any]:
        """Extract valid kwargs for a node class from config.

        Also converts string constants to their integer values, by the
        class's ``config_value_maps``: config key to a map of the names a
        scenario may write to the integers the node takes.

        Args:
            node_class: The node class to check against.
            config: Configuration dictionary.

        Returns:
            Filtered dictionary with only valid kwargs.
        """
        import inspect

        sig = inspect.signature(node_class.__init__)
        valid_params = set(sig.parameters.keys()) - {"self", "device_id", "coap_rpc", "udp_rpc"}

        result = {}
        for k, v in config.items():
            if k not in valid_params:
                continue

            # Convert string constants to integers where applicable
            result[k] = cls._convert_value(getattr(node_class, "config_value_maps", {}), k, v)

        return result

    @classmethod
    def _convert_value(cls, value_maps: Mapping[str, Mapping[str, int]], key: str, value: Any) -> Any:
        """Convert string constants to their integer values.

        Args:
            value_maps: The node class's ``config_value_maps``.
            key: Configuration key name.
            value: Value to potentially convert.

        Returns:
            Converted value (int if string matched a constant, otherwise unchanged).
        """
        if key not in value_maps:
            return value

        if isinstance(value, str):
            value_map = value_maps[key]
            upper_value = value.upper()
            if upper_value in value_map:
                return value_map[upper_value]
            # Log warning for unknown string values
            log.warning(f"Unknown string value '{value}' for '{key}'. " f"Valid values: {list(value_map.keys())}")

        return value

    @classmethod
    def get_available_templates(cls) -> list[str]:
        """Get list of available template names.

        Returns:
            List of template names.
        """
        cls._ensure_registered()
        return list(cls._templates.keys())

    @classmethod
    def register_template(cls, name: str, node_class: type) -> None:
        """Register a mock-node template — the sole registration path.

        The core baseline registers here via ``register_core_templates``; each
        product's composition root registers its pack's node kinds here too.
        No node class enters the registry any other way.

        Args:
            name: Template name (the string scenarios reference).
            node_class: Node class (must subclass MockNode).
        """
        if not issubclass(node_class, MockNode):
            raise TypeError(f"{node_class} must be a subclass of MockNode")
        cls._templates[name] = node_class
        log.info("Registered mock-node template: %s", name)

    @classmethod
    def compose(cls, packs: Iterable[Any]) -> None:
        """Compose the mock-template registry for a product.

        The mock-node analogue of ``model_registry.register_models``: the core
        baseline is always registered, then each of the product's packs'
        ``mock_templates``, the packs' scenario folders (``mock_scenarios``)
        for ``ScenarioLoader``, their node command verbs (``mock_verbs``)
        for ``MockNetwork.send_command`` and their control routers
        (``mock_control_routers``) for the mock control plane. A product
        refuses loudly any template none of its packs provides.

        Resets first so this process-global registry reflects exactly one
        product, and marks it composed so ``_ensure_registered`` lets nodes be
        built.
        ``register_template`` remains the sole registration primitive.
        """
        from src.composition.errors import PackConflictError
        from src.simulation.mock.control.server import set_pack_control_routers
        from src.simulation.mock.network import set_pack_command_handlers

        cls.reset_templates()
        cls.register_core_templates()
        scenario_dirs = []
        verbs = []
        control_routers = []
        owners = dict.fromkeys(cls._templates, "the core")
        for pack in packs:
            pack_id = getattr(pack, "id", "?")
            for name, node_class in getattr(pack, "mock_templates", {}).items():
                # A second template of one name would replace the first, and a
                # scenario naming it would build the other pack's node.
                if name in owners:
                    raise PackConflictError(
                        [f"mock template {name!r} of pack {pack_id!r} is already declared by {owners[name]}"]
                    )
                owners[name] = f"pack {pack_id!r}"
                cls.register_template(name, node_class)
            if getattr(pack, "mock_scenarios", None) is not None:
                scenario_dirs.append(pack.mock_scenarios)
            verbs.extend(getattr(pack, "mock_verbs", {}).items())
            control_routers.extend(getattr(pack, "mock_control_routers", ()))
        set_pack_scenario_dirs(scenario_dirs)
        set_pack_command_handlers(verbs)
        set_pack_control_routers(control_routers)
        cls._composed = True

    @classmethod
    def register_core_templates(cls) -> None:
        """Register the core (product-agnostic) mock-node templates.

        The connectivity / fault-injection and firmware / lifecycle behaviour
        nodes every product's mock fleet has — the core baseline. Their node
        classes are imported lazily *here* (not at module load) so the factory
        module stays pack-agnostic and a tree without the packs can import it
        without pulling any pack's node classes. ``register_template`` remains
        the sole primitive.

        Each of these imports only ``base_node``, the codec and the standard
        library, and none reports a pack's feature set.

        ``envsensor`` rides this core baseline rather than a pack: its
        ``envsns`` set is demo-range (key 64), and the node imports only
        ``base_node`` + the codec, so the core registers and builds it. Baseline registration is
        also what makes it resolvable under the demo composition
        (``compose(packs=[])``) — a demo-range template contributed via a pack
        hook would be invisible to that empty-pack compose.
        """
        from src.simulation.mock.nodes.connectivity import (
            ConnectivityIssueNode,
            DeafAfterNNode,
            FlapAfterNNode,
            RegisterThenDieNode,
        )
        from src.simulation.mock.nodes.envsensor import EnvSensorNode
        from src.simulation.mock.nodes.firmware import FirmwareUpdateNode
        from src.simulation.mock.nodes.schema_app import SchemaAppNode

        cls.register_template("connectivity_issue", ConnectivityIssueNode)
        cls.register_template("register_then_die", RegisterThenDieNode)
        cls.register_template("flap_after_n", FlapAfterNNode)
        cls.register_template("deaf_after_n", DeafAfterNNode)
        cls.register_template("firmware_update", FirmwareUpdateNode)
        cls.register_template("envsensor", EnvSensorNode)
        cls.register_template("schema_app", SchemaAppNode)

    @classmethod
    def _ensure_registered(cls) -> None:
        """Refuse to build a node before a product has composed the registry.

        Raises:
            RuntimeError: no ``compose(packs)`` since the last reset.
        """
        if not cls._composed:
            raise RuntimeError(
                "NodeFactory has no product composed: call NodeFactory.compose(packs) "
                "with the product's packs before building nodes"
            )

    @classmethod
    def reset_templates(cls) -> None:
        """Clear the template registry (product re-composition / test isolation).

        Drops every registered template and marks the registry uncomposed, so
        no node is built until the next composition, which starts from a clean
        registry — the demo can never inherit a pack's template a prior
        composition (or test) left behind in this process-global registry.
        """
        from src.simulation.mock.control.server import set_pack_control_routers

        cls._templates.clear()
        set_pack_scenario_dirs(())
        set_pack_control_routers(())
        cls._composed = False
