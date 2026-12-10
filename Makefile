# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

# One command for each thing a newcomer does first, from this repository's root:
#
#   make setup   install the web workspace and the gateway server's environment from their locks
#   make test    the gateway server's, the web packages', the firmware host and the node Python tests
#   make build   build the web packages, the console among them
#   make demo    build, then serve the reference application on the mock mesh, with the console,
#                on port 8000, and its MCP endpoint for an AI assistant at /mcp
#
# They need git, make, a C compiler, uv and Node 22.14 or later with corepack enabled
# (`corepack enable`); README.md lists them. Each target runs the commands CONTRIBUTING.md
# documents, so the two never disagree.

.PHONY: setup test build demo

setup:
	cd gateway && pnpm install --frozen-lockfile
	cd gateway/gateway-server && uv sync --frozen

test:
	cd gateway/gateway-server && uv run --frozen pytest -q
	cd gateway && pnpm test
	$(MAKE) -C firmware/core/tests
	uv run --no-project --with pytest --with-requirements firmware/python/tools/requirements.txt \
		python -m pytest -q firmware/python/tests firmware/python/sdk/tests

build:
	cd gateway && pnpm build

# The demo's ports: the console and the gateway's API, and the agent host behind /mcp.
DEMO_PORT ?= 8000
DEMO_AGENT_PORT ?= 8090

# The gateway with no radio runs the reference application's mock fleet (src/cli/serve/run.py),
# and serves the console from the dist/ folder the build writes. It builds first, so `make setup`
# then `make demo` is enough; a second build finds turbo's cache and takes seconds. The gateway
# ships with no user: while it runs, `cd gateway/gateway-server && uv run gw-setup-code new`
# prints a one-time code that claims it from the console's sign-in page.
#
# The agent host (gateway/apps/agent-host) runs beside it, and the gateway hands it /mcp
# (DEV_AGENT_HOST_URL), as caddy does on a gateway, so an assistant connects to
# http://localhost:8000/mcp with an agent key made on the console's Connect an agent page, which
# shows that address and the line that adds it. Stopping the demo stops both.
demo: build
	NODESCALE_GATEWAY_URL=http://127.0.0.1:$(DEMO_PORT) AGENT_HOST_PORT=$(DEMO_AGENT_PORT) \
		node gateway/apps/agent-host/dist/main.js & \
	agent=$$!; trap 'kill $$agent 2> /dev/null' EXIT INT TERM; \
	cd gateway/gateway-server && \
		API_PORT=$(DEMO_PORT) DEV_AGENT_HOST_URL=http://127.0.0.1:$(DEMO_AGENT_PORT) \
		API_WEB_BUILD_DIR="$(CURDIR)/packs/demo/web/dist" \
		uv run --frozen python -m src.cli.serve.run
