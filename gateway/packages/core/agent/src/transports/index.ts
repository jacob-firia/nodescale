// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

/**
 * One server build, three ways to reach it: in-process (tests and evals),
 * stdio (a developer's local client) and Streamable HTTP (a host's `/mcp`).
 */

import type { IncomingMessage, ServerResponse } from 'node:http'
import { Client } from '@modelcontextprotocol/sdk/client/index.js'
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js'
import type { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'
import { StdioServerTransport } from '@modelcontextprotocol/sdk/server/stdio.js'
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js'
import { isInitializeRequest } from '@modelcontextprotocol/sdk/types.js'

/** A client connected to `server` inside this process. */
export async function connectInProcess(
  server: McpServer,
  clientName = 'in-process'
): Promise<Client> {
  const [clientSide, serverSide] = InMemoryTransport.createLinkedPair()
  await server.connect(serverSide)
  const client = new Client({ name: clientName, version: '0.0.0' })
  await client.connect(clientSide)
  return client
}

/** Serves `server` on this process's stdin and stdout until the client closes them. */
export async function serveStdio(server: McpServer): Promise<void> {
  await server.connect(new StdioServerTransport())
}

/** What a request to `/mcp` is, as far as building its server goes. */
export interface McpRequestInfo {
  /**
   * The client's `initialize`: the one request whose answer carries the
   * server's instructions, so the only one a server needs them for.
   */
  readonly initialize: boolean
}

/**
 * A Node HTTP handler for `/mcp` with no session state: each request gets its
 * own server from `makeServer`, which is where a host checks the caller and
 * builds a server for them. `body` is the parsed JSON body when the host's
 * framework has already read it; otherwise the handler reads it, so it can
 * tell `makeServer` what the request is before the server answers it.
 */
export function streamableHttpHandler(
  makeServer: (
    req: IncomingMessage,
    request: McpRequestInfo
  ) => Promise<McpServer>
): (
  req: IncomingMessage,
  res: ServerResponse,
  body?: unknown
) => Promise<void> {
  return async (req, res, given) => {
    const body =
      given === undefined && req.method === 'POST' ? await readBody(req) : given
    const messages: unknown[] = Array.isArray(body) ? body : [body]
    const server = await makeServer(req, {
      initialize: messages.some(m => isInitializeRequest(m)),
    })
    // No session id generator: stateless, a new server per request.
    const transport = new StreamableHTTPServerTransport({})
    res.on('close', () => {
      void transport.close()
      void server.close()
    })
    // The SDK's transport types its optional callbacks loosely for exactOptionalPropertyTypes.
    await server.connect(transport as Parameters<McpServer['connect']>[0])
    await transport.handleRequest(req, res, body)
  }
}

/** A request body parsed as JSON; text that is not JSON is passed on as it is, for the transport to refuse. */
async function readBody(req: IncomingMessage): Promise<unknown> {
  const chunks: Buffer[] = []
  for await (const chunk of req)
    chunks.push(Buffer.isBuffer(chunk) ? chunk : Buffer.from(String(chunk)))
  const text = Buffer.concat(chunks).toString('utf8')
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}
