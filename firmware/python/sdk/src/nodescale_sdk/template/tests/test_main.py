# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""{{name}}'s tests, on a laptop: `nodescale app test`.

Each test gets `node`, the application on fakes of the node's services, on a virtual clock:
`node.start()` runs main.py until it calls nodescale.sys.ready(), and `node.run_for(seconds)`
runs its tasks for that long, at once. The test plays the gateway: `node.read()` and
`node.write()` a property, `node.alarms()` and `node.ack()`, `node.net_down()` and
`node.net_up()`. This folder is never part of the bundle.
"""


def test_it_starts_and_counts_its_samples(node):
    node.start()
    node.run_for(25)
    # A sample at the start, then one every 10 s (sample_interval's initial value).
    assert node.read("{{name}}", "samples") == 3


def test_a_gateway_write_changes_how_often_it_samples(node):
    node.start()
    node.write("{{name}}", "sample_interval", 1)
    before = node.read("{{name}}", "samples")
    node.run_for(20)
    assert node.read("{{name}}", "samples") - before >= 10
