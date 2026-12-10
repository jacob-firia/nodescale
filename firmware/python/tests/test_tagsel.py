# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The BLE tag selection (lib/tagsel.py), and the org ID the tag scan matches
(lib/tags.py), on the host:

    python3 -m pytest firmware/python/tests
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "lib"))
sys.path.insert(0, os.path.dirname(__file__))

import fakes  # noqa: E402
import pytest  # noqa: E402

fakes._micropython()     # time's ticks functions, as the node has them
import tagsel  # noqa: E402

TAG_ORG = b"NSAT"   # lib/tags.py's TAG_ORG; the tests below check they agree
ADDR = bytes([0x01, 0x02, 0x03, 0x04, 0x05, 0x06])


def beacon(rssi_max, addr=ADDR):
    return (TAG_ORG + bytes(16), 3, rssi_max - 2, rssi_max, -59, 0, 0x005A, addr)


def test_mac_is_the_address_last_byte_on_top():
    seen = {}
    tagsel.heard(seen, (beacon(-50),), 1000, -70)
    assert list(seen) == [0x060504030201]


def test_below_the_threshold_is_out_of_range():
    seen = {}
    tagsel.heard(seen, (beacon(-80),), 1000, -70)
    assert seen == {}


def test_a_tag_not_heard_for_the_timeout_is_dropped():
    seen = {}
    tagsel.heard(seen, (beacon(-50),), 1000, -70)
    assert tagsel.select(seen, 31000, 30, 8)[0] == [0x060504030201]
    assert tagsel.select(seen, 31001, 30, 8)[0] == []
    assert seen == {}


def test_the_strongest_are_reported_and_more_is_overflow():
    seen = {}
    window = tuple(beacon(-40 - i, bytes([i, 0, 0, 0, 0, 0])) for i in range(10))
    tagsel.heard(seen, window, 0, -70)
    macs, rssis, over = tagsel.select(seen, 0, 30, 8)
    assert macs == list(range(8))
    assert rssis == [float(-40 - i) for i in range(8)]
    assert over
    assert not tagsel.select({1: (-50, 0)}, 0, 30, 8)[2]


def test_seen_holds_at_most_its_cap_keeping_the_strongest():
    """Many tags in range: the table stays at SEEN_MAX (one small allocation
    on the node), the strongest kept, and overflow still shows."""
    seen = {}
    window = tuple(beacon(-90 + i, bytes([i, 0, 0, 0, 0, 1])) for i in range(40))
    tagsel.heard(seen, window, 0, -100)
    assert len(seen) == tagsel.SEEN_MAX
    assert min(r for r, _ in seen.values()) == -90 + 40 - tagsel.SEEN_MAX
    tagsel.heard(seen, (beacon(-95, bytes([99, 0, 0, 0, 0, 1])),), 0, -100)        # weaker than all: left out
    assert len(seen) == tagsel.SEEN_MAX and all(r > -95 for r, _ in seen.values())
    macs, _, over = tagsel.select(seen, 0, 30, 8)
    assert over and len(macs) == 8


# The tag scan's org ID: TAG_ORG, unless the application names another in
# run(tag_org=...).

class FakeBle:
    def __init__(self):
        self.scans = []

    def scan(self, en, prefix=b"", mfg=None, window_ms=1000, duty=50):
        self.scans.append(bytes(prefix))

    def advertise(self, beacon_id, **kw):
        pass

    def on_beacon(self, callback):
        pass

    def stats(self):
        return {"windows": 0, "dropped": 0}


@pytest.fixture
def tags():
    nodescale = fakes.install()
    nodescale.ble = FakeBle()
    sys.modules["nodescale.ble"] = nodescale.ble
    sys.modules.pop("tags", None)
    import tags as mod  # noqa: E402
    yield mod
    sys.modules.pop("tags", None)


def test_the_tag_org_id_is_four_ascii_bytes_apart_from_the_node_beacon(tags):
    assert tags.TAG_ORG == TAG_ORG
    assert len(tags.TAG_ORG) == 4 and tags.TAG_ORG.isalnum()
    assert tags.TAG_ORG != tags.NODE_ORG


def test_the_scan_matches_the_project_tag_org_id_by_default(tags):
    tags.apply_scan()
    assert sys.modules["nodescale"].ble.scans == [TAG_ORG]


def run_briefly(coro):
    async def go():
        task = asyncio.create_task(coro)
        await asyncio.sleep(0.05)
        task.cancel()
    asyncio.run(go())


def test_an_application_names_its_own_tag_org_id(tags):
    run_briefly(tags.run(tag_org=b"ABCD"))
    assert sys.modules["nodescale"].ble.scans[:1] == [b"ABCD"]
