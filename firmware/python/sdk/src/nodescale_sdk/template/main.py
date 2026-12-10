# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# {{name}}: a NodeScale node application.
#
# It registers its own feature set, {{name}}, declared in sets/{{name}}.json, and
# counts its samples in it. To report a real reading, add a property to
# sets/{{name}}.json, say how to show it in spec.json, and set it here with
# dm.set(). `nodescale app build` makes the bundle the gateway installs.
import asyncio

from nodescale import dm, sys
from nodescale_features import {{name}}

dm.register({{name}})


async def run():
    while True:
        dm.set({{name}}, {{name}}.SAMPLES, dm.get({{name}}, {{name}}.SAMPLES) + 1)
        await asyncio.sleep(max(1, dm.get({{name}}, {{name}}.SAMPLE_INTERVAL)))


sys.ready()
asyncio.run(run())
