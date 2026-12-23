import type { DatabaseState, HealthResponse, InfoResponse } from '../types/api'

/** The request could not be completed or the response was not what the contract promises. */
export class ApiError extends Error {
  readonly kind: 'network' | 'timeout' | 'http' | 'invalid-response'
  readonly status: number | undefined

  constructor(kind: ApiError['kind'], message: string, status?: number) {
    super(message)
    this.name = 'ApiError'
    this.kind = kind
    this.status = status
  }
}

export interface ApiClient {
  readonly baseUrl: string
  getHealth(signal?: AbortSignal): Promise<HealthResponse>
  getReady(signal?: AbortSignal): Promise<DatabaseState>
  getInfo(signal?: AbortSignal): Promise<InfoResponse>
}

export const DEFAULT_TIMEOUT_MS = 10_000

/** True for the error produced when a request is cancelled. Realm-independent (duck-typed). */
export function isAbortError(error: unknown): boolean {
  return typeof error === 'object' && error !== null && 'name' in error && error.name === 'AbortError'
}

type Json = Record<string, unknown>

function isObject(value: unknown): value is Json {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function isHealth(v: unknown): v is HealthResponse {
  return isObject(v) && v.status === 'healthy' && typeof v.service === 'string'
}

function isInfo(v: unknown): v is InfoResponse {
  return (
    isObject(v) &&
    typeof v.name === 'string' &&
    typeof v.version === 'string' &&
    typeof v.environment === 'string'
  )
}

export function createApiClient(
  baseUrl: string,
  options: { fetchImpl?: typeof fetch; timeoutMs?: number } = {},
): ApiClient {
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS

  async function request(path: string, outer?: AbortSignal): Promise<{ status: number; body: unknown }> {
    const fetchImpl = options.fetchImpl ?? fetch
    const timeout = AbortSignal.timeout(timeoutMs)
    const signal = outer ? AbortSignal.any([outer, timeout]) : timeout
    let response: Response
    try {
      response = await fetchImpl(`${baseUrl}${path}`, { headers: { Accept: 'application/json' }, signal })
    } catch (error) {
      if (outer?.aborted) throw error // caller cancelled: not a failure to report
      // Decide by signal state, not `instanceof DOMException` (which fails across realms).
      if (timeout.aborted) {
        throw new ApiError('timeout', `No response from the backend within ${String(timeoutMs / 1000)}s`)
      }
      throw new ApiError('network', 'Could not reach the backend')
    }
    let body: unknown
    try {
      body = await response.json()
    } catch {
      body = undefined
    }
    return { status: response.status, body }
  }

  return {
    baseUrl,

    async getHealth(signal) {
      const { status, body } = await request('/health', signal)
      if (status !== 200) throw new ApiError('http', `Health check returned HTTP ${String(status)}`, status)
      if (!isHealth(body)) throw new ApiError('invalid-response', 'Unexpected /health response')
      return body
    },

    async getReady(signal) {
      const { status, body } = await request('/ready', signal)
      if (status === 200 && isObject(body) && body.status === 'ready' && body.database === 'connected') {
        return 'connected'
      }
      // 503 is a *valid, expected* answer meaning "backend is up, database is not".
      if (status === 503 && isObject(body) && body.status === 'not_ready') return 'unavailable'
      if (status === 200 || status === 503) throw new ApiError('invalid-response', 'Unexpected /ready response')
      throw new ApiError('http', `Readiness check returned HTTP ${String(status)}`, status)
    },

    async getInfo(signal) {
      const { status, body } = await request('/api/v1/info', signal)
      if (status !== 200) throw new ApiError('http', `Info request returned HTTP ${String(status)}`, status)
      if (!isInfo(body)) throw new ApiError('invalid-response', 'Unexpected /api/v1/info response')
      return body
    },
  }
}
