# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Verify src.mesh.gateway encodes/decodes property dicts through MeshCodec.

The wire boundary is the sole place where float32 quantization
happens, and the inverse canonicalization of firmware echoes is the sole
place where raw CBOR floats get rounded back to clean decimals. This
test pins that `MeshGateway.poll_node` routes through the codec's
`encode_outbound` / `decode_inbound` and does not call the
raw `encode_message` / `decode_message` APIs from `features_desc`
directly — which would silently skip both egress
quantization and ingress canonicalization.
"""

from __future__ import annotations

import inspect
import re

import pytest

from src.mesh import gateway as mesh_gateway

pytestmark = pytest.mark.unit


# Source cached once per module so both tests read the same snapshot.
_SOURCE = inspect.getsource(mesh_gateway)


def test_mesh_gateway_calls_codec_not_legacy_registry() -> None:
    """The wire boundary must route through the codec, not the legacy
    `encode_message` / `decode_message` registry APIs. The codec owns
    float32 quantization on egress AND
    canonicalization on ingress; regressing to the raw registry APIs
    would skip both."""
    # Codec import present at module top
    assert "from src.mesh.codec import" in _SOURCE

    # At least one call site each — not just the import line — proves the
    # wire boundary is actually routed through the codec
    assert _SOURCE.count("encode_outbound(") >= 1, (
        "no encode_outbound() call sites — import present but wire boundary " "still uses the legacy encoder"
    )
    assert _SOURCE.count("decode_inbound_partial(") >= 1, (
        "no decode_inbound_partial() call sites — import present but wire boundary "
        "still uses the strict decoder; partial decode is required so per-feature "
        "schema mismatches don't sink the whole message"
    )


def test_mesh_gateway_does_not_use_legacy_features_desc_encode_decode() -> None:
    """Guard against a bypass of the codec.

    Catches any import form (order-swap, single-name, alias, module-qualified)
    that would route through encode_message / decode_message directly rather
    than through the codec.
    """
    forbidden_import = re.compile(
        r"from\s+src\.mesh\.features_desc\s+import\s+[^\n]*" r"\b(encode_message|decode_message)\b"
    )
    assert not forbidden_import.search(_SOURCE), (
        "legacy features_desc import of encode_message / decode_message is "
        "back — route the call through src.mesh.codec instead"
    )

    # Also catch module-qualified references like `features_desc.encode_message(...)`
    assert "features_desc.encode_message" not in _SOURCE
    assert "features_desc.decode_message" not in _SOURCE


def test_mesh_gateway_records_schema_mismatches_to_error_store() -> None:
    """When the codec's partial decode returns errors, mesh_gateway must record
    them to the ErrorStore so the schema_mismatch signal surfaces via the
    errors / error_stats / error_rate API. Structural check — confirms both the
    fetch and the record call site exist; the codec's own unit tests cover the
    behavior of what gets recorded."""
    assert "get_error_store(" in _SOURCE, (
        "no get_error_store() call site — schema mismatches will be silently "
        "dropped instead of surfaced via the errors API"
    )
    assert "error_store.record(" in _SOURCE, (
        "no error_store.record() call site — schema mismatches will be silently "
        "dropped instead of surfaced via the errors API"
    )
