# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Multicast FOTA: push one firmware image to a whole fleet over Wi-SUN multicast.

TFTP (core/firmware) is one node at a time and stays the fallback. This package
is the additive push path beside it: the gateway fragments an image, broadcasts
the fragments to [ff03::1]:2114, and enrolled nodes (a negative goal) assemble
and stage them. A multicast update (``use_cases/update_service.py``) applies what
its nodes staged itself, by a word that fetches nothing, with the rollout's step
order, commit re-send, rejoin wait and pacing defaults (``src.core.firmware.constants``);
an image a campaign run on its own staged is applied by an ordinary Rollout. See
firmware/docs/MulticastUpdate.md.
"""
