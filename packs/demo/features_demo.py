# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Demo data-model fragment: the demo product's feature sets.

envsns (a mikroBUS temp/humidity board) and the envsensor/envnode role presets.
Assembled into the data model by features_desc.py, which is the entry point:
import from there, not here.
"""

# Import generic feature encoding infrastructure: the same module objects
# features_desc.py uses. It imports this fragment under its own package (the
# gateway: src.mesh.*; scripts and the firmware build: top-level modules beside
# this file), so whether we are in a package says which encoder is the right one:
# the package's own, whatever its name.
if __package__:
    from .feature_encoder import *  # noqa: F403 -- the authoring API, feature_encoder.__all__
else:
    from feature_encoder import *  # noqa: F403


# =============================================================================
#                         FEATURE SET INTEGER KEYS
# =============================================================================
# Transmitted over the air: permanent once deployed. Allocations and ranges
# (core 1-31, other packs 32-63, demo 64-95; a few sets hold keys below these ranges) are
# recorded in the demo pack's lock, packs/demo/feature_allocation.lock.yaml;
# each set's enable-mask position stays in shared/feature_allocation.lock.yaml.

# 64 is the first demo-range key; 65-95 are free for more demo sets.
FEATURE_KEY_ENVSNS = 64  # Environmental sensing (temp/humidity) — DEMO product


# =============================================================================
#                         ENVSNS FEATURE SET  (DEMO product, key 64)
# =============================================================================
# Environmental sensing demo: a single off-the-shelf mikroBUS temp/humidity
# click board (SHT3x-class, I2C). Self-contained — config + readings + fixed-
# threshold alarms in one set. Deliberately simple: no multi-
# channel array, no dynamically configured / rate-of-change alarms (those belong to a
# fuller sensing pack).
#
# NV PERSISTENCE: the node core's images (every image that registers sets at
# run time) are generated with `--nv-layout extended` (NV_LAYOUTS in
# feature_encoder.py): a property persists at
# NV_KEY(f, p) = (feature_key << 8) | prop_key for feature keys up to 0xEF,
# and the core's own records start at 0xF000. envsns's seven RW_NV properties
# (keys 4-10: sample_interval, heater_en and the five alarm thresholds)
# persist at 0x4004-0x400A, restored when the envsensor application registers
# the set (firmware/python/docs/EnvSensor.md section 4).

# Environmental-sensor alarm IDs (bit positions in the alarm bitmask).
# All fixed alarms, allocated low and contiguous (0-4) — envsns has no dynamic
# configured alarms owning the low bits (unlike a pack with dynamic alarms, which may reserve a high bit for its
# one fixed hardware alarm). Low bits are SAFE here because the gateway keys
# alarms by (node_id, feature_set, alarm_id) — INCLUDING the feature set
# (the gateway's alarm manager). That feature_set discriminator is what keeps envsns
# TEMP_HIGH(0)/TEMP_LOW(1) from colliding with tagctl SCAN_FAULT(0)/OVERFLOW(1) on
# the shared envsensor node; avoiding particular bits could not.
ENVSNS_ALARM_ENUM = EnumDef(
    name="envsns_alarm_id_t",
    description="Environmental sensor alarm IDs (bit positions in alarm bitmask)",
    values=[
        EnumValue("ENVSNS_ALM_TEMP_HIGH",  0, "Temperature above temp_high threshold"),
        EnumValue("ENVSNS_ALM_TEMP_LOW",   1, "Temperature below temp_low threshold"),
        EnumValue("ENVSNS_ALM_HUM_HIGH",   2, "Humidity above hum_high threshold"),
        EnumValue("ENVSNS_ALM_HUM_LOW",    3, "Humidity below hum_low threshold"),
        EnumValue("ENVSNS_ALM_BRD_ABSENT", 4, "Sensor board not responding"),
    ],
)

ENVSNS_FEATURE = FeatureSet(
    name="envsns",
    key=FEATURE_KEY_ENVSNS,
    description="Environmental sensing: mikroBUS temp/humidity click board with alarms",
    # conflicts=[] is deliberate and load-bearing. The mikroBUS-socket mutual
    # exclusion with other packs' roles is enforced by
    # PRODUCT COMPOSITION, not here: the demo build contains envsns and none of
    # those; another pack's build contains those and not envsns — they never share a
    # registry. A cross-pack conflict name would break a build of the core and
    # demo fragments alone, because validate() errors when a conflict references a feature set
    # absent from the composed FEATURE_SETS (feature_encoder.py:583-586).
    conflicts=[],
    enums=[
        ENVSNS_ALARM_ENUM,
    ],
    properties=[
        # --- Readings (a temperature and humidity pair) ---
        PropDescriptor("air_temp", 1, PropType.FLOAT, PropAccess.READ,
                      description="Air temperature (C)",
                      change_detect=ChangeDetect.DEADBAND_1_0,
                      init_value=float('nan')),
        PropDescriptor("humidity", 2, PropType.FLOAT, PropAccess.READ,
                      description="Relative humidity (%)",
                      change_detect=ChangeDetect.DEADBAND_1_0,
                      init_value=float('nan')),

        # --- Sensor health (a sensor-responding flag) ---
        PropDescriptor("sensor_ok", 3, PropType.BOOL, PropAccess.READ,
                      description="Temp/humidity sensor responding",
                      init_value=False),

        # --- Sample config (NV) ---
        PropDescriptor("sample_interval", 4, PropType.UINT16, PropAccess.RW_NV,
                      description="Sensor sample interval (seconds)",
                      init_value=10),
        # The SHT40's on-chip heater for condensation clearing — config, not
        # process actuation. The envsensor
        # application pulses it after each sample while this is set.
        PropDescriptor("heater_en", 5, PropType.BOOL, PropAccess.RW_NV,
                      description="Enable sensor on-chip heater (condensation clearing)",
                      init_value=False),

        # --- Alarm thresholds (NV). The defaults are placeholders suited to a
        # warehouse demo. ---
        PropDescriptor("temp_high", 6, PropType.FLOAT, PropAccess.RW_NV,
                      description="High-temperature alarm threshold (C)",
                      init_value=60.0),
        PropDescriptor("temp_low", 7, PropType.FLOAT, PropAccess.RW_NV,
                      description="Low-temperature alarm threshold (C)",
                      init_value=-20.0),
        PropDescriptor("hum_high", 8, PropType.FLOAT, PropAccess.RW_NV,
                      description="High-humidity alarm threshold (%)",
                      init_value=85.0),
        PropDescriptor("hum_low", 9, PropType.FLOAT, PropAccess.RW_NV,
                      description="Low-humidity alarm threshold (%)",
                      init_value=15.0),
        # Single return-to-normal hysteresis band applied to all four thresholds.
        # Shaped like pwr.htrHystC. The band is on the device; the other sets
        # return to normal through gateway-side alarm rules.
        PropDescriptor("alarm_hyst", 10, PropType.FLOAT, PropAccess.RW_NV,
                      description="Return-to-normal hysteresis band applied to all "
                                  "thresholds (deg C / %RH)",
                      init_value=2.0),

        # --- Alarm status (standard quartet; keys kept <=23 for 1-byte heads) ---
        PropDescriptor("alarm", 20, PropType.UINT8, PropAccess.READ,
                      description="Overall alarm state",
                      c_field_name="alarm_state",
                      c_type_override="alarm_state_t",
                      init_value="ALARM_STATE_NO_ALARM"),
        PropDescriptor("alarms_active", 21, PropType.UINT64, PropAccess.READ,
                      description="Bitmask of alarm IDs currently active",
                      init_value=0),
        PropDescriptor("alarms_rtn", 22, PropType.UINT64, PropAccess.READ,
                      description="Bitmask of alarm IDs returned to normal",
                      init_value=0),
        PropDescriptor("alarms_ack", 23, PropType.UINT64, PropAccess.RW,
                      description="Write to acknowledge RTN alarms",
                      init_value=0),
    ],
)
# The click board is the MIKROE-4496 (Temp&Hum 15), a Sensirion SHT40: temp + RH
# only. Should the demo move to a BME280-class board, it adds barometric
# pressure — append ONE property at key 11 (do NOT renumber the alarm block):
#     PropDescriptor("pressure", 11, PropType.FLOAT, PropAccess.READ,
#                   description="Barometric pressure (hPa)",
#                   change_detect=ChangeDetect.DEADBAND_1_0,
#                   init_value=float('nan')),
# (+ press_high/press_low thresholds and two more alarm bits only if the demo
# wants pressure alarms.)

# =============================================================================
#                              ROLES
# =============================================================================

DEMO_ROLES = [
    Role(
        # DEMO product node. node + pwr are always-on and OR'd in automatically.
        # Bundles both demo showcase apps on one node — temp/humidity on the
        # mikroBUS socket, BLE tags on the node's BLE radio (no hardware contention). A
        # tags-free env-only role (features=["envsns"]) is the trivial split
        # alternative if the demo wants the two apps on separate devices.
        name="envsensor",
        features=["envsns", "tagctl"],
        description="Environmental sensing demo node (temp/humidity + BLE asset tags)",
    ),
    Role(
        # DEMO product node without BLE tags: the bare temp/humidity sensor, for
        # an image that has no tag scanner. A preset, not a capability role:
        # envsns is already envsensor's discriminator, so a gateway reports this
        # node as envsensor, and a separate role would strip envsns out of
        # envsensor's discriminators (leaving no role to name the node) while
        # adding a key to every device's role map on every product.
        name="envnode",
        features=["envsns"],
        description="Environmental sensing demo node (temp/humidity only)",
        preset_only=True,
    ),
    Role(
        # DEMO product node on Thread: the bare temp/humidity sensor plus the
        # node's own mesh report (thrdnet, owned by the OpenThread network
        # adapter). A preset for the same reason as envnode; its own name
        # because envnode images on other networks (the SIL responder) carry
        # no Thread stack to fill thrdnet.
        name="thread_envnode",
        features=["envsns", "thrdnet"],
        description="Environmental sensing demo node on Thread (temp/humidity + mesh report)",
        preset_only=True,
    ),
]


# =============================================================================
#                              FRAGMENT
# =============================================================================

DEMO_FRAGMENT = Fragment(
    pack="demo",
    feature_sets=[ENVSNS_FEATURE],
    roles=DEMO_ROLES,
    spec=spec_beside(__file__, "demo.spec.json"),
)
