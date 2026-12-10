<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# Agents and a NodeScale gateway

An AI assistant can read a site, and with an operator's agent key change it, through the
gateway's own agent endpoint. The endpoint runs on the site network and needs no outside service.

- [Connect an assistant](#connect-an-assistant): your agent key, then one pasted line or the plugin.
- [tools.md](tools.md): the tools, the operations and the guide topics.
- [hooks.md](hooks.md): what a node tells an agent, and what an application author does to keep
  each promise.
- [facts-api.md](facts-api.md): the gateway routes the tools read, generated from its API.

## Connect an assistant

1. **Run the agent host.** The gateway serves `/mcp` when it is deployed with the agent overlay
   (`deploy/agent/compose.agent.yml`). On one machine, `make demo` runs the agent host beside
   the demo gateway, so its endpoint is `http://localhost:8000/mcp`. The console shows the
   endpoint as **Running** on the **Connect an agent** page. If the page says **Not running**,
   there is nothing to connect to yet.
2. **Make your agent key.** Every person who signs in, at any role, has a **My Agent Key**
   card on that page. Choose what the assistant may do and press **Create my key**:
   - **Look only (Viewer)** reads the site.
   - **Look and make changes (Operator)** also writes settings and runs operations. The write
     tools are marked destructive (MCP's `destructiveHint`), so a client that honours the hint
     asks you before each one; the gateway does not wait for that confirmation itself. A
     viewer's key can only look.

   The key acts as you: it never does more than your role now, and never more than operator,
   even for an owner. It works for a year and stops after 90 days unused; from 14 days before
   it expires, the card counts the days left, so rotate it then. The page shows it once,
   inside the line to paste; the gateway keeps no copy. **Rotate key** replaces it (the old
   one stops at once) and **Turn off** stops it. An owner can turn off anyone's key from the
   Users page, and claiming the gateway with a recovery code turns off every key. Each person
   holds one key.
3. **Connect.** With Claude Code, paste the line the card shows into a terminal:

   ```sh
   claude mcp remove -s user nodescale-<site> 2>/dev/null; claude mcp add --transport http -s user nodescale-<site> https://<gateway>/mcp --header "Authorization: Bearer <key>"
   ```

   The gateway names itself `nodescale-<site>`: its product's prefix (the `AGENT_SERVER_PREFIX`
   setting) and a slug of its site name, else its host name, at most 32 characters, so every
   tool's full name, `mcp__<name>__<tool>`, stays within Claude Code's 64. The line removes an
   entry of that name first, so pasting it again replaces it.

   Or enable the plugin in `agent-plugin/` and give it the page's MCP URL and the key. Any MCP
   client that speaks Streamable HTTP and can send a bearer header works the same way.

When the key stops working the tools answer 401, and the answer says why and names the gateway
and an owner to ask: make a new key on the same page. A 403 means your key's role does not allow
the call: a viewer's key is asking to write.

## How it signs in

The client's key never reaches the gateway's API. On every request the agent host exchanges
it at `POST /api/v1/auth/agent-session` for one session, and calls the gateway with that session.
A person's key is made at `POST /api/v1/me/agent-key`, from a password session only. Each request
on its session reads the person's account again and acts at the lowest of their role now, the
key's cap and operator, so the agent loses what the person loses at its next request. Rotating or
turning off the key, or removing the person, ends its session at once.

A cloud the gateway trusts may sign an agent token for a person instead, exchanged the same way;
its role is in the token. The only agent tokens the gateway itself signs are agent keys: an
agent token of kind `agent` that it signed is refused, expired or not, with words that send its holder to Connect an Agent. `AGENTS.md` ("Signing in") has the
rules a change to sign-in keeps.

## For contributors

- A new tool or operation gets a row in [tools.md](tools.md). The agent core's `docs.test.ts`
  fails until it has one.
- What an agent reads about a site lives in guide topics, the framework's and each pack's.
  `AGENTS.md` ("Agent content") has the rules.
- These pages, the guide and the plugin's skill use the framework's words only. The same test
  fails on a word a pack lists in its `domain-words.txt`.
