# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Node feature constants."""

# Node Status
STATUS_PENDING = "Pending"
STATUS_ONLINE = "Online"
STATUS_OFFLINE = "Offline"
STATUS_ALARM = "Alarm"
STATUS_ACKNOWLEDGED = "Acknowledged"
STATUS_RTN = "RTN"
STATUS_NORMAL = "Normal"

# Link Quality
DEFAULT_LINK_QUALITY = 85

# Temperature Reporting
REPORT_HISTORY_MAX_SIZE = 150  # Max temperature reports to store per node
DEFAULT_TEMP_THRESHOLD = 32.0  # Default threshold for sensors without specific config
