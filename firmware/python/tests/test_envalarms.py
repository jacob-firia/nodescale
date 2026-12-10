# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""envsensor's alarm rules (firmware/python/docs/EnvSensor.md 2.2), on the host:

    python3 -m pytest firmware/python/tests
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "packs", "demo", "apps", "envsensor"))

import envalarms as ea  # noqa: E402

LIMITS = (30.0, 0.0, 80.0, 20.0, 2.0)   # temp_high, temp_low, hum_high, hum_low, hyst
NAN = float("nan")


def bits(*ids):
    return sum(1 << i for i in ids)


def test_quiet_inside_the_band():
    assert ea.evaluate(0, True, 20.0, 50.0, LIMITS) == 0


def test_high_latches_above_and_clears_below_the_hysteresis():
    a = ea.evaluate(0, True, 30.5, 50.0, LIMITS)
    assert a == bits(ea.TEMP_HIGH)
    assert ea.evaluate(a, True, 29.0, 50.0, LIMITS) == a        # inside the band: held
    assert ea.evaluate(a, True, 28.0, 50.0, LIMITS) == a        # at threshold - hyst: held
    assert ea.evaluate(a, True, 27.9, 50.0, LIMITS) == 0


def test_at_the_threshold_is_not_above_it():
    assert ea.evaluate(0, True, 30.0, 80.0, LIMITS) == 0


def test_low_alarms_mirror_the_high_ones():
    a = ea.evaluate(0, True, -0.1, 19.9, LIMITS)
    assert a == bits(ea.TEMP_LOW, ea.HUM_LOW)
    assert ea.evaluate(a, True, 2.0, 22.0, LIMITS) == a
    assert ea.evaluate(a, True, 2.1, 22.1, LIMITS) == 0


def test_humidity_high():
    assert ea.evaluate(0, True, 20.0, 80.1, LIMITS) == bits(ea.HUM_HIGH)


def test_absent_sensor_raises_board_absent_and_holds_the_rest():
    a = bits(ea.TEMP_HIGH)
    gone = ea.evaluate(a, False, NAN, NAN, LIMITS)
    assert gone == bits(ea.TEMP_HIGH, ea.BRD_ABSENT)
    assert ea.evaluate(gone, True, 20.0, 50.0, LIMITS) == 0


def test_absent_from_the_start():
    assert ea.evaluate(0, False, NAN, NAN, LIMITS) == bits(ea.BRD_ABSENT)


def test_bit_numbers_match_the_data_model():
    gen = os.path.join(os.path.dirname(__file__), "..", "gen", "nodescale_features", "envsns.py")
    with open(gen) as f:
        src = f.read()
    for name in ("TEMP_HIGH", "TEMP_LOW", "HUM_HIGH", "HUM_LOW", "BRD_ABSENT"):
        assert "ENVSNS_ALM_%s = const(%d)" % (name, getattr(ea, name)) in src
