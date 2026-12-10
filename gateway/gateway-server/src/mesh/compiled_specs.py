# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Display hints for the compiled data model's feature sets.

A learned set brings its display hints in its bundle's ``spec.cbor``. A compiled
set brings them from its fragment: ``Fragment.spec`` names a spec v1 document
(``spec_v1``) beside the fragment, giving each property's label, unit, range,
enum labels and kind, and each set's alarm block, keyed by property key. A set
whose fragment names no spec, or that its spec leaves out, has no hints.

Each document is read and checked once, against the sets of its own fragment:
a document that names a set the fragment does not have, or a property key the
set does not have, or makes a read-only property writable, is refused, and the
gateway does not start (``check_data_model`` reads this at startup).
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from src.mesh import features_desc, spec_v1
from src.mesh.feature_encoder import PropAccess

if TYPE_CHECKING:
    from collections.abc import Mapping

    from src.mesh.feature_encoder import Fragment

__all__ = ["CompiledSpecError", "compiled_set_hints", "fragment_set_hints"]


class CompiledSpecError(RuntimeError):
    """A fragment's spec file is missing, unreadable or does not match the fragment's sets."""


def fragment_set_hints(fragment: Fragment) -> dict[str, Mapping[str, Any]]:
    """The hints of each set ``fragment``'s spec describes, by set name; empty when it names no spec.

    Raises:
        CompiledSpecError: the file is missing or not a spec v1 document that
            fits the fragment's sets; the message names the pack and the file.
    """
    if fragment.spec is None:
        return {}
    path = Path(fragment.spec)
    sets = {fs.name: {p.key: bool(p.access & PropAccess.WRITE) for p in fs.properties} for fs in fragment.feature_sets}
    try:
        doc = spec_v1.check(json.loads(path.read_text(encoding="utf-8")), sets)
    except (OSError, ValueError) as exc:  # SpecError and JSONDecodeError are ValueErrors
        raise CompiledSpecError(f"pack {fragment.pack}'s spec {path}: {exc}") from exc
    return dict(doc.get("sets", {}))


@functools.cache
def compiled_set_hints() -> Mapping[str, Mapping[str, Any]]:
    """The hints of every compiled set that has some, by set name, from every fragment in the model."""
    out: dict[str, Mapping[str, Any]] = {}
    for fragment in features_desc.FRAGMENTS:
        out.update(fragment_set_hints(fragment))
    return out
