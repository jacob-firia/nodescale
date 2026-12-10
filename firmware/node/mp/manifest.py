# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# Frozen into wp2_fg25_app (TheoryOfOps.md 8.3). Applications never are.
# The files are named because a freeze with no list takes a folder in the
# filesystem's directory order, which differs between macOS and Linux and
# would make one tree freeze different images. The order is fixed, since it
# shapes the image. A new module in modules/ must be added here.
freeze("$(PORT_DIR)/modules", ("board.py", "_paths.py", "_boot.py", "_install.py"))
# The build's secure profile, which _boot.py reads (cmake/secure_profile.cmake).
freeze("$(NODESCALE_PROFILE_DIR)", "_profile.py")
include("$(MPY_DIR)/extmod/asyncio")
