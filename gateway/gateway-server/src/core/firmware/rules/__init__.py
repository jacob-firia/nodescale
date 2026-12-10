# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Firmware rules layer — pure validation and rollout rule functions."""

from .bundle_rules import BundleError as BundleError
from .bundle_rules import BundleHeader as BundleHeader
from .bundle_rules import bundle_filename as bundle_filename
from .bundle_rules import bundle_id as bundle_id
from .bundle_rules import parse_bundle as parse_bundle
from .bundle_rules import parse_bundle_filename as parse_bundle_filename
from .bundle_rules import parse_bundle_id as parse_bundle_id
from .bundle_rules import validate_bundle_prefix as validate_bundle_prefix
from .delete_rules import is_firmware_in_active_rollout as is_firmware_in_active_rollout
from .firmware_properties import FirmwareProperties as FirmwareProperties
from .firmware_properties import get_firmware_properties as get_firmware_properties
from .firmware_rules import compare_versions as compare_versions
from .firmware_rules import compute_stage_device_counts as compute_stage_device_counts
from .firmware_rules import compute_success_rate as compute_success_rate
from .firmware_rules import derive_awaiting_approval as derive_awaiting_approval
from .firmware_rules import derive_holding_since as derive_holding_since
from .firmware_rules import has_real_firmware_activity as has_real_firmware_activity
from .firmware_rules import is_processor_timed_out as is_processor_timed_out
from .firmware_rules import should_retry_processor as should_retry_processor
from .firmware_rules import should_trigger_update as should_trigger_update
from .firmware_rules import strip_empty_stages as strip_empty_stages
from .firmware_rules import version_matches as version_matches
from .mesh_depth import compute_node_depths as compute_node_depths
from .upload_rules import check_disk_space_sufficient as check_disk_space_sufficient
from .upload_rules import check_firmware_count_within_limit as check_firmware_count_within_limit
from .upload_rules import check_path_within_root as check_path_within_root
from .upload_rules import check_size_within_limits as check_size_within_limits
from .upload_rules import compute_sha256_hex as compute_sha256_hex
from .upload_rules import files_are_identical as files_are_identical
from .upload_rules import validate_gbl_header as validate_gbl_header
from .upload_rules import validate_processor_supported as validate_processor_supported
