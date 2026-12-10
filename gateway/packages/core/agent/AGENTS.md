<!-- SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors -->
<!-- SPDX-License-Identifier: Apache-2.0 -->

# The agent core

One MCP server for every host: the gateway's own agent host, a cloud, and a
developer's stdio process all build it with `createAgentServer(host)`. It
serves eight verbs (`start`, `guide`, `nodes`, `landed`, `alarms`, `set`,
`invoke`, `history`), instructions assembled from `guide/` and the installed
packs' topics, and three transports (in-process, stdio, Streamable HTTP).

## Rules

- **Tools never compute what the facts API serves.** A value's unit and
  label, a node's checklist, an alarm's severity and a write's sync state come
  from the gateway (`/api/v1/facts/*`), so an agent and the console say the
  same thing. A verb filters, orders and words what it reads; if it needs a
  fact the gateway does not serve, add it to the facts API first.
- **Every write tool is destructive-annotated, every read tool read-only.**
  There is no third kind. `server.test.ts` checks each tool's annotation,
  title and output schema.
- **A host whose clients already hold its tool list can keep that list
  exactly.** `createAgentServer`'s options can drop the verbs (`verbs: false`
  or a subset), the instructions (`instructions: false` or the host's own
  text), and a host tool's title, output schema and annotations
  (`annotations: false`); a `raw` host tool writes its own MCP answer. The
  input schema a tool lists never depends on these. Every verb the server does
  register keeps its title, annotations and output schema.
- **The core imports no host.** Only its own files, Node, the MCP SDK and zod
  (`architecture.test.ts`). A host hands the core what it needs through the
  three interfaces in `src/host.ts`: identity and visibility, gateway
  transport and history store. The core holds no credentials, decides no
  permissions and records no writes: a gateway's refusal comes back as the
  tool's error, and the gateway keeps its own record of each write it takes.
- **The tool set stays within budget**: at most 12 tools and 8 KB of
  description text (`src/budget.ts`), so a host adds at most four tools to the
  eight verbs. A host that adds tools runs `overBudget` on its own server's
  tool list; it raises the limit only with the maintainers' approval on the pull request.
- `history` reads the host's history store (`HistoryStore`), never the
  gateway directly: what it holds, and how far back, is the host's.
- A write verb reports what was not done first, and tells the agent to
  confirm with `landed`: accepted is not landed.
- **A value only the person can give is never the agent's to fill in.** A
  node's name (and later a confirmation naming a node) is an argument the
  operation lists in `fromPerson`. Left out, the tool asks the person through
  MCP elicitation when the client can show a form; when it cannot (a client
  without elicitation, or the stateless HTTP host, which builds a server per
  request and so never sees the client's capabilities), the tool does nothing
  and tells the agent to ask the person and call again.

- **Every verb has an eval fixture** (`evals/`): a task, a scripted agent and
  a grade from outcomes, never from call order. A read fixture names the facts
  its answer must state, read from the gateway when it is graded; a write
  fixture names the end state the mock and the gateway must be in.
  `evals/fixtures.test.ts` fails when a verb has none or a read fixture names
  no fact. A change that breaks a tool should fail a named fixture;
  `evals/mutation.it.test.ts` checks that for `landed`.

## Layout

- `src/host.ts` the three host interfaces; `src/hosts/single-gateway.ts` a host
  for one gateway over HTTP (the stdio bin and the tests use it)
- `src/gateway/` the transport over HTTP, the client that unwraps the
  gateway's envelope and problem details, and the facts API's types
- `src/verbs/` one file per verb; `operations.ts` the operations `invoke` runs,
  `commissioning.ts` the ones only commissioning needs (`rename`), `ask.ts` how a
  tool asks the person
- `src/server.ts` registration, annotations and instructions;
  `src/transports/` the three transports; `src/bin/stdio.ts` the stdio bin
- `evals/` the eval fixtures (`fixture.ts` the shape and grader, `fixtures.ts`
  the tasks on the demo mock); `index.ts` is `@iot/agent-core/evals`, for a
  harness that gives the same tasks to a model and grades it the same way
- `guide/` the framework's topics, read by `guide` and listed in the
  instructions; the pack checker holds pack topics to the same format

## Tests

`pnpm test` runs both tiers: `unit` (a scripted gateway,
`src/testing/fake-host.ts`) and `integration` (`*.it.test.ts`, a real
gateway-server on the reference application's mock fleet, booted once; the
stdio test builds `dist/` first). `src/docs.test.ts` holds
`docs/agents/tools.md` to `VERBS`, `OPERATIONS` and the guide's topics, so a
new verb or operation needs its row there. `pnpm typecheck` and `pnpm lint`
before handing off.
