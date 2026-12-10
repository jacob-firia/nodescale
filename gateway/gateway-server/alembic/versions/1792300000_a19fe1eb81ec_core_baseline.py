# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""core baseline

Every table the core defines, as one revision: the first revision of the
core's line. A revision that changes these tables follows it.

It runs only on an empty database, so it creates without checking first.

Revision ID: a19fe1eb81ec
Revises:
Create Date: 2026-11-26 00:00:00.000000

"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a19fe1eb81ec"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "assertion_jti",
        sa.Column("jti", sa.String(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("redeemed_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("jti", name="pk_assertion_jti"),
    )
    op.create_index("ix_assertion_jti_expires_at", "assertion_jti", ["expires_at"], unique=False)

    op.create_table(
        "asset_tag_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("gw_rssi_threshold_dbm", sa.Float(), nullable=False, server_default=sa.text("'-60.0'")),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("tag_control_enabled", sa.Boolean(), nullable=False, server_default=sa.text("'1'")),
        sa.Column("activation_dwell_sec", sa.Integer(), nullable=False, server_default=sa.text("'45'")),
        sa.Column("clearout_grace_sec", sa.Integer(), nullable=False, server_default=sa.text("'90'")),
        sa.Column("identify_lamp_enabled", sa.Boolean(), nullable=False, server_default=sa.text("'1'")),
        sa.PrimaryKeyConstraint("id", name="pk_asset_tag_settings"),
    )

    op.create_table(
        "asset_tags",
        sa.Column("mac", sa.String(), nullable=False),
        sa.Column("type", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.PrimaryKeyConstraint("mac", name="pk_asset_tags"),
    )

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("timestamp", sa.DateTime(), nullable=True),
        sa.Column("user", sa.String(), nullable=True),
        sa.Column("action", sa.String(), nullable=True),
        sa.Column("target", sa.String(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_audit_log"),
    )

    op.create_table(
        "device_links",
        sa.Column("mesh_id", sa.String(), nullable=False),
        sa.Column("link_mac", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("address", sa.String(), nullable=False),
        sa.Column("last_heard", sa.Float(), nullable=True),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.PrimaryKeyConstraint("mesh_id", "link_mac", name="pk_device_links"),
    )
    op.create_index("ix_device_links_device_id", "device_links", ["device_id"], unique=False)

    op.create_table(
        "firmware_rollouts",
        sa.Column("rollout_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("waypoint_ids", sa.JSON(), nullable=False),
        sa.Column("firmware_targets", sa.JSON(), nullable=False),
        sa.Column("stage_percentages", sa.JSON(), nullable=False),
        sa.Column("auto_advance_stages", sa.Boolean(), nullable=False),
        sa.Column("auto_pause_threshold", sa.Integer(), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(), nullable=True),
        sa.Column("trigger_timeout_sec", sa.Integer(), nullable=False),
        sa.Column("stall_timeout_sec", sa.Integer(), nullable=False),
        sa.Column("max_retries", sa.Integer(), nullable=False),
        sa.Column("max_concurrent", sa.Integer(), nullable=False),
        sa.Column("soak_time_minutes", sa.Integer(), nullable=False),
        sa.Column("min_success_rate", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("finalized_at", sa.DateTime(), nullable=True),
        sa.Column("arm_timeout_sec", sa.Integer(), nullable=False, server_default=sa.text("'600'")),
        sa.Column("approved_stage", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("stage_timestamps", sa.JSON(), nullable=True),
        sa.Column("devices_completed", sa.Integer(), nullable=True),
        sa.Column("devices_failed", sa.Integer(), nullable=True),
        sa.Column("device_results", sa.JSON(), nullable=True),
        sa.PrimaryKeyConstraint("rollout_id", name="pk_firmware_rollouts"),
        sa.CheckConstraint(
            "status IN ('pending', 'active', 'paused', 'completed', 'failed', 'cancelled')",
            name="ck_firmware_rollouts_check_rollout_status",
        ),
    )

    op.create_table(
        "firmware_update_batches",
        sa.Column("batch_id", sa.String(), nullable=False),
        sa.Column("processor", sa.String(), nullable=False),
        sa.Column("target_version", sa.String(), nullable=False),
        sa.Column("waypoint_ids", sa.JSON(), nullable=False),
        sa.Column("total_count", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("rollout_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("completed_count", sa.Integer(), nullable=True),
        sa.Column("failed_count", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("batch_id", name="pk_firmware_update_batches"),
        sa.ForeignKeyConstraint(
            ["rollout_id"],
            ["firmware_rollouts.rollout_id"],
            name="fk_firmware_update_batches_rollout_id_firmware_rollouts",
        ),
    )

    op.create_table(
        "gateway_settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("mqtt_provider", sa.String(), nullable=True),
        sa.Column("mqtt_broker_url", sa.String(), nullable=True),
        sa.Column("mqtt_port", sa.Integer(), nullable=True),
        sa.Column("mqtt_username", sa.String(), nullable=True),
        sa.Column("mqtt_password", sa.String(), nullable=True),
        sa.Column("mqtt_tls_enabled", sa.Boolean(), nullable=True),
        sa.Column("mqtt_client_id", sa.String(), nullable=True),
        sa.Column("gateway_lat", sa.Float(), nullable=True),
        sa.Column("gateway_lng", sa.Float(), nullable=True),
        sa.Column("gateway_timezone", sa.String(), nullable=True),
        sa.Column("site_name", sa.String(), nullable=True),
        sa.Column("temperature_unit", sa.String(), nullable=True),
        sa.Column("view_model_cache_enabled", sa.Boolean(), nullable=False, server_default=sa.text("1")),
        sa.Column("length_unit", sa.String(), nullable=False, server_default=sa.text("'m'")),
        sa.Column("site_notes", sa.String(), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_gateway_settings"),
    )

    op.create_table(
        "learned_bundle",
        sa.Column("bundle_sha", sa.String(), nullable=False),
        sa.Column("app", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("pack", sa.String(), nullable=False),
        sa.Column("spec", sa.LargeBinary(), nullable=True),
        sa.Column("uploaded_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("bundle_sha", name="pk_learned_bundle"),
    )
    op.create_index("ix_learned_bundle_app_version", "learned_bundle", ["app", "version"], unique=False)

    op.create_table(
        "learned_schema",
        sa.Column("schema_sha", sa.String(), nullable=False),
        sa.Column("set_key", sa.Integer(), nullable=False),
        sa.Column("set_name", sa.String(), nullable=False),
        sa.Column("blob", sa.LargeBinary(), nullable=False),
        sa.Column("first_seen", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("schema_sha", name="pk_learned_schema"),
    )

    op.create_table(
        "learned_bundle_set",
        sa.Column("bundle_sha", sa.String(), nullable=False),
        sa.Column("set_key", sa.Integer(), nullable=False),
        sa.Column("schema_sha", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("bundle_sha", "set_key", name="pk_learned_bundle_set"),
        sa.ForeignKeyConstraint(
            ["bundle_sha"], ["learned_bundle.bundle_sha"], name="fk_learned_bundle_set_bundle_sha_learned_bundle"
        ),
        sa.ForeignKeyConstraint(
            ["schema_sha"], ["learned_schema.schema_sha"], name="fk_learned_bundle_set_schema_sha_learned_schema"
        ),
    )

    op.create_table(
        "log_formats",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("source", sa.Integer(), nullable=False),
        sa.Column("fmt", sa.String(), nullable=False),
        sa.Column("origin", sa.String(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_log_formats"),
        sa.UniqueConstraint("source", "fmt", name="uq_log_formats_source_fmt"),
    )

    op.create_table(
        "mesh_rollups",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("waypoint_id", sa.String(), nullable=False),
        sa.Column("bucket_start", sa.DateTime(), nullable=False),
        sa.Column("bucket_end", sa.DateTime(), nullable=False),
        sa.Column("polls", sa.Integer(), nullable=False),
        sa.Column("responses", sa.Integer(), nullable=False),
        sa.Column("success_pct", sa.Float(), nullable=True),
        sa.Column("rssi_avg_pct", sa.Integer(), nullable=True),
        sa.Column("rssi_worst_pct", sa.Integer(), nullable=True),
        sa.Column("rssi_samples", sa.Integer(), nullable=False, server_default=sa.text("'0'")),
        sa.Column("latency_p50_ms", sa.Float(), nullable=True),
        sa.Column("latency_p95_ms", sa.Float(), nullable=True),
        sa.Column("mesh", sa.String(), nullable=False, server_default=sa.text("'subghz'")),
        sa.PrimaryKeyConstraint("id", name="pk_mesh_rollups"),
        sa.UniqueConstraint("waypoint_id", "bucket_start", name="uq_mesh_rollups_node_bucket"),
    )
    op.create_index("ix_mesh_rollups_bucket_start", "mesh_rollups", ["bucket_start"], unique=False)

    op.create_table(
        "mesh_tuning",
        sa.Column("radio", sa.String(), nullable=False),
        sa.Column("polling_interval", sa.Integer(), nullable=True),
        sa.Column("advertisement_interval", sa.Integer(), nullable=True),
        sa.Column("offline_timeout", sa.Integer(), nullable=True),
        sa.Column("rpc_timeout", sa.Integer(), nullable=True),
        sa.Column("max_failed_polls", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("radio", name="pk_mesh_tuning"),
    )

    op.create_table(
        "mfota_sessions",
        sa.Column("campaign_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("processor", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("image_id", sa.Integer(), nullable=False),
        sa.Column("image_size", sa.Integer(), nullable=False),
        sa.Column("frag_size", sa.Integer(), nullable=False),
        sa.Column("frag_count", sa.Integer(), nullable=False),
        sa.Column("packets_per_pass", sa.Integer(), nullable=False),
        sa.Column("rate_pps", sa.Float(), nullable=False),
        sa.Column("parity", sa.Boolean(), nullable=False),
        sa.Column("waypoint_ids", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("pause_reason", sa.String(), nullable=True),
        sa.Column("pause_detail", sa.String(), nullable=True),
        sa.Column("stopped_at", sa.DateTime(), nullable=True),
        sa.Column("pass_number", sa.Integer(), nullable=False),
        sa.Column("next_packet", sa.Integer(), nullable=False),
        sa.Column("packets_sent", sa.Integer(), nullable=False),
        sa.Column("baseline_poll_success", sa.Float(), nullable=True),
        sa.Column("pass_start_pct", sa.JSON(), nullable=False),
        sa.Column("last_pass_gainers", sa.JSON(), nullable=False),
        sa.Column("passes", sa.JSON(), nullable=False),
        sa.Column("curve", sa.JSON(), nullable=False),
        sa.Column("curve_interval_s", sa.Float(), nullable=False),
        sa.Column("mesh_id", sa.String(), nullable=False, server_default=sa.text("'subghz'")),
        sa.PrimaryKeyConstraint("campaign_id", name="pk_mfota_sessions"),
    )
    op.create_index("ix_mfota_sessions_created_at", "mfota_sessions", ["created_at"], unique=False)

    op.create_table(
        "mfota_updates",
        sa.Column("update_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("created_by", sa.String(), nullable=False),
        sa.Column("mesh_id", sa.String(), nullable=False),
        sa.Column("waypoint_ids", sa.JSON(), nullable=False),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("pause_reason", sa.String(), nullable=True),
        sa.Column("pause_detail", sa.String(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("step_index", sa.Integer(), nullable=False),
        sa.Column("results", sa.JSON(), nullable=False),
        sa.PrimaryKeyConstraint("update_id", name="pk_mfota_updates"),
    )
    op.create_index("ix_mfota_updates_created_at", "mfota_updates", ["created_at"], unique=False)

    op.create_table(
        "node_log_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("ring_id", sa.Integer(), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("record", sa.LargeBinary(), nullable=False),
        sa.Column("level", sa.Integer(), nullable=False),
        sa.Column("source", sa.Integer(), nullable=False),
        sa.Column("uptime_ms", sa.Integer(), nullable=False),
        sa.Column("boot_epoch", sa.Float(), nullable=True),
        sa.Column("received_at", sa.Float(), nullable=False),
        sa.Column("lost_before", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_node_log_records"),
        sa.UniqueConstraint("device_id", "ring_id", "seq", name="uq_node_log_records_place"),
    )
    op.create_index("ix_node_log_records_device_id", "node_log_records", ["device_id", "id"], unique=False)

    op.create_table(
        "overlays",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("opacity", sa.Float(), nullable=True),
        sa.Column("rotation", sa.Float(), nullable=True),
        sa.Column("position_x1", sa.Float(), nullable=True),
        sa.Column("position_y1", sa.Float(), nullable=True),
        sa.Column("position_x2", sa.Float(), nullable=True),
        sa.Column("position_y2", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("filename", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("image", sa.LargeBinary(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_overlays"),
    )

    op.create_table(
        "waypoints",
        sa.Column("waypoint_id", sa.String(), nullable=False),
        sa.Column("device_id", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("commissioned_at", sa.DateTime(), nullable=True),
        sa.Column("commissioned_by", sa.String(), nullable=True),
        sa.Column("is_detached", sa.Boolean(), nullable=False),
        sa.Column("nv_config", sa.JSON(), nullable=True),
        sa.Column("nv_config_updated_at", sa.DateTime(), nullable=True),
        sa.Column("feature_mask", sa.Integer(), nullable=True),
        sa.PrimaryKeyConstraint("waypoint_id", name="pk_waypoints"),
        sa.UniqueConstraint("device_id", name="uq_waypoints_device_id"),
    )

    op.create_table(
        "device_notes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("waypoint_id", sa.String(), nullable=False),
        sa.Column("body", sa.String(), nullable=False),
        sa.Column("author", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_device_notes"),
        sa.ForeignKeyConstraint(
            ["waypoint_id"], ["waypoints.waypoint_id"], name="fk_device_notes_waypoint_id_waypoints", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_device_notes_waypoint_created", "device_notes", ["waypoint_id", "created_at"], unique=False)

    op.create_table(
        "property_sync",
        sa.Column("waypoint_id", sa.String(), nullable=False),
        sa.Column("feature_set", sa.String(), nullable=False),
        sa.Column("prop", sa.String(), nullable=False),
        sa.Column("desired", sa.JSON(), nullable=True),
        sa.Column("reported", sa.JSON(), nullable=True),
        sa.Column("sync_status", sa.String(), nullable=True),
        sa.Column("source_kind", sa.String(), nullable=True),
        sa.Column("source_subsystem", sa.String(), nullable=True),
        sa.Column("auto_captured", sa.Boolean(), nullable=False, server_default=sa.text("0")),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("undo_value", sa.JSON(), nullable=True),
        sa.Column("queued_at", sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint("waypoint_id", "feature_set", "prop", name="pk_property_sync"),
        sa.ForeignKeyConstraint(
            ["waypoint_id"],
            ["waypoints.waypoint_id"],
            name="fk_property_sync_waypoint_id_waypoints",
            ondelete="CASCADE",
        ),
    )


def downgrade() -> None:
    raise NotImplementedError("a baseline has no earlier revision to go back to")
