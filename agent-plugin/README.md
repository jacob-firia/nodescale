<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# NodeScale gateway plugin for Claude Code

Connects Claude Code to a NodeScale gateway's agent endpoint, so an assistant can read a site
and, with an operator's agent key, change it. The plugin has two parts:

- `.mcp.json`: one MCP server, `nodescale`, reached over Streamable HTTP at the gateway's
  `/mcp`, with your agent key as a bearer header. Its name is the bare prefix, because a
  plugin's server name is fixed when it is installed; the line the page gives names the
  gateway for its site instead.
- `skills/nodescale-gateway/`: a skill that tells the assistant how to use the tools. It begins
  with `start`, reads before it writes, writes only when asked, and confirms each write with
  `landed`.

The plugin carries no gateway address. You give it two values when you enable it:

| Option | What to give |
|---|---|
| `gateway_url` | The MCP URL the gateway console's **Connect an agent** page shows, ending in `/mcp` |
| `agent_token` | Your agent key, made on that page. It is kept in the system's credential store |

## Get your agent key

1. Sign in to the gateway console, at any role, and open **Connect an agent**.
2. Check that the agent endpoint shows **Running**. If it does not, the gateway is not running
   its agent host, so there is nothing to connect to.
3. On the **My Agent Key** card, choose **Look only (Viewer)** or **Look and make changes
   (Operator)** and press **Create my key**. The key acts as you, never above your role and
   never above operator. It works for a year and stops after 90 days unused; from 14 days
   before it expires, the card counts the days left.
4. Copy the key from the line the card shows. The page shows it only once.

When the key stops working, the tools answer 401 with the reason and an owner to ask. Make a new
key on the same card and update the plugin's `agent_token`.

## Install

```sh
claude plugin validate ./agent-plugin
claude --plugin-dir ./agent-plugin
```

Claude Code asks for both values when the plugin is enabled.

If you would rather not install the plugin, the Connect an agent page gives the one
line that adds the server by hand, with your key in it:

```sh
claude mcp remove -s user nodescale-<site> 2>/dev/null; claude mcp add --transport http -s user nodescale-<site> <gateway>/mcp --header "Authorization: Bearer <key>"
```

`nodescale-<site>` is the name the gateway serves with the key: its product's prefix and its
site name (else its host name), at most 32 characters.
