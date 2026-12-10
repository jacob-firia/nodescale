#!/usr/bin/env python3
# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Write the index of which pack owns each committed nodescale_features set.

    python3 firmware/python/tools/set_owners.py           # writes gen/nodescale_features/owners.json
    python3 firmware/python/tools/set_owners.py --check   # exits 1 if it is stale

bundle.py has to refuse an application that imports another pack's set, so it
needs each set's owner. Reading that from shared/features_desc.py means every
bundle build needs the whole data model beside it. The index records the owner
and key of every set that has a committed module in python/gen/nodescale_features/,
so a bundle that imports only those builds from this folder alone.

The index is derived from the data model, like the modules it describes:
regenerate both after any change to shared/features_*.py. tests/test_set_owners.py
fails when it is stale.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PYDIR = os.path.dirname(HERE)
SHARED = os.path.normpath(os.path.join(PYDIR, "..", "..", "shared"))
GEN = os.path.join(PYDIR, "gen", "nodescale_features")
INDEX = os.path.join(GEN, "owners.json")


def build():
    """The index's text: {set name: {"pack": owner, "key": key}} for every set
    with a committed module, sorted."""
    sys.path.insert(0, SHARED)
    import features_desc

    registry = features_desc.get_registry()
    committed = {n[:-3] for n in os.listdir(GEN) if n.endswith(".py") and n != "__init__.py"}
    owners = {}
    for fragment in features_desc.FRAGMENTS:
        for fs in fragment.feature_sets:
            if fs.name in committed:
                owners[fs.name] = {"pack": fragment.pack, "key": registry.features[fs.name].key}
    missing = sorted(committed - set(owners))
    if missing:
        raise SystemExit("gen/nodescale_features has modules for sets the data model lacks: %s"
                         % ", ".join(missing))
    return json.dumps(dict(sorted(owners.items())), indent=2) + "\n"


def main():
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed index is stale")
    args = parser.parse_args()
    text = build()
    if args.check:
        try:
            with open(INDEX) as f:
                current = f.read()
        except FileNotFoundError:
            current = None
        if current != text:
            print("%s is stale; run python3 firmware/python/tools/set_owners.py"
                  % os.path.relpath(INDEX), file=sys.stderr)
            return 1
        print("%s is current" % os.path.relpath(INDEX))
        return 0
    with open(INDEX, "w", newline="\n") as f:
        f.write(text)
    print("wrote %s" % os.path.relpath(INDEX))
    return 0


if __name__ == "__main__":
    sys.exit(main())
