import { useCallback, useEffect, useState } from 'react'
import type { ApiClient } from '../services/api'
import { ApiError, isAbortError } from '../services/api'
import type { DatabaseState, HealthResponse, InfoResponse } from '../types/api'

/** One probe of one endpoint. `loading` is also the initial state: nothing is assumed healthy. */
export type Probe<T> =
  | { kind: 'loading' }
  | { kind: 'ok'; data: T }
  | { kind: 'error'; message: string }

export interface BackendStatus {
  health: Probe<HealthResponse>
  ready: Probe<DatabaseState>
  info: Probe<InfoResponse>
  /** True while any probe is in flight. */
  loading: boolean
  refresh: () => void
}

/** A sleeping backend answers after about a minute, so a failed check repeats itself. */
const RECHECK_MS = 5_000

const LOADING: Probe<never> = { kind: 'loading' }

function describe(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Unexpected error'
}

async function probe<T>(run: () => Promise<T>): Promise<Probe<T>> {
  try {
    return { kind: 'ok', data: await run() }
  } catch (error) {
    if (isAbortError(error)) throw error
    return { kind: 'error', message: describe(error) }
  }
}

/** Calls /health, /ready and /api/v1/info in parallel; `refresh` repeats them (Retry button). */
export function useBackendStatus(client: ApiClient): BackendStatus {
  const [health, setHealth] = useState<Probe<HealthResponse>>(LOADING)
  const [ready, setReady] = useState<Probe<DatabaseState>>(LOADING)
  const [info, setInfo] = useState<Probe<InfoResponse>>(LOADING)
  // Incremented by `refresh`; the effect below re-runs whenever it changes.
  const [run, setRun] = useState(0)

  useEffect(() => {
    // Cleanup aborts in-flight requests when a newer run starts or the component unmounts,
    // so a slow, stale response can never overwrite fresher state.
    const controller = new AbortController()
    const { signal } = controller
    Promise.all([
      probe(() => client.getHealth(signal)),
      probe(() => client.getReady(signal)),
      probe(() => client.getInfo(signal)),
    ])
      .then(([h, r, i]) => {
        if (signal.aborted) return
        setHealth(h)
        setReady(r)
        setInfo(i)
      })
      .catch(() => {
        /* aborted by a newer run or by unmount: nothing to report */
      })
    return () => {
      controller.abort()
    }
  }, [client, run])

  const refresh = useCallback(() => {
    setHealth(LOADING)
    setReady(LOADING)
    setInfo(LOADING)
    setRun((n) => n + 1)
  }, [])

  useEffect(() => {
    if (health.kind !== 'error') return
    const timer = setTimeout(refresh, RECHECK_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [health, refresh])

  const loading = health.kind === 'loading' || ready.kind === 'loading' || info.kind === 'loading'
  return { health, ready, info, loading, refresh }
}
