import { ShopError, tryDemo } from './shop'

const TIMEOUT_MS = 30_000

/** What a tool answered. A refusal is a normal answer, not an exception. */
export interface ToolAnswer {
  refused: boolean
  text: string
  data: unknown
}

interface RpcReply {
  result?: { isError?: boolean; structuredContent?: unknown; content?: { text?: string }[] }
}

/**
 * A small MCP client for the "Connect your AI" page. It calls the same public endpoint as Claude does.
 * The server is stateless and answers with plain JSON, so one request per call is enough.
 */
export async function connectMcp(baseUrl: string) {
  const token = await tryDemo(baseUrl)
  let id = 0

  async function call(tool: string, args: Record<string, unknown>): Promise<ToolAnswer> {
    id += 1
    let reply: RpcReply
    try {
      const response = await fetch(`${baseUrl}/mcp`, {
        method: 'POST',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
          Accept: 'application/json, text/event-stream',
        },
        body: JSON.stringify({ jsonrpc: '2.0', id, method: 'tools/call', params: { name: tool, arguments: args } }),
        signal: AbortSignal.timeout(TIMEOUT_MS),
      })
      if (!response.ok) throw new Error(String(response.status))
      reply = (await response.json()) as RpcReply
    } catch {
      throw new ShopError('network', 'The MCP server did not answer. Try again.')
    }
    if (!reply.result) throw new ShopError('mcp', 'The MCP server could not run this tool.')
    const text = reply.result.content?.[0]?.text ?? ''
    return {
      refused: reply.result.isError ?? false,
      text: text.replace(/^Error executing tool \w+: (\[\w+\] )?/, ''),
      data: reply.result.structuredContent,
    }
  }
  return { token, call }
}

export type Mcp = Awaited<ReturnType<typeof connectMcp>>
