<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Release checklist: the hardware checks

CI runs every test that needs no hardware. The checks here need a device that no CI runner has,
so a person runs them on a gateway with that device, from the release candidate's bundle (a
`v<VERSION>-rc.<n>` tag, `docs/release-signing.md`), before the release is published. Note each
result, with the candidate's version, in the release's pull request or its notes. A check that
fails stops the release until a fix and a new candidate pass it.

A change that adds behaviour only hardware can show adds its check here, in the same pull request.

## Zigbee: the coordinator at boot and on a replug

Docker gives zigbee2mqtt the coordinator's device only as it starts the container, so the udev
rule that `install.sh --radio zigbee` writes starts zigbee2mqtt each time the coordinator appears
(`deploy/README.md`, "Zigbee"). These checks show it does, on a gateway with a USB Zigbee
coordinator and at least one paired device.

1. **Install.** Set `ZIGBEE_SERIAL_PORT` in `/opt/nodescale/.env` to the coordinator's
   `/dev/serial/by-id/` link and run `install.sh --radio zigbee`. Expect
   `/etc/udev/rules.d/99-nodescale-zigbee.rules` to match that link (`SYMLINK==`), and
   `nodescale-gateway status` to show zigbee2mqtt running with no warning about the rule.
2. **Cold boot, coordinator attached.** Power the gateway off, wait ten seconds, power it on.
   Expect `nodescale-gateway status` to show zigbee2mqtt running, and
   `journalctl -b -u nodescale-zigbee-coordinator` to show the hook ran, starting zigbee2mqtt or
   finding it running on the coordinator.
3. **Cold boot, coordinator unplugged.** Power off, unplug the coordinator, power on, and let the
   gateway finish booting: zigbee2mqtt is stopped. Plug the coordinator in. Expect zigbee2mqtt
   running within a few seconds (`docker ps`), and the journal as in step 2 to say it started.
4. **Replug while running.** Unplug the coordinator and plug it back in. Expect zigbee2mqtt
   running on it again within a minute, and the paired device to report again in the console's
   Zigbee page. Back under new device numbers, the journal says the hook restarted zigbee2mqtt
   (a replug); back under the same ones, zigbee2mqtt stops on losing the port and Docker
   restarts it (`docker logs zigbee2mqtt`).
5. **The container's devices.** Run `docker exec zigbee2mqtt ls -l /dev`. Expect
   `zigbee-coordinator` and no other serial device of the host's.

When step 3 or 4 fails, the journal names each try the hook made and what Docker answered.
