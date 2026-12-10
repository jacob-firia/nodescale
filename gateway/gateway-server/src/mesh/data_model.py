# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The gateway's startup check of the data model it decodes with.

The data model (``features_desc``) is the framework's fragments plus those the
product's packs register, and it is built the first time anything reads it.
A pack's fragment that was registered too late raises at registration; one
that was never registered would leave the gateway without the pack's feature
sets and alarms, and nothing else would say so. ``check_data_model`` turns
that into a startup failure.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from src.mesh import features_desc
from src.mesh.codec import array_sizes
from src.mesh.compiled_specs import compiled_set_hints

if TYPE_CHECKING:
    from collections.abc import Iterable

    from src.mesh.feature_encoder import Fragment


def check_data_model(required: Iterable[Fragment]) -> None:
    """Fail unless every fragment in ``required`` is in the assembled model.

    Reading the model builds it, so no fragment can join after this. It also
    resolves the codec's array-size table now, so a property whose array cap
    names an unknown constant fails startup rather than the first poll, and
    reads every fragment's spec file, so a spec that names a set or property
    key its fragment lacks fails startup rather than the first schema read.

    Raises:
        RuntimeError: a required fragment is not in the model; the message
            names its pack.
        CompiledSpecError: a fragment's spec file is missing or does not fit
            its sets; the message names the pack and the file.
    """
    assembled = features_desc.FRAGMENTS
    missing = [fragment.pack for fragment in required if not any(fragment is a for a in assembled)]
    if missing:
        raise RuntimeError(
            f"the data model lacks the fragment of pack(s) {', '.join(missing)}: each pack registers its "
            "fragment with features_desc.register_fragment before anything reads the data model"
        )
    array_sizes()
    compiled_set_hints()
