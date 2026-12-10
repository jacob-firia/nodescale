<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The agent host

The gateway's own MCP endpoint: the agent core (`@iot/agent-core`), every verb,
over Streamable HTTP at `/mcp`, in a container of its own beside
gateway-server. An AI assistant's client reaches it through the gateway's
reverse proxy with a person's agent key, made in the console, or an agent token
a cloud the gateway trusts signed.

## How a request is served

1. The client sends its agent key or token as `Authorization: Bearer`.
2. The host exchanges the token at gateway-server's
   `POST /api/v1/auth/agent-session` for the one session it maps to.
3. It builds the agent server for that request, whose every gateway call
   carries the session as the `session` cookie. The framework's guide is read
   once, when the host starts; the server's instructions, which name each
   installed pack's topics and so ask the gateway for its packs, are built
   only for the client's `initialize`, the one answer that carries them.

No token, or one the gateway refuses (bad signature, wrong gateway, expired,
revoked, a key the person rotated or turned off, a cloud's token on a gateway
that trusts no cloud, an agent token of kind `agent` the gateway signed), is a 401 with a `WWW-Authenticate: Bearer` challenge. A gateway that
cannot be asked is a 503. The host keeps nothing between requests: stopping a
key or revoking a token ends its session at the gateway, so the next request
is refused.

## Rules

- **The client's token never leaves the host except to the exchange route.**
  Every other gateway call carries the derived session, never the token, and
  nothing the host logs contains it. `src/handler.test.ts` records every
  request a scripted gateway receives and fails if the token appears on any
  other route; the compose test checks the same against a real gateway.
- **The host decides no permission.** It lists every verb, `set` and
  `invoke` included; the session's role (for a person's key, the lowest of
  their role now, the key's cap and operator; for a cloud's token, its role
  claim) decides what the gateway allows, and a write the gateway
  refuses comes back as the tool's error (a 403 for a viewer), which the agent
  can explain.
- **Elicitation does not reach a person here.** The endpoint is stateless (a
  server per request), so a tool that needs a value only the person can give
  (a node's name) tells the agent to ask and call again; the agent core's
  `ask.ts` has the rule.
- **The reverse proxy is the way in.** The host listens on the loopback
  (`AGENT_HOST_BIND`, default `127.0.0.1`, port `AGENT_HOST_PORT`, default
  8090); Caddy's `/mcp` route forwards to it. Where nothing stands in front of
  gateway-server (`make demo`), gateway-server forwards `/mcp` the same way, to
  the host its `DEV_AGENT_HOST_URL` setting names.
- No OAuth metadata: a person makes the key in the console, not through a
  client's authorization flow, so a 401 carries a plain Bearer challenge.

## Commands

```bash
pnpm build                          # dist/main.js
pnpm test                           # unit (scripted gateway) and integration (mock gateway)
NODESCALE_GATEWAY_URL=http://127.0.0.1:8080 node dist/main.js
```

`make demo`, from the repository root, runs it beside the demo gateway (on
port 8000), which hands it `/mcp`.
