// SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
// SPDX-License-Identifier: Apache-2.0

export type {
  AgentHost,
  Caller,
  GatewayRef,
  GatewayReply,
  GatewayRequest,
  GatewayTransport,
  HistoryQuery,
  HistoryStore,
  HttpMethod,
  IdentityHost,
  Role,
  SiteRef,
} from './host.js'
export { call, GatewayError, problemDetail } from './gateway/client.js'
export {
  httpGatewayTransport,
  type HttpGateway,
  type HttpTransportOptions,
} from './gateway/http.js'
export * as facts from './gateway/facts.js'
export {
  frameworkTopics,
  parseTopic,
  section,
  sections,
  type Topic,
  FRAMEWORK_GUIDE_DIR,
} from './guide/topics.js'
export {
  buildInstructions,
  createAgentServer,
  DESTRUCTIVE,
  READ_ONLY,
  VERBS,
  type AgentServerOptions,
  type HostTool,
  type RawHostTool,
  type StructuredHostTool,
  type VerbName,
} from './server.js'
export {
  connectInProcess,
  serveStdio,
  streamableHttpHandler,
  type McpRequestInfo,
} from './transports/index.js'
export {
  GATEWAY_ID,
  singleGatewayHost,
  type SingleGatewayOptions,
} from './hosts/single-gateway.js'
export { landedState, type LandedState } from './verbs/landed-state.js'
export { OPERATIONS, type Operation } from './verbs/operations.js'
export type { AgentContext, ToolManifestEntry } from './verbs/shared.js'
export {
  fromPerson,
  NO_PERSON,
  type Answer,
  type AskField,
  type Person,
  type ToolCall,
} from './verbs/ask.js'
export {
  descriptionBytes,
  MAX_DESCRIPTION_BYTES,
  MAX_TOOLS,
  overBudget,
} from './budget.js'
