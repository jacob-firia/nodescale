# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""How the Wi-SUN card's radio operations report to the error store: one component, two severities.

The size change, the network rename and the switch all record under one
component, so an operator reads the card's errors together. A severity is a
plain ``int`` on the ``Severity`` ladder (LOW=1 .. CRITICAL=4), as
``ErrorReporterPort`` takes it, so this context need not import the
observability context to name one.
"""

#: The error-store component of every Wi-SUN card operation.
ERROR_COMPONENT = "wisun"

#: Something failed and was undone, or needs a look: the ladder's MEDIUM.
SEVERITY_MEDIUM = 2
#: Something failed and the mesh may be left down: the ladder's HIGH.
SEVERITY_HIGH = 3
